#!/usr/bin/env python3
"""
oplus_cfg_decode.py — descifra con la propia libOplusSecurity.so (emulada con Unicorn) los
ficheros oplus_camera_*_config de /odm/etc/camera/config.
Uso:  python3 oplus_cfg_decode.py libOplusSecurity.so FICHERO_CIFRADO [-o salida.txt] [--encode]
Requiere:  pip install unicorn
"""
import sys, struct, argparse
from unicorn import *
from unicorn.arm64_const import *

ap = argparse.ArgumentParser()
ap.add_argument("lib"); ap.add_argument("inp")
ap.add_argument("-o", "--out"); ap.add_argument("--encode", action="store_true")
ap.add_argument("--ref", help="con --encode: fichero original del que copiar cabecera (4 B) y cola (4 B)")
ap.add_argument("--head", type=int, default=0, help="bytes de cabecera a saltar (los configs de cámara: 4)")
ap.add_argument("--tail", type=int, default=0, help="bytes finales a ignorar")
a = ap.parse_args()

lib = open(a.lib, "rb").read()
# --- cargar segmentos LOAD
e_phoff = struct.unpack_from("<Q", lib, 0x20)[0]
e_phentsize, e_phnum = struct.unpack_from("<HH", lib, 0x36)
BASE = 0x10000000
mu = Uc(UC_ARCH_ARM64, UC_MODE_ARM)
mu.mem_map(BASE, 0x20000)
syms = {}
for i in range(e_phnum):
    p_type, p_flags, p_off, p_va, p_pa, p_fsz, p_msz, p_al = struct.unpack_from("<IIQQQQQQ", lib, e_phoff + i * e_phentsize)
    if p_type == 1:
        mu.mem_write(BASE + p_va, lib[p_off:p_off + p_fsz])
# --- relocaciones RELATIVE
def rd64(va): return struct.unpack("<Q", bytes(mu.mem_read(BASE + va, 8)))[0]
for off, val in ((0x9d60, 0x9d60), (0x9d68, 0x4c30), (0x9d70, 0x4c18)):
    mu.mem_write(BASE + off, struct.pack("<Q", BASE + val))
# stdout/stderr GOT -> punteros a dato falso
mu.mem_write(BASE + 0x9f18, struct.pack("<Q", BASE + 0x1d000)); mu.mem_write(BASE + 0x9f20, struct.pack("<Q", BASE + 0x1d000))
# --- heap, pila, entrada
HEAP = 0x30000000; mu.mem_map(HEAP, 0x4000000)
STACK = 0x50000000; mu.mem_map(STACK, 0x100000)
data = open(a.inp, "rb").read()
data = data[a.head:len(data) - a.tail if a.tail else len(data)]
IN = 0x40000000; mu.mem_map(IN, (len(data) + 0x2000) & ~0xfff | 0x1000)
mu.mem_write(IN, data)
heap_ptr = [HEAP]
def malloc(n):
    p = (heap_ptr[0] + 15) & ~15
    heap_ptr[0] = p + n + 16
    return p
# --- hooks PLT
ENC_LEN = [None]
PLT = {0x5d00: "strlen", 0x5d10: "malloc", 0x5d20: "fprintf", 0x5d30: "free", 0x5d40: "fwrite", 0x5d50: "memset",
       0x5cd0: "nop", 0x5ce0: "nop", 0x5cf0: "nop"}
RET = BASE + 0x1f000
mu.mem_write(RET, b"\x00\x00\x00\x00")  # destino de retorno: provoca parada con hook
def hook_code(uc, addr, size, ud):
    off = addr - BASE
    if off in PLT:
        n = PLT[off]
        x0 = uc.reg_read(UC_ARM64_REG_X0); x1 = uc.reg_read(UC_ARM64_REG_X1); x2 = uc.reg_read(UC_ARM64_REG_X2)
        if n == "malloc": uc.reg_write(UC_ARM64_REG_X0, malloc(x0))
        elif n == "memset":
            uc.mem_write(x0, bytes([x1 & 0xff]) * x2)
        elif n == "strlen":
            s = 0
            while bytes(uc.mem_read(x0 + s, 1)) != b"\x00": s += 1
            uc.reg_write(UC_ARM64_REG_X0, s)
        elif n == "fprintf":
            fmt = b""
            q = x1
            while True:
                c = bytes(uc.mem_read(q, 1))
                if c == b"\x00": break
                fmt += c; q += 1
            if b"encodeLen" in fmt:
                ENC_LEN[0] = x2 & 0xffffffff
        elif n == "fwrite":
            pass
        uc.reg_write(UC_ARM64_REG_PC, uc.reg_read(UC_ARM64_REG_X30))  # simula ret
mu.hook_add(UC_HOOK_CODE, hook_code, None, BASE + 0x5cd0, BASE + 0x5d60)

fn = 0x4c78 if a.encode else 0x51c4
mu.reg_write(UC_ARM64_REG_SP, STACK + 0xf0000)
mu.reg_write(UC_ARM64_REG_X0, IN)
mu.reg_write(UC_ARM64_REG_X1, len(data))
mu.reg_write(UC_ARM64_REG_X2, 1)
mu.reg_write(UC_ARM64_REG_X30, RET)
try:
    mu.emu_start(BASE + fn, RET)
except UcError as e:
    print("error de emulación:", e, "pc=%#x" % (mu.reg_read(UC_ARM64_REG_PC) - BASE), file=sys.stderr)
    sys.exit(1)
res = mu.reg_read(UC_ARM64_REG_X0)
out = bytearray()
if a.encode:
    n = ENC_LEN[0] if ENC_LEN[0] else ((len(data) // 16) + 1) * 16
    out = bytearray(mu.mem_read(res, n))
    if a.ref:
        r = open(a.ref, "rb").read()
        out = bytearray(r[:4]) + out + bytearray(r[-4:])
while (not a.encode) and len(out) < 0x2000000:
    b = bytes(mu.mem_read(res + len(out), 1))
    if b == b"\x00": break
    out += b
open(a.out or (a.inp + ".dec"), "wb").write(out)
print("bytes de salida:", len(out), "->", a.out or (a.inp + ".dec"))
print(out[:300].decode("utf-8", "replace"))

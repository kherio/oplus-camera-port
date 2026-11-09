#!/usr/bin/env python3
"""
dex_rename.py — renombra el prefijo de paquete de los descriptores de tipo de un DEX
manteniendo la longitud (sin mover offsets) y recalcula checksum/SHA-1.

Solo toca strings que son descriptores de tipo (incluidos arrays) que empiezan por OLD.
Comprueba que la tabla de strings sigue ordenada; si no, aborta (ART lo rechazaría).
Solo librería estándar.
"""
import hashlib
import struct
import sys
import zlib


def uleb(buf, pos):
    r = s = 0
    while True:
        b = buf[pos]
        pos += 1
        r |= (b & 0x7F) << s
        if not b & 0x80:
            return r, pos
        s += 7


def skey(b):
    # orden DEX: por unidades UTF-16 (MUTF-8: \0 va como C0 80, surrogates como 2x3 bytes)
    return bytes(b).replace(b"\xc0\x80", b"\x00").decode("utf-8", "surrogatepass").encode("utf-16-be", "surrogatepass")


def fix_header(buf):
    buf[12:32] = hashlib.sha1(bytes(buf[32:])).digest()
    struct.pack_into("<I", buf, 8, zlib.adler32(bytes(buf[12:])) & 0xFFFFFFFF)


def rename(data, old, new):
    """old/new: descriptores sin 'L' ni ';' finales, p.ej. 'com/oplus/wrapper/' -> 'com/oplus/wrappez/'"""
    assert len(old) == len(new), "misma longitud"
    o, n = old.encode(), new.encode()
    buf = bytearray(data)
    n_str, off_str, n_type, off_type = struct.unpack_from("<IIII", buf, 0x38)
    offs = struct.unpack_from("<%dI" % n_str, buf, off_str)
    tstr = {struct.unpack_from("<I", buf, off_type + 4 * i)[0] for i in range(n_type)}
    changed = 0
    for i in range(n_str):
        ln, q = uleb(buf, offs[i])
        end = buf.index(b"\0", q)
        seg = buf[q:end]
        if o in seg:
            buf[q:end] = bytes(seg).replace(o, n)
            changed += 1
    # ordenación de strings
    prev = None
    for i in range(n_str):
        ln, q = uleb(buf, offs[i])
        end = buf.index(b"\0", q)
        cur = skey(buf[q:end])
        if prev is not None and not prev < cur:
            raise ValueError("strings desordenadas tras renombrar (índice %d): %r >= %r" % (i, prev, cur))
        prev = cur
    fix_header(buf)
    return bytes(buf), changed


if __name__ == "__main__":
    if len(sys.argv) != 5:
        sys.exit("uso: dex_rename.py in.dex out.dex OLD NEW")
    out, c = rename(open(sys.argv[1], "rb").read(), sys.argv[3], sys.argv[4])
    open(sys.argv[2], "wb").write(out)
    print("tipos renombrados:", c)


def nop_calls(data, cls_desc, name):
    """Sustituye por nops (0000) toda invocación (invoke-*, formato 35c, 3 unidades) a cls_desc->name.
    cls_desc p.ej. 'Landroid/app/KeyguardManager;'. Devuelve (datos, nº de llamadas anuladas)."""
    import re
    import os
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import wrapper_diff
    dx = wrapper_diff.Dex(data)
    idxs = [i for i in range(dx.n_meth)
            if dx.method_ref(i)[0] == cls_desc and dx.method_ref(i)[1].split("(")[0] == name]
    if not idxs:
        return data, 0
    buf = bytearray(data)
    n = 0
    for idx in idxs:
        lo, hi = idx & 0xFF, idx >> 8
        pat = re.compile(b"[\x6e\x6f\x70\x71\x72][\\x00-\\x5f]" + re.escape(bytes([lo, hi])), re.S)
        for m in pat.finditer(bytes(buf)):
            p = m.start()
            if p % 2:
                continue
            buf[p:p + 6] = b"\0" * 6
            n += 1
    if n:
        fix_header(buf)
    return bytes(buf), n


def patch_goto(data, cls_desc, name, proto, frm, to, expect=None):
    """En el método cls->name+proto sustituye la instrucción en la unidad `frm` (>=2 unidades) por
    goto/16 hacia la unidad `to`. expect: byte de opcode esperado en `frm` (seguro anti-errores)."""
    import os
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import wrapper_diff
    dx = wrapper_diff.Dex(data)
    d = dx.d
    cdo = dx.class_defs().get(cls_desc, (None, None, 0))[2]
    if not cdo:
        return data, 0
    p = cdo
    sf, p = uleb(d, p)
    inf, p = uleb(d, p)
    dm, p = uleb(d, p)
    vm, p = uleb(d, p)
    for count in (sf, inf):
        for _ in range(count):
            _, p = uleb(d, p)
            _, p = uleb(d, p)
    buf = bytearray(data)
    n = 0
    for count in (dm, vm):
        idx = 0
        for _ in range(count):
            diff, p = uleb(d, p)
            _acc, p = uleb(d, p)
            code, p = uleb(d, p)
            idx += diff
            mname, msig = dx.method_ref(idx)[1].split("(", 1)
            if mname == name and ("(" + msig) == proto and code:
                site = code + 16 + 2 * frm
                if expect is not None and buf[site] != expect:
                    raise ValueError("%s->%s@%#x: opcode %#x, esperaba %#x (¿otra versión de la APK?)"
                                     % (cls_desc, name, frm, buf[site], expect))
                off = to - frm
                buf[site:site + 4] = bytes([0x29, 0x00]) + struct.pack("<h", off)
                n += 1
    if n:
        fix_header(buf)
    return bytes(buf), n


STUBS = {  # tipo de retorno -> (bytes del cuerpo, registros mínimos)
    "false": (bytes([0x12, 0x00, 0x0F, 0x00]), 1, "Z"),          # const/4 v0,0 ; return v0
    "zero": (bytes([0x12, 0x00, 0x0F, 0x00]), 1, "I"),
    "null": (bytes([0x12, 0x00, 0x11, 0x00]), 1, None),          # const/4 v0,0 ; return-object v0
    "zero_long": (bytes([0x16, 0x00, 0x00, 0x00, 0x10, 0x00]), 2, "J"),  # const-wide/16 v0,0 ; return-wide v0
}


def float_stub(value):
    """Cuerpo 'const/high16 v0, <value> ; return v0' para un método que devuelve float (value con 16 bits
    bajos a cero, p. ej. 10.0, 20.0, 30.0, 40.0). Devuelve el nombre para usar en patch_stub."""
    bits = struct.unpack("<I", struct.pack("<f", float(value)))[0]
    if bits & 0xFFFF:
        raise ValueError("%s no cabe en const/high16; usa 10, 20, 30, 40..." % value)
    name = "float_%s" % value
    STUBS[name] = (bytes([0x15, 0x00, bits >> 16 & 0xFF, bits >> 24]) + bytes([0x0F, 0x00]), 1, "F")
    return name


def patch_stub(data, cls_desc, name, proto, kind):
    """Sustituye el inicio del método por 'return <neutro>' (false/0/null/0L)."""
    import os
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import wrapper_diff
    body, minregs, rtype = STUBS[kind]
    ret = proto[proto.index(")") + 1:]
    if rtype is not None and ret != rtype:
        raise ValueError("%s->%s%s: el retorno es %s, no %s" % (cls_desc, name, proto, ret, rtype))
    if rtype is None and not (ret.startswith("L") or ret.startswith("[")):
        raise ValueError("%s->%s%s: 'null' exige retorno de objeto" % (cls_desc, name, proto))
    dx = wrapper_diff.Dex(data)
    d = dx.d
    cdo = dx.class_defs().get(cls_desc, (None, None, 0))[2]
    if not cdo:
        return data, 0
    p = cdo
    sf, p = uleb(d, p)
    inf, p = uleb(d, p)
    dm, p = uleb(d, p)
    vm, p = uleb(d, p)
    for count in (sf, inf):
        for _ in range(count):
            _, p = uleb(d, p)
            _, p = uleb(d, p)
    buf = bytearray(data)
    n = 0
    for count in (dm, vm):
        idx = 0
        for _ in range(count):
            diff, p = uleb(d, p)
            _acc, p = uleb(d, p)
            code, p = uleb(d, p)
            idx += diff
            mname, msig = dx.method_ref(idx)[1].split("(", 1)
            if mname == name and ("(" + msig) == proto and code:
                regs, _ins, _outs, _tries, _dbg, insns = struct.unpack_from("<HHHHII", d, code)
                if regs < minregs or insns * 2 < len(body):
                    raise ValueError("%s->%s: método demasiado pequeño para el stub" % (cls_desc, name))
                # resto del cuerpo a nop: así el verificador de DEX decodifica una secuencia válida
                buf[code + 16:code + 16 + insns * 2] = b"\0" * (insns * 2)
                buf[code + 16:code + 16 + len(body)] = body
                n += 1
    if n:
        fix_header(buf)
    return bytes(buf), n

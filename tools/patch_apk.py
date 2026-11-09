#!/usr/bin/env python3
"""
patch_apk.py — parchea OplusCamera.apk para que use sus propias clases com.oplus.wrapper.*

  1. renombra (misma longitud) el paquete com.oplus.wrapper -> com.oplus.<NUEVO> en todos los
     classesN.dex de la APK (la ROM trae su propio com.oplus.wrapper.* incompleto y el classpath
     del sistema gana siempre a la APK)
  2. añade como classesM.dex los DEX de --shim (el oplus-framework.jar de OxygenOS 16),
     renombrados igual, y por tanto con las clases wrapper completas
  3. reescribe el zip alineado (libs .so sin comprimir a 16 KB, el resto a 4) y firma con APK Signature
     Scheme v2 usando openssl (clave nueva autofirmada, se guarda para reutilizarla)

Solo librería estándar + el binario `openssl`.

Uso:
  python3 patch_apk.py IN.apk OUT.apk --shim oplus-framework-oos16.jar [--new wrappez] [--keydir DIR]
"""
import argparse
import hashlib
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import zipfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import dex_rename  # noqa: E402

OLD = "wrapper"
DEFAULT_NOPS = ["Landroid/app/KeyguardManager;->addKeyguardLockedStateListener",
                "Landroid/app/KeyguardManager;->removeKeyguardLockedStateListener"]
# (clase, método, prototipo, desde, hasta, opcode esperado): salta un trozo del método
# r3.a(Context): lee OplusBaseConfiguration.mOplusExtraConfiguration (null en AOSP) -> usar Typeface.DEFAULT
DEFAULT_GOTOS = [("Ld6/r3;", "a", "(Landroid/content/Context;)Landroid/graphics/Typeface;", 0x0A, 0x83, 0x1C),
                 # FlashPresenter.J3: tras aplicar el flash escribe Settings.System "oplus.camera.flash"; el
                 # SettingsProvider de una ROM AOSP lo rechaza (IllegalArgumentException) y la app se cierra.
                 # Se salta solo esa escritura (0x11 iget-object -> 0x21 return-void).
                 ("Le8/j0;", "J3", "()V", 0x11, 0x21, 0x54)]
# métodos que consultan OplusExtraConfiguration (inexistente en AOSP): devolver un valor neutro
DEFAULT_STUBS = [
    ("Lc3/a;", "b", "(Landroid/content/res/Configuration;)J", "zero_long"),
    ("Lc3/a;", "c", "(Landroid/content/res/Configuration;)Loplus/content/res/OplusExtraConfiguration;", "null"),
    ("Lc3/a;", "g", "(Landroid/content/Context;)Z", "false"),
    ("Lc3/a;", "i", "(Landroid/content/Context;)Z", "false"),
]
CANDIDATES = ["wrappez", "wrapp3r", "wrappex", "wrappey", "wrapper9"]  # 'wrapper9' distinta longitud: no se usa


# ---------------------------------------------------------------- DEX
def rename_all(dexes, new_word):
    """dexes: lista (nombre, bytes). Devuelve lista renombrada o lanza ValueError."""
    old_s, new_s = "com/oplus/%s/" % OLD, "com/oplus/%s/" % new_word
    old_d, new_d = "com.oplus.%s." % OLD, "com.oplus.%s." % new_word
    out = []
    for name, data in dexes:
        try:
            nd, _ = dex_rename.rename(data, old_s, new_s)
            nd2, _ = dex_rename.rename(nd, old_d, new_d)  # strings con puntos (reflexión)
            nd = nd2
        except ValueError:
            # sin la variante con puntos
            nd, _ = dex_rename.rename(data, old_s, new_s)
        out.append((name, nd))
    return out


# ---------------------------------------------------------------- ZIP
def u16(b, o):
    return struct.unpack_from("<H", b, o)[0]


def u32(b, o):
    return struct.unpack_from("<I", b, o)[0]


class Entry:
    def __init__(self, name, method, crc, csize, usize, dt, ext_attr, flags, data=None, src=None):
        self.name, self.method, self.crc = name, method, crc
        self.csize, self.usize = csize, usize
        self.dt, self.ext_attr, self.flags = dt, ext_attr, flags
        self.data = data  # bytes ya listos (comprimidos según method)
        self.src = src    # (offset de datos crudos en el fichero origen)


def dos_time(dt):
    y, mo, d, h, mi, s = dt
    return ((y - 1980) << 9 | mo << 5 | d) & 0xFFFF, (h << 11 | mi << 5 | s // 2) & 0xFFFF


def read_entries(path):
    ents = []
    with zipfile.ZipFile(path) as z, open(path, "rb") as f:
        for zi in z.infolist():
            f.seek(zi.header_offset)
            lh = f.read(30)
            if lh[:4] != b"PK\x03\x04":
                raise ValueError("cabecera local inválida: %s" % zi.filename)
            start = zi.header_offset + 30 + u16(lh, 26) + u16(lh, 28)
            ents.append(Entry(zi.filename, zi.compress_type, zi.CRC, zi.compress_size, zi.file_size,
                              zi.date_time, zi.external_attr, zi.flag_bits & 0x0800, src=start))
    return ents


def write_zip(path, ents, srcpath):
    """Escribe el zip alineado. Devuelve (offset_cd, tamaño_cd)."""
    import zlib
    with open(path, "wb") as out, open(srcpath, "rb") as src:
        cd = []
        for e in ents:
            name = e.name.encode("utf-8")
            off = out.tell()
            hdr_len = 30 + len(name)
            pad = 0
            if e.method == 0:
                align = 16384 if e.name.endswith(".so") else 4
                pad = (-(off + hdr_len)) % align
            t, d = dos_time(e.dt)
            extra = b"\0" * pad
            out.write(struct.pack("<IHHHHHIIIHH", 0x04034B50, 20, e.flags, e.method, t, d,
                                  e.crc, e.csize, e.usize, len(name), len(extra)))
            out.write(name)
            out.write(extra)
            if e.data is not None:
                out.write(e.data)
            else:
                src.seek(e.src)
                left = e.csize
                while left:
                    chunk = src.read(min(left, 1 << 20))
                    if not chunk:
                        raise ValueError("fin de fichero inesperado en %s" % e.name)
                    out.write(chunk)
                    left -= len(chunk)
            cd.append(struct.pack("<IHHHHHHIIIHHHHHII", 0x02014B50, 20, 20, e.flags, e.method, t, d,
                                  e.crc, e.csize, e.usize, len(name), 0, 0, 0, 0, e.ext_attr, off) + name)
        cd_off = out.tell()
        blob = b"".join(cd)
        out.write(blob)
        out.write(struct.pack("<IHHHHIIH", 0x06054B50, 0, 0, len(cd), len(cd), len(blob), cd_off, 0))
    return cd_off, len(blob)


# ---------------------------------------------------------------- firma v2
def run(cmd, inp=None):
    return subprocess.run(cmd, input=inp, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True).stdout


def ensure_key(keydir):
    os.makedirs(keydir, exist_ok=True)
    k, c = os.path.join(keydir, "key.pem"), os.path.join(keydir, "cert.pem")
    if not (os.path.exists(k) and os.path.exists(c)):
        run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-keyout", k, "-out", c,
             "-subj", "/CN=oplus-camera-port", "-days", "10000"])
    return k, c


def lp(b):
    return struct.pack("<I", len(b)) + b


def sign_v2(path, keydir):
    key, cert = ensure_key(keydir)
    with open(path, "rb") as f:
        data = f.read()
    # localizar EOCD (sin comentario: está en los últimos 22 bytes)
    eocd_pos = len(data) - 22
    assert data[eocd_pos:eocd_pos + 4] == b"PK\x05\x06", "EOCD no encontrado"
    cd_size, cd_off = struct.unpack_from("<II", data, eocd_pos + 12)
    entries = data[:cd_off]
    cd = data[cd_off:eocd_pos]
    eocd = bytearray(data[eocd_pos:])

    cert_der = run(["openssl", "x509", "-in", cert, "-outform", "DER"])
    pub_der = run(["openssl", "pkey", "-in", key, "-pubout", "-outform", "DER"])

    # el digest se calcula con el cd_off del EOCD apuntando al inicio del bloque de firma
    # (= cd_off actual, porque el bloque se inserta justo ahí)
    CH = 1 << 20
    digs = []
    for blob in (entries, cd, bytes(eocd)):
        for i in range(0, len(blob), CH):
            c = blob[i:i + CH]
            digs.append(hashlib.sha256(b"\xa5" + struct.pack("<I", len(c)) + c).digest())
    top = hashlib.sha256(b"\x5a" + struct.pack("<I", len(digs)) + b"".join(digs)).digest()

    ALGO = 0x0103  # RSASSA-PKCS1-v1_5 + SHA-256
    digests = lp(struct.pack("<I", ALGO) + lp(top))
    signed_data = lp(digests) + lp(lp(cert_der)) + lp(b"")
    with tempfile.NamedTemporaryFile(delete=False) as t:
        t.write(signed_data)
        tn = t.name
    try:
        sig = run(["openssl", "dgst", "-sha256", "-sign", key, tn])
    finally:
        os.unlink(tn)
    signer = lp(signed_data) + lp(lp(struct.pack("<I", ALGO) + lp(sig))) + lp(pub_der)
    v2 = lp(lp(signer))
    pair = struct.pack("<QI", len(v2) + 4, 0x7109871A) + v2
    block_size = len(pair) + 8 + 16
    block = struct.pack("<Q", block_size) + pair + struct.pack("<Q", block_size) + b"APK Sig Block 42"
    struct.pack_into("<I", eocd, 16, cd_off + len(block))
    with open(path, "wb") as f:
        f.write(entries)
        f.write(block)
        f.write(cd)
        f.write(bytes(eocd))


# ---------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("apk")
    ap.add_argument("out")
    ap.add_argument("--shim", action="append", default=[], help="jar/apk con DEX a añadir (renombrados)")
    ap.add_argument("--nop", action="append", default=None, metavar="'Lcls;->metodo'",
                    help="anula (nop) las llamadas a ese método en la APK; repetible. Por defecto: "
                         + ", ".join(DEFAULT_NOPS))
    ap.add_argument("--max-zoom", type=float, default=None, metavar="N",
                    help="fuerza que Lv6/f1;->b()F (availableMaxDigitalZoom que lee la app) devuelva N (p. ej. 20)")
    ap.add_argument("--new", default=None, help="nuevo nombre de 7 letras en lugar de 'wrapper'")
    ap.add_argument("--keydir", default=os.path.expanduser("~/.oplus_port_key"))
    a = ap.parse_args()
    if not shutil.which("openssl"):
        sys.exit("ERROR: falta openssl (sudo apt install openssl)")

    ents = read_entries(a.apk)
    dex_re = re.compile(r"^classes(\d*)\.dex$")
    apk_dex = []
    with zipfile.ZipFile(a.apk) as z:
        for e in ents:
            if dex_re.match(e.name):
                apk_dex.append((e.name, z.read(e.name)))
    shim = []
    for s in a.shim:
        with zipfile.ZipFile(s) as z:
            for n in sorted(z.namelist()):
                if dex_re.match(n):
                    shim.append(("%s!%s" % (os.path.basename(s), n), z.read(n)))
    if not apk_dex:
        sys.exit("ERROR: la APK no tiene classes*.dex")

    for spec in (a.nop if a.nop is not None else DEFAULT_NOPS):
        cls, _, meth = spec.partition("->")
        total = 0
        for i, (n, d) in enumerate(apk_dex):
            d2, k = dex_rename.nop_calls(d, cls, meth)
            apk_dex[i] = (n, d2)
            total += k
        print("Llamadas anuladas a %s: %d" % (spec, total))

    for cls, meth, proto, frm, to, exp in DEFAULT_GOTOS:
        total = 0
        for i, (n, d) in enumerate(apk_dex):
            d2, k = dex_rename.patch_goto(d, cls, meth, proto, frm, to, exp)
            apk_dex[i] = (n, d2)
            total += k
        print("Saltos parcheados en %s->%s: %d" % (cls, meth, total))
        if total == 0:
            sys.exit("ERROR: no encuentro %s->%s%s (¿es otra versión de la APK?)" % (cls, meth, proto))

    for cls, meth, proto, kind in DEFAULT_STUBS:
        total = 0
        for i, (n, d) in enumerate(apk_dex):
            d2, k = dex_rename.patch_stub(d, cls, meth, proto, kind)
            apk_dex[i] = (n, d2)
            total += k
        print("Stub (%s) en %s->%s: %d" % (kind, cls, meth, total))
        if total == 0:
            sys.exit("ERROR: no encuentro %s->%s%s (¿es otra versión de la APK?)" % (cls, meth, proto))

    if a.max_zoom:
        kind = dex_rename.float_stub(a.max_zoom)
        total = 0
        for i, (n, d) in enumerate(apk_dex):
            d2, k = dex_rename.patch_stub(d, "Lv6/f1;", "b", "()F", kind)
            apk_dex[i] = (n, d2)
            total += k
        print("Zoom máximo forzado a %s en Lv6/f1;->b()F: %d" % (a.max_zoom, total))
        if total == 0:
            sys.exit("ERROR: no encuentro Lv6/f1;->b()F (¿es otra versión de la APK?)")

    cands = [a.new] if a.new else [c for c in CANDIDATES if len(c) == len(OLD)]
    done = None
    for cand in cands:
        try:
            r_apk = rename_all(apk_dex, cand)
            r_shim = rename_all(shim, cand)
            done = cand
            break
        except ValueError as ex:
            print("  candidato %s descartado: %s" % (cand, ex))
    if not done:
        sys.exit("ERROR: ningún nombre mantiene ordenadas las strings")
    print("Paquete com.oplus.%s -> com.oplus.%s" % (OLD, done))

    import zlib
    new_ents = []
    repl = dict(r_apk)
    nums = [int(m.group(1) or 1) for n, _ in apk_dex for m in [dex_re.match(n)]]
    nxt = max(nums) + 1
    for e in ents:
        if e.name.startswith("META-INF/") and re.search(r"\.(SF|RSA|DSA|EC)$|/MANIFEST\.MF$", e.name):
            continue  # firma anterior
        if e.name in repl:
            raw = repl[e.name]
            co = zlib.compressobj(6, zlib.DEFLATED, -15)
            comp = co.compress(raw) + co.flush()
            new_ents.append(Entry(e.name, 8, zlib.crc32(raw) & 0xFFFFFFFF, len(comp), len(raw), e.dt,
                                  e.ext_attr, e.flags, data=comp))
        else:
            new_ents.append(e)
    dt = ents[0].dt
    for _, raw in r_shim:
        name = "classes%d.dex" % nxt
        nxt += 1
        co = zlib.compressobj(6, zlib.DEFLATED, -15)
        comp = co.compress(raw) + co.flush()
        new_ents.append(Entry(name, 8, zlib.crc32(raw) & 0xFFFFFFFF, len(comp), len(raw), dt, 0o100644 << 16, 0,
                              data=comp))
        print("  + %s (%d bytes)" % (name, len(raw)))

    tmp = a.out + ".tmp"
    write_zip(tmp, new_ents, a.apk)
    sign_v2(tmp, a.keydir)
    os.replace(tmp, a.out)
    print("OK ->", a.out)


if __name__ == "__main__":
    main()

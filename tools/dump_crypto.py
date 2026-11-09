#!/usr/bin/env python3
"""
dump_crypto.py — vuelca el bytecode de todo método que use SecretKeySpec/Cipher (descifrado de configs).
Uso:  python3 dump_crypto.py FICHERO.jar|apk [-o crypto_dump.txt]
Requiere androguard (igual que dump_method.py).
"""
import argparse, re, sys, zipfile, logging
try:
    from loguru import logger
    logger.remove()
except Exception:
    pass
logging.disable(logging.CRITICAL)
from androguard.core.dex import DEX

ap = argparse.ArgumentParser()
ap.add_argument("file")
ap.add_argument("-o", "--out", default="crypto_dump.txt")
a = ap.parse_args()
KEYS = ("SecretKeySpec", "Cipher;->getInstance", "Cipher;->doFinal", "IvParameterSpec")
out = []
with zipfile.ZipFile(a.file) as z:
    for n in sorted(x for x in z.namelist() if re.fullmatch(r"classes\d*\.dex", x)):
        data = z.read(n)
        if b"SecretKeySpec" not in data:
            continue
        d = DEX(data)
        for c in d.get_classes():
            cn = c.get_name()
            if "okhttp" in cn or "okio" in cn or "exoplayer" in cn or "/google/" in cn:
                continue
            for m in c.get_methods():
                code = m.get_code()
                if code is None:
                    continue
                lines, idx, hit = [], 0, False
                for ins in m.get_instructions():
                    o = ins.get_output()
                    if any(k in o for k in KEYS):
                        hit = True
                    lines.append("   %04x: %s %s" % (idx, ins.get_name(), o))
                    idx += ins.get_length() // 2
                if hit:
                    out.append("\n### %s->%s%s  [%s]" % (cn, m.get_name(), m.get_descriptor(), n))
                    out.extend(lines)
text = "\n".join(out) + "\n"
open(a.out, "w", encoding="utf-8").write(text)
print("métodos encontrados:", sum(1 for l in out if l.startswith("\n###")))
print("Guardado en", a.out, "(%d bytes)" % len(text))

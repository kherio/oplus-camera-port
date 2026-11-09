#!/usr/bin/env python3
"""
dump_method.py — vuelca el bytecode Dalvik de un método de una APK.
Requiere: pip install androguard   (en Ubuntu: pip install --break-system-packages androguard)

Uso:
  python3 dump_method.py OplusCamera.apk 'Ld6/r3;' a            # todos los métodos llamados 'a'
  python3 dump_method.py OplusCamera.apk 'Ld6/r3;' a -o dump.txt
"""
import argparse
import re
import sys
import zipfile
import logging

try:
    from loguru import logger
    logger.remove()
except Exception:
    pass
logging.disable(logging.CRITICAL)
from androguard.core.dex import DEX  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("apk")
ap.add_argument("cls")
ap.add_argument("method")
ap.add_argument("-o", "--out", default="dump.txt")
a = ap.parse_args()

out = []
found = False
with zipfile.ZipFile(a.apk) as z:
    for n in sorted(x for x in z.namelist() if re.fullmatch(r"classes\d*\.dex", x)):
        data = z.read(n)
        if a.cls.encode() not in data:
            continue
        d = DEX(data)
        c = d.get_class(a.cls)
        if c is None:
            continue
        found = True
        out.append("### %s en %s" % (a.cls, n))
        for m in c.get_methods():
            if m.get_name() != a.method:
                continue
            out.append("\n== %s%s  (%s)" % (m.get_name(), m.get_descriptor(), m.get_access_flags_string()))
            code = m.get_code()
            if code is None:
                out.append("   (sin código)")
                continue
            out.append("   registros: %d" % code.get_registers_size())
            idx = 0
            for ins in m.get_instructions():
                out.append("   %04x: %s %s" % (idx, ins.get_name(), ins.get_output()))
                idx += ins.get_length() // 2
            for t in (code.get_tries_size() and code.tries or []):
                out.append("   try: start=%04x count=%d handler=%s" % (t.get_start_addr(), t.get_insn_count(), t.get_handler_off()))
        break
if not found:
    sys.exit("No encuentro la clase %s en la APK" % a.cls)
text = "\n".join(out) + "\n"
open(a.out, "w", encoding="utf-8").write(text)
print(text[:3000])
print("Guardado en", a.out)

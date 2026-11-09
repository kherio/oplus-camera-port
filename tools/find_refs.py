#!/usr/bin/env python3
"""
find_refs.py — lista los métodos de una APK cuyo bytecode menciona un texto (clase, campo, método...).
Requiere: pip install --break-system-packages androguard

Uso:
  python3 find_refs.py OplusCamera.apk 'OplusExtraConfiguration' 'OplusBaseConfiguration' -o refs.txt
"""
import argparse
import logging
import re
import sys
import zipfile

try:
    from loguru import logger
    logger.remove()
except Exception:
    pass
logging.disable(logging.CRITICAL)
from androguard.core.dex import DEX  # noqa: E402

# Algunos dex traen flags de HiddenApi que esta versión de androguard no conoce (ValueError "4 is not a valid
# ... DomapiApiFlag"). Se aceptan como valores genéricos en vez de abortar.
try:
    from androguard.core.dex import HiddenApiClassDataItem as _H

    def _missing(cls, value):
        obj = int.__new__(cls, value)
        obj._value_ = value
        obj._name_ = "UNK%d" % value
        return obj

    _H.DomapiApiFlag._missing_ = classmethod(_missing)
except Exception:
    pass

ap = argparse.ArgumentParser()
ap.add_argument("apk")
ap.add_argument("needle", nargs="+")
ap.add_argument("-o", "--out", default="refs.txt")
a = ap.parse_args()

out = []
with zipfile.ZipFile(a.apk) as z:
    for n in sorted(x for x in z.namelist() if re.fullmatch(r"classes\d*\.dex", x)):
        data = z.read(n)
        # El filtro por texto solo vale para cadenas; las referencias a métodos/campos (con '->') no están
        # en el dex como texto literal, así que en ese caso se analiza todo.
        if not any("->" in s for s in a.needle) and not any(s.encode() in data for s in a.needle):
            continue
        try:
            d = DEX(data)
        except Exception as e:
            out.append("# AVISO: no se pudo abrir %s (%s: %s)" % (n, type(e).__name__, e))
            continue
        for c in d.get_classes():
            for m in c.get_methods():
                if m.get_code() is None:
                    continue
                idx = 0
                try:
                    for ins in m.get_instructions():
                        o = ins.get_output()
                        if any(s in o for s in a.needle):
                            out.append("%s  %s->%s%s  @%04x  %s %s" % (n, c.get_name(), m.get_name(), m.get_descriptor(),
                                                                       idx, ins.get_name(), o))
                        idx += ins.get_length() // 2
                except Exception as e:  # método con bytecode que androguard no sabe leer: se salta
                    out.append("# AVISO: no se pudo leer %s->%s%s tras @%04x (%s)" % (c.get_name(), m.get_name(), m.get_descriptor(), idx, type(e).__name__))
text = "\n".join(out) + "\n"
open(a.out, "w", encoding="utf-8").write(text)
print(text[:4000])
print("%d referencias. Guardado en %s" % (len(out), a.out))

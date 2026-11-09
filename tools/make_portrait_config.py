#!/usr/bin/env python3
"""
make_portrait_config.py — en la tabla de algoritmos del APS, hace que el modo 'portrait' de la cámara
trasera (id 0) use las MISMAS definiciones que el modo 'common' (foto normal, una cámara lógica SAT),
tanto en captura como en preview. Sirve cuando el HAL no soporta la pipeline dual de retrato.

Uso: python3 make_portrait_config.py libOplusSecurity.so ENTRADA -o SALIDA
Requiere oplus_cfg_decode.py en la misma carpeta.
"""
import argparse, os, re, subprocess, sys, tempfile
ap = argparse.ArgumentParser()
ap.add_argument("lib"); ap.add_argument("orig"); ap.add_argument("-o", "--out", required=True)
a = ap.parse_args()
dec = os.path.join(os.path.dirname(os.path.abspath(__file__)), "oplus_cfg_decode.py")
tmp = tempfile.mkdtemp(); txt = os.path.join(tmp, "plain.txt")
subprocess.run([sys.executable, dec, a.lib, a.orig, "--head", "4", "--tail", "4", "-o", txt], check=True, stdout=subprocess.DEVNULL)
text = open(txt, "rb").read().decode("utf-8")

def entity_span(text, section, mode, ident):
    s0 = text.index('"%s"' % section)
    m = re.compile(r'"mode"\s*:\s*"%s"' % re.escape(mode)).search(text, s0)
    mi = re.compile(r'"id"\s*:\s*%d\s*,' % ident).search(text, m.end())
    start = text.rindex("{", 0, mi.start())
    depth = 0
    for i in range(start, len(text)):
        c = text[i]
        if c == "{": depth += 1
        elif c == "}":
            depth -= 1
            if depth == 0: return start, i + 1
    raise SystemExit("llaves desbalanceadas")

new = text
for section in ("aps_preview_configs", "aps_capture_configs"):   # se hace de abajo arriba para no desplazar offsets
    pass
# primero preview (está después en el fichero), luego captura
for section in ("aps_preview_configs", "aps_capture_configs"):
    cs, ce = entity_span(new, section, "common", 0)
    ps, pe = entity_span(new, section, "portrait", 0)
    src = new[cs:ce]
    print("%s: portrait id0 (%d bytes) <- common id0 (%d bytes)" % (section, pe - ps, ce - cs))
    new = new[:ps] + src + new[pe:]
newtxt = os.path.join(tmp, "new.txt"); open(newtxt, "wb").write(new.encode("utf-8"))
subprocess.run([sys.executable, dec, a.lib, newtxt, "--encode", "--ref", a.orig, "-o", a.out], check=True, stdout=subprocess.DEVNULL)
chk = os.path.join(tmp, "chk.txt")
subprocess.run([sys.executable, dec, a.lib, a.out, "--head", "4", "--tail", "4", "-o", chk], check=True, stdout=subprocess.DEVNULL)
print("verificación:", "OK" if open(chk, "rb").read().decode("utf-8") == new else "FALLO")
print("escrito", a.out, os.path.getsize(a.out), "bytes")

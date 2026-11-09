#!/usr/bin/env python3
"""
make_algo_config.py — genera una versión modificada de /odm/etc/camera/config/oplus_camera_algo_switch_config
apagando algoritmos del APS en un modo de captura, y la vuelve a cifrar con la propia libOplusSecurity.so.

Uso:
  python3 make_algo_config.py libOplusSecurity.so ORIGINAL -o oplus_camera_algo_switch_config
         [--mode common] [--ids 0] [--off flag1,flag2,...] [--list]

Por defecto apaga en la captura del modo "common", id 0 (cámara trasera), los algoritmos multi-frame/IA
pesados que el modo profesional (que funciona) no usa.
Requiere:  pip install unicorn   y oplus_cfg_decode.py en la misma carpeta.
"""
import argparse, os, re, subprocess, sys, tempfile

DEFAULT_OFF = ["aps_algo_blurless", "aps_algo_superphoto", "aps_algo_yuvsr", "aps_algo_super_text",
               "aps_algo_pf_v1", "aps_algo_cfr", "aps_algo_tilt_shift", "aps_algo_ice_ainr",
               "aps_algo_ai_sr", "aps_algo_merge_hdr", "aps_algo_turbo_hdr"]
ap = argparse.ArgumentParser()
ap.add_argument("lib"); ap.add_argument("orig")
ap.add_argument("-o", "--out", default="oplus_camera_algo_switch_config")
ap.add_argument("--mode", default="common")
ap.add_argument("--ids", default="0")
ap.add_argument("--off", default=",".join(DEFAULT_OFF))
ap.add_argument("--section", default="aps_capture_configs")
ap.add_argument("--list", action="store_true", help="solo descifrar y escribir el texto en <out>.txt")
a = ap.parse_args()
here = os.path.dirname(os.path.abspath(__file__))
dec = os.path.join(here, "oplus_cfg_decode.py")
tmp = tempfile.mkdtemp()
txt = os.path.join(tmp, "plain.txt")
subprocess.run([sys.executable, dec, a.lib, a.orig, "--head", "4", "--tail", "4", "-o", txt],
               check=True, stdout=subprocess.DEVNULL)
text = open(txt, "rb").read().decode("utf-8")
if a.list:
    open(a.out + ".txt", "w", encoding="utf-8").write(text); print("texto en", a.out + ".txt"); sys.exit()

# localizar la sección y el bloque del modo
s0 = text.index('"%s"' % a.section)
m = re.compile(r'"mode"\s*:\s*"%s"' % re.escape(a.mode)).search(text, s0)
if not m:
    sys.exit("no encuentro el modo %s en %s" % (a.mode, a.section))
m_next = re.compile(r'"mode"\s*:\s*"').search(text, m.end())
blk_end = m_next.start() if m_next else len(text)
blk = text[m.start():blk_end]
ids = set(int(x) for x in a.ids.split(","))
offs = [x for x in a.off.split(",") if x]
changed = []
# trocear el bloque por entidades ("id" : N)
parts = re.split(r'(?="id"\s*:\s*\d+\s*,)', blk)
for i, p in enumerate(parts):
    mi = re.match(r'"id"\s*:\s*(\d+)', p)
    if not mi or int(mi.group(1)) not in ids:
        continue
    for f in offs:
        p2, n = re.subn(r'("%s"\s*:\s*)1\b' % re.escape(f), r'\g<1>0', p)
        if n:
            changed.append((int(mi.group(1)), f)); p = p2
    parts[i] = p
new = text[:m.start()] + "".join(parts) + text[blk_end:]
print("flags apagados:", len(changed))
for c in changed: print("   id %d  %s" % c)
newtxt = os.path.join(tmp, "new.txt")
open(newtxt, "wb").write(new.encode("utf-8"))
subprocess.run([sys.executable, dec, a.lib, newtxt, "--encode", "--ref", a.orig, "-o", a.out],
               check=True, stdout=subprocess.DEVNULL)
print("escrito", a.out, os.path.getsize(a.out), "bytes")
# verificación: descifrar lo generado
chk = os.path.join(tmp, "chk.txt")
subprocess.run([sys.executable, dec, a.lib, a.out, "--head", "4", "--tail", "4", "-o", chk],
               check=True, stdout=subprocess.DEVNULL)
ok = open(chk, "rb").read().decode("utf-8") == new
print("verificación (descifrar lo generado == texto modificado):", "OK" if ok else "FALLO")

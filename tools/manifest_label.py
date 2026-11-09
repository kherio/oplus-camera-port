#!/usr/bin/env python3
"""manifest_label.py APK -> etiqueta/icono que declara el manifiesto y a qué recursos apuntan."""
import sys, re, zipfile
try:
    from loguru import logger
    logger.remove()
except Exception:
    pass
from androguard.core.apk import APK

NS = "{http://schemas.android.com/apk/res/android}"
apk = sys.argv[1]
a = APK(apk)
root = a.get_android_manifest_xml()
arsc = a.get_android_resources()
print("paquete:", a.get_package())

def resolve(v):
    if v is None:
        return None
    m = re.fullmatch(r"@(?:0x)?([0-9A-Fa-f]{8})", v)
    if not m or arsc is None:
        return v
    rid = int(m.group(1), 16)
    out = []
    try:
        for cfg, val in arsc.get_resolved_res_configs(rid):
            out.append("%s=%s" % (getattr(cfg, "get_qualifier", lambda: "")() or "default", val))
    except Exception as e:
        out.append("(sin resolver: %s)" % e)
    return "%s -> %s" % (v, "; ".join(out[:6]) if out else "NO EXISTE en resources.arsc")

app = root.find("application")
print("\n== <application> ==")
for k in ("name", "label", "icon", "roundIcon", "theme"):
    print("  %-10s %s" % (k, resolve(app.get(NS + k))))
print("\n== actividades con LAUNCHER ==")
for el in list(app.findall("activity")) + list(app.findall("activity-alias")):
    for f in el.findall("intent-filter"):
        cats = [c.get(NS + "name") for c in f.findall("category")]
        if "android.intent.category.LAUNCHER" in cats:
            print(" ", el.get(NS + "name"))
            for k in ("label", "icon", "roundIcon", "enabled", "exported"):
                print("    %-10s %s" % (k, resolve(el.get(NS + k))))
print("\n== iconos dentro del APK ==")
with zipfile.ZipFile(apk) as z:
    names = [n for n in z.namelist() if re.search(r"(launcher|app_icon|ic_camera|camera_icon)", n, re.I) and n.startswith("res/")]
    for n in sorted(names)[:40]:
        print(" ", n)
    print("  (%d coincidencias)" % len(names))

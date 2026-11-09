#!/usr/bin/env python3
"""patch_sdk.py — parchea com.oplus.camera.unit.sdk.jar para la cámara lenta.

Cambio: SlowVideoMode.getSurfaceUseCase(String,Z,Float) devuelve SIEMPRE "hfr_video_case"
(caso de superficies de alta velocidad) en vez de caer a "recorder_video_case" (vídeo normal,
vista previa YUV formato 35, que el framework rechaza en sesiones de 240 fps).
Se hace cambiando el `if-eqz v0, +5` de la unidad 0x2 por un goto a la unidad 0x4.

Uso:  python3 patch_sdk.py ENTRADA.jar SALIDA.jar
"""
import os, sys, zipfile, re, zlib
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import dex_rename

CLS = "Lcom/oplus/ocs/camera/producer/mode/SlowVideoMode;"
METH = "getSurfaceUseCase"
PROTO = "(Ljava/lang/String;ZLjava/lang/Float;)Ljava/lang/String;"

def main():
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    src, dst = sys.argv[1], sys.argv[2]
    dex_re = re.compile(r"^classes(\d*)\.dex$")
    total = 0
    with zipfile.ZipFile(src) as zi, zipfile.ZipFile(dst + ".tmp", "w", zipfile.ZIP_DEFLATED) as zo:
        for info in zi.infolist():
            data = zi.read(info.filename)
            if dex_re.match(info.filename):
                data, n = dex_rename.patch_goto(data, CLS, METH, PROTO, 0x2, 0x4, 0x38)
                total += n
                print("  %s: %d salto(s) parcheado(s)" % (info.filename, n))
            zo.writestr(info, data, compress_type=zipfile.ZIP_DEFLATED)
    if total != 1:
        os.remove(dst + ".tmp")
        sys.exit("ERROR: esperaba parchear 1 sitio y parcheé %d (¿otra versión del jar?)" % total)
    os.replace(dst + ".tmp", dst)
    print("OK ->", dst)

if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Uso: python3 find_cfg_crypto.py FICHERO1.apk|jar [FICHERO2 ...]
Busca en los classes*.dex las cadenas relacionadas con cómo la app lee y descifra
/odm/etc/camera/config/oplus_camera_algo_switch_config."""
import sys, zipfile, re
pat = re.compile(rb"(algo_switch|UpdateHelper|getValidConfigData|AES/|/CBC|/GCM|Cipher|SecretKey|IvParameter|decrypt|Decrypt|PBKDF|MessageDigest|oplus_camera_[a-z_]*config)")
for f in sys.argv[1:]:
    try:
        z = zipfile.ZipFile(f)
    except Exception as e:
        print("##", f, "no se puede abrir:", e); continue
    for n in z.namelist():
        if not re.fullmatch(r"classes\d*\.dex", n):
            continue
        data = z.read(n)
        found = set()
        for m in re.finditer(rb"[\x20-\x7e]{4,200}", data):
            s = m.group()
            if pat.search(s):
                found.add(s.decode())
        print("##", f, n, len(found))
        for s in sorted(found)[:60]:
            print("   ", s)

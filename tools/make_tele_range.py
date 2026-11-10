#!/usr/bin/env python3
# make_tele_range.py LIB ORIGINAL SALIDA — cambia com.oplus.sat.tele.zoom.range 2.0,20.0 -> 2.0,60.0 en oplus_camera_aps_config / oplus_camera_config
# (usa oplus_cfg_decode.py de esta carpeta; ruta ajustada abajo)
import re,sys,subprocess,os
lib,orig,out=sys.argv[1:4]
dec=os.path.join(os.path.dirname(os.path.abspath(__file__)),"oplus_cfg_decode.py")
subprocess.run([sys.executable,dec,lib,orig,"--head","4","--tail","4","-o","/tmp/t.txt"],check=True,stdout=subprocess.DEVNULL)
t=open("/tmp/t.txt","rb").read().decode()
pat=re.compile(r'("VendorTag":\s*"com\.oplus\.sat\.tele\.zoom\.range",\s*"Type":\s*"Float",\s*"Count":\s*"2",\s*"Value":\s*")2\.0,20\.0(")')
t2,n=pat.subn(r'\g<1>2.0,60.0\2',t)
print("sustituciones:",n)
open("/tmp/t2.txt","wb").write(t2.encode())
subprocess.run([sys.executable,dec,lib,"/tmp/t2.txt","--encode","--ref",orig,"-o",out],check=True,stdout=subprocess.DEVNULL)
subprocess.run([sys.executable,dec,lib,out,"--head","4","--tail","4","-o","/tmp/chk.txt"],check=True,stdout=subprocess.DEVNULL)
print("verif:",open("/tmp/chk.txt","rb").read().decode()==t2, os.path.getsize(out))

#!/system/bin/sh
# Ejecutar como root en el móvil con la cámara congelada.
# Vuelca el registro sp/pc y 12 KB de pila de cada hilo del algoritmo de la app.
PID=$(pidof com.oplus.camera)
[ -z "$PID" ] && { echo "com.oplus.camera no está en marcha"; exit 1; }
OUT=/data/local/tmp/stk
rm -rf $OUT; mkdir -p $OUT
cp /proc/$PID/maps $OUT/maps.txt
: > $OUT/threads.txt
for t in /proc/$PID/task/*; do
  tid=${t##*/}
  comm=$(cat $t/comm 2>/dev/null)
  case "$comm" in
    CapThread*|apsRoutine|ClassThread|ProcThread*|RefHdr*|preview_*|ImageProcess*|ApsCapture*|CameraUnit*) ;;
    *) continue;;
  esac
  sc=$(cat $t/syscall 2>/dev/null)
  set -- $sc
  [ -z "$9" ] && continue
  sp=$8; pc=$9
  echo "$tid|$comm|$(cat $t/wchan 2>/dev/null)|$sp|$pc" >> $OUT/threads.txt
  dd if=/proc/$PID/mem of=$OUT/$tid.bin bs=1 skip=$((sp)) count=12288 2>/dev/null
done
echo "PID=$PID"
wc -l $OUT/threads.txt
ls $OUT | wc -l

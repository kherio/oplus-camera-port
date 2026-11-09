#!/usr/bin/env python3
"""Uso: python3 analyze_stacks.py DIR   (DIR = carpeta 'stk' bajada con adb pull)
Para cada hilo busca en su pila valores que sean direcciones dentro de librerías
(excluyendo libc/libc++/libart) y los imprime como lib+offset."""
import sys, os, struct, bisect
d = sys.argv[1]
maps = []
for line in open(os.path.join(d, "maps.txt")):
    p = line.split(None, 5)
    if len(p) < 6 or "x" not in p[1]:
        continue
    a, b = [int(x, 16) for x in p[0].split("-")]
    maps.append((a, b, int(p[2], 16), p[5].strip()))
maps.sort()
starts = [m[0] for m in maps]
SKIP = ("libc.so", "libc++", "libart", "libdl.so", "linker", "libbase", "libutils", "libbinder", "libcutils", "libandroid_runtime", "boot", ".oat", ".art", "libm.so")
def resolve(v):
    i = bisect.bisect_right(starts, v) - 1
    if i >= 0:
        a, b, off, name = maps[i]
        if a <= v < b and name.startswith("/"):
            return name, v - a + off
    return None
for line in open(os.path.join(d, "threads.txt")):
    tid, comm, wchan, sp, pc = line.strip().split("|")
    print("== tid %s %s wchan=%s" % (tid, comm, wchan))
    r = resolve(int(pc, 16))
    print("   pc  %s" % ("%s+0x%x" % r if r else pc))
    f = os.path.join(d, tid + ".bin")
    if not os.path.exists(f):
        continue
    data = open(f, "rb").read()
    seen = 0
    for i in range(0, len(data) - 7, 8):
        v = struct.unpack_from("<Q", data, i)[0]
        r = resolve(v)
        if r and not any(s in r[0] for s in SKIP):
            print("   +0x%03x %s+0x%x" % (i, r[0], r[1]))
            seen += 1
            if seen >= 25:
                break

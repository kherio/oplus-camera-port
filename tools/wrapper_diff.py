#!/usr/bin/env python3
"""
wrapper_diff.py — qué pide una APK a clases del sistema (com.oplus.*, etc.) que tu ROM no tiene.

Lee los DEX de la APK, saca todas las referencias a clases/métodos/campos que casan con
--prefix y las comprueba contra los DEX de los jars que le pases con --lib. Solo usa la
librería estándar de Python 3 (sin instalar nada).

Uso:
  python3 wrapper_diff.py OplusCamera.apk --lib oplus-fwk-rom.jar --lib framework.jar \
      [--lib otro.jar ...] [--prefix REGEX] [--out wrapper_diff.txt] [--check-own]

  --lib F        jar/apk/dex cuyas clases cuentan como "disponibles" (repetible)
  --prefix R     regex sobre el descriptor de clase (por defecto: clases de Oplus)
  --check-own    comprueba también las clases definidas en la propia APK (solo para pruebas)
"""
import argparse
import re
import struct
import sys
import zipfile
from collections import defaultdict

NO_INDEX = 0xFFFFFFFF
DEFAULT_PREFIX = r"^L(com/(oplus|oneplus|heytap|coloros)|oplus|vendor/oplus)/|^Landroid/.*Oplus"


def uleb(buf, pos):
    result = shift = 0
    while True:
        b = buf[pos]
        pos += 1
        result |= (b & 0x7F) << shift
        if not b & 0x80:
            return result, pos
        shift += 7


class Dex:
    def __init__(self, data, name=""):
        self.d = data
        self.name = name
        if data[:4] != b"dex\n":
            raise ValueError("no es un DEX: %s" % name)
        (self.n_str, self.off_str, self.n_type, self.off_type, self.n_proto, self.off_proto,
         self.n_field, self.off_field, self.n_meth, self.off_meth, self.n_cls, self.off_cls) = \
            struct.unpack_from("<12I", data, 0x38)
        self._str = {}
        self._proto = {}
        self._type_name = {}
        self._classes = None

    # --- tablas básicas -------------------------------------------------
    def string(self, i):
        s = self._str.get(i)
        if s is None:
            off = struct.unpack_from("<I", self.d, self.off_str + 4 * i)[0]
            _, p = uleb(self.d, off)
            end = self.d.index(b"\0", p)
            s = self.d[p:end].decode("utf-8", "replace")
            self._str[i] = s
        return s

    def type(self, i):
        t = self._type_name.get(i)
        if t is None:
            t = self.string(struct.unpack_from("<I", self.d, self.off_type + 4 * i)[0])
            self._type_name[i] = t
        return t

    def type_list(self, off):
        if off == 0:
            return []
        n = struct.unpack_from("<I", self.d, off)[0]
        return [self.type(x) for x in struct.unpack_from("<%dH" % n, self.d, off + 4)]

    def proto(self, i):
        p = self._proto.get(i)
        if p is None:
            _, ret, params = struct.unpack_from("<3I", self.d, self.off_proto + 12 * i)
            p = "(" + "".join(self.type_list(params)) + ")" + self.type(ret)
            self._proto[i] = p
        return p

    def method_ref(self, i):
        cls, proto, name = struct.unpack_from("<HHI", self.d, self.off_meth + 8 * i)
        return self.type(cls), self.string(name) + self.proto(proto)

    def field_ref(self, i):
        cls, typ, name = struct.unpack_from("<HHI", self.d, self.off_field + 8 * i)
        return self.type(cls), self.string(name) + ":" + self.type(typ)

    # --- referencias a una clase que casa con el regex ------------------
    def refs(self, rx):
        wanted = {i for i in range(self.n_type) if rx.search(self.type(i))}
        out = set()
        if not wanted:
            return out
        for i in range(self.n_meth):
            cls = struct.unpack_from("<H", self.d, self.off_meth + 8 * i)[0]
            if cls in wanted:
                c, sig = self.method_ref(i)
                out.add((c, "m", sig))
        for i in range(self.n_field):
            cls = struct.unpack_from("<H", self.d, self.off_field + 8 * i)[0]
            if cls in wanted:
                c, sig = self.field_ref(i)
                out.add((c, "f", sig))
        return out

    # --- clases definidas ----------------------------------------------
    def class_defs(self):
        """descriptor -> (superclase, [interfaces], class_data_off)"""
        if self._classes is None:
            res = {}
            for i in range(self.n_cls):
                c, _acc, sup, ifo, _src, _ann, cdo, _sv = struct.unpack_from("<8I", self.d, self.off_cls + 32 * i)
                res[self.type(c)] = (self.type(sup) if sup != NO_INDEX else None,
                                     self.type_list(ifo), cdo)
            self._classes = res
        return self._classes

    def members(self, cdo):
        """conjunto de miembros ('m'|'f', firma) definidos en class_data_item"""
        out = set()
        if cdo == 0:
            return out
        p = cdo
        sf, p = uleb(self.d, p)
        inf, p = uleb(self.d, p)
        dm, p = uleb(self.d, p)
        vm, p = uleb(self.d, p)
        for count in (sf, inf):
            idx = 0
            for _ in range(count):
                diff, p = uleb(self.d, p)
                _acc, p = uleb(self.d, p)
                idx += diff
                out.add(("f", self.field_ref(idx)[1]))
        for count in (dm, vm):
            idx = 0
            for _ in range(count):
                diff, p = uleb(self.d, p)
                _acc, p = uleb(self.d, p)
                _code, p = uleb(self.d, p)
                idx += diff
                out.add(("m", self.method_ref(idx)[1]))
        return out


def load_dexes(path):
    """Devuelve la lista de Dex dentro de un jar/apk/dex."""
    if path.lower().endswith(".dex"):
        with open(path, "rb") as f:
            return [Dex(f.read(), path)]
    res = []
    with zipfile.ZipFile(path) as z:
        names = sorted(n for n in z.namelist() if re.fullmatch(r"classes\d*\.dex", n))
        for n in names:
            res.append(Dex(z.read(n), "%s!%s" % (path, n)))
    if not res:
        raise ValueError("%s no contiene classes*.dex (¿es un jar de Java normal?)" % path)
    return res


class Universe:
    """Clases definidas en un conjunto de DEX, con miembros calculados bajo demanda."""

    def __init__(self, dexes):
        self.defs = {}
        for dx in dexes:
            for desc, (sup, ifs, cdo) in dx.class_defs().items():
                self.defs.setdefault(desc, (dx, sup, ifs, cdo))
        self._members = {}

    def has(self, desc):
        return desc in self.defs

    def members(self, desc):
        m = self._members.get(desc)
        if m is None:
            dx, _s, _i, cdo = self.defs[desc]
            m = dx.members(cdo)
            self._members[desc] = m
        return m

    def check(self, cls, kind, sig):
        """'ok' | 'falta_clase' | 'falta_miembro' | 'no_verificable'"""
        if cls not in self.defs:
            return "falta_clase"
        seen, stack, unknown = set(), [cls], False
        while stack:
            c = stack.pop()
            if c in seen:
                continue
            seen.add(c)
            if c not in self.defs:
                if c != "Ljava/lang/Object;":
                    unknown = True
                continue
            if (kind, sig) in self.members(c):
                return "ok"
            _dx, sup, ifs, _cdo = self.defs[c]
            if sup:
                stack.append(sup)
            stack.extend(ifs)
        return "no_verificable" if unknown else "falta_miembro"


def dotted(desc):
    return desc[1:-1].replace("/", ".") if desc.startswith("L") and desc.endswith(";") else desc


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("apk")
    ap.add_argument("--lib", action="append", default=[])
    ap.add_argument("--prefix", default=DEFAULT_PREFIX)
    ap.add_argument("--out", default="wrapper_diff.txt")
    ap.add_argument("--check-own", action="store_true")
    a = ap.parse_args(argv)

    rx = re.compile(a.prefix)
    try:
        apk_dexes = load_dexes(a.apk)
        lib_dexes = []
        for l in a.lib:
            lib_dexes += load_dexes(l)
    except (OSError, zipfile.BadZipFile, ValueError) as e:
        sys.stderr.write("ERROR: %s\n" % e)
        return 1
    refs = set()
    for dx in apk_dexes:
        refs |= dx.refs(rx)
    own = set()
    for dx in apk_dexes:
        own |= set(dx.class_defs())
    if not refs:
        sys.stderr.write("AVISO: la APK no referencia ninguna clase que case con --prefix\n")

    uni_dexes = lib_dexes + (apk_dexes if a.check_own else [])
    uni = Universe(uni_dexes)

    missing_cls = defaultdict(set)
    missing_mem = defaultdict(set)
    unverifiable = defaultdict(set)
    ok = 0
    skipped_own = 0
    shadow_cls = set()
    shadow_bad = defaultdict(set)
    for cls, kind, sig in sorted(refs):
        if cls in own and not a.check_own:
            if not uni.has(cls):
                skipped_own += 1
                continue
            # la APK la define, pero la ROM también: en runtime gana la de la ROM
            shadow_cls.add(cls)
            if uni.check(cls, kind, sig) == "falta_miembro":
                shadow_bad[cls].add((kind, sig))
            continue
        r = uni.check(cls, kind, sig)
        if r == "ok":
            ok += 1
        elif r == "falta_clase":
            missing_cls[cls].add((kind, sig))
        elif r == "falta_miembro":
            missing_mem[cls].add((kind, sig))
        else:
            unverifiable[cls].add((kind, sig))

    lines = []
    w = lines.append
    w("APK: %s  (%d DEX)" % (a.apk, len(apk_dexes)))
    w("Libs: %s" % (", ".join(a.lib) or "(ninguna)"))
    w("Prefijo: %s" % a.prefix)
    w("Referencias encontradas: %d | correctas: %d | propias de la APK: %d" % (len(refs), ok, skipped_own))
    w("")
    w("== CLASES QUE FALTAN (%d) ==" % len(missing_cls))
    for cls in sorted(missing_cls):
        w("  %s   [%d referencias]" % (dotted(cls), len(missing_cls[cls])))
        for kind, sig in sorted(missing_cls[cls])[:6]:
            w("      %s %s" % ("método" if kind == "m" else "campo ", sig))
    w("")
    n = sum(len(v) for v in missing_mem.values())
    w("== MIEMBROS QUE FALTAN EN CLASES QUE SÍ EXISTEN (%d en %d clases) ==" % (n, len(missing_mem)))
    for cls in sorted(missing_mem):
        w("  %s" % dotted(cls))
        for kind, sig in sorted(missing_mem[cls]):
            w("      %s %s" % ("método" if kind == "m" else "campo ", sig))
    w("")
    n = sum(len(v) for v in shadow_bad.values())
    w("== CLASES QUE LA APK TRAE PERO LA ROM SOBREESCRIBE (%d clases; %d miembros que la versión de la ROM no tiene) ==" % (len(shadow_cls), n))
    for cls in sorted(shadow_bad):
        w("  %s" % dotted(cls))
        for kind, sig in sorted(shadow_bad[cls]):
            w("      %s %s" % ("método" if kind == "m" else "campo ", sig))
    w("  (clases solapadas sin problemas: %s)" % ", ".join(dotted(c) for c in sorted(shadow_cls - set(shadow_bad))[:40]))
    w("")
    w("== NO VERIFICABLES: la herencia sale de las --lib (%d clases) ==" % len(unverifiable))
    for cls in sorted(unverifiable):
        w("  %s   [%d miembros]" % (dotted(cls), len(unverifiable[cls])))
    text = "\n".join(lines) + "\n"
    with open(a.out, "w", encoding="utf-8") as f:
        f.write(text)
    sys.stdout.write(text)
    print("Guardado en %s" % a.out)
    return 0


if __name__ == "__main__":
    sys.exit(main())

# -*- coding: utf-8 -*-
"""扫描安装目录里的 PE 模块，输出：类型(托管/原生)、架构、依赖(导入表)、导出符号、是否有调试信息。

用法: python peinfo.py <安装目录> <输出目录>
"""
import json
import mmap
import os
import struct
import sys
import time

SRC = sys.argv[1]
OUT = sys.argv[2]
MAX_DEPTH = 2

MACHINE = {0x14c: "x86", 0x8664: "x64", 0xaa64: "arm64", 0x1c0: "arm"}
SUBSYS = {1: "native", 2: "gui", 3: "console", 9: "winCE", 10: "efi"}
PACKERS = ("UPX", ".aspack", ".themida", ".vmp", "petite", "MEW", ".ndata")


def cstr(mm, off):
    if off is None or off < 0 or off >= len(mm):
        return ""
    end = mm.find(b"\x00", off)
    if end < 0:
        end = min(off + 512, len(mm))
    return mm[off:end].decode("latin-1", "replace")


class PE:
    def __init__(self, path):
        self.path = path
        self.ok = False
        self.f = open(path, "rb")
        self.mm = mmap.mmap(self.f.fileno(), 0, access=mmap.ACCESS_READ)
        self._parse()

    def close(self):
        try:
            self.mm.close()
        finally:
            self.f.close()

    def _parse(self):
        mm = self.mm
        if len(mm) < 0x40 or mm[:2] != b"MZ":
            return
        e_lfanew = struct.unpack_from("<I", mm, 0x3C)[0]
        if e_lfanew + 24 > len(mm) or mm[e_lfanew:e_lfanew + 4] != b"PE\x00\x00":
            return
        coff = e_lfanew + 4
        (self.machine, self.nsec, self.tstamp, _sym, _nsym,
         self.optsize, self.chars) = struct.unpack_from("<HHIIIHH", mm, coff)
        opt = coff + 20
        magic = struct.unpack_from("<H", mm, opt)[0]
        self.pe32plus = (magic == 0x20B)
        self.subsystem = struct.unpack_from("<H", mm, opt + (0x5C if self.pe32plus else 0x44))[0]
        ddoff = opt + (112 if self.pe32plus else 96)
        self.numdd = struct.unpack_from("<I", mm, ddoff - 4)[0]
        self.dd = []
        for i in range(min(self.numdd, 16)):
            rva, size = struct.unpack_from("<II", mm, ddoff + i * 8)
            self.dd.append((rva, size))
        sect_off = opt + self.optsize
        self.sections = []
        for i in range(self.nsec):
            b = sect_off + i * 40
            if b + 40 > len(mm):
                break
            name = mm[b:b + 8].rstrip(b"\x00").decode("latin-1", "replace")
            vsize, vaddr, rawsize, rawptr = struct.unpack_from("<IIII", mm, b + 8)
            self.sections.append({"name": name, "vsize": vsize, "vaddr": vaddr,
                                  "rawsize": rawsize, "rawptr": rawptr})
        self.ok = True

    def off(self, rva):
        for s in self.sections:
            span = max(s["vsize"], s["rawsize"])
            if s["vaddr"] <= rva < s["vaddr"] + span:
                o = s["rawptr"] + (rva - s["vaddr"])
                return o if o < len(self.mm) else None
        return None

    # -- 导出表
    def exports(self, limit=None):
        if not self.ok or len(self.dd) < 1 or self.dd[0][0] == 0:
            return [], ""
        rva = self.dd[0][0]
        o = self.off(rva)
        if o is None or o + 40 > len(self.mm):
            return [], ""
        (_c, _t, _mj, _mn, name_rva, _base, nfunc, nnames,
         _aof, aon, _aono) = struct.unpack_from("<IIHHIIIIIII", self.mm, o)
        dll_name = cstr(self.mm, self.off(name_rva))
        names = []
        base = self.off(aon)
        if base is None:
            return [], dll_name
        for i in range(nnames):
            if base + i * 4 + 4 > len(self.mm):
                break
            nrva = struct.unpack_from("<I", self.mm, base + i * 4)[0]
            s = cstr(self.mm, self.off(nrva))
            if s:
                names.append(s)
            if limit and len(names) >= limit:
                break
        return names, dll_name

    # -- 导入表
    def imports(self):
        if not self.ok or len(self.dd) < 2 or self.dd[1][0] == 0:
            return []
        o = self.off(self.dd[1][0])
        out = []
        if o is None:
            return out
        for i in range(4096):
            b = o + i * 20
            if b + 20 > len(self.mm):
                break
            oft, _t, _f, name_rva, ft = struct.unpack_from("<IIIII", self.mm, b)
            if oft == 0 and name_rva == 0 and ft == 0:
                break
            nm = cstr(self.mm, self.off(name_rva))
            if nm:
                out.append(nm)
        return out

    # -- 托管 / 调试信息
    def is_managed(self):
        return self.ok and len(self.dd) > 14 and self.dd[14][0] != 0

    def pdb_path(self):
        if not self.ok or len(self.dd) < 7 or self.dd[6][0] == 0:
            return ""
        o = self.off(self.dd[6][0])
        if o is None:
            return ""
        n = self.dd[6][1] // 28
        for i in range(min(n, 32)):
            b = o + i * 28
            if b + 28 > len(self.mm):
                break
            _c, _t, _mj, _mn, typ, sz, _arva, praw = struct.unpack_from("<IIHHIIII", self.mm, b)
            if typ == 2 and praw and praw + 24 < len(self.mm):
                if self.mm[praw:praw + 4] == b"RSDS":
                    return cstr(self.mm, praw + 24)
        return ""

    def packed(self):
        for s in self.sections:
            for p in PACKERS:
                if p.lower() in s["name"].lower():
                    return s["name"]
        return ""


def main():
    os.makedirs(OUT, exist_ok=True)
    mods = []
    root_depth = SRC.rstrip("\\").count("\\")
    for root, dirs, files in os.walk(SRC):
        depth = root.count("\\") - root_depth
        if depth >= MAX_DEPTH:
            dirs[:] = []
        for fn in files:
            ext = os.path.splitext(fn)[1].lower()
            if ext not in (".dll", ".exe", ".tx", ".txr", ".txv", ".arx", ".dbx"):
                continue
            full = os.path.join(root, fn)
            rel = os.path.relpath(full, SRC).replace("\\", "/")
            try:
                pe = PE(full)
            except Exception as e:
                mods.append({"path": rel, "error": str(e)})
                continue
            if not pe.ok:
                pe.close()
                continue
            try:
                names, dllname = pe.exports(limit=4000)
                rec = {
                    "path": rel,
                    "size": os.path.getsize(full),
                    "arch": MACHINE.get(pe.machine, hex(pe.machine)),
                    "subsystem": SUBSYS.get(pe.subsystem, pe.subsystem),
                    "is_dll": bool(pe.chars & 0x2000),
                    "managed": pe.is_managed(),
                    "sections": [s["name"] for s in pe.sections],
                    "packed": pe.packed(),
                    "pdb": pe.pdb_path(),
                    "export_count": len(names),
                    "exports_sample": names[:60],
                    "imports": pe.imports(),
                }
                mods.append(rec)
            finally:
                pe.close()

    stamp = time.strftime("%Y-%m-%d %H:%M:%S")
    with open(os.path.join(OUT, "pe_模块清单.json"), "w", encoding="utf-8") as f:
        json.dump({"source": SRC, "scanned": stamp, "count": len(mods), "modules": mods},
                  f, ensure_ascii=False, indent=1)

    native = [m for m in mods if not m.get("managed")]
    managed = [m for m in mods if m.get("managed")]
    with_pdb = [m for m in mods if m.get("pdb")]
    packed = [m for m in mods if m.get("packed")]

    lines = ["# PE 模块清单\n",
             "- 扫描目录：`%s`（深度 ≤ %d）" % (SRC, MAX_DEPTH),
             "- 扫描时间：%s" % stamp,
             "- 模块总数：%d；原生：%d；托管(.NET)：%d" % (len(mods), len(native), len(managed)),
             "- 带 PDB 调试信息：%d；疑似加壳：%d\n" % (len(with_pdb), len(packed)),
             "## 托管程序集\n",
             "| 模块 | 架构 | 导出数 | PDB |", "|---|---|---|---|"]
    for m in sorted(managed, key=lambda x: x["path"]):
        lines.append("| `%s` | %s | %d | %s |" % (m["path"], m["arch"], m["export_count"],
                                                m["pdb"] or "-"))
    lines.append("\n## 疑似加壳\n")
    lines.append("、".join("`%s`(%s)" % (m["path"], m["packed"]) for m in packed) or "无")
    lines.append("\n## 带 PDB 的模块\n")
    lines.append("、".join("`%s`" % m["path"] for m in with_pdb) or "无")

    lines.append("\n## 全部模块（按大小降序，前 120）\n")
    lines.append("| 模块 | 大小MB | 架构 | 托管 | 导出 | 导入 | 段数 |")
    lines.append("|---|---|---|---|---|---|---|")
    for m in sorted(mods, key=lambda x: -x.get("size", 0))[:120]:
        lines.append("| `%s` | %.1f | %s | %s | %d | %d | %d |" % (
            m["path"], m.get("size", 0) / 1048576, m.get("arch", "-"),
            "是" if m.get("managed") else "", m.get("export_count", 0),
            len(m.get("imports", [])), len(m.get("sections", []))))

    with open(os.path.join(OUT, "pe_模块清单.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")

    # 依赖图
    edges = []
    for m in mods:
        for imp in m.get("imports", []):
            edges.append({"from": m["path"], "to": imp})
    with open(os.path.join(OUT, "pe_依赖关系.json"), "w", encoding="utf-8") as f:
        json.dump({"scanned": stamp, "edges": edges}, f, ensure_ascii=False, indent=1)

    print("modules=%d native=%d managed=%d pdb=%d packed=%d edges=%d" %
          (len(mods), len(native), len(managed), len(with_pdb), len(packed), len(edges)))


if __name__ == "__main__":
    main()

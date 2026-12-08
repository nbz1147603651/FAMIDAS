# -*- coding: utf-8 -*-
"""PoC 辅助：原始解析 PE 的导出名表与导入模块表（不依赖 pefile 的名字表解析）。

用法:
    python poc_abi_probe.py exports <pe> [regex]
    python poc_abi_probe.py imports <pe>
    python poc_abi_probe.py load <pe>            # 尝试在当前进程里加载该模块
"""
import ctypes
import os
import re
import struct
import sys


def cstr(buf, off):
    if off is None or off < 0 or off >= len(buf):
        return ""
    end = buf.find(b"\x00", off)
    if end < 0:
        end = min(off + 512, len(buf))
    return buf[off:end].decode("latin-1", "replace")


class PE:
    def __init__(self, path):
        self.path = path
        self.buf = open(path, "rb").read()
        e_lfanew = struct.unpack_from("<I", self.buf, 0x3C)[0]
        assert self.buf[e_lfanew:e_lfanew + 4] == b"PE\x00\x00", "not PE"
        coff = e_lfanew + 4
        (self.machine, self.nsec, _ts, _sym, _nsym,
         self.optsize, self.chars) = struct.unpack_from("<HHIIIHH", self.buf, coff)
        opt = coff + 20
        magic = struct.unpack_from("<H", self.buf, opt)[0]
        self.pe32plus = (magic == 0x20B)
        ddoff = opt + (112 if self.pe32plus else 96)
        self.numdd = struct.unpack_from("<I", self.buf, ddoff - 4)[0]
        self.dd = []
        for i in range(min(self.numdd, 16)):
            self.dd.append(struct.unpack_from("<II", self.buf, ddoff + i * 8))
        sect_off = opt + self.optsize
        self.sections = []
        for i in range(self.nsec):
            b = sect_off + i * 40
            name = self.buf[b:b + 8].rstrip(b"\x00").decode("latin-1", "replace")
            vsize, vaddr, rawsize, rawptr = struct.unpack_from("<IIII", self.buf, b + 8)
            self.sections.append({"name": name, "vsize": vsize, "vaddr": vaddr,
                                  "rawsize": rawsize, "rawptr": rawptr})

    def off(self, rva):
        for s in self.sections:
            span = max(s["vsize"], s["rawsize"])
            if s["vaddr"] <= rva < s["vaddr"] + span:
                o = s["rawptr"] + (rva - s["vaddr"])
                return o if o < len(self.buf) else None
        return None

    def export_names(self):
        if not self.dd or self.dd[0][0] == 0:
            return []
        o = self.off(self.dd[0][0])
        (_c, _t, _mj, _mn, name_rva, _base, nfunc, nnames,
         _aof, aon, _aono) = struct.unpack_from("<IIHHIIIIIII", self.buf, o)
        self.dll_name = cstr(self.buf, self.off(name_rva))
        self.nfunc = nfunc
        base = self.off(aon)
        out = []
        if base is None:
            return out
        for i in range(nnames):
            nrva = struct.unpack_from("<I", self.buf, base + i * 4)[0]
            out.append(cstr(self.buf, self.off(nrva)))
        return out

    def import_modules(self):
        if len(self.dd) < 2 or self.dd[1][0] == 0:
            return []
        o = self.off(self.dd[1][0])
        out = []
        if o is None:
            return out
        for i in range(4096):
            b = o + i * 20
            if b + 20 > len(self.buf):
                break
            oft, _t, _f, name_rva, ft = struct.unpack_from("<IIIII", self.buf, b)
            if oft == 0 and name_rva == 0 and ft == 0:
                break
            nm = cstr(self.buf, self.off(name_rva))
            if nm:
                out.append(nm)
        return out


def main():
    mode = sys.argv[1]
    path = sys.argv[2]
    pe = PE(path)
    if mode == "exports":
        rx = re.compile(sys.argv[3]) if len(sys.argv) > 3 else None
        names = pe.export_names()
        print("# %s  machine=0x%x  exports_named=%d  funcs=%d" %
              (os.path.basename(path), pe.machine, len(names), getattr(pe, "nfunc", -1)))
        hits = [n for n in names if (rx.search(n) if rx else True)]
        print("# matched %d" % len(hits))
        for n in hits:
            print(n)
    elif mode == "imports":
        print("# %s imports:" % os.path.basename(path))
        for m in pe.import_modules():
            print(m)
    elif mode == "load":
        d = os.path.dirname(path)
        os.add_dll_directory(d)
        h = ctypes.WinDLL(path)
        print("loaded handle=0x%x" % h._handle)


if __name__ == "__main__":
    main()

# -*- coding: utf-8 -*-
"""反汇编定位 V4 导出的编排调用链。

依赖 capstone（已装在 _tools/_pydeps）。

用法:
    python poc_orch.py iat <pe> [regex]              # 列出导入符号（可按正则过滤）
    python poc_orch.py sites <pe> <regex>            # 找出所有 call/jmp [IAT] 命中该正则的指令地址
    python poc_orch.py ctx <pe> <rva> [before] [after]   # 反汇编该地址前后窗口，并按顺序列出被调用的导入符号
    python poc_orch.py str <pe> <text>               # 找字符串（ASCII/UTF-16）的 RVA
    python poc_orch.py strref <pe> <text>            # 找引用该字符串的代码地址
"""
import os
import re
import struct
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "_pydeps"))
import capstone  # noqa: E402

from poc_abi_probe import PE, cstr  # noqa: E402


def build_iat(pe):
    """返回 {iat_slot_rva: (dll, name)} 以及 {dll: [(slot_rva, name)]}"""
    iat = {}
    if len(pe.dd) < 2 or pe.dd[1][0] == 0:
        return iat
    o = pe.off(pe.dd[1][0])
    i = 0
    while i < 4096:
        b = o + i * 20
        if b + 20 > len(pe.buf):
            break
        oft, _t, _f, name_rva, ft = struct.unpack_from("<IIIII", pe.buf, b)
        if oft == 0 and name_rva == 0 and ft == 0:
            break
        dll = cstr(pe.buf, pe.off(name_rva))
        # 用 OriginalFirstThunk 拿名字，FirstThunk 是 IAT 槽
        toff = pe.off(oft) if oft else pe.off(ft)
        n = 0
        while True:
            v = struct.unpack_from("<Q", pe.buf, toff + n * 8)[0]
            if v == 0:
                break
            if v & (1 << 63):
                nm = "#%d" % (v & 0xFFFF)
            else:
                nm = cstr(pe.buf, pe.off(v & 0x7FFFFFFF) + 2)
            slot = ft + n * 8
            iat[slot] = (dll, nm)
            n += 1
        i += 1
    return iat


def text_ranges(pe):
    out = []
    for s in pe.sections:
        if s["name"] in (".text", "CODE", ".code"):
            out.append((s["vaddr"], s["rawsize"], s["rawptr"]))
    if not out:
        for s in pe.sections:
            out.append((s["vaddr"], s["rawsize"], s["rawptr"]))
    return out


def disasm_window(pe, start_rva, size):
    """返回 [(addr, mnemonic, op_str, size)]"""
    for vaddr, rawsize, rawptr in text_ranges(pe):
        if vaddr <= start_rva < vaddr + rawsize:
            off = rawptr + (start_rva - vaddr)
            end = min(off + size, rawptr + rawsize)
            code = pe.buf[off:end]
            md = capstone.Cs(capstone.CS_ARCH_X86, capstone.CS_MODE_64)
            md.detail = False
            out = []
            for ins in md.disasm(code, start_rva):
                out.append((ins.address, ins.mnemonic, ins.op_str, ins.size))
            return out
    return []


def scan_calls(pe, iat, rx):
    """扫描整个代码段，找 call/jmp [rip+disp] 命中 iat 且名字匹配 rx 的站点。"""
    md = capstone.Cs(capstone.CS_ARCH_X86, capstone.CS_MODE_64)
    md.detail = False
    hits = []
    for vaddr, rawsize, rawptr in text_ranges(pe):
        code = pe.buf[rawptr:rawptr + rawsize]
        for ins in md.disasm(code, vaddr):
            if ins.mnemonic not in ("call", "jmp"):
                continue
            m = re.match(r"qword ptr \[rip ([+-] 0x[0-9a-f]+|[+-] \d+)\]", ins.op_str)
            if not m:
                continue
            disp = int(m.group(1).replace(" ", ""), 16) if "0x" in m.group(1) else int(m.group(1).replace(" ", ""))
            target = ins.address + ins.size + disp
            if target in iat:
                dll, nm = iat[target]
                if rx is None or rx.search(nm):
                    hits.append((ins.address, ins.mnemonic, dll, nm))
    return hits


def main():
    mode = sys.argv[1]
    path = sys.argv[2]
    pe = PE(path)
    iat = build_iat(pe)
    if mode == "iat":
        rx = re.compile(sys.argv[3]) if len(sys.argv) > 3 else None
        rows = sorted(iat.items())
        n = 0
        for slot, (dll, nm) in rows:
            if rx is None or rx.search(nm) or rx.search(dll):
                print("0x%08x  %-24s %s" % (slot, dll, nm))
                n += 1
        print("# %d 条" % n)
    elif mode == "sites":
        rx = re.compile(sys.argv[3])
        hits = scan_calls(pe, iat, rx)
        print("# %d 个站点" % len(hits))
        for addr, mn, dll, nm in hits:
            print("0x%08x  %s  %s!%s" % (addr, mn, dll, nm))
    elif mode == "ctx":
        rva = int(sys.argv[3], 16)
        before = int(sys.argv[4], 16) if len(sys.argv) > 4 else 0x200
        after = int(sys.argv[5], 16) if len(sys.argv) > 5 else 0x400
        ins = disasm_window(pe, rva - before, before + after)
        print("# 窗口 0x%x .. 0x%x，共 %d 条指令" % (rva - before, rva + after, len(ins)))
        for addr, mn, op, size in ins:
            mark = " <<<" if addr == rva else ""
            resolved = ""
            m = re.match(r"qword ptr \[rip ([+-] 0x[0-9a-f]+|[+-] \d+)\]", op)
            if m and mn in ("call", "jmp"):
                s = m.group(1).replace(" ", "")
                disp = int(s, 16) if s.startswith(("+0x", "-0x")) else int(s)
                target = addr + size + disp
                if target in iat:
                    resolved = "   ; %s!%s" % iat[target]
                else:
                    resolved = "   ; -> 0x%x" % target
            print("0x%08x  %-8s %s%s%s" % (addr, mn, op, resolved, mark))
    elif mode == "str":
        text = sys.argv[3]
        for enc in ("utf-16-le", "latin-1"):
            b = text.encode(enc, errors="ignore")
            i = 0
            while True:
                i = pe.buf.find(b, i)
                if i < 0:
                    break
                rva = None
                for s in pe.sections:
                    if s["rawptr"] <= i < s["rawptr"] + s["rawsize"]:
                        rva = s["vaddr"] + (i - s["rawptr"])
                print("%s  fileoff=0x%x  rva=%s" % (enc, i, hex(rva) if rva else "?"))
                i += 1
    elif mode == "strref":
        text = sys.argv[3]
        rvas = []
        for enc in ("utf-16-le", "latin-1"):
            b = text.encode(enc, errors="ignore")
            i = 0
            while True:
                i = pe.buf.find(b, i)
                if i < 0:
                    break
                for s in pe.sections:
                    if s["rawptr"] <= i < s["rawptr"] + s["rawsize"]:
                        rvas.append(s["vaddr"] + (i - s["rawptr"]))
                i += 1
        print("# 字符串 RVA: %s" % [hex(x) for x in rvas])
        md = capstone.Cs(capstone.CS_ARCH_X86, capstone.CS_MODE_64)
        for vaddr, rawsize, rawptr in text_ranges(pe):
            code = pe.buf[rawptr:rawptr + rawsize]
            for ins in md.disasm(code, vaddr):
                m = re.search(r"\[rip ([+-] 0x[0-9a-f]+|[+-] \d+)\]", ins.op_str)
                if not m:
                    continue
                s = m.group(1).replace(" ", "")
                disp = int(s, 16) if s.startswith(("+0x", "-0x")) else int(s)
                target = ins.address + ins.size + disp
                if target in rvas:
                    print("0x%08x  %-8s %s   ; 引用字符串" % (ins.address, ins.mnemonic, ins.op_str))
    else:
        print(__doc__)


if __name__ == "__main__":
    main()

# -*- coding: utf-8 -*-
"""方案设计师 V2026 —— 进程内 ctypes 宿主（最小 PoC）。

本机没有 C/C++ 编译器，也没有 Python 3.8（JsonData4Python.pyd 用不上），
因此直接用 ctypes 按 MSVC x64 C++ ABI 调用厂商 DLL 的导出符号。

要点：
1. 本机 System32 的 mfc140.dll 名字表被剥离（AddressOfNames=0），厂商 DLL 全部按序号
   导入 MFC，所以不能按名字取 MFC 符号。解决办法：从厂商 DLL 返回的**真实 CString**
   里读出 pStringMgr，再通过它的虚表按地址调用真实 Allocate/Free，造出完全真实的 CString。
2. 只用 std::vector 形态的枚举接口，避开 CStringArray / CObArray 的构造。
3. CString 是 ANSI（mfc140.dll），路径需按系统 ACP（GBK）编码。

用法：
    python poc_host.py probe            # 只做加载 + ABI 引导
    python poc_host.py stage1 <bdn>     # 载入 + 枚举全部桥梁/桥幅/构件
"""
import ctypes
import os
import struct
import sys
import traceback

# ---- 日志：同时写文件（pythonw 无控制台时也能看到进度，且逐行 flush 便于定位卡点）
_LOG_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "_poc_log.txt")


class _Tee:
    def __init__(self, *fs):
        self.fs = [f for f in fs if f is not None]

    def write(self, s):
        for f in self.fs:
            try:
                f.write(s)
                f.flush()
            except Exception:
                pass

    def flush(self):
        for f in self.fs:
            try:
                f.flush()
            except Exception:
                pass


def _install_log():
    try:
        lf = open(_LOG_PATH, "w", encoding="utf-8", buffering=1)
    except Exception:
        return
    sys.stdout = _Tee(sys.__stdout__, lf)
    sys.stderr = _Tee(sys.__stderr__, lf)


_install_log()

INSTALL = r"D:\Program Files\Tonghao\方案设计师V2026企业版"

K32 = ctypes.WinDLL("kernel32", use_last_error=True)
K32.LoadLibraryExW.restype = ctypes.c_void_p
K32.LoadLibraryExW.argtypes = [ctypes.c_wchar_p, ctypes.c_void_p, ctypes.c_uint32]
K32.GetProcAddress.restype = ctypes.c_void_p
K32.GetProcAddress.argtypes = [ctypes.c_void_p, ctypes.c_char_p]
K32.GetCurrentProcess.restype = ctypes.c_void_p
K32.GetCurrentProcess.argtypes = []
K32.GetACP.restype = ctypes.c_uint
K32.GetACP.argtypes = []

# ---- CStringT<char, StrTraitMFC_DLL<char, ChTraitsCRT<char>>> 的修饰名片段
CS = "?$CStringT@DV?$StrTraitMFC_DLL@DV?$ChTraitsCRT@D@ATL@@@@@ATL"
VEC_CS = ("?$vector@V" + CS + "V?$allocator@V" + CS + "@std@@@std")
VEC_P1 = "?$vector@PEAVCP1Obj@@V?$allocator@PEAVCP1Obj@@@std@@@std"

# CStringData 头：pStringMgr(8) nDataLength(4) nAllocLength(4) nRefs(4) + 对齐 => 数据在 +24
CS_HDR = 24


def rd(addr, n):
    return ctypes.string_at(addr, n)


def q(addr):
    return struct.unpack("<Q", rd(addr, 8))[0]


def d32(addr):
    return struct.unpack("<I", rd(addr, 4))[0]


def i32(addr):
    return struct.unpack("<i", rd(addr, 4))[0]


class Host:
    def __init__(self, install=INSTALL, verbose=True):
        self.install = install
        self.verbose = verbose
        try:
            os.add_dll_directory(install)
        except Exception:
            pass
        os.environ["PATH"] = install + os.pathsep + os.environ.get("PATH", "")
        self.mods = {}
        self._keep = []          # 保活：所有我们分配的 CString 对象
        self.mgr = None          # 真实 IAtlStringMgr*
        self.mgr_vt = None       # 真实虚表
        self.acp = K32.GetACP()

    # ---------- 模块与符号 ----------
    def load(self, name):
        key = name.lower()
        if key in self.mods:
            return self.mods[key]
        p = name if os.path.isabs(name) else os.path.join(self.install, name)
        h = K32.LoadLibraryExW(p, None, 0x8)  # LOAD_WITH_ALTERED_SEARCH_PATH
        if not h:
            raise OSError("LoadLibraryExW 失败 %s err=%d" % (p, ctypes.get_last_error()))
        self.mods[key] = h
        return h

    def addr(self, mod, mangled):
        h = self.load(mod)
        a = K32.GetProcAddress(h, mangled.encode("ascii"))
        if not a:
            raise KeyError("%s!%s" % (mod, mangled))
        return a

    def fn(self, mod, mangled, restype, *argtypes):
        return ctypes.CFUNCTYPE(restype, *argtypes)(self.addr(mod, mangled))

    # ---------- 加载校验 ----------
    def loaded_modules(self):
        ps = ctypes.WinDLL("psapi", use_last_error=True)
        ps.EnumProcessModules.argtypes = [ctypes.c_void_p, ctypes.c_void_p,
                                          ctypes.c_uint32, ctypes.POINTER(ctypes.c_uint32)]
        ps.GetModuleFileNameExW.argtypes = [ctypes.c_void_p, ctypes.c_void_p,
                                            ctypes.c_wchar_p, ctypes.c_uint32]
        arr = (ctypes.c_void_p * 2048)()
        cb = ctypes.c_uint32(0)
        hp = K32.GetCurrentProcess()
        if not ps.EnumProcessModules(hp, arr, ctypes.sizeof(arr), ctypes.byref(cb)):
            return []
        n = cb.value // ctypes.sizeof(ctypes.c_void_p)
        out = []
        for i in range(n):
            buf = ctypes.create_unicode_buffer(1024)
            ps.GetModuleFileNameExW(hp, arr[i], buf, 1024)
            out.append((arr[i], buf.value))
        return out

    def module_range(self, path_or_name):
        """返回 (base, size)"""
        base = K32.GetModuleHandleW(path_or_name)
        if not base:
            return None
        e = struct.unpack("<I", rd(base + 0x3C, 4))[0]
        opt = base + e + 24
        magic = struct.unpack("<H", rd(opt, 2))[0]
        size = struct.unpack("<I", rd(opt + 56, 4))[0]  # SizeOfImage
        return (base, size)

    def in_module(self, addr, path_or_name):
        r = self.module_range(path_or_name)
        if not r:
            return False
        return r[0] <= addr < r[0] + r[1]

    # ---------- CString ----------
    def _call_ret_cstring(self, mod, mangled, this=None):
        """调用返回 CString（按值）的函数；返回 m_pszData 指针。"""
        buf = ctypes.create_string_buffer(8)
        args = [ctypes.c_void_p]
        vals = [ctypes.addressof(buf)]
        if this is not None:
            args.append(ctypes.c_void_p)
            vals.append(this)
        f = self.fn(mod, mangled, None, *args)
        f(*vals)
        self._keep.append(buf)
        return struct.unpack("<Q", buf.raw)[0]

    def bootstrap(self):
        """用无参函数 ?GetExeStrCH@@YA?AVCString@@XZ 拿到第一个真实 CString。"""
        mangled = "?GetExeStrCH@@YA?AV" + CS + "@XZ"
        psz = self._call_ret_cstring("GWP1Manager.dll", mangled)
        return psz

    def learn_cstring(self, psz):
        """从真实 CString 反推 CStringData 布局并取真实 pStringMgr / 虚表。"""
        s = ctypes.string_at(psz)
        hdr = rd(psz - CS_HDR, CS_HDR)
        mgr = struct.unpack_from("<Q", hdr, 0)[0]
        nlen = struct.unpack_from("<i", hdr, 8)[0]
        nalloc = struct.unpack_from("<i", hdr, 12)[0]
        nrefs = struct.unpack_from("<i", hdr, 16)[0]
        info = {"text": s, "mgr": mgr, "nDataLength": nlen, "nAllocLength": nalloc,
                "nRefs": nrefs, "hdr_hex": hdr.hex(" ")}
        # 虚表
        vt = q(mgr)
        slots = [q(vt + 8 * i) for i in range(5)]
        info["vtable"] = vt
        info["slots"] = slots
        info["slots_in_mfc140"] = [self.in_module(a, "mfc140.dll") for a in slots]
        self.mgr = mgr
        self.mgr_vt = vt
        self.mgr_slots = slots
        # Allocate(nAllocLength, nCharSize) -> CStringData*
        self._alloc = ctypes.CFUNCTYPE(ctypes.c_void_p, ctypes.c_void_p,
                                       ctypes.c_int, ctypes.c_int)(slots[0])
        self._free = ctypes.CFUNCTYPE(None, ctypes.c_void_p, ctypes.c_void_p)(slots[1])
        self._realloc = ctypes.CFUNCTYPE(ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p,
                                         ctypes.c_int, ctypes.c_int)(slots[2])
        return info

    def cs_text(self, psz):
        if not psz:
            return b""
        return ctypes.string_at(psz)

    def cs_new(self, text):
        """造一个真实 CString 对象，返回该对象（8 字节，含 m_pszData）的地址。"""
        if isinstance(text, str):
            text = text.encode("gbk", errors="replace")
        n = len(text) + 8
        data = self._alloc(self.mgr, n, 1)
        if not data:
            raise MemoryError("IAtlStringMgr::Allocate 返回 NULL")
        buf = (ctypes.c_char * (n + 1)).from_address(data + CS_HDR)
        ctypes.memmove(data + CS_HDR, text + b"\x00", len(text) + 1)
        # nDataLength / nAllocLength
        ctypes.memmove(data + 8, struct.pack("<i", len(text)), 4)
        obj = ctypes.create_string_buffer(8)
        struct.pack_into("<Q", obj, 0, data + CS_HDR)
        self._keep.append((obj, data, text))
        return ctypes.addressof(obj)

    def cs_new_ptr(self, text):
        """返回 m_pszData（用于需要直接给 m_pszData 的场合）。"""
        o = self.cs_new(text)
        return struct.unpack("<Q", rd(o, 8))[0]

    # ---------- std::vector ----------
    @staticmethod
    def vec_new():
        return ctypes.create_string_buffer(24)

    @staticmethod
    def vec_span(buf):
        first, last, end = struct.unpack("<QQQ", buf.raw[:24])
        return first, last, end

    def vec_cstrings(self, buf):
        first, last, _end = self.vec_span(buf)
        n = (last - first) // 8 if last >= first else 0
        out = []
        for i in range(n):
            out.append(self.cs_text(q(first + i * 8)))
        return out

    def vec_ptrs(self, buf):
        first, last, _end = self.vec_span(buf)
        n = (last - first) // 8 if last >= first else 0
        return [q(first + i * 8) for i in range(n)]

    def vec_destroy_cstrings(self, buf):
        """尽量回收 vector<CString>：逐元素调用 CString 析构（走真实 Free）。"""
        first, last, end = self.vec_span(buf)
        n = (last - first) // 8 if last >= first else 0
        for i in range(n):
            psz = q(first + i * 8)
            if psz:
                data = psz - CS_HDR
                nrefs = i32(data + 16)
                if nrefs <= 1:
                    self._free(self.mgr, data)
        if first:
            # vector 的缓冲区由 DLL 侧 operator new 分配，这里不释放（泄漏，PoC 可接受）
            pass


# ======================= 阶段驱动 =======================
def stage_probe():
    h = Host()
    print("[ACP] %d" % h.acp)
    print("[load] GWP1Manager.dll ...")
    h.load("GWP1Manager.dll")
    print("  handle=0x%x" % h.mods["gwp1manager.dll"])
    print("[modules] 关键依赖实际路径：")
    want = ("gwp1manager", "gwp2manager", "dbmodelscript", "gwbase", "mfc140",
            "thcommon", "toolkitpro", "bridgeModeling", "bwdesign")
    for base, path in h.loaded_modules():
        low = os.path.basename(path).lower()
        if any(w.lower() in low for w in want):
            print("  0x%012x  %s" % (base, path))
    print("[p1manager] GetP1Manager() ...")
    f = h.fn("GWP1Manager.dll", "?GetP1Manager@@YAPEAVCP1Manager@@XZ",
             ctypes.c_void_p)
    pm = f()
    print("  CP1Manager* = 0x%x" % (pm or 0))
    print("[bootstrap] GetExeStrCH() -> 真实 CString ...")
    psz = h.bootstrap()
    print("  m_pszData = 0x%x" % psz)
    info = h.learn_cstring(psz)
    print("  text        = %r" % info["text"])
    print("  nDataLength = %d  nAllocLength = %d  nRefs = %d"
          % (info["nDataLength"], info["nAllocLength"], info["nRefs"]))
    print("  pStringMgr  = 0x%x" % info["mgr"])
    print("  hdr hex     = %s" % info["hdr_hex"])
    print("  vtable      = 0x%x" % info["vtable"])
    for i, (a, ok) in enumerate(zip(info["slots"], info["slots_in_mfc140"])):
        print("    slot[%d] = 0x%x  in_mfc140=%s" % (i, a, ok))
    print("[self-test] 用真实 Allocate 造 CString ...")
    o = h.cs_new("C:\\测试\\abc.bdn")
    psz2 = struct.unpack("<Q", rd(o, 8))[0]
    print("  obj=0x%x m_pszData=0x%x text=%r nDataLength=%d"
          % (o, psz2, h.cs_text(psz2), i32(psz2 - CS_HDR + 8)))
    return h


def stage1(bdn):
    h = stage_probe()
    print()
    print("=" * 70)
    print("[stage1] LoadFile(%s)" % bdn)
    print("=" * 70)
    pm = h.fn("GWP1Manager.dll", "?GetP1Manager@@YAPEAVCP1Manager@@XZ", ctypes.c_void_p)()
    if not pm:
        print("  !! GetP1Manager() 返回 NULL —— 需要其它初始化路径")
        return h
    cpath = h.cs_new(bdn)
    loadfile = h.fn("GWP1Manager.dll", "?LoadFile@CP1Manager@@QEAAHAEBV" + CS + "@Z",
                    ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p)
    try:
        ret = loadfile(pm, cpath)
        print("  LoadFile 返回 %d" % ret)
    except Exception:
        traceback.print_exc()
        return h

    print()
    print("[枚举] GetAllQiaoName() -> vector<CString>（全部桥梁）")
    vq = h.vec_new()
    f = h.fn("GWP1Manager.dll", "?GetAllQiaoName@CP1Manager@@QEAA?AV" + VEC_CS + "@XZ",
             None, ctypes.c_void_p, ctypes.c_void_p)
    f(ctypes.addressof(vq), pm)
    qiaos = h.vec_cstrings(vq)
    print("  桥梁数 = %d" % len(qiaos))
    for i, s in enumerate(qiaos):
        print("   [%d] %s" % (i, s.decode("gbk", "replace")))

    print()
    print("[枚举] GetAllBridgeFuNames2(vector<CString>&)")
    vf = h.vec_new()
    f = h.fn("GWP1Manager.dll", "?GetAllBridgeFuNames2@@YAXAEAV" + VEC_CS + "@Z",
             None, ctypes.c_void_p)
    f(ctypes.addressof(vf))
    fus = h.vec_cstrings(vf)
    print("  桥幅数 = %d" % len(fus))
    for i, s in enumerate(fus):
        print("   [%d] %s" % (i, s.decode("gbk", "replace")))

    print()
    print("[枚举] 每个桥梁 -> 桥幅 / 桥幅对象 / 构件")
    f_byqiao = h.fn("GWP1Manager.dll",
                    "?GetBridgeFuByQiao@CP1Manager@@QEAAXAEBV" + CS + "AEAV" + VEC_CS + "@Z",
                    None, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p)
    f_p1byqiao = h.fn("GWP1Manager.dll",
                      "?GetBridgeFuP1ByQiao@CP1Manager@@QEAAXAEBV" + CS + "AEAV" + VEC_P1 + "@Z",
                      None, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p)
    getname = h.fn("GWP1Manager.dll", "?GetName@CP1Obj@@UEAA?AV" + CS + "@XZ",
                   None, ctypes.c_void_p, ctypes.c_void_p)
    gettype = h.fn("GWP1Manager.dll", "?GetP1Type@CP1Obj@@UEAA?AW4GWCOMPONENTTYPE@@XZ",
                   ctypes.c_int, ctypes.c_void_p)
    getfuobjname = h.fn("GWP1Manager.dll", "?GetBridgeFuObjName@CP1Obj@@UEAA?AV" + CS + "@XZ",
                        None, ctypes.c_void_p, ctypes.c_void_p)
    for qs in qiaos:
        qname = qs.decode("gbk", "replace")
        cq = h.cs_new(qs)
        vf2 = h.vec_new()
        f_byqiao(pm, cq, ctypes.addressof(vf2))
        names = h.vec_cstrings(vf2)
        vp = h.vec_new()
        f_p1byqiao(pm, cq, ctypes.addressof(vp))
        objs = h.vec_ptrs(vp)
        print("  桥梁「%s」: 桥幅 %d 个, 桥幅对象 %d 个" % (qname, len(names), len(objs)))
        for i, nm in enumerate(names):
            print("     桥幅[%d] %s" % (i, nm.decode("gbk", "replace")))
        for i, ob in enumerate(objs):
            nb = ctypes.create_string_buffer(8)
            getname(ctypes.addressof(nb), ob)
            p = struct.unpack("<Q", nb.raw)[0]
            name = h.cs_text(p).decode("gbk", "replace") if p else ""
            nb2 = ctypes.create_string_buffer(8)
            getfuobjname(ctypes.addressof(nb2), ob)
            p2 = struct.unpack("<Q", nb2.raw)[0]
            fuobj = h.cs_text(p2).decode("gbk", "replace") if p2 else ""
            t = gettype(ob)
            print("     对象[%d] 0x%x  GetName=%s  GetBridgeFuObjName=%s  P1Type=%d"
                  % (i, ob, name, fuobj, t))
    return h


if __name__ == "__main__":
    mode = sys.argv[1] if len(sys.argv) > 1 else "probe"
    if mode == "probe":
        stage_probe()
    elif mode == "probe-load":
        h = Host()
        print("[ACP] %d" % h.acp)
        print("[step] LoadLibraryExW(GWP1Manager.dll) ...", flush=True)
        h.load("GWP1Manager.dll")
        print("[step] loaded handle=0x%x" % h.mods["gwp1manager.dll"], flush=True)
        print("[step] module count=%d" % len(h.loaded_modules()), flush=True)
        print("[done] probe-load", flush=True)
    elif mode == "probe-p1":
        h = Host()
        print("[step] load ...", flush=True)
        h.load("GWP1Manager.dll")
        print("[step] loaded", flush=True)
        print("[step] GetP1Manager() ...", flush=True)
        f = h.fn("GWP1Manager.dll", "?GetP1Manager@@YAPEAVCP1Manager@@XZ", ctypes.c_void_p)
        pm = f()
        print("[step] CP1Manager* = 0x%x" % (pm or 0), flush=True)
        print("[done] probe-p1", flush=True)
    elif mode == "stage1":
        stage1(sys.argv[2])
    else:
        print(__doc__)

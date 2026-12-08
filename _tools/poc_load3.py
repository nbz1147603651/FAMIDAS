# -*- coding: utf-8 -*-
"""加载厂商 DLL 时按需在本进程内"短路"某些系统 API，规避 UIA/COM 死等。

只修改本进程内存里的代码页（VirtualProtect + 写几个字节），不触碰任何磁盘文件。

用法:
    python poc_load3.py <mode> [target.dll]
mode:
    none        不打补丁（对照）
    nowindow    CreateWindowExW/A -> 直接返回 NULL（窗口创建失败）
    nocom       CoCreateInstance / CoCreateInstanceEx -> 返回 E_NOINTERFACE
    both        两者都打
"""
import ctypes
import os
import sys
import time

LOG = os.path.join(os.path.dirname(os.path.abspath(__file__)), "_poc_load3.log")
INSTALL = r"D:\Program Files\Tonghao\方案设计师V2026企业版"

_lf = open(LOG, "w", encoding="utf-8", buffering=1)


def log(*a):
    s = " ".join(str(x) for x in a)
    try:
        _lf.write(s + "\n")
        _lf.flush()
    except Exception:
        pass


K32 = ctypes.WinDLL("kernel32", use_last_error=True)
K32.LoadLibraryExW.restype = ctypes.c_void_p
K32.LoadLibraryExW.argtypes = [ctypes.c_wchar_p, ctypes.c_void_p, ctypes.c_uint32]
K32.LoadLibraryW.restype = ctypes.c_void_p
K32.LoadLibraryW.argtypes = [ctypes.c_wchar_p]
K32.GetProcAddress.restype = ctypes.c_void_p
K32.GetProcAddress.argtypes = [ctypes.c_void_p, ctypes.c_char_p]
K32.VirtualProtect.restype = ctypes.c_int
K32.VirtualProtect.argtypes = [ctypes.c_void_p, ctypes.c_size_t, ctypes.c_uint32,
                               ctypes.POINTER(ctypes.c_uint32)]
K32.GetCurrentThreadId.restype = ctypes.c_uint32
K32.GetCurrentThreadId.argtypes = []

PAGE_EXECUTE_READWRITE = 0x40
XOR_EAX_RET = b"\x33\xC0\xC3"          # xor eax,eax ; ret
RET_E_NOINTERFACE = b"\xB8\x02\x40\x00\x80\xC3"  # mov eax,0x80004002 ; ret
RET_E_FAIL = b"\xB8\x05\x40\x00\x80\xC3"         # mov eax,0x80004005 ; ret


def patch(modname, funcname, code):
    h = K32.LoadLibraryW(modname)
    if not h:
        log("[patch] LoadLibrary(%s) 失败" % modname)
        return False
    a = K32.GetProcAddress(h, funcname.encode("ascii"))
    if not a:
        log("[patch] %s!%s 不存在" % (modname, funcname))
        return False
    old = ctypes.c_uint32(0)
    if not K32.VirtualProtect(a, 32, PAGE_EXECUTE_READWRITE, ctypes.byref(old)):
        log("[patch] VirtualProtect(%s!%s) 失败 err=%d" % (modname, funcname, ctypes.get_last_error()))
        return False
    ctypes.memmove(a, code, len(code))
    K32.VirtualProtect(a, 32, old.value, ctypes.byref(old))
    log("[patch] %s!%s @0x%x -> %s" % (modname, funcname, a, code.hex()))
    return True


def apply(mode):
    if mode in ("nowindow", "both", "acc", "acc+nowindow"):
        for m, f in (("user32.dll", "CreateWindowExW"), ("user32.dll", "CreateWindowExA"),
                     ("user32.dll", "CreateWindowW"), ("user32.dll", "CreateWindowA")):
            patch(m, f, XOR_EAX_RET)
    if mode in ("nocom", "both"):
        for m, f in (("ole32.dll", "CoCreateInstance"), ("combase.dll", "CoCreateInstance"),
                     ("ole32.dll", "CoCreateInstanceEx"), ("combase.dll", "CoCreateInstanceEx")):
            patch(m, f, RET_E_NOINTERFACE)
    if mode in ("acc", "acc+nowindow"):
        # MSAA(oleacc) 会桥接到 UIAutomationCore，是本机死等的可疑来源
        for f in ("AccessibleObjectFromWindow", "CreateStdAccessibleObject",
                  "LresultFromObject", "WindowFromAccessibleObject",
                  "AccessibleChildren", "AccessibleChildren"):
            patch("oleacc.dll", f, RET_E_FAIL)
        # UIA provider 侧常用导出
        for f in ("UiaRegisterProviderCallback", "UiaHostProviderFromHwnd",
                  "UiaReturnRawElementProvider", "UiaDisconnectProvider",
                  "UiaLookupId", "UiaRaiseAutomationEvent",
                  "UiaRaiseAutomationPropertyChangedEvent"):
            patch("UIAutomationCore.dll", f, XOR_EAX_RET)


def main():
    mode = sys.argv[1] if len(sys.argv) > 1 else "none"
    target = sys.argv[2] if len(sys.argv) > 2 else "GWP1Manager.dll"
    log("[mode] %s target=%s pid=%d tid=%d" % (mode, target, os.getpid(), K32.GetCurrentThreadId()))
    try:
        os.add_dll_directory(INSTALL)
    except Exception:
        pass
    os.environ["PATH"] = INSTALL + os.pathsep + os.environ.get("PATH", "")
    apply(mode)
    log("[load] begin %s" % target)
    t0 = time.time()
    try:
        p = target if os.path.isabs(target) else os.path.join(INSTALL, target)
        h = K32.LoadLibraryExW(p, None, 0x8)
        log("[load] done handle=%s elapsed=%.1fs" % (hex(h) if h else "NULL", time.time() - t0))
    except Exception as e:
        log("[load] EXC %r" % (e,))
    log("[end]")


if __name__ == "__main__":
    main()

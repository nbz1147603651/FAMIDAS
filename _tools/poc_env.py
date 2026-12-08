# -*- coding: utf-8 -*-
"""环境诊断 + 独立桌面加载。

mode:
    uia   创建一个 UIA 客户端并调用 GetRootElement / GetFocusedElement，看是否卡住
    hung  枚举顶层窗口，报告 IsHungAppWindow
    desk  创建独立桌面，在其上启动 poc_load2.py plain（带超时）
"""
import ctypes
import os
import sys
import time
import uuid

LOG = os.path.join(os.path.dirname(os.path.abspath(__file__)), "_poc_env.log")
_lf = open(LOG, "w", encoding="utf-8", buffering=1)


def log(*a):
    s = " ".join(str(x) for x in a)
    try:
        _lf.write(s + "\n")
        _lf.flush()
    except Exception:
        pass


K32 = ctypes.WinDLL("kernel32", use_last_error=True)
U32 = ctypes.WinDLL("user32", use_last_error=True)
OLE = ctypes.WinDLL("ole32", use_last_error=True)


class GUID(ctypes.Structure):
    _fields_ = [("Data1", ctypes.c_uint32), ("Data2", ctypes.c_uint16),
                ("Data3", ctypes.c_uint16), ("Data4", ctypes.c_ubyte * 8)]


def guid(s):
    u = uuid.UUID(s)
    return GUID(u.time_low, u.time_mid, u.time_hi_version,
                (ctypes.c_ubyte * 8)(*u.bytes[8:]))


def vcall(p, idx, restype, *argtypes):
    vt = ctypes.cast(p, ctypes.POINTER(ctypes.c_void_p))[0]
    faddr = ctypes.cast(vt, ctypes.POINTER(ctypes.c_void_p))[idx]
    return ctypes.CFUNCTYPE(restype, ctypes.c_void_p, *argtypes)(faddr)


def mode_uia():
    OLE.CoInitializeEx.restype = ctypes.c_long
    OLE.CoInitializeEx.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
    log("[uia] CoInitializeEx(MTA) ...")
    hr = OLE.CoInitializeEx(None, 0x0)
    log("[uia] hr=0x%x" % (hr & 0xFFFFFFFF))
    clsid = guid("FF48DBA4-60EF-4201-AA87-54103EEF594E")   # CLSID_CUIAutomation
    iid = guid("30CBE57D-D333-48A4-9B13-0D58B0D63D6F")    # IID_IUIAutomation
    p = ctypes.c_void_p()
    log("[uia] CoCreateInstance(CUIAutomation) ...")
    t0 = time.time()
    hr = OLE.CoCreateInstance(ctypes.byref(clsid), None, 1 | 4,
                              ctypes.byref(iid), ctypes.byref(p))
    log("[uia] CoCreateInstance hr=0x%x p=%s elapsed=%.2fs"
        % (hr & 0xFFFFFFFF, hex(p.value or 0), time.time() - t0))
    if not p.value:
        return
    root = ctypes.c_void_p()
    log("[uia] GetRootElement ... (vtable[5])")
    t0 = time.time()
    try:
        hr = vcall(p, 5, ctypes.c_long, ctypes.POINTER(ctypes.c_void_p))(p, ctypes.byref(root))
        log("[uia] GetRootElement hr=0x%x root=%s elapsed=%.2fs"
            % (hr & 0xFFFFFFFF, hex(root.value or 0), time.time() - t0))
    except Exception as e:
        log("[uia] GetRootElement EXC %r" % (e,))
    foc = ctypes.c_void_p()
    log("[uia] GetFocusedElement ... (vtable[7])")
    t0 = time.time()
    try:
        hr = vcall(p, 7, ctypes.c_long, ctypes.POINTER(ctypes.c_void_p))(p, ctypes.byref(foc))
        log("[uia] GetFocusedElement hr=0x%x foc=%s elapsed=%.2fs"
            % (hr & 0xFFFFFFFF, hex(foc.value or 0), time.time() - t0))
    except Exception as e:
        log("[uia] GetFocusedElement EXC %r" % (e,))
    log("[uia] done")


def mode_hung():
    WNDENUMPROC = ctypes.WINFUNCTYPE(ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p)
    U32.IsHungAppWindow.argtypes = [ctypes.c_void_p]
    U32.IsHungAppWindow.restype = ctypes.c_int
    U32.GetWindowTextW.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_int]
    U32.GetWindowTextLengthW.argtypes = [ctypes.c_void_p]
    U32.IsWindowVisible.argtypes = [ctypes.c_void_p]
    rows = []

    def cb(hwnd, lparam):
        if U32.IsWindowVisible(hwnd):
            n = U32.GetWindowTextLengthW(hwnd)
            buf = ctypes.create_unicode_buffer(n + 2)
            U32.GetWindowTextW(hwnd, buf, n + 2)
            if buf.value.strip():
                rows.append((hwnd, buf.value, U32.IsHungAppWindow(hwnd)))
        return 1

    U32.EnumWindows(WNDENUMPROC(cb), 0)
    log("[hung] 可见顶层窗口 %d" % len(rows))
    for hwnd, title, hung in rows:
        log("   0x%x hung=%d  %s" % (hwnd, hung, title[:90]))


class STARTUPINFOW(ctypes.Structure):
    _fields_ = [("cb", ctypes.c_uint32), ("lpReserved", ctypes.c_wchar_p),
                ("lpDesktop", ctypes.c_wchar_p), ("lpTitle", ctypes.c_wchar_p),
                ("dwX", ctypes.c_uint32), ("dwY", ctypes.c_uint32),
                ("dwXSize", ctypes.c_uint32), ("dwYSize", ctypes.c_uint32),
                ("dwXCountChars", ctypes.c_uint32), ("dwYCountChars", ctypes.c_uint32),
                ("dwFillAttribute", ctypes.c_uint32), ("dwFlags", ctypes.c_uint32),
                ("wShowWindow", ctypes.c_uint16), ("cbReserved2", ctypes.c_uint16),
                ("lpReserved2", ctypes.c_void_p),
                ("hStdInput", ctypes.c_void_p), ("hStdOutput", ctypes.c_void_p),
                ("hStdError", ctypes.c_void_p)]


class PROCESS_INFORMATION(ctypes.Structure):
    _fields_ = [("hProcess", ctypes.c_void_p), ("hThread", ctypes.c_void_p),
                ("dwProcessId", ctypes.c_uint32), ("dwThreadId", ctypes.c_uint32)]


def mode_desk():
    U32.CreateDesktopW.restype = ctypes.c_void_p
    U32.CreateDesktopW.argtypes = [ctypes.c_wchar_p, ctypes.c_wchar_p, ctypes.c_void_p,
                                  ctypes.c_uint32, ctypes.c_uint32]
    GENERIC_ALL = 0x10000000
    desk = U32.CreateDesktopW("pocdesk", None, None, 0, GENERIC_ALL)
    log("[desk] CreateDesktopW -> %s err=%d" % (hex(desk or 0), ctypes.get_last_error()))
    if not desk:
        return
    K32.CreateProcessW.restype = ctypes.c_int
    K32.CreateProcessW.argtypes = [ctypes.c_wchar_p, ctypes.c_wchar_p, ctypes.c_void_p,
                                   ctypes.c_void_p, ctypes.c_int, ctypes.c_uint32,
                                   ctypes.c_void_p, ctypes.c_wchar_p,
                                   ctypes.POINTER(STARTUPINFOW),
                                   ctypes.POINTER(PROCESS_INFORMATION)]
    K32.WaitForSingleObject.restype = ctypes.c_uint32
    K32.WaitForSingleObject.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
    si = STARTUPINFOW()
    si.cb = ctypes.sizeof(STARTUPINFOW)
    si.lpDesktop = "winsta0\\pocdesk"
    pi = PROCESS_INFORMATION()
    pyw = r"D:\SoftwareInstall\Python\pythonw.exe"
    script = os.path.join(os.path.dirname(os.path.abspath(__file__)), "poc_load2.py")
    cmd = '"%s" "%s" plain' % (pyw, script)
    log("[desk] CreateProcessW: %s" % cmd)
    ok = K32.CreateProcessW(None, cmd, None, None, 0, 0, None, None,
                            ctypes.byref(si), ctypes.byref(pi))
    log("[desk] ok=%d pid=%d err=%d" % (ok, pi.dwProcessId, ctypes.get_last_error()))
    if not ok:
        return
    WAIT_TIMEOUT = 0x102
    r = K32.WaitForSingleObject(pi.hProcess, 75000)
    log("[desk] wait=0x%x (0x102=超时)" % r)
    if r == WAIT_TIMEOUT:
        log("[desk] 仍卡住 -> 独立桌面无效")
        K32.TerminateProcess.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
        K32.TerminateProcess(pi.hProcess, 1)
    else:
        log("[desk] 子进程已退出")


if __name__ == "__main__":
    m = sys.argv[1] if len(sys.argv) > 1 else "hung"
    log("[mode] %s pid=%d" % (m, os.getpid()))
    if m == "uia":
        mode_uia()
    elif m == "hung":
        mode_hung()
    elif m == "desk":
        mode_desk()
    log("[end]")

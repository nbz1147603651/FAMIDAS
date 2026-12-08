# -*- coding: utf-8 -*-
"""加载厂商 DLL 的几种"防卡死"变体。

背景：GWP1Manager.dll 的依赖链（ACADLL.dll -> THDWAccessory -> THGridControl -> mfc140）
在初始化时创建窗口，触发 UIAutomationCore 的跨进程 COM 调用，在本机会死等。
对策：让别的线程泵消息 / 让加载线程成为 STA / 换独立桌面。

用法（配合 pythonw + 外部超时）：
    python poc_load2.py <mode> [target.dll]
mode:
    plain        直接加载（对照）
    pump-helper  主线程加载，后台线程泵消息
    pump-main    工作线程加载，主线程泵消息
    sta-worker   工作线程 CoInitialize(STA) 后加载，主线程泵消息
"""
import ctypes
import os
import sys
import threading
import time

LOG = os.path.join(os.path.dirname(os.path.abspath(__file__)), "_poc_load2.log")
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
U32 = ctypes.WinDLL("user32", use_last_error=True)
OLE = ctypes.WinDLL("ole32", use_last_error=True)

K32.LoadLibraryExW.restype = ctypes.c_void_p
K32.LoadLibraryExW.argtypes = [ctypes.c_wchar_p, ctypes.c_void_p, ctypes.c_uint32]
K32.CreateEventW.restype = ctypes.c_void_p
K32.CreateEventW.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.c_wchar_p]
K32.SetEvent.argtypes = [ctypes.c_void_p]
K32.GetCurrentThreadId.restype = ctypes.c_uint32
K32.GetCurrentThreadId.argtypes = []
K32.Sleep.argtypes = [ctypes.c_uint32]

U32.GetMessageW.restype = ctypes.c_int
U32.GetMessageW.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint32, ctypes.c_uint32]
U32.PeekMessageW.restype = ctypes.c_int
U32.PeekMessageW.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint32,
                             ctypes.c_uint32, ctypes.c_uint32]
U32.TranslateMessage.argtypes = [ctypes.c_void_p]
U32.DispatchMessageW.argtypes = [ctypes.c_void_p]
U32.MsgWaitForMultipleObjects.restype = ctypes.c_uint32
U32.MsgWaitForMultipleObjects.argtypes = [ctypes.c_uint32, ctypes.c_void_p, ctypes.c_int,
                                         ctypes.c_uint32, ctypes.c_uint32]
U32.PostThreadMessageW.argtypes = [ctypes.c_uint32, ctypes.c_uint32,
                                   ctypes.c_void_p, ctypes.c_void_p]

OLE.CoInitializeEx.restype = ctypes.c_long
OLE.CoInitializeEx.argtypes = [ctypes.c_void_p, ctypes.c_uint32]

QS_ALLINPUT = 0x04FF
PM_REMOVE = 0x0001
INFINITE = 0xFFFFFFFF
WAIT_OBJECT_0 = 0
WM_QUIT = 0x0012
COINIT_APARTMENTTHREADED = 0x2
COINIT_MULTITHREADED = 0x0

MSG = ctypes.create_string_buffer(64)


def do_load(target):
    log("[load] begin %s (tid=%d)" % (target, K32.GetCurrentThreadId()))
    t0 = time.time()
    try:
        p = target if os.path.isabs(target) else os.path.join(INSTALL, target)
        h = K32.LoadLibraryExW(p, None, 0x8)
        log("[load] done handle=%s elapsed=%.1fs" % (hex(h) if h else "NULL", time.time() - t0))
    except Exception as e:
        log("[load] EXC %r" % (e,))


def pump_forever():
    while True:
        r = U32.GetMessageW(MSG, None, 0, 0)
        if r <= 0:
            break
        U32.TranslateMessage(MSG)
        U32.DispatchMessageW(MSG)


def pump_until_event(ev):
    """泵消息直到事件被触发。"""
    handles = (ctypes.c_void_p * 1)(ev)
    n = 0
    while True:
        r = U32.MsgWaitForMultipleObjects(1, handles, 0, QS_ALLINPUT, INFINITE)
        if r == WAIT_OBJECT_0:
            log("[pump] event signaled, pumped %d msgs" % n)
            return
        while U32.PeekMessageW(MSG, None, 0, 0, PM_REMOVE):
            U32.TranslateMessage(MSG)
            U32.DispatchMessageW(MSG)
            n += 1


def main():
    mode = sys.argv[1] if len(sys.argv) > 1 else "plain"
    target = sys.argv[2] if len(sys.argv) > 2 else "GWP1Manager.dll"
    log("[mode] %s target=%s pid=%d" % (mode, target, os.getpid()))
    try:
        os.add_dll_directory(INSTALL)
    except Exception:
        pass
    os.environ["PATH"] = INSTALL + os.pathsep + os.environ.get("PATH", "")

    if mode == "plain":
        do_load(target)
    elif mode == "pump-helper":
        t = threading.Thread(target=pump_forever, daemon=True)
        t.start()
        time.sleep(0.3)
        do_load(target)
    elif mode == "pump-main":
        ev = K32.CreateEventW(None, 1, 0, None)
        t = threading.Thread(target=lambda: (do_load(target), K32.SetEvent(ev)), daemon=True)
        t.start()
        pump_until_event(ev)
        time.sleep(0.5)
    elif mode == "sta-worker":
        ev = K32.CreateEventW(None, 1, 0, None)

        def worker():
            hr = OLE.CoInitializeEx(None, COINIT_APARTMENTTHREADED)
            log("[sta] CoInitializeEx hr=0x%x tid=%d" % (hr & 0xFFFFFFFF, K32.GetCurrentThreadId()))
            do_load(target)
            K32.SetEvent(ev)

        t = threading.Thread(target=worker, daemon=True)
        t.start()
        pump_until_event(ev)
        time.sleep(0.5)
    else:
        log("unknown mode")
    log("[end] mode=%s" % mode)


if __name__ == "__main__":
    main()

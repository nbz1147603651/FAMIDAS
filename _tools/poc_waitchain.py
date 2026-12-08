# -*- coding: utf-8 -*-
"""用 Windows Wait Chain API 查看卡死线程在等什么。

用法: python poc_waitchain.py <pid>
"""
import ctypes
import os
import sys

LOG = os.path.join(os.path.dirname(os.path.abspath(__file__)), "_poc_waitchain.log")
_lf = open(LOG, "w", encoding="utf-8", buffering=1)


def log(*a):
    s = " ".join(str(x) for x in a)
    try:
        _lf.write(s + "\n")
        _lf.flush()
    except Exception:
        pass


K32 = ctypes.WinDLL("kernel32", use_last_error=True)

K32.OpenThreadWaitChainSession.restype = ctypes.c_void_p
K32.OpenThreadWaitChainSession.argtypes = [ctypes.c_uint32, ctypes.c_void_p]
K32.GetThreadWaitChain.restype = ctypes.c_int
K32.GetThreadWaitChain.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_uint32,
                                   ctypes.c_uint32, ctypes.POINTER(ctypes.c_uint32),
                                   ctypes.c_void_p, ctypes.POINTER(ctypes.c_uint32)]
K32.CloseThreadWaitChainSession.argtypes = [ctypes.c_void_p]
K32.CreateToolhelp32Snapshot.restype = ctypes.c_void_p
K32.CreateToolhelp32Snapshot.argtypes = [ctypes.c_uint32, ctypes.c_uint32]

WCT_OUT_OF_PROC_FLAG = 1
WCT_OBJNAME_LENGTH = 128
NODE_SIZE = 280  # WAITCHAIN_NODE_INFO (x64)
MAX_NODES = 16

TYPES = {1: "CriticalSection", 2: "SendMessage", 3: "Mutex", 4: "Alpc", 5: "ComCall",
         6: "ThreadWait", 7: "ProcessWait", 8: "ComActivation", 9: "Unknown",
         10: "SocketIo", 11: "ThreadWaitType", 12: "Max"}
STATUS = {0: "None", 1: "NoOwner", 2: "Abandoned", 3: "Unknown", 4: "Error", 5: "Success"}


class THREADENTRY32(ctypes.Structure):
    _fields_ = [("dwSize", ctypes.c_uint32), ("cntUsage", ctypes.c_uint32),
                ("th32ThreadID", ctypes.c_uint32), ("th32OwnerProcessID", ctypes.c_uint32),
                ("tpBasePri", ctypes.c_long), ("tpDeltaPri", ctypes.c_long),
                ("dwFlags", ctypes.c_uint32)]


def main():
    pid = int(sys.argv[1])
    log("[waitchain] pid=%d" % pid)
    h = K32.OpenThreadWaitChainSession(0, None)
    log("[waitchain] session=%s err=%d" % (hex(h or 0), ctypes.get_last_error()))
    if not h:
        return
    snap = K32.CreateToolhelp32Snapshot(0x00000004, 0)
    te = THREADENTRY32()
    te.dwSize = ctypes.sizeof(THREADENTRY32)
    first = True
    while True:
        ok = K32.Thread32First(snap, ctypes.byref(te)) if first else \
            K32.Thread32Next(snap, ctypes.byref(te))
        first = False
        if not ok:
            break
        if te.th32OwnerProcessID != pid:
            continue
        tid = te.th32ThreadID
        nodes = ctypes.create_string_buffer(NODE_SIZE * MAX_NODES)
        cnt = ctypes.c_uint32(MAX_NODES)
        iscycle = ctypes.c_uint32(0)
        ok = K32.GetThreadWaitChain(h, 0, WCT_OUT_OF_PROC_FLAG, tid,
                                    ctypes.byref(cnt), nodes, ctypes.byref(iscycle))
        log("--- tid=%d ok=%d nodes=%d cycle=%d err=%d"
            % (tid, ok, cnt.value, iscycle.value, ctypes.get_last_error()))
        if not ok:
            continue
        for i in range(cnt.value):
            base = i * NODE_SIZE
            otype = int.from_bytes(nodes[base:base + 4], "little")
            ostatus = int.from_bytes(nodes[base + 4:base + 8], "little")
            payload = nodes[base + 8:base + NODE_SIZE]
            tname = TYPES.get(otype, "type%d" % otype)
            extra = ""
            if otype in (2, 5, 8, 4, 9, 1, 3):
                # ObjectName 在 union 起始处（WCHAR[128]）
                try:
                    nm = payload[:WCT_OBJNAME_LENGTH * 2].decode("utf-16-le", "ignore")
                    nm = nm.split("\x00")[0]
                except Exception:
                    nm = ""
                if nm:
                    extra = " name=%r" % nm
            if otype in (5, 8, 4, 6, 7):
                # ThreadObject / AsyncObject / AlpcObject: (DWORD ThreadId, DWORD ProcessId)
                t2 = int.from_bytes(payload[0:4], "little")
                p2 = int.from_bytes(payload[4:8], "little")
                extra += " target_tid=%d target_pid=%d" % (t2, p2)
            log("    node[%d] %s status=%s%s" % (i, tname, STATUS.get(ostatus, ostatus), extra))
    K32.CloseThreadWaitChainSession(h)
    log("[end]")


if __name__ == "__main__":
    main()

# -*- coding: utf-8 -*-
"""跨进程线程检查器：定位"卡死"的宿主进程停在哪一个模块里。

用法: python poc_inspect.py <pid>

做法：Toolhelp32 枚举线程 -> SuspendThread -> GetThreadContext(AMD64) 取 RIP/RSP
     -> ReadProcessMemory 扫栈上落在已加载模块内的返回地址，近似还原调用链。
"""
import ctypes
import struct
import sys

K32 = ctypes.WinDLL("kernel32", use_last_error=True)

TH32CS_SNAPTHREAD = 0x00000004
THREAD_SUSPEND_RESUME = 0x0002
THREAD_GET_CONTEXT = 0x0008
THREAD_QUERY_INFORMATION = 0x0040
CONTEXT_AMD64 = 0x00100000
CONTEXT_CONTROL = 0x00000001
CONTEXT_INTEGER = 0x00000002
CONTEXT_FULL = CONTEXT_AMD64 | CONTEXT_CONTROL | CONTEXT_INTEGER
PROCESS_QUERY_INFORMATION = 0x0400
PROCESS_VM_READ = 0x0010

K32.CreateToolhelp32Snapshot.restype = ctypes.c_void_p
K32.CreateToolhelp32Snapshot.argtypes = [ctypes.c_uint32, ctypes.c_uint32]
K32.OpenThread.restype = ctypes.c_void_p
K32.OpenThread.argtypes = [ctypes.c_uint32, ctypes.c_int, ctypes.c_uint32]
K32.SuspendThread.argtypes = [ctypes.c_void_p]
K32.ResumeThread.argtypes = [ctypes.c_void_p]
K32.GetThreadContext.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
K32.OpenProcess.restype = ctypes.c_void_p
K32.OpenProcess.argtypes = [ctypes.c_uint32, ctypes.c_int, ctypes.c_uint32]
K32.ReadProcessMemory.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p,
                                  ctypes.c_size_t, ctypes.POINTER(ctypes.c_size_t)]
K32.CloseHandle.argtypes = [ctypes.c_void_p]


class THREADENTRY32(ctypes.Structure):
    _fields_ = [("dwSize", ctypes.c_uint32), ("cntUsage", ctypes.c_uint32),
                ("th32ThreadID", ctypes.c_uint32), ("th32OwnerProcessID", ctypes.c_uint32),
                ("tpBasePri", ctypes.c_long), ("tpDeltaPri", ctypes.c_long),
                ("dwFlags", ctypes.c_uint32)]


def modules(pid):
    ps = ctypes.WinDLL("psapi", use_last_error=True)
    ps.EnumProcessModules.argtypes = [ctypes.c_void_p, ctypes.c_void_p,
                                      ctypes.c_uint32, ctypes.POINTER(ctypes.c_uint32)]
    ps.GetModuleFileNameExW.argtypes = [ctypes.c_void_p, ctypes.c_void_p,
                                        ctypes.c_wchar_p, ctypes.c_uint32]
    hp = K32.OpenProcess(PROCESS_QUERY_INFORMATION | PROCESS_VM_READ, 0, pid)
    if not hp:
        raise OSError("OpenProcess 失败 err=%d" % ctypes.get_last_error())
    arr = (ctypes.c_void_p * 4096)()
    cb = ctypes.c_uint32(0)
    out = []
    if ps.EnumProcessModules(hp, arr, ctypes.sizeof(arr), ctypes.byref(cb)):
        n = cb.value // ctypes.sizeof(ctypes.c_void_p)
        for i in range(n):
            buf = ctypes.create_unicode_buffer(1024)
            ps.GetModuleFileNameExW(hp, arr[i], buf, 1024)
            base = arr[i]
            size = 0
            hdr = ctypes.create_string_buffer(0x400)
            got = ctypes.c_size_t(0)
            if K32.ReadProcessMemory(hp, base, hdr, 0x400, ctypes.byref(got)) and got.value >= 0x200:
                e = struct.unpack_from("<I", hdr, 0x3C)[0]
                if e + 24 + 60 < 0x400:
                    size = struct.unpack_from("<I", hdr, e + 24 + 56)[0]
            out.append((base, size, buf.value))
    K32.CloseHandle(hp)
    return out


def which(mods, addr):
    for base, size, path in mods:
        if size and base <= addr < base + size:
            return path
    return None


def main():
    pid = int(sys.argv[1])
    mods = modules(pid)
    print("=== 已加载模块 %d ===" % len(mods))
    for base, size, path in mods:
        name = path.lower()
        if any(k in name for k in ("tonghao", "mfc140", "toolkitpro", "acad", "dwg")):
            print("  0x%012x +0x%08x  %s" % (base, size, path))

    hp = K32.OpenProcess(PROCESS_QUERY_INFORMATION | PROCESS_VM_READ, 0, pid)
    snap = K32.CreateToolhelp32Snapshot(TH32CS_SNAPTHREAD, 0)
    te = THREADENTRY32()
    te.dwSize = ctypes.sizeof(THREADENTRY32)
    ctx = ctypes.create_string_buffer(1232)
    print("=== 线程 ===")
    first = True
    while True:
        if first:
            ok = K32.Thread32First(snap, ctypes.byref(te))
            first = False
        else:
            ok = K32.Thread32Next(snap, ctypes.byref(te))
        if not ok:
            break
        if te.th32OwnerProcessID != pid:
            continue
        hth = K32.OpenThread(THREAD_SUSPEND_RESUME | THREAD_GET_CONTEXT, 0, te.th32ThreadID)
        if not hth:
            print("  tid=%d OpenThread 失败" % te.th32ThreadID)
            continue
        K32.SuspendThread(hth)
        struct.pack_into("<I", ctx, 0x30, CONTEXT_FULL)
        if K32.GetThreadContext(hth, ctx):
            rip = struct.unpack_from("<Q", ctx, 0xF8)[0]
            rsp = struct.unpack_from("<Q", ctx, 0x98)[0]
            print("  tid=%d RIP=0x%x (%s)  RSP=0x%x" %
                  (te.th32ThreadID, rip, which(mods, rip) or "?", rsp))
            # 扫栈（分块读，避免跨到未映射页导致整体失败）
            SCAN = 262144
            CHUNK = 4096
            seen = []
            base = rsp
            off = 0
            while off < SCAN:
                stack = ctypes.create_string_buffer(CHUNK)
                got = ctypes.c_size_t(0)
                if not K32.ReadProcessMemory(hp, base + off, stack, CHUNK, ctypes.byref(got)):
                    break
                n = got.value
                for i in range(0, n - 8, 8):
                    v = struct.unpack_from("<Q", stack, i)[0]
                    m = which(mods, v)
                    if m:
                        seen.append((off + i, v, m))
                off += n
                if n < CHUNK:
                    break
            prev = None
            for i, v, m in seen[:400]:
                short = m.split("\\")[-1]
                if short != prev:
                    print("      [RSP+0x%06x] 0x%x %s" % (i, v, m))
                    prev = short
        else:
            print("  tid=%d GetThreadContext 失败 err=%d" % (te.th32ThreadID, ctypes.get_last_error()))
        K32.ResumeThread(hth)
        K32.CloseHandle(hth)
    K32.CloseHandle(snap)


if __name__ == "__main__":
    main()

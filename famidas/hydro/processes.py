"""Child processes started by a run, so that a run can be stopped.

The pipeline executes one run at a time, so one process-wide registry is enough:
a stop request terminates every child the active run has started. A ``.bat``
launcher (``python-qgis.bat``, ``HEC-HMS.cmd``) spawns its own children, so on
Windows the whole tree is killed with ``taskkill /T``; elsewhere the process
group is signalled.

Nothing here decides *whether* a run may be stopped - that is the pipeline's
job. This module only owns the mechanics.
"""
from __future__ import annotations

import os
import signal
import subprocess
import threading
import time

_LOCK = threading.Lock()
_LIVE: set[subprocess.Popen] = set()
_STOP_EPOCH = 0


class Stopped(RuntimeError):
    """A child process was terminated because the run was stopped."""


def live_count() -> int:
    """Number of registered child processes that are still running."""
    with _LOCK:
        return sum(1 for proc in _LIVE if proc.poll() is None)


def _kill_tree(proc: subprocess.Popen) -> None:
    if proc.poll() is not None:
        return
    try:
        if os.name == "nt":
            subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"],
                           capture_output=True, timeout=30)
        else:
            os.killpg(os.getpgid(proc.pid), signal.SIGTERM)
    except (OSError, subprocess.SubprocessError):
        try:
            proc.kill()
        except OSError:
            pass


def terminate_all() -> int:
    """Terminate every registered child process; returns how many were asked."""
    global _STOP_EPOCH
    with _LOCK:
        _STOP_EPOCH += 1
        procs = list(_LIVE)
    for proc in procs:
        _kill_tree(proc)
    return len(procs)


def run_managed(command, *, timeout=None, poll=0.25, **kwargs) -> subprocess.CompletedProcess:
    """``subprocess.run`` with the process registered so a stop request reaches it.

    ``kwargs`` are handed to :class:`subprocess.Popen`, so ``capture_output``,
    ``text``, ``encoding``, ``errors``, ``cwd`` and ``env`` behave exactly as
    they do with ``subprocess.run``. A timeout raises
    :class:`subprocess.TimeoutExpired`; a stop request raises :class:`Stopped`.
    """
    if kwargs.pop("capture_output", False):
        kwargs.setdefault("stdout", subprocess.PIPE)
        kwargs.setdefault("stderr", subprocess.PIPE)
    if os.name != "nt":
        # A POSIX child needs its own process group, otherwise signalling the
        # group would reach the server itself.
        kwargs.setdefault("start_new_session", True)
    with _LOCK:
        epoch = _STOP_EPOCH
    proc = subprocess.Popen(command, **kwargs)
    with _LOCK:
        _LIVE.add(proc)
    try:
        deadline = None if timeout is None else time.monotonic() + timeout
        while True:
            try:
                stdout, stderr = proc.communicate(timeout=poll)
                break
            except subprocess.TimeoutExpired:
                if deadline is not None and time.monotonic() >= deadline:
                    _kill_tree(proc)
                    stdout, stderr = proc.communicate()
                    raise subprocess.TimeoutExpired(command, timeout, output=stdout,
                                                    stderr=stderr) from None
    finally:
        with _LOCK:
            _LIVE.discard(proc)
    with _LOCK:
        stopped = _STOP_EPOCH != epoch
    if stopped and proc.returncode != 0:
        raise Stopped("已按请求停止子进程")
    return subprocess.CompletedProcess(command, proc.returncode, stdout, stderr)

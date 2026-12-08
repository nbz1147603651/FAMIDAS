"""Run ``HEC-HMS.cmd -script`` and capture what the program printed.

Facts measured on this machine (HEC-HMS 4.14):

* the entry point is ``HEC-HMS.cmd`` in the *installation root*, not in ``bin``;
* the batch file calls ``jre\\bin\\java`` with a **relative** path, so the
  working directory of the process has to be the installation root;
* the batch file echoes every command it runs, so the console log starts
  with the batch transcript - that transcript is kept verbatim;
* a script that raises makes the process exit with a non-zero code and the
  traceback appears in the console log.
"""
from __future__ import annotations

import os
import subprocess
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

from ..contracts import ContractError
from ..processes import run_managed

#: Default wall-clock limit for one HMS script (seconds).
DEFAULT_TIMEOUT = 1800

#: Patterns that mark a failed HMS run in the console log.
ERROR_MARKERS = ("ERROR", "Exception", "SEVERE", "FATAL")

#: Jython writes the compiled form of every imported module next to the
#: source as ``<name>$py.class``; it is a build product and must not stay in
#: the source tree.
JYTHON_CLASS_PATTERN = "*$py.class"


def jython_dir():
    """The directory that holds the Jython scripts of this package."""
    return Path(__file__).resolve().parent / "jython"


def clear_jython_cache(directory=None):
    """Remove the compiled Jython classes and return the removed file names.

    Jython compiles an imported module into ``<name>$py.class`` beside its
    source.  The HMS script runner does not give the backend a way to move
    that cache directory, so the files are removed before and after every
    script run instead.
    """
    target = Path(directory) if directory is not None else jython_dir()
    if not target.is_dir():
        return []
    removed = []
    for path in sorted(target.glob(JYTHON_CLASS_PATTERN)):
        try:
            path.unlink()
        except OSError:
            continue
        removed.append(path.name)
    return removed


def hms_home(env):
    """The HMS installation root; the working directory every script needs."""
    if not env.hms_home:
        raise ContractError("未找到 HEC-HMS 安装目录（env.hms_home 为空）")
    home = Path(env.hms_home)
    if not (home / "HEC-HMS.cmd").is_file():
        raise ContractError(f"HEC-HMS 安装目录缺少 HEC-HMS.cmd：{home}")
    return home


def script_path(env, name):
    """Absolute path of one of the Jython scripts shipped with this package."""
    path = Path(__file__).resolve().parent / "jython" / name
    if not path.is_file():
        raise ContractError(f"HMS 脚本不存在：{path}")
    return path


def run_script(env, script, params=None, log_path=None, timeout=DEFAULT_TIMEOUT,
               extra_args=()):
    """Execute one Jython script inside HMS.

    ``params`` is the JSON payload the script reads; it is handed over
    through the environment variable ``FAMIDAS_HMS_PARAMS`` because the HMS
    script runner does not pass the script arguments on in ``sys.argv``.

    Returns a dict with ``exit_code``, ``log`` (path), ``started``, ``ended``
    and ``seconds``.  The console output is written verbatim to ``log_path``.
    """
    home = hms_home(env)
    script = Path(script).resolve()
    if not script.is_file():
        raise ContractError(f"HMS 脚本不存在：{script}")
    command = ["cmd.exe", "/c", "HEC-HMS.cmd", "-script", str(script)]
    command.extend(str(item) for item in extra_args)
    environment = os.environ.copy()
    environment["FAMIDAS_JYTHON_DIR"] = str(jython_dir())
    # Jython compiles the imported modules into the script directory; the
    # build products are removed before and after the run so that the source
    # tree stays clean.
    clear_jython_cache()
    if params is not None:
        payload = params if isinstance(params, (str, Path)) else write_params(
            Path(log_path).parent / "hms_params.json" if log_path else
            Path(tempfile.gettempdir()) / "famidas_hms_params.json", params)
        environment["FAMIDAS_HMS_PARAMS"] = str(Path(payload).resolve())
    started = datetime.now(timezone.utc).isoformat(timespec="seconds")
    begin = time.monotonic()
    try:
        completed = run_managed(command, cwd=str(home), capture_output=True,
                                timeout=timeout, env=environment)
        output = (completed.stdout or b"") + (completed.stderr or b"")
        code = completed.returncode
    except subprocess.TimeoutExpired as exc:
        output = (exc.stdout or b"") + (exc.stderr or b"")
        code = -1
        output += f"\n[famidas] HMS 脚本超时（{timeout} s）\n".encode("utf-8")
    except OSError as exc:
        raise ContractError(f"无法启动 HEC-HMS：{exc}") from exc
    finally:
        clear_jython_cache()
    seconds = time.monotonic() - begin
    ended = datetime.now(timezone.utc).isoformat(timespec="seconds")
    text = output.decode("utf-8", errors="replace")
    if log_path:
        target = Path(log_path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
    return {"exit_code": code, "log": str(log_path) if log_path else None,
            "started": started, "ended": ended, "seconds": round(seconds, 3),
            "console": text}


def log_has_failure(text):
    """Return the list of error markers found in a console log."""
    hits = []
    for line in str(text).splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        for marker in ERROR_MARKERS:
            if stripped.startswith(marker) or f" {marker} " in stripped:
                hits.append(stripped[:200])
                break
    return hits


def write_params(path, payload):
    """Write the JSON parameter file a Jython script reads."""
    import json

    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(payload, ensure_ascii=False, allow_nan=False,
                                 indent=2, default=str), encoding="utf-8")
    return target


def read_result(path):
    """Read the JSON result file a Jython script wrote.

    A missing or unreadable result file is an error: it means the script died
    before it could report, and the caller must not continue with an empty
    result.
    """
    import json

    target = Path(path)
    if not target.is_file():
        raise ContractError(f"HMS 脚本没有写出结果文件：{target}")
    try:
        return json.loads(target.read_text(encoding="utf-8"))
    except (ValueError, OSError) as exc:
        raise ContractError(f"HMS 结果文件无法解析：{target}（{exc}）") from exc

"""Executor for the QGIS side of the hydrology module (stages S00-S05).

The backend never imports GDAL, GRASS or PyQGIS, so every raster or vector
operation has to be started as a separate process. Two QGIS entry points are
used:

``python-qgis.bat``
    Runs the scripts in ``gis/scripts``. It provides PyQGIS, GDAL and numpy.
    GRASS is reachable because the runner exports ``GISBASE``: the QGIS GRASS
    provider refuses to run without it, and the provider then calls the
    ``grass85.bat`` launcher that ships with this QGIS.

``qgis_process-qgis.bat``
    Used for ``help <algorithm>`` so that the algorithm identifiers and the
    parameter names written into the stage logs are read from the installed
    QGIS instead of being hard-coded.

Both entry points are batch files, so the parameters travel as one JSON file
instead of a long command line: a ``.bat`` splits its argument list on
whitespace and newlines, which mangles long JSON strings.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import time
from dataclasses import dataclass, field
from pathlib import Path

from ..envprobe import Environment
from ..processes import run_managed

SCRIPT_DIR = Path(__file__).resolve().parent / "scripts"

#: Parameter names in ``qgis_process help`` output look like ``elevation: ...``
#: but GRASS options may start with a dash (``-s``, ``-a``).
_HELP_NAME = re.compile(r"^(-?[A-Za-z_][A-Za-z0-9_\-]*):\s*(\S.*)?$")


class GisError(RuntimeError):
    """A QGIS-side step failed; the message carries the tail of the log."""


@dataclass
class StepResult:
    """Outcome of one QGIS-side invocation."""

    name: str
    command: list
    returncode: int
    stdout: str
    stderr: str
    seconds: float
    log_path: Path
    data: dict = field(default_factory=dict)


def _version_key(name):
    return [int(part) if part.isdigit() else 0 for part in re.split(r"[.\-]", name)]


def parse_help_parameters(text):
    """Parameter names of one algorithm, read from ``qgis_process help`` output.

    Only the ``Arguments`` section is scanned; the ``Outputs`` section lists
    result names, not parameter names.
    """
    lines = text.splitlines()
    start = None
    for index, line in enumerate(lines):
        if line.strip() == "Arguments":
            start = index + 1
            break
    if start is None:
        return []
    names = []
    for line in lines[start:]:
        if line.strip() == "Outputs":
            break
        match = _HELP_NAME.match(line)
        if match:
            names.append(match.group(1))
    return names


@dataclass
class QgisRunner:
    """Runs QGIS-side scripts and queries the installed QGIS."""

    env: Environment
    workdir: Path
    timeout_s: int = 3600

    def __post_init__(self):
        self.workdir = Path(self.workdir)
        self.workdir.mkdir(parents=True, exist_ok=True)
        self.log_dir = self.workdir / "logs"
        self.log_dir.mkdir(parents=True, exist_ok=True)
        self.grass_base = self._discover_grass_base()
        self._help_cache: dict[str, dict] = {}

    # ------------------------------------------------------------- discovery
    def _discover_grass_base(self):
        """The GRASS installation shipped with this QGIS (``GISBASE``)."""
        root = self.env.qgis_root
        if not root:
            return None
        base = Path(root) / "apps" / "grass"
        if not base.is_dir():
            return None
        candidates = [item for item in base.iterdir()
                      if item.is_dir() and item.name.lower().startswith("grass")]
        if not candidates:
            return None
        candidates.sort(key=lambda item: _version_key(item.name))
        return str(candidates[-1])

    def _child_env(self):
        env = os.environ.copy()
        # QT_QPA_PLATFORM makes the QGIS process abort on this machine.
        env.pop("QT_QPA_PLATFORM", None)
        env["PYTHONIOENCODING"] = "utf-8"
        env["PYTHONUNBUFFERED"] = "1"
        env["GRASS_MESSAGE_FORMAT"] = "plain"
        if self.grass_base:
            env["GISBASE"] = self.grass_base
        return env

    def _cwd(self):
        return self.env.qgis_bin or None

    # ------------------------------------------------------------------- run
    def _run(self, command, name, timeout=None):
        started = time.time()
        try:
            completed = run_managed(
                [str(item) for item in command],
                cwd=self._cwd(),
                env=self._child_env(),
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout or self.timeout_s,
            )
        except subprocess.TimeoutExpired as exc:
            raise GisError(f"{name} 超时（{timeout or self.timeout_s} s）") from exc
        except OSError as exc:
            raise GisError(f"{name} 无法启动：{exc}") from exc
        seconds = time.time() - started
        log_path = self.log_dir / f"{name}.log"
        log_path.write_text(
            f"# command: {' '.join(str(item) for item in command)}\n"
            f"# cwd: {self._cwd()}\n# seconds: {seconds:.1f}\n"
            f"# exit code: {completed.returncode}\n"
            f"--- stdout ---\n{completed.stdout}\n--- stderr ---\n{completed.stderr}\n",
            encoding="utf-8")
        return StepResult(name=name, command=[str(item) for item in command],
                          returncode=completed.returncode, stdout=completed.stdout or "",
                          stderr=completed.stderr or "", seconds=seconds, log_path=log_path)

    @staticmethod
    def _tail(result, limit=2500):
        text = (result.stdout or "") + ("\n" + result.stderr if result.stderr else "")
        return text[-limit:]

    # --------------------------------------------------------------- scripts
    def run_script(self, script_name, parameters, timeout=None):
        """Run one script from ``gis/scripts`` and return its result payload.

        The parameters are written next to the stage outputs so that the
        manifest records exactly what was handed to the QGIS runtime.
        """
        script = SCRIPT_DIR / script_name
        if not script.is_file():
            raise GisError(f"脚本不存在：{script}")
        stem = script.stem
        payload = dict(parameters)
        payload["result_json"] = str(self.workdir / f"{stem}_result.json")
        params_path = self.workdir / f"{stem}_params.json"
        params_path.write_text(
            json.dumps(payload, ensure_ascii=False, allow_nan=False, indent=2, default=str),
            encoding="utf-8")
        command = [self.env.python_qgis.path, script, params_path]
        result = self._run(command, stem, timeout)
        if result.returncode != 0:
            raise GisError(f"{stem} 失败（退出码 {result.returncode}）：\n{self._tail(result)}")
        result_path = Path(payload["result_json"])
        if not result_path.is_file():
            raise GisError(f"{stem} 未写出结果文件 {result_path}：\n{self._tail(result)}")
        try:
            result.data = json.loads(result_path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise GisError(f"{stem} 的结果文件无法解析：{exc}") from exc
        return result

    # -------------------------------------------------------------- QGIS CLI
    def algorithm_help(self, algorithm):
        """Parameter names of ``algorithm``, read from the installed QGIS."""
        if algorithm in self._help_cache:
            return self._help_cache[algorithm]
        command = [self.env.qgis_process.path, "help", algorithm]
        result = self._run(command, f"help_{algorithm.replace(':', '_')}", timeout=300)
        text = result.stdout or ""
        info = {"algorithm": algorithm, "exit_code": result.returncode,
                "parameters": parse_help_parameters(text),
                "log": str(result.log_path)}
        self._help_cache[algorithm] = info
        return info

    def gdalinfo(self, path):
        """``gdalinfo -json`` for one raster, executed in the QGIS environment."""
        command = [self.env.gdalinfo.path, "-json", str(path)]
        result = self._run(command, f"gdalinfo_{Path(path).stem}", timeout=300)
        if result.returncode != 0:
            raise GisError(f"gdalinfo 无法读取 {path}：\n{self._tail(result, 800)}")
        try:
            return json.loads(result.stdout)
        except ValueError as exc:
            raise GisError(f"gdalinfo 输出无法解析（{path}）：{exc}") from exc

"""Discover the local toolchain the hydrology module drives.

Nothing here raises: an unusable tool becomes a recorded problem so the UI can
say exactly what is missing instead of failing later inside a stage.
"""
from __future__ import annotations

import json
import locale
import os
import re
import shutil
import subprocess
import time
from dataclasses import dataclass, field
from pathlib import Path

CACHE_TTL_SECONDS = 7 * 24 * 3600

#: GRASS modules the pipeline cannot work without.
REQUIRED_GRASS = ("grass:r.watershed", "grass:r.water.outlet")
#: Modules used when present; their absence changes the method, not the result.
OPTIONAL_GRASS = ("grass:r.stream.extract", "grass:r.thin", "grass:r.to.vect",
                  "grass:r.fill.dir", "grass:r.mapcalc.simple", "grass:r.accumulate")


@dataclass
class Tool:
    name: str
    path: str | None = None
    version: str | None = None
    detail: str = ""

    @property
    def ok(self):
        return bool(self.path)

    def as_dict(self):
        return {"name": self.name, "path": self.path, "version": self.version,
                "ok": self.ok, "detail": self.detail}


@dataclass
class Environment:
    qgis_root: str | None = None
    qgis_bin: str | None = None
    qgis_process: Tool = field(default_factory=lambda: Tool("qgis_process"))
    python_qgis: Tool = field(default_factory=lambda: Tool("python-qgis"))
    grass: Tool = field(default_factory=lambda: Tool("grass"))
    gdalinfo: Tool = field(default_factory=lambda: Tool("gdalinfo"))
    hms_home: str | None = None
    hms_cmd: Tool = field(default_factory=lambda: Tool("HEC-HMS.cmd"))
    hms_jython: Tool = field(default_factory=lambda: Tool("jython-standalone"))
    latexmk: Tool = field(default_factory=lambda: Tool("latexmk"))
    xelatex: Tool = field(default_factory=lambda: Tool("xelatex"))
    python: Tool = field(default_factory=lambda: Tool("python"))
    grass_algorithms: list[str] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)
    probed_at: float = 0.0

    # ------------------------------------------------------------------ queries
    def fingerprint(self):
        """Versions that invalidate cached stage results when they change."""
        return {
            "qgis": self.qgis_process.version,
            "grass": self.grass.version,
            "gdal": self.gdalinfo.version,
            "hms": self.hms_cmd.version,
            "latexmk": self.latexmk.version,
            "xelatex": self.xelatex.version,
            "python": self.python.version,
        }

    def has_grass(self, algorithm):
        return algorithm in self.grass_algorithms

    def missing_for(self, stages):
        """Problems that block the given stages."""
        needs_qgis = any(s in ("S00_inventory", "S01_terrain", "S02_drainage", "S03_outlets",
                               "S04_basins", "S05_characteristics") for s in stages)
        needs_hms = any(s in ("S07_rainfall", "S08_hms_project", "S09_hms_run",
                              "S10_dss_extract") for s in stages)
        needs_tex = any(s in ("S14_report",) for s in stages)
        missing = []
        if needs_qgis:
            if not self.qgis_process.ok:
                missing.append("未找到 QGIS（需要 bin\\qgis_process-qgis.bat 或 python-qgis.bat）")
            elif not self.python_qgis.ok:
                missing.append("未找到 QGIS 自带 Python（python-qgis.bat）")
            else:
                for algorithm in REQUIRED_GRASS:
                    if not self.has_grass(algorithm):
                        missing.append(f"QGIS 缺少必需的 GRASS 算法 {algorithm}")
        if needs_hms:
            if not self.hms_cmd.ok:
                missing.append("未找到 HEC-HMS 4.14（需要安装目录下的 HEC-HMS.cmd）")
            elif not self.hms_jython.ok:
                missing.append("未找到 HMS 自带的 Jython（lib\\jython-standalone-*.jar）")
        if needs_tex and not (self.latexmk.ok and self.xelatex.ok):
            missing.append("未找到 latexmk / xelatex（需要 TeX Live 或 MiKTeX）")
        return missing

    def as_dict(self):
        tools = [self.qgis_process, self.python_qgis, self.grass, self.gdalinfo,
                 self.hms_cmd, self.hms_jython, self.latexmk, self.xelatex, self.python]
        return {
            "qgis_root": self.qgis_root,
            "hms_home": self.hms_home,
            "tools": [tool.as_dict() for tool in tools],
            "grass_algorithms": sorted(self.grass_algorithms),
            "problems": list(self.problems),
            "probed_at": self.probed_at,
        }


# ------------------------------------------------------------------- discovery


def _glob_dirs(base, pattern):
    try:
        return sorted(Path(base).glob(pattern))
    except OSError:
        return []


def _version_key(path):
    return [int(part) if part.isdigit() else 0 for part in re.split(r"[.\-]", path.name)]


def _first_existing(directory, names):
    for name in names:
        candidate = directory / name
        if candidate.is_file():
            return candidate
    lowered = {p.name.lower(): p for p in directory.glob("*") if p.is_file()}
    for name in names:
        if name.lower() in lowered:
            return lowered[name.lower()]
    return None


def find_qgis_root():
    candidates = []
    override = os.getenv("FAMIDAS_QGIS_HOME")
    if override:
        candidates.append(Path(override))
    for base, pattern in ((r"D:\Program Files", "QGIS *"), (r"C:\Program Files", "QGIS *"),
                          (r"C:\Program Files (x86)", "QGIS *"), ("C:\\", "OSGeo4W*"),
                          ("D:\\", "OSGeo4W*")):
        candidates += _glob_dirs(base, pattern)
    for root in sorted(candidates, key=_version_key, reverse=True):
        if (root / "bin").is_dir() and _first_existing(root / "bin", ("qgis_process-qgis.bat",
                                                                      "qgis_process-qgis-ltr.bat",
                                                                      "qgis_process.bat")):
            return root
    return None


def find_hms_home():
    candidates = []
    override = os.getenv("FAMIDAS_HMS_HOME")
    if override:
        candidates.append(Path(override))
    for base in (r"D:\Program Files\HEC\HEC-HMS", r"C:\Program Files\HEC\HEC-HMS"):
        candidates += _glob_dirs(base, "*")
    for root in sorted(candidates, key=_version_key, reverse=True):
        if _first_existing(root, ("HEC-HMS.cmd", "hec-hms.cmd")):
            return root
    return None


def _run(command, cwd=None, timeout=180):
    """Run a tool and return ``(exit code, combined output as text)``.

    Tool output mixes encodings on this platform: QGIS writes UTF-8 while TeX
    Live warnings use the console code page. Bytes are decoded as UTF-8 first and
    fall back to the locale encoding, so a version string never turns into
    mojibake and never raises.
    """
    try:
        result = subprocess.run([str(c) for c in command], cwd=str(cwd) if cwd else None,
                                capture_output=True, timeout=timeout)
    except (OSError, subprocess.SubprocessError) as exc:
        return None, str(exc)
    raw = (result.stdout or b"") + (result.stderr or b"")
    for encoding in ("utf-8", locale.getpreferredencoding(False) or "cp936"):
        try:
            return result.returncode, raw.decode(encoding)
        except (UnicodeDecodeError, LookupError):
            continue
    return result.returncode, raw.decode("utf-8", errors="replace")


def _first_line(text):
    for line in text.splitlines():
        if line.strip():
            return line.strip()
    return None


def _version_line(text, *patterns):
    """First line that looks like a version banner, ignoring start-up warnings."""
    for pattern in patterns:
        for line in text.splitlines():
            if re.search(pattern, line, re.IGNORECASE):
                return line.strip()
    return _first_line(text)


def _grass_version(qgis_root, grass_bat):
    if grass_bat:
        match = re.search(r"grass(\d)(\d)", grass_bat.name.lower())
        if match:
            return f"{match.group(1)}.{match.group(2)}"
    if qgis_root:
        for directory in _glob_dirs(qgis_root / "apps" / "grass", "grass*"):
            return directory.name.replace("grass", "")
    return None


def _discover_grass_algorithms(qgis_process, qgis_bin, cache_path=None, ttl=CACHE_TTL_SECONDS):
    """List GRASS algorithms exposed by this QGIS install (cached)."""
    if cache_path and Path(cache_path).is_file():
        try:
            cached = json.loads(Path(cache_path).read_text(encoding="utf-8"))
            if time.time() - float(cached.get("created", 0)) < ttl and cached.get("algorithms"):
                return cached["algorithms"], None
        except (OSError, ValueError, TypeError):
            pass
    code, text = _run([qgis_process, "list"], cwd=qgis_bin, timeout=300)
    if code != 0:
        return [], f"qgis_process list 失败（退出码 {code}）：{text[-300:]}"
    algorithms = sorted(set(re.findall(r"^\s*(grass:[A-Za-z0-9_.]+)\s", text, re.MULTILINE)))
    if cache_path and algorithms:
        try:
            Path(cache_path).parent.mkdir(parents=True, exist_ok=True)
            Path(cache_path).write_text(json.dumps({"created": time.time(), "algorithms": algorithms}),
                                        encoding="utf-8")
        except OSError:
            pass
    return algorithms, None


def probe(cache_path=None, refresh=False):
    """Inspect the machine and return an :class:`Environment`."""
    env = Environment(probed_at=time.time())

    qgis_root = find_qgis_root()
    if qgis_root is None:
        env.problems.append("未找到 QGIS 安装目录（可用 FAMIDAS_QGIS_HOME 指定）")
    else:
        env.qgis_root = str(qgis_root)
        qgis_bin = qgis_root / "bin"
        env.qgis_bin = str(qgis_bin)
        process = _first_existing(qgis_bin, ("qgis_process-qgis.bat", "qgis_process-qgis-ltr.bat",
                                             "qgis_process.bat"))
        if process:
            env.qgis_process = Tool("qgis_process", str(process))
            code, text = _run([process, "--version"], cwd=qgis_bin)
            env.qgis_process.version = _first_line(text) if code == 0 else None
            if code != 0:
                env.qgis_process.detail = f"--version 退出码 {code}"
                env.problems.append("qgis_process 无法运行（请在 QGIS 环境中调用，且不要设置 QT_QPA_PLATFORM）")
            else:
                algorithms, error = _discover_grass_algorithms(
                    process, qgis_bin, None if refresh else cache_path)
                env.grass_algorithms = algorithms
                if error:
                    env.problems.append(error)
        else:
            env.problems.append("QGIS 目录中缺少 qgis_process 启动脚本")
        python_qgis = _first_existing(qgis_bin, ("python-qgis.bat", "python-qgis-ltr.bat"))
        if python_qgis:
            env.python_qgis = Tool("python-qgis", str(python_qgis))
        else:
            env.problems.append("QGIS 目录中缺少 python-qgis.bat")
        grass_bat = _first_existing(qgis_bin, ("grass85.bat", "grass8.bat", "grass.bat"))
        env.grass = Tool("grass", str(grass_bat) if grass_bat else None,
                         version=_grass_version(qgis_root, grass_bat))
        gdalinfo = _first_existing(qgis_bin, ("gdalinfo.exe",))
        if gdalinfo:
            code, text = _run([gdalinfo, "--version"], cwd=qgis_bin, timeout=60)
            env.gdalinfo = Tool("gdalinfo", str(gdalinfo), version=_first_line(text) if code == 0 else None)

    hms_home = find_hms_home()
    if hms_home is None:
        env.problems.append("未找到 HEC-HMS 安装目录（可用 FAMIDAS_HMS_HOME 指定）")
    else:
        env.hms_home = str(hms_home)
        cmd = _first_existing(hms_home, ("HEC-HMS.cmd", "hec-hms.cmd"))
        if cmd:
            version = hms_home.name
            config = hms_home / "HEC-HMS.config"
            if config.is_file():
                match = re.search(r"consoleTitle\s+HEC-HMS\s+([\d.]+)", config.read_text(encoding="utf-8", errors="replace"))
                if match:
                    version = match.group(1)
            env.hms_cmd = Tool("HEC-HMS.cmd", str(cmd), version=version)
        else:
            env.problems.append("HEC-HMS 目录中缺少 HEC-HMS.cmd")
        jars = sorted(_glob_dirs(hms_home / "lib", "jython-standalone-*.jar"))
        if jars:
            env.hms_jython = Tool("jython-standalone", str(jars[-1]), version=jars[-1].stem)
        else:
            env.problems.append("HEC-HMS 目录中缺少 jython-standalone-*.jar")

    for name, tool in (("latexmk", env.latexmk), ("xelatex", env.xelatex)):
        found = shutil.which(name)
        if found:
            tool.path = found
            code, text = _run([found, "--version"], timeout=60)
            # latexmk prints a console code-page warning before its banner.
            tool.version = _version_line(text, r"latexmk", r"xetex", r"version\s+\d") if code == 0 else None
        else:
            env.problems.append(f"未找到 {name}")

    import sys
    env.python = Tool("python", sys.executable, version=".".join(str(p) for p in sys.version_info[:3]))
    return env


def probe_cached(paths, refresh=False):
    """Probe once per session, reusing the on-disk algorithm cache."""
    return probe(cache_path=paths.env_cache, refresh=refresh)

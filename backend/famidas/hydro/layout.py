"""Run directory layout. A stage only ever writes inside its own directory."""
from __future__ import annotations

from pathlib import Path

STAGES = (
    "S00_inventory",
    "S01_terrain",
    "S02_drainage",
    "S03_outlets",
    "S04_basins",
    "S05_characteristics",
    "S06_parameters",
    "S07_rainfall",
    "S08_hms_project",
    "S09_hms_run",
    "S10_dss_extract",
    "S11_validate",
    "S12_summarise",
    "S13_figures",
    "S14_report",
    "S15_release",
)

#: Stages that run inside the QGIS Python runtime.
GIS_STAGES = STAGES[0:6]
#: Stages that drive HEC-HMS (Jython) or prepare its inputs.
HMS_STAGES = STAGES[6:11]
#: Stages that validate, summarise and publish.
REPORT_STAGES = STAGES[11:]

STAGE_DIRS = {name: name.split("_", 1)[0] + "_" + name.split("_", 1)[1] for name in STAGES}


def stage_index(name):
    return STAGES.index(name)


def downstream_of(name):
    """Stages that must be redone when ``name`` is recomputed."""
    return list(STAGES[stage_index(name):])


def upstream_of(name):
    return list(STAGES[:stage_index(name)])


class RunLayout:
    """Paths of one run. Nothing here creates directories implicitly."""

    def __init__(self, root, run_id):
        self.root = Path(root).resolve()
        self.run_id = str(run_id)
        self.run_dir = self.root / "runs" / self.run_id

    def stage_dir(self, stage):
        if stage not in STAGE_DIRS:
            raise KeyError(f"未知阶段：{stage}")
        return self.run_dir / STAGE_DIRS[stage]

    def manifest_path(self, stage):
        return self.run_dir / "stage_manifests" / f"{stage}.json"

    @property
    def log_dir(self):
        return self.run_dir / "logs"

    @property
    def temp_dir(self):
        return self.run_dir / "temp"

    def ensure_stage(self, stage):
        directory = self.stage_dir(stage)
        directory.mkdir(parents=True, exist_ok=True)
        self.log_dir.mkdir(parents=True, exist_ok=True)
        self.temp_dir.mkdir(parents=True, exist_ok=True)
        return directory

    def ensure_run(self):
        self.run_dir.mkdir(parents=True, exist_ok=True)
        return self.run_dir

    def stage_file(self, stage, name):
        """A path inside a stage directory; refuses to escape it."""
        base = self.stage_dir(stage).resolve()
        target = (base / name).resolve()
        if not target.is_relative_to(base):
            raise ValueError(f"路径越界：{name}")
        return target

    def relative(self, path):
        try:
            return str(Path(path).resolve().relative_to(self.run_dir))
        except ValueError:
            return str(path)


class HydroPaths:
    """Root-level locations shared by all projects and runs."""

    def __init__(self, root):
        self.root = Path(root).resolve()

    @property
    def database(self):
        return self.root / "hydro.sqlite3"

    @property
    def projects_dir(self):
        return self.root / "projects"

    @property
    def runs_dir(self):
        return self.root / "runs"

    @property
    def smoke_dir(self):
        return self.root / "_smoke"

    @property
    def env_cache(self):
        return self.root / "env_cache.json"

    def project_dir(self, project_id):
        return self.projects_dir / project_id

    def project_file(self, project_id):
        return self.project_dir(project_id) / "project.json"

    def run(self, run_id):
        return RunLayout(self.root, run_id)

    def ensure(self):
        self.root.mkdir(parents=True, exist_ok=True)
        self.projects_dir.mkdir(parents=True, exist_ok=True)
        self.runs_dir.mkdir(parents=True, exist_ok=True)
        return self.root

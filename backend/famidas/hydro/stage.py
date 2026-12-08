"""Stage base class and the context a stage runs in.

A stage is the only place that knows how one step of the pipeline is done. It
declares what it depends on, produces files inside its own directory and returns
checks. Everything else (manifests, caching, invalidation, status) is the
pipeline's job.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import ClassVar, Sequence

from .contracts import Check, ContractError, load_json, dump_json, read_csv_rows
from .envprobe import Environment
from .layout import RunLayout

LOG = logging.getLogger("famidas.hydro")


@dataclass
class StageContext:
    """Everything a stage may touch. Paths are always inside the run directory."""

    layout: RunLayout
    config: dict
    env: Environment
    project_id: str
    stage: str
    _bridges: list | None = field(default=None, repr=False)

    @property
    def dir(self) -> Path:
        return self.layout.stage_dir(self.stage)

    @property
    def temp(self) -> Path:
        return self.layout.temp_dir

    def log(self, message, *args):
        LOG.info("[%s/%s] " + message, self.layout.run_id, self.stage, *args)

    def path(self, name) -> Path:
        return self.layout.stage_file(self.stage, name)

    def write_json(self, name, obj):
        return dump_json(self.path(name), obj)

    def read_json(self, name):
        return load_json(self.path(name))

    def upstream(self, stage, name):
        """Read a file produced by an earlier stage."""
        return self.layout.stage_file(stage, name)

    def upstream_json(self, stage, name):
        return load_json(self.layout.stage_file(stage, name))

    def upstream_csv(self, stage, name):
        return read_csv_rows(self.layout.stage_file(stage, name))

    def bridges(self):
        """Normalised bridge table of this project (cached per context)."""
        if self._bridges is None:
            from .contracts import normalise_bridges, validate_bridges, require_valid
            if self.config.get("bridges"):
                rows = self.config["bridges"]
            elif self.config.get("bridges_file"):
                rows = read_csv_rows(self.config["bridges_file"])
            else:
                raise ContractError("项目未提供桥位表")
            rows = normalise_bridges(rows, default_crs=self.config.get("crs"))
            require_valid(validate_bridges(rows), "桥位表")
            self._bridges = rows
        return self._bridges

    def active_bridges(self):
        return [row for row in self.bridges() if str(row.get("active")) in ("1", "True", "true")]


class Stage:
    """One step of the pipeline.

    Subclasses implement :meth:`run` and usually :meth:`verify`. ``plan`` returns
    the parameters actually used, which is what the cache key and the manifest
    record, so a parameter change always invalidates the stage.
    """

    name: ClassVar[str] = ""
    runtime: ClassVar[str] = "backend"
    depends_on: ClassVar[tuple[str, ...]] = ()
    #: When true the pipeline stops after this stage if a check needs review.
    stop_on_review: ClassVar[bool] = False
    #: File names (inside the stage directory) that must exist after ``run``.
    outputs: ClassVar[tuple[str, ...]] = ()

    def plan(self, ctx: StageContext) -> dict:
        return {}

    def run(self, ctx: StageContext) -> None:
        raise NotImplementedError

    def verify(self, ctx: StageContext) -> Sequence[Check]:
        return ()

    # ------------------------------------------------------------------ helpers
    def describe(self):
        return {"name": self.name, "runtime": self.runtime, "depends_on": list(self.depends_on),
                "stop_on_review": self.stop_on_review, "outputs": list(self.outputs)}

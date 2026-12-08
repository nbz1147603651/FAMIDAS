"""The report stages S11–S15 of the hydrology module.

The pipeline imports this module to register the stages; each stage lives in
its own module so that a stage can be reworked without touching the others.
"""
from __future__ import annotations

from .figures import FiguresStage
from .release import ReleaseStage
from .render import ReportStage
from .summarise import SummariseStage
from .validate import ValidateStage


def stages():
    """The report stages, in the order the pipeline runs them."""
    return [ValidateStage(), SummariseStage(), FiguresStage(), ReportStage(), ReleaseStage()]

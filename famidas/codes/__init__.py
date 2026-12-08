"""Rule package registry.

Every design standard is a package exposing the same entry point, so the
workbench can switch between them without touching the surrounding code. A
package returns the same shape of result whatever the standard: the profile
that was applied, the load cases, the combinations, the section checks, the
coverage list and the sources.
"""
from __future__ import annotations

from .eurocode import resolve as resolve_eurocode

#: Standards the workbench can apply, newest Eurocode generation first.
STANDARDS = ("EUROCODE", "AASHTO", "CHINA")

#: Eurocode editions that can be selected for the EUROCODE standard.
EDITIONS = ("G2", "G1")


def resolve(standard, edition=None):
    """Return the rule package for a standard, or None when unregistered."""
    key = str(standard or "EUROCODE").strip().upper()
    if key in ("EUROCODE", "EUROCODES", "EC", "EN"):
        return resolve_eurocode(edition or "G2")
    if key == "AASHTO":
        from .aashto import package as aashto_package
        return aashto_package
    if key == "CHINA":
        from .china import package as china_package
        return china_package
    return None


def describe(standard, edition=None):
    """Human readable name of the package that will be applied."""
    key = str(standard or "EUROCODE").strip().upper()
    if key in ("EUROCODE", "EUROCODES", "EC", "EN"):
        chosen = str(edition or "G2").strip().upper()
        if chosen in ("G1", "EN1992-2004"):
            return "EN 1992-1-1:2004 · 第一代欧标"
        return "EN 1992-1-1:2023 · 第二代欧标"
    if key == "AASHTO":
        return "AASHTO LRFD · 公路桥"
    if key == "CHINA":
        return "JTG 3362-2018 · 公路钢筋混凝土及预应力混凝土桥涵设计规范"
    return key

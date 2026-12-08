"""Provenance record for every rule the verification kernel applies.

A calculation book is only defensible if a reviewer can trace each number
back to the clause it came from. Every result produced by the rule packages
therefore carries a `Citation` naming the standard, the clause, and where the
value was confirmed.
"""
from __future__ import annotations

from dataclasses import dataclass, field, asdict


@dataclass(frozen=True)
class Citation:
    """One rule source: standard, clause, and the text it was read from.

    `verified` distinguishes a clause read in the standard's own text from one
    taken from a secondary source or from engineering judgement.
    """

    standard: str
    clause: str
    title: str = ""
    source: str = ""
    verified: bool = True
    note: str = ""

    def label(self):
        parts = [self.standard, self.clause]
        if self.title:
            parts.append(self.title)
        text = " · ".join(p for p in parts if p)
        if self.source:
            text += f"（{self.source}）"
        if not self.verified:
            text += "［待核实］"
        return text

    def as_dict(self):
        data = asdict(self)
        data["label"] = self.label()
        return data


@dataclass
class Evidence:
    """A group of citations plus the free text that explains their use."""

    citations: list[Citation] = field(default_factory=list)
    remarks: list[str] = field(default_factory=list)

    def add(self, citation):
        if citation:
            self.citations.append(citation)
        return self

    def as_dict(self):
        return {"citations": [c.as_dict() for c in self.citations],
                "remarks": list(self.remarks)}

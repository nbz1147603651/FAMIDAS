"""Eurocode rule packages.

Two generations are implemented behind one interface:

* ``g1`` — EN 1992-1-1:2004 with EN 1990:2002+A1:2005 Annex A2. The texts are
  available locally and every clause can be checked against the published PDF.
* ``g2`` — EN 1992-1-1:2023, the second generation, with the revised shear
  model, the compression-field strut check and the punching shear method
  based on the critical shear crack theory.

The second generation is the project baseline. The first generation stays
available because it is the reference used by the existing calculation books
and it is the only generation whose National Annex values can be verified
against a published document.
"""
from __future__ import annotations

from . import g1, g2

#: Registered Eurocode editions, newest first.
EDITIONS = {
    "EUROCODE2": g2,
    "EN1992-2023": g2,
    "G2": g2,
    "EUROCODE": g1,
    "EN1992-2004": g1,
    "G1": g1,
}


def resolve(edition):
    """Return the rule package for an edition key, or None."""
    if edition is None:
        return None
    return EDITIONS.get(str(edition).strip().upper())


def available():
    return sorted(EDITIONS)

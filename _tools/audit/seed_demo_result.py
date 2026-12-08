"""Seed a run with a synthetic beam-force table so the checks are computed.

The workbench only produces a real check when MIDAS results exist. This
script writes a result table with the shape `verification._force_samples`
reads, so the whole chain (solver output -> check -> trace -> API payload)
can be exercised without a solver.

It is a development aid, not part of the product: it writes into the local
workspace only.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from famidas.workspace import Workspace

WORKSPACE = Path(__file__).resolve().parents[2] / ".famidas"


def beam_force_table(model: dict, cases: list[str]) -> dict:
    """A table shaped like a Civil NX BeamForce export."""
    head = ["elem", "part", "load", "axial", "shearz", "momenty", "momentz", "torsion"]
    data = []
    for element in model["elements"]:
        for part in ("Part I", "Part J"):
            for case in cases:
                # The load column carries the combination name; only the
                # branch suffixes (MAX/MIN/CB) are part of it.
                data.append([element["id"], part, case, 0.0, 100.0, 120.0, 0.0, 0.0])
    return {"HEAD": head, "DATA": data, "FORCE": "kN", "DIST": "m"}


def main() -> None:
    ws = Workspace(str(WORKSPACE))
    # A box girder is needed: a plain rectangle is checked with the stress
    # block, which records no formula.
    key = ws.add_sample(sys.argv[1] if len(sys.argv) > 1 else "e6be3556eabf")
    project, model, rules, plan, results, run = ws.analysis(key, "EUROCODE")
    # The table has to name the combinations the project actually defines.
    cases = [c["name"] for c in rules["combinations"] if c["family"] == "ULS"][:2]
    table = beam_force_table(model, cases)
    payload = {"tables": {"beam_forces": table}}

    run_id = "demo-seeded-0002"
    import sqlite3

    with ws.connect() as db:
        db.execute(
            "INSERT OR REPLACE INTO runs (id,project,standard,status,created,message,result)"
            " VALUES(?,?,?,?,?,?,?)",
            (run_id, key, "EUROCODE", "complete", "2026-12-08T00:00:00+00:00",
             "本地构造的演示结果", json.dumps(payload, ensure_ascii=False)),
        )
    print("seeded run:", run_id)


if __name__ == "__main__":
    main()

"""Remove the seeded demonstration runs from the local workspace.

The seeded run carries synthetic solver output. It is useful for exercising
the checks page without a solver, but it must never be mistaken for a real
analysis result, so it is removed once the demonstration is over.
"""
import sqlite3
from pathlib import Path

WORKSPACE = Path(__file__).resolve().parents[2] / ".famidas"
db_path = WORKSPACE / "workspace.sqlite3"

if not db_path.exists():
    print("no local workspace")
else:
    with sqlite3.connect(str(db_path)) as db:
        rows = db.execute("SELECT id FROM runs WHERE id LIKE 'demo-seeded-%'").fetchall()
        for (run_id,) in rows:
            db.execute("DELETE FROM runs WHERE id=?", (run_id,))
            print("removed seeded run:", run_id)

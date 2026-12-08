"""Reusable LaTeX calculation report (ctexart + xelatex).

Mirrors the HTML report chapters, embeds MIDAS captures and matplotlib
envelope/section figures, and compiles a PDF via latexmk. All dynamic strings
are LaTeX-escaped. The template lives in templates/report.tex.j2.
"""
from __future__ import annotations

import shutil
import subprocess
import tempfile
from datetime import datetime, timezone
from pathlib import Path

import jinja2

from .report import display

TEMPLATE_DIR = Path(__file__).resolve().parent / "templates"
_SPECIAL = {"\\": r"\textbackslash{}", "&": r"\&", "%": r"\%", "$": r"\$",
            "#": r"\#", "_": r"\_", "{": r"\{", "}": r"\}",
            "~": r"\textasciitilde{}", "^": r"\textasciicircum{}"}


def latex_escape(value):
    text = display(value)
    # Escape backslash first via placeholder to avoid double-escaping replacements.
    text = text.replace("\\", "\x00")
    for char, repl in _SPECIAL.items():
        if char != "\\":
            text = text.replace(char, repl)
    return text.replace("\x00", _SPECIAL["\\"])


def _fmt(value, digits=4):
    if value is None or value == "":
        return "—"
    if isinstance(value, float):
        return f"{value:.{digits}g}"
    return str(value)


def _section_figure(section, directory, index):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.patches import PathPatch
    from matplotlib.path import Path as MPath
    rings = [r.get("points", []) for r in section.get("rings", []) if len(r.get("points", [])) >= 3]
    if not rings:
        return None
    verts, codes = [], []
    for ring in rings:
        pts = list(ring) + [ring[0]]
        verts += [(y, z) for y, z in pts]
        codes += [MPath.MOVETO] + [MPath.LINETO] * (len(pts) - 2) + [MPath.CLOSEPOLY]
    fig, ax = plt.subplots(figsize=(8, 2.4), dpi=150)
    ax.add_patch(PathPatch(MPath(verts, codes), facecolor="#c8dfd5", edgecolor="#1d6751", lw=1.2))
    ax.set_aspect("equal")
    ax.autoscale_view()
    ax.margins(0.05)
    ax.set_xlabel("y (m)")
    ax.set_ylabel("z (m)")
    ax.grid(True, ls=":", alpha=0.4)
    fig.tight_layout()
    name = f"section_{index}.png"
    fig.savefig(directory / name)
    plt.close(fig)
    return name


def _envelope_figure(results, directory):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from .verification import rows, _combination, _part_ratio
    table = (results or {}).get("tables", {}).get("beam_forces", {})
    if not table.get("DATA"):
        return None
    force = {"kn": 1, "n": 0.001, "mn": 1000}.get(str(table.get("FORCE", "")).lower())
    dist = {"m": 1, "mm": 0.001, "cm": 0.01}.get(str(table.get("DIST", "")).lower())
    if not force or not dist:
        return None
    points = {}
    for row in rows(table):
        part = _part_ratio(row.get("part"))
        if part is None:
            continue
        try:
            x = float(row.get("elem")) + part
            my = float(row["momenty"]) * force * dist
        except (ValueError, TypeError, KeyError):
            continue
        points.setdefault(x, []).append(my)
    if len(points) < 2:
        return None
    xs = sorted(points)
    ymax = [max(points[x]) for x in xs]
    ymin = [min(points[x]) for x in xs]
    fig, ax = plt.subplots(figsize=(8, 3), dpi=150)
    ax.fill_between(xs, ymin, ymax, color="#147252", alpha=0.25)
    ax.plot(xs, ymax, color="#147252", lw=1.3, label="max My")
    ax.plot(xs, ymin, color="#a33", lw=1.3, label="min My")
    ax.axhline(0, color="#888", lw=0.6)
    ax.set_xlabel("element + part ratio")
    ax.set_ylabel("My (kN·m)")
    ax.legend(fontsize=8)
    ax.grid(True, ls=":", alpha=0.4)
    fig.tight_layout()
    fig.savefig(directory / "envelope.png")
    plt.close(fig)
    return "envelope.png"


def _benchmark_figure(benchmark, directory):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    stations = (benchmark or {}).get("stations", [])
    if not stations:
        return None
    governing = max(stations, key=lambda r: abs(r["m_knm"]))["case"]
    pts = sorted({(r["x_m"], r["m_knm"]) for r in stations if r["case"] == governing})
    if len(pts) < 2:
        return None
    xs = [p[0] for p in pts]
    ms = [p[1] for p in pts]
    fig, ax = plt.subplots(figsize=(8, 3), dpi=150)
    ax.plot(xs, ms, "-o", color="#147252", ms=3, lw=1.3)
    ax.axhline(0, color="#888", lw=0.6)
    ax.set_xlabel("station (m)")
    ax.set_ylabel("M (kN·m)")
    ax.grid(True, ls=":", alpha=0.4)
    fig.tight_layout()
    fig.savefig(directory / "benchmark.png")
    plt.close(fig)
    return "benchmark.png"


def _context(project, model, design, results, directory):
    results = results or {}
    materials = model.get("materials") or project.get("materials", [])
    sections = model.get("sections") or project.get("sections", [])
    source = project.get("source", {})
    profile = design.get("profile", {})

    section_figures = []
    drawn = project.get("drawing_sections") or [s for s in sections if s.get("rings")][:6]
    for i, s in enumerate(drawn, 1):
        name = _section_figure(s, directory, i)
        if name:
            section_figures.append({"path": name, "caption": s.get("name", f"截面 {i}")})

    result_figures = []
    for img in results.get("images", []):
        src = Path(img.get("path", ""))
        if src.is_file():
            dest = directory / src.name
            shutil.copyfile(src, dest)
            result_figures.append({"path": src.name, "caption": f"{img.get('name','')} · {img.get('case','')}"})
    envelope = _envelope_figure(results, directory)
    envelope_figures = [{"path": envelope, "caption": "梁单元弯矩 My 包络（全部组合）"}] if envelope else []

    bench = results.get("benchmark")
    bench_fig = _benchmark_figure(bench, directory)
    benchmark = None
    if bench:
        benchmark = {"method": bench.get("method"), "scope": bench.get("scope"),
                     "figure": bench_fig,
                     "checks": [{"case": r["case"], "face": r["face"], "x": _fmt(r["x_m"]),
                                 "m": _fmt(r["m_knm"]), "mr": _fmt(r["resistance_kNm"]),
                                 "ratio": _fmt(r["utilization"])} for r in bench.get("checks", [])]}

    result_tables = []
    titles = {"beam_forces": "梁单元内力", "displacements": "节点位移", "reactions": "支座反力"}
    for key, t in results.get("tables", {}).items():
        head = t.get("HEAD", [])
        data = t.get("DATA", [])
        ncol = min(len(head), 8)
        result_tables.append({"title": titles.get(key, key), "rows": len(data),
                              "units": f"{t.get('FORCE','')} / {t.get('DIST','')}",
                              "head": head[:ncol], "preview": [r[:ncol] for r in data[:12]],
                              "colspec": "L{2cm}" * ncol if ncol else "L{2cm}"})

    combos = []
    for c in design.get("combinations", []):
        expr = " ".join(f"{t['factor']:+.6g}·{t['case']}" for t in c["terms"]).lstrip("+")
        combos.append({"name": c["name"], "family": c.get("family"),
                       "leading": c.get("leading") or "—", "expr": expr})

    tendons = [{"name": t.get("name"), "strands": t.get("strands"),
                "jacking": _fmt(t.get("jacking_stress_mpa")),
                "range": f"{_fmt(t.get('start_m'))}–{_fmt(t.get('end_m'))}",
                "loss": f"μ={t.get('midas',{}).get('property',{}).get('FF','—')}, 回缩{t.get('midas',{}).get('property',{}).get('ASB','—')}mm"}
               for t in project.get("tendons", [])]

    checks = [{"item": c.get("item"), "demand": _fmt(c.get("demand")),
               "resistance": _fmt(c.get("resistance")), "unit": c.get("unit"),
               "ratio": _fmt(c.get("ratio")), "status": c.get("status"),
               "controlling": c.get("controlling") or "—"}
              for c in design.get("checks", [])
              if c.get("kind") not in ("bearing", "foundation")]
    from collections import Counter
    counts = Counter(c["status"] for c in design.get("checks", []))
    status_summary = "，".join(f"{k} {n} 项" for k, n in counts.items()) if counts else ""

    notes = list(dict.fromkeys([*project.get("conversion_notes", []), *project.get("issues", []),
                                *model.get("issues", []), *design.get("errors", []),
                                *design.get("warnings", []), *results.get("warnings", [])]))
    bearings = [{"item": c.get("item"), "controlling": c.get("controlling") or "—",
                 "status": c.get("status"), "ratio": _fmt(c.get("ratio")),
                 "rows": [{"name": i.get("name"), "value": _fmt(i.get("value")),
                           "limit": _fmt(i.get("limit")), "ratio": _fmt(i.get("ratio")),
                           "status": i.get("status"), "unit": i.get("unit") or "—"}
                          for i in c.get("checks", [])]}
                for c in design.get("checks", []) if c.get("kind") == "bearing"]
    foundations = [{"item": c.get("item"), "demand": _fmt(c.get("demand")),
                    "resistance": _fmt(c.get("resistance")), "ratio": _fmt(c.get("ratio")),
                    "status": c.get("status"), "detail": c.get("detail") or "—"}
                   for c in design.get("checks", []) if c.get("kind") == "foundation"]
    return {
        "name": project.get("name", "桥梁工程"),
        "standard": design.get("standard", "EUROCODE"),
        "edition": profile.get("edition", ""),
        "description": project.get("description", "项目设计数据详见源文件与模型资料。"),
        "date": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
        "source_format": source.get("format", ""), "source_filename": source.get("filename", ""),
        "source_items": [(k, display(v)) for k, v in source.items()] if isinstance(source, dict) else [],
        "spans": display(project.get("spans")),
        "node_count": len(model.get("nodes", [])), "elem_count": len(model.get("elements", [])),
        "case_count": len(design.get("load_cases", [])), "combo_count": len(design.get("combinations", [])),
        "notes": notes,
        "materials": [{"id": m.get("id"), "name": m.get("name"), "type": m.get("type"),
                       "e": _fmt(m.get("e_kN_m2")), "weight": _fmt(m.get("weight_kN_m3")),
                       "strength": _fmt(m.get("fck_mpa") or m.get("fyk_mpa") or m.get("fpk_mpa"))} for m in materials],
        "sections": [{"id": s.get("id"), "name": s.get("name"), "type": s.get("type"),
                      "area": _fmt(s.get("area_m2")), "iy": _fmt(s.get("iy_m4")), "iz": _fmt(s.get("iz_m4"))} for s in sections],
        "section_figures": section_figures,
        "supports": [{"name": s.get("name"), "node": s.get("node"), "station": _fmt(s.get("station_m")),
                      "restraint": s.get("restraint"), "source": s.get("source") or s.get("stiffness_source") or ""}
                     for s in model.get("supports", [])],
        "tendons": tendons,
        "profile_items": [(k, display(v)) for k, v in profile.items()],
        "load_cases": [{"name": c.get("name"), "label": c.get("label"), "type": c.get("type"),
                        "analysis": c.get("analysis", "ST"), "source": c.get("source", "")} for c in design.get("load_cases", [])],
        "combinations": combos,
        "has_results": any(t.get("DATA") for t in results.get("tables", {}).values()),
        "run_id": results.get("run_id", ""), "completed": len(results.get("completed", [])),
        "result_tables": result_tables, "result_figures": result_figures, "envelope_figures": envelope_figures,
        "benchmark": benchmark, "checks": checks,
        "bearings": bearings, "foundations": foundations,
        "coverage": design.get("coverage", []), "status_summary": status_summary,
        "sources": design.get("sources", []),
    }


def render_tex(project, model, design, results=None, directory=None):
    """Render the LaTeX source and write figures into directory. Returns tex string."""
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    env = jinja2.Environment(loader=jinja2.FileSystemLoader(str(TEMPLATE_DIR)),
                             autoescape=False, trim_blocks=True, lstrip_blocks=True,
                             comment_start_string="<%#", comment_end_string="#%>")
    env.filters["tex"] = latex_escape
    context = _context(project, model, design, results, directory)
    return env.get_template("report.tex.j2").render(**context)


def render_pdf(project, model, design, results=None, output_dir=None):
    """Compile the report to PDF. Returns (pdf_bytes, tex_source). Raises on compile failure."""
    work = Path(output_dir) if output_dir else Path(tempfile.mkdtemp(prefix="famidas_tex_"))
    work.mkdir(parents=True, exist_ok=True)
    tex = render_tex(project, model, design, results, work)
    (work / "report.tex").write_text(tex, encoding="utf-8")
    proc = subprocess.run(["latexmk", "-xelatex", "-interaction=nonstopmode", "-halt-on-error",
                           "report.tex"], cwd=work, capture_output=True, timeout=300,
                          encoding="utf-8", errors="replace")
    pdf = work / "report.pdf"
    if not pdf.is_file():
        log = (work / "report.log")
        detail = log.read_text(encoding="utf-8", errors="replace")[-2000:] if log.is_file() else proc.stdout[-2000:]
        raise RuntimeError(f"LaTeX 编译失败：{detail}")
    return pdf.read_bytes(), tex
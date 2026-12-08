"""S14 — the LaTeX report: Jinja2 → tex → latexmk → PDF.

Rules of this stage:

* Jinja2 runs with ``StrictUndefined`` and LaTeX friendly delimiters
  (``((* *))``, ``((% %))``, ``((# #))``), so a missing variable is an error
  instead of an empty string;
* automatic HTML escaping is off, and every dynamic string is escaped by
  :func:`escape_latex`, which does not escape text that is already escaped;
* the numbers are not computed here: the template only renders the values of
  ``report_payload.json``;
* the compilation is ``latexmk -xelatex -interaction=nonstopmode
  -halt-on-error``. A failed compilation never leaves an old PDF behind;
* after the compilation the tex is scanned for unreplaced placeholders, the log
  for undefined references and missing characters, and the figure list for
  missing files.
"""
from __future__ import annotations

import re
import shutil
import subprocess
from datetime import datetime, timezone
from pathlib import Path

import jinja2

from ..contracts import Check, ContractError, load_json, sha256_file
from ..stage import Stage, StageContext
from . import TEMPLATE_DIR

STAGE_VERSION = "1.0"

#: LaTeX special characters and their replacements.
_ESCAPES = (
    ("\\", r"\textbackslash{}"),
    ("&", r"\&"),
    ("%", r"\%"),
    ("$", r"\$"),
    ("#", r"\#"),
    ("_", r"\_"),
    ("{", r"\{"),
    ("}", r"\}"),
    ("~", r"\textasciitilde{}"),
    ("^", r"\textasciicircum{}"),
)

#: Sequences that are already escaped and must not be escaped a second time.
_ALREADY_ESCAPED = re.compile(
    r"\\(?:textbackslash\{\}|textasciitilde\{\}|textasciicircum\{\}"
    r"|[&%$#_{}])")

#: Unicode symbols that the Latin font of the document does not carry. They are
#: written as LaTeX math instead, so the Chinese text never needs a special
#: font.
_MATH_SYMBOLS = (("≈", r"$\approx$"), ("±", r"$\pm$"), ("×", r"$\times$"),
                 ("≤", r"$\leq$"), ("≥", r"$\geq$"), ("→", r"$\rightarrow$"))

_LATEXMK_ARGS = ("-xelatex", "-interaction=nonstopmode", "-halt-on-error")


def escape_latex(value) -> str:
    """Escape the LaTeX special characters of a string.

    The function is idempotent: text that was escaped before is recognised and
    left alone, so ``escape_latex(r"100\\%")`` stays ``100\\%``. The
    replacements are inserted after the pass that escapes them, so the braces
    of ``\\textbackslash{}`` are not escaped a second time.
    """
    if value is None:
        return "—"
    text = str(value)
    protected: list[str] = []

    def stash(match):
        protected.append(match.group(0))
        return f"\x01{len(protected) - 1}\x01"

    text = _ALREADY_ESCAPED.sub(stash, text)
    text = text.replace("\\", "\x02")
    for char, replacement in _ESCAPES:
        if char == "\\":
            continue
        text = text.replace(char, replacement)
    text = text.replace("\x02", r"\textbackslash{}")
    for char, replacement in _MATH_SYMBOLS:
        text = text.replace(char, replacement)
    return re.sub(r"\x01(\d+)\x01", lambda m: protected[int(m.group(1))], text)


def _environment():
    env = jinja2.Environment(
        loader=jinja2.FileSystemLoader(str(TEMPLATE_DIR)),
        autoescape=False,
        undefined=jinja2.StrictUndefined,
        trim_blocks=True,
        lstrip_blocks=True,
        variable_start_string="((*", variable_end_string="*))",
        block_start_string="((%", block_end_string="%))",
        comment_start_string="((#", comment_end_string="#))",
        keep_trailing_newline=True,
    )
    env.filters["tex"] = escape_latex
    return env


def build_context(payload, manifest, pdf_pages=None):
    """The template context: everything comes from the payload."""
    # The payload describes the figures (title, caption, source); the manifest
    # describes the files that were written (path, digest, size). The report
    # shows the payload's description and the manifest's file.
    planned = {figure.get("id"): figure for figure in payload.get("figures", [])}
    figures = []
    for entry in manifest.get("figures", []):
        record = dict(entry)
        description = planned.get(entry.get("id"), {})
        record["title_zh"] = description.get("title_zh", entry.get("id", ""))
        record["source"] = description.get("source", "")
        record["caption_zh"] = description.get("caption_zh", entry.get("caption_zh", ""))
        record["file"] = entry.get("file", "")
        record["exists"] = True
        figures.append(record)
    layers = []
    titles = {"structure": "结构", "input_consistency": "输入一致性",
              "numeric_consistency": "数值一致性", "reproducibility": "可复现性",
              "engineering_reasoning": "工程合理性"}
    for layer, entries in (payload.get("qa") or {}).get("layers", {}).items():
        layers.append({"key": layer, "title_zh": titles.get(layer, layer),
                       "entries": entries})
    review_items = [entry for entries in layers for entry in entries["entries"]
                    if entry.get("status") == "needs_review"]
    stage_checks = payload.get("stage_checks", [])
    stage_review = [entry for entry in stage_checks if entry.get("status") == "needs_review"]
    qa = payload.get("qa") or {}
    return {
        "meta": payload.get("meta", {}),
        "counts": payload.get("counts", {}),
        "display_precision": payload.get("display_precision", {}),
        "scenarios": payload.get("scenarios", []),
        "bridges": payload.get("bridges", []),
        "statistics": payload.get("statistics", []),
        "envelopes": payload.get("envelopes", []),
        "area_audit": payload.get("area_audit", []),
        "qa_layers": layers,
        "qa": qa,
        "qa_counts": qa.get("counts", {}),
        "qa_worst": qa.get("worst", ""),
        "review_items": review_items,
        "stage_review_items": stage_review,
        "figures": figures,
        "input_files": payload.get("input_files", []),
        "notes": payload.get("notes", []),
        "manual_gates": payload.get("manual_gates", []),
        "pdf_pages": pdf_pages,
    }


def render_tex(payload, manifest, directory) -> str:
    """Render the LaTeX source of the report."""
    env = _environment()
    context = build_context(payload, manifest)
    template = env.get_template("report.tex.j2")
    return template.render(**context)


def scan_placeholders(tex: str) -> list[str]:
    """Find the places where a template value was not replaced.

    Only the Jinja2 delimiters of this template are looked for: ``}}`` is
    ordinary LaTeX (``\\end{longtable}``) and must not be reported.
    """
    problems = []
    for marker in ("((*", "*))", "((%", "%))", "((#", "#))", "{{"):
        if marker in tex:
            problems.append(f"未替换的占位符：{marker}")
    for marker in ("None", "TODO", "FIXME"):
        if marker in tex:
            problems.append(f"残留文本：{marker}")
    return problems


def scan_log(log_text: str) -> list[str]:
    """Problems that the compilation log reports."""
    problems = []
    for pattern, message in (
        (r"Missing character", "字体缺字（Missing character）"),
        (r"LaTeX Warning: Reference .* undefined", "未定义的交叉引用"),
        (r"Citation .* undefined", "未定义的文献引用"),
        (r"There were undefined references", "存在未定义的引用"),
        (r"! LaTeX Error", "LaTeX 错误"),
        (r"! Package .* Error", "宏包错误"),
        (r"File `.*' not found", "引用的文件不存在"),
    ):
        if re.search(pattern, log_text):
            problems.append(message)
    return problems


def pdf_page_count(path) -> int | None:
    """The number of pages of a PDF, or ``None`` when it cannot be read."""
    try:
        import fitz
        with fitz.open(str(path)) as document:
            return document.page_count
    except Exception:  # noqa: BLE001 - the fallback below is good enough
        pass
    try:
        data = Path(path).read_bytes()
    except OSError:
        return None
    return data.count(b"/Type /Page") - data.count(b"/Type /Pages")


# -------------------------------------------------------------------- the stage


class ReportStage(Stage):
    """S14: render and compile the report."""

    name = "S14_report"
    runtime = "backend"
    depends_on = ("S12_summarise", "S13_figures")
    stop_on_review = False
    outputs = ("report.tex", "report.pdf")

    def input_files(self, ctx: StageContext):
        paths = []
        for stage, name in (("S12_summarise", "report_payload.json"),
                            ("S12_summarise", "auto_values.tex"),
                            ("S13_figures", "figures_manifest.json")):
            path = ctx.upstream(stage, name)
            if path.is_file():
                paths.append(path)
        return paths

    def plan(self, ctx: StageContext):
        return {"stage_version": STAGE_VERSION, "template": "report.tex.j2",
                "language": "zh", "engine": "latexmk", "args": list(_LATEXMK_ARGS),
                "undefined": "StrictUndefined", "autoescape": False}

    def run(self, ctx: StageContext):
        latexmk = shutil.which("latexmk")
        if not latexmk:
            raise ContractError("未找到 latexmk（需要 TeX Live 或 MiKTeX），无法编译报告")
        payload = load_json(ctx.upstream("S12_summarise", "report_payload.json"))
        manifest = load_json(ctx.upstream("S13_figures", "figures_manifest.json"))

        directory = ctx.dir
        directory.mkdir(parents=True, exist_ok=True)
        figures_dir = directory / "figures"
        figures_dir.mkdir(parents=True, exist_ok=True)
        for entry in manifest.get("figures", []):
            name = Path(entry["file"]).name
            source = ctx.upstream("S13_figures", entry["file"])
            if not source.is_file():
                raise ContractError(f"缺少图件：{entry['file']}（S13 阶段未生成）")
            shutil.copyfile(source, figures_dir / name)

        macros = ctx.upstream("S12_summarise", "auto_values.tex")
        if not macros.is_file():
            raise ContractError("缺少 S12_summarise/auto_values.tex，无法排版")
        shutil.copyfile(macros, directory / "auto_values.tex")

        tex = render_tex(payload, manifest, directory)
        problems = scan_placeholders(tex)
        if problems:
            raise ContractError("报告源文件存在未替换的占位符：" + "；".join(problems[:4]))
        (directory / "report.tex").write_text(tex, encoding="utf-8")

        # A failed compilation must never publish an old PDF.
        pdf = directory / "report.pdf"
        if pdf.exists():
            pdf.unlink()
        build = directory / "build"
        if build.is_dir():
            shutil.rmtree(build)
        build.mkdir(parents=True, exist_ok=True)

        proc = subprocess.run([latexmk, *_LATEXMK_ARGS, "report.tex"],
                              cwd=str(directory), capture_output=True, timeout=900,
                              encoding="utf-8", errors="replace")
        output = (proc.stdout or "") + (proc.stderr or "")
        # The log of the last xelatex run is the one that matters: the stdout
        # of latexmk repeats the messages of the earlier runs.
        stage_log = directory / "report.log"
        log_path = build / "report.log"
        if stage_log.is_file():
            shutil.move(str(stage_log), str(log_path))
        else:
            log_path.write_text(output, encoding="utf-8")
        (build / "latexmk.log").write_text(output, encoding="utf-8")
        for name in ("report.aux", "report.fls", "report.fdb_latexmk", "report.out",
                     "report.toc", "report.xdv", "report.synctex.gz"):
            candidate = directory / name
            if candidate.is_file():
                shutil.move(str(candidate), str(build / name))
        if not pdf.is_file():
            tail = (log_path.read_text(encoding="utf-8", errors="replace")[-2500:]
                    if log_path.is_file() else output[-2500:])
            raise ContractError("LaTeX 编译失败，未生成 report.pdf：\n" + tail)
        log_text = log_path.read_text(encoding="utf-8", errors="replace")
        issues = scan_log(log_text)
        if issues:
            raise ContractError("LaTeX 编译日志存在问题，未发布 report.pdf："
                                + "；".join(issues[:6]))
        pages = pdf_page_count(pdf)
        ctx.write_json("build_report.json", {
            "stage": self.name,
            "generated": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "pdf_pages": pages,
            "pdf_bytes": pdf.stat().st_size,
            "pdf_sha256": sha256_file(pdf)["sha256"],
            "log": "build/report.log",
            "figures": [entry["file"] for entry in manifest.get("figures", [])],
        })
        ctx.write_json("checks.json", {"stage": self.name,
                                       "checks": [{"id": item[0], "status": item[1],
                                                   "detail": item[2]}
                                                  for item in report_checks(ctx)]})

    def verify(self, ctx: StageContext):
        return [Check(item[0], item[1], item[2]) for item in report_checks(ctx)]


def report_checks(ctx):
    """The checks of S14, computed from the files of this run."""
    checks = []
    tex = ctx.path("report.tex")
    pdf = ctx.path("report.pdf")
    checks.append(("report_tex_present", "pass" if tex.is_file() else "fail",
                   "report.tex 已生成" if tex.is_file() else "缺少 report.tex"))
    if not pdf.is_file():
        checks.append(("report_pdf_present", "fail", "缺少 report.pdf"))
        return checks
    with pdf.open("rb") as stream:
        head = stream.read(4)
    checks.append(("report_pdf_header", "pass" if head == b"%PDF" else "fail",
                   "PDF 文件头正常" if head == b"%PDF" else "report.pdf 不是有效的 PDF"))
    pages = pdf_page_count(pdf)
    checks.append(("report_pdf_pages", "pass" if pages and pages > 1 else "fail",
                   f"PDF 共 {pages} 页" if pages else "无法读取 PDF 页数"))
    if tex.is_file():
        problems = scan_placeholders(tex.read_text(encoding="utf-8"))
        checks.append(("report_no_placeholders", "fail" if problems else "pass",
                       "；".join(problems[:4]) if problems
                       else "报告源文件没有未替换的占位符"))
    log = ctx.path("build/report.log")
    if log.is_file():
        issues = scan_log(log.read_text(encoding="utf-8", errors="replace"))
        checks.append(("report_log_clean", "fail" if issues else "pass",
                       "；".join(issues[:4]) if issues else "编译日志没有缺字或未定义引用"))
    else:
        checks.append(("report_log_present", "fail", "缺少 build/report.log"))
    return checks

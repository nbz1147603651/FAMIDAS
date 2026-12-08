"""Self-contained, printable calculation report. All model strings are escaped."""
import base64
from collections import Counter
from datetime import datetime, timezone
from html import escape
import json
from math import isfinite
from pathlib import Path

from .euro import ACTION_FACTORS, FAMILIES


def display(value):
    if value is None or value == "":
        return "—"
    if isinstance(value, float):
        return f"{value:.7g}"
    if isinstance(value, (tuple, list)):
        return " / ".join(display(item) for item in value)
    if isinstance(value, dict):
        return json.dumps(value, ensure_ascii=False, separators=(", ", ": "))
    return str(value)


def safe(value):
    return escape(display(value), quote=True)


def table(headers, body, empty="暂无记录"):
    rows = ["<tr>" + "".join(f"<td>{safe(cell)}</td>" for cell in row) + "</tr>" for row in body]
    if not rows:
        return f'<p class="muted">{safe(empty)}</p>'
    return ('<div class="scroll"><table><thead><tr>' +
            "".join(f"<th>{safe(head)}</th>" for head in headers) +
            "</tr></thead><tbody>" + "".join(rows) + "</tbody></table></div>")


def bullets(lines):
    return "<ul>" + "".join(f"<li>{safe(line)}</li>" for line in lines) + "</ul>" if lines else ""


def _section_figures(sections):
    figures = []
    for s in sections:
        rings = [r.get("points", []) for r in s.get("rings", [])]
        pts = [p for ring in rings for p in ring]
        if not pts or any(len(p)!=2 or not all(isinstance(n,(float,int)) and isfinite(n) for n in p) for p in pts):
            continue
        ys, zs = zip(*pts)
        width, height = max(ys)-min(ys), max(zs)-min(zs)
        if min(width,height) <= 0:
            continue
        factor = min(700 / width, 130 / height)
        def xy(point):
            y,z = point
            return f"{20+(y-min(ys))*factor:.3f},{15+(max(zs)-z)*factor:.3f}"
        path = " ".join("M"+" L".join(xy(point) for point in ring)+" Z" for ring in rings if len(ring)>=3)
        name = safe(s.get("name"))
        figures.append(f'<figure><svg viewBox="0 0 740 {height*factor+30:.2f}" width="100%" role="img" aria-label="{name}"><path d="{path}" fill="#c8dfd5" fill-rule="evenodd" stroke="#1d6751" stroke-width="1.4"/></svg>'
                       f'<figcaption>{name} · 原图闭合轮廓。横向 y、竖向 z 同比例。图源 {safe(s.get("source",{}).get("path"))}</figcaption></figure>')
    return "".join(figures)


def _geometry(project, model):
    materials = model.get("materials") or project.get("materials", [])
    sections = model.get("sections") or project.get("sections", [])
    return (
        "<h3>材料与截面</h3>"
        + table(["材料编号 / 名称", "E（kN/m²）", "泊松比", "容重（kN/m³）", "fck（MPa）"], (
            ((s.get("id"), s.get("name")), s.get("e_kN_m2"), s.get("poisson"), s.get("weight_kN_m3"), s.get("fck_mpa")) for s in materials))
        + table(["编号 / 截面", "类别", "宽 × 高（m）", "A（m²）", "Iy / Iz（m⁴）", "J（m⁴）"], (
            ((s.get("id"), s.get("name")), s.get("type"), (s.get("width_m"), s.get("height_m")),
             s.get("area_m2"), (s.get("iy_m4"), s.get("iz_m4")), s.get("j_m4")) for s in sections))
        + _section_figures(project.get("drawing_sections", []))
        + "<h3>支承与连接</h3><p>约束位依次为 X、Y、Z 平动与绕 X、Y、Z 转动。线弹簧平动单位为 kN/m，转动单位为 kN·m/rad。</p>"
        + table(["支承", "节点", "里程（m）", "约束位", "线弹簧六分量", "取值依据"], (
            (s.get("name"), s.get("node"), s.get("station_m"), s.get("restraint"), s.get("spring"),
             s.get("source", s.get("stiffness_source"))) for s in model.get("supports", [])))
        + table(["连接编号", "形式", "节点 i / j", "刚度六分量"], (
            (s.get("id"), s.get("type"), (s.get("i"), s.get("j")), s.get("stiffness")) for s in model.get("connections", [])),
                "模型未列出独立连接单元。")
        + "<h3>配筋与预应力</h3>"
        + table(["纵筋", "截面 / 配筋面", "起讫里程（m）", "数量 × 直径（mm）", "钢级 / fyk（MPa）"], (
            (s.get("name"), (s.get("section_id"), s.get("face")), (s.get("start_m"), s.get("end_m")),
             (s.get("count"), s.get("diameter_mm")), (s.get("grade"), s.get("fyk_mpa"))) for s in project.get("reinforcement", []) if s.get("type")!="quantity_only"),
            "源文件中暂无可直接用于验算的纵筋层参数。")
        + (table(["钢筋工程量部位", "材料", "源表原值", "工作表 / 单元格"], (
            ((s.get("member"),s.get("note")),s.get("item"),s.get("value"),(s.get("sheet"),s.get("cell")))
            for s in project.get("reinforcement", []) if s.get("type")=="quantity_only")) if any(
               s.get("type")=="quantity_only" for s in project.get("reinforcement", [])) else "")
        + table(["钢束编号 / 名称", "构件 / 股数", "钢级 / 张拉应力（MPa）", "锚具 / 波纹管", "三维控制点 / 截面观测条数", "源数据标识"], (
            ((s.get("id"), s.get("name")), (s.get("member"),s.get("strands")),(s.get("grade"),s.get("jacking_stress_mpa")),
             (s.get("start_anchor"),s.get("end_anchor"),s.get("duct")),(len(s.get("points", [])),len(s.get("observations", []))),
             s.get("source")) for s in project.get("tendons", [])),
                "源数据未列钢束。")
    )


def _actions(design):
    profile = design["profile"]
    ec = design["standard"] == "EUROCODE"
    html = table(["参数", "本次采用值"], profile.items())
    def factor_values(case):
        if not ec or case.get("kind") != "variable":
            return None
        if case.get("action") == "traffic_lm1":
            return case.get("representative_factors", "整车车辆代表值按 TS / UDL 分项配置")
        defaults = ACTION_FACTORS.get(case.get("action"), [None]*4)
        return tuple(case.get(k, d) for k, d in zip(("psi0","psi1","psi2","gamma_q"), defaults))
    html += table(["工况", "说明 / 类型", "作用 / 分析", "输入值", "ψ0 / ψ1 / ψ2 / γQ", "来源及取值依据"], (
        (c.get("name"), (c.get("label"), c.get("type")), (c.get("action"), c.get("analysis", "ST")),
         c.get("value"), factor_values(c), " ".join(str(v) for v in (c.get("source"), c.get("factor_reference")) if v))
        for c in design["load_cases"]))
    html += "<p>采用 kN、m、°C。均布梁荷载单位为 kN/m，正负号按输入方向；自重由材料容重及截面面积产生。</p>"
    if ec:
        html += ("<p>ULS 按所列公式逐一取主导作用与永久作用有利、不利分支。同一永久来源统一取系数。"
                 "特征组合以主导作用特征值配合其他作用的 ψ0；频遇组合对应 ψ1 及 ψ2；准永久组合采用 ψ2。"
                 "同一作用组的各分量同时出现，参数保留至各工况。结果按实际组合名称回查。</p>")
    html += table(["MIDAS 名称", "组合族", "公式", "主导组", "工况与系数"], (
        (c["name"], FAMILIES.get(c["family"], c["family"]) if ec else c["family"], c.get("equation"), c.get("leading"),
         " ".join(f"{t['factor']:+.6g}·{t['case']}" + (f" [{t['representation']}]" if "representation" in t else "")
                  for t in c["terms"]).lstrip("+")) for c in design["combinations"]))
    return html


def _figures(results):
    out = []
    for image in results.get("images", []):
        try:
            path = Path(image["path"]).resolve(strict=True)
            if (path.parent.name != results.get("run_id") or
                    path.suffix.lower() not in (".png", ".jpeg", ".jpg") or
                    path.stat().st_size > 16 * 1024 * 1024):
                raise ValueError
            data = path.read_bytes()
            if data.startswith(b"\x89PNG\r\n\x1a\n"):
                media = "image/png"
            elif data.startswith(b"\xff\xd8\xff"):
                media = "image/jpeg"
            else:
                raise ValueError
            src = base64.b64encode(data).decode("ascii")
            title = safe(image.get("name"))
            out.append(f'<figure><img alt="{title}" src="data:{media};base64,{src}"><figcaption>{title} · 工况/组合 {safe(image.get("case"))}</figcaption></figure>')
        except (ValueError, OSError, KeyError):
            out.append(f"<p>图件 {safe(image.get('name'))} 未读取到本次运行的有效图片。</p>")
    return "".join(out) or '<p class="muted">本次无已回收的 MIDAS 图件。</p>'


def _results(results):
    tables = results.get("tables", {})
    if not any(t.get("DATA") for t in tables.values()):
        return '<p class="notice">尚无 MIDAS 求解回传。连接 Civil NX 并完成分析后，本章将列出内力、位移、反力及图件。</p>'
    names = {"beam_forces": "梁单元内力", "displacements": "节点位移", "reactions": "支座反力"}
    entries = [table(["运行编号", "模型路径", "执行步骤数"], [(results.get("run_id"), results.get("model_path"), len(results.get("completed", [])))])]
    for key, t in tables.items():
        count = len(t.get("DATA", []))
        entries.append(f"<h3>{safe(names.get(key,key))}</h3><p>表内共 {count} 行。显示单位为 {safe(t.get('FORCE'))}、{safe(t.get('DIST'))}。</p>")
        entries.append(f'<details><summary>展开全部 {count} 行原始结果</summary>' + table(t.get("HEAD", []), t.get("DATA", [])) + "</details>")
    entries.append(_figures(results))
    return "".join(entries)


def _benchmark(reference):
    if not reference:
        return "<p>当前模型超出内置纵梁对算的适用范围。</p>"
    return (
        f"<p><strong>{safe(reference['method'])}</strong>。{safe(reference['scope'])}</p>"
        + bullets(reference.get("notes", []))
        + _moment_figure(reference.get("stations", []))
        + "<h3>独立对算的关键截面</h3>"
        + table(["组合", "受拉缘", "里程（m）", "MEd（kN·m）", "MRd（kN·m）", "|MEd| / MRd"], (
            (r["case"], r["face"], r["x_m"], r["m_knm"], r["resistance_kNm"], r["utilization"]) for r in reference.get("checks", [])))
        + table(["工况或组合", "支点里程（m）", "竖向反力（kN）"], (
            (r["case"], r["x_m"], r["rz_kn"]) for r in reference.get("supports", [])))
        + "<details><summary>独立对算截面内力及位移</summary>" +
        table(["工况或组合", "里程（m）", "My（kN·m）", "Vz（kN）", "竖向位移（mm）"], (
            (r["case"], r["x_m"], r["m_knm"], r["v_kn"], r["uz_mm"]) for r in reference.get("stations", []))) + "</details>"
    )


def _moment_figure(stations):
    if not stations:
        return ""
    governing = max(stations,key=lambda r:abs(r["m_knm"]))["case"]
    points = sorted({(r["x_m"],r["m_knm"]) for r in stations if r["case"]==governing})
    xs = [r[0] for r in points]
    moments = [r[1] for r in points]
    extent = max(abs(x) for x in moments)
    if not extent or min(xs)==max(xs):
        return ""
    x = lambda v: 72+638*(v-min(xs))/(max(xs)-min(xs))
    y = lambda v: 97-67*v/extent
    line = " ".join(f"{x(a):.2f},{y(b):.2f}" for a,b in points)
    dots = "".join(f'<circle cx="{x(a):.2f}" cy="{y(b):.2f}" r="3" fill="#147252"/>' for a,b in points)
    return (f'<figure><svg viewBox="0 0 740 200" width="100%" aria-label="独立对算弯矩控制点" role="img">'
            '<g fill="#435a50" font-family="sans-serif" font-size="12"><text x="4" y="18">M (kN·m)</text>'
            f'<text x="6" y="38">{extent:.3g}</text><text x="6" y="169">−{extent:.3g}</text>'
            f'<text x="65" y="190">{min(xs):.3g} m</text><text x="680" y="190">{max(xs):.3g} m</text></g>'
            '<path d="M72 28V167 M72 97H710" fill="none" stroke="#9eb4a9"/>'
            f'<polyline points="{line}" fill="none" stroke="#147252" stroke-width="2.2"/>{dots}</svg>'
            f'<figcaption>{safe(governing)} · 独立纵梁对算弯矩控制点。折线连接已输出的截面，下缘受拉为正。</figcaption></figure>')


def _checks(design):
    # The bearings and the foundations have their own chapter, so they are
    # not repeated in the table of the section checks.
    checks = [c for c in design["checks"] if c.get("kind") not in ("bearing", "foundation")]
    if not checks:
        return "<p>本规则包或当前源模型尚无可计算的关键截面。</p>"
    html = ("<p>截面抗力和 MIDAS 作用效应分别列示。每条判定仅适用于表中指定的截面、分量和组合。"
            "单位列同时用于效应及限值。缺失单位、输出位置或组合时保留待核状态。</p>")
    html += table(["截面 / 项目", "单元 / 里程（m）", "控制组合", "效应", "抗力或限值", "单位", "利用率", "状态与说明"], (
        (p["item"], (p.get("element_id"), p.get("station_m")), p.get("controlling"), p.get("demand"),
         p.get("resistance"), p.get("unit"), p.get("ratio"), f"{p['status']} · {p['detail']}") for p in checks))
    derived = [(p, face, r) for p in checks for face, r in p.get("resistances", {}).items()
               if isinstance(r, dict) and "resistance_kNm" in r]
    if derived:
        html += ("<h3>矩形截面抗弯计算过程</h3><p>采用单筋矩形纯弯近似，忽略受压钢筋；"
                 "fcd = αcc fck / γc，Fs = Σ As fyk / γs，x = Fs / (0.8 b fcd)，"
                 "z = d − 0.4x，MRd = Fs z。程序校核受拉钢筋在极限应变分布下达到屈服。"
                 "抗弯抗力未计入预应力、轴力、双向效应、锚固不足及截面削弱。</p>")
        html += table(["部位 / 受拉缘", "As（mm²）", "αcc / γc / γs", "fcd（MPa）", "Fs（kN）",
                       "d / x / z（mm）", "MRd（kN·m）"], (
            ((p["item"], face), r["area_mm2"], (r["alpha_cc"], r["gamma_c"], r["gamma_s"]),
             r["fcd_mpa"], r["tension_kN"], (r["d_mm"], r["x_mm"], r["z_mm"]), r["resistance_kNm"])
            for p,face,r in derived))
    shears = [(p,p.get("resistances", {})) for p in checks if p.get("kind") == "shear" and p.get("resistances")]
    if shears:
        html += ("<h3>竖向箍筋抗剪</h3><p>VRd,s = (Asw/s) z fywd cotθ；"
                 "VRd,max = bw z ν₁ fcd / (cotθ + tanθ)。取两者较小值。</p>")
        html += table(["部位", "cotθ", "VRd,s / VRd,max（kN）", "依据"], (
            (p["item"], r["cot_theta"], (r["vrds_kN"], r["vrdmax_kN"]), r["source"]) for p,r in shears))
    return html


def _bearings_and_foundations(design):
    """The bearing and the foundation checks of the calculation book.

    The bearings are checked against EN 1337 with the reactions of the
    analysis; the foundations against EN 1997-1 with the parameters of the
    geotechnical report. Both carry the number that decides the verdict, so
    they are printed in full rather than summarised.
    """
    checks = design.get("checks", [])
    bearings = [c for c in checks if c.get("kind") == "bearing"]
    foundations = [c for c in checks if c.get("kind") == "foundation"]
    if not bearings and not foundations:
        return ("<p>本次没有支座与基础的验算记录。支座验算需要 MIDAS 的支座反力与位移，"
                "基础验算需要地勘报告的土层参数；两者缺失时程序报「待补资料」而不作判定。</p>")
    html = ""
    if bearings:
        html += ("<h3>支座连接（EN 1337）</h3>"
                 "<p>剪切应变 γ = τ/G ≤ 0,7（EN 1337-3 5.2.3）；转动限值按支座类型取用；"
                 "反力偏心距须留在支座底面中间三分之一内；滑动支座须能跟随设计位移。"
                 "竖向压缩应变在项目给出限值后核对。</p>")
        html += table(["支座", "控制组合", "状态", "利用率"], (
            (c["item"], c.get("controlling"), c.get("status"), c.get("ratio"))
            for c in bearings))
        rows = [(c["item"], item["name"], item["value"], item["limit"],
                 item["ratio"], item["status"], item.get("unit"))
                for c in bearings for item in c.get("checks", [])]
        html += table(["支座", "核查项", "计算值", "限值", "利用率", "状态", "单位"], rows)
    if foundations:
        html += ("<h3>基础（EN 1997-1）</h3>"
                 "<p>单桩竖向承载力按附录 D 的 β 法逐层求和，端阻取勘察报告的 q_b；"
                 "设计值 R_d = R_k/γ_R。群桩按工程常用的效率系数折减；"
                 "沉降按附录 H.4 等效桩法。浅基础按 §7.2 的承载力表达式并计入偏心折减。</p>")
        html += table(["基础", "需求（kN）", "抗力（kN）", "利用率", "状态", "说明"], (
            (c["item"], c.get("demand"), c.get("resistance"), c.get("ratio"),
             c.get("status"), c.get("detail")) for c in foundations))
    return html


STYLE = """
@page{size:A4;margin:17mm 14mm 17mm}
*{box-sizing:border-box}body{margin:0;background:#eef1ef;color:#18302c;font:15px/1.7 'Microsoft YaHei','Noto Sans CJK SC',sans-serif}main{background:white;max-width:1050px;margin:32px auto;padding:48px 6%;box-shadow:0 1px 8px #1c393418}header{border-top:5px solid #146754;padding:24px 0 18px}h1{font-size:2.4em;line-height:1.3;margin:8px 0 14px}h2{font-size:1.45em;margin:32px 0 10px;border-bottom:1px solid #bed2c8;padding-bottom:6px}h3{font-size:1.05em;margin:18px 0 5px}p{margin:9px 0}nav{display:flex;flex-wrap:wrap;gap:6px 18px;border-bottom:1px solid #cbd7d2;padding:15px 0}a{color:#136754}table{border-collapse:collapse;width:100%;font-size:.88em;margin:10px 0 16px}th,td{border-bottom:1px solid #d4ded8;padding:6px 8px;text-align:left;vertical-align:top;overflow-wrap:anywhere}th{background:#e7f0eb;font-weight:650;color:#23473d}td{font-variant-numeric:tabular-nums}.muted,small,figcaption{color:#536760}.notice{padding:10px 14px;background:#fbf3d9;border-left:3px solid #ad8128}.scroll{overflow-x:auto}summary{cursor:pointer;color:#136754}img{display:block;width:100%;height:auto}figure{margin:16px 0}footer{border-top:1px solid #cbd7d2;margin-top:28px;padding:12px 0;font-size:.85em}ul{padding-left:1.5em}@media(max-width:650px){main{margin:0;padding:20px 14px}h1{font-size:1.8em}}@media print{body{background:white;font-size:10pt}main{max-width:none;margin:0;padding:0;box-shadow:none}nav{display:none}h2,h3{break-after:avoid}tr,figure{break-inside:avoid}thead{display:table-header-group}.scroll{overflow:visible}a{text-decoration:none;color:inherit}}
"""


def render_report(project, model, design, results=None):
    results = results or {}
    profile = design.get("profile", {})
    warnings = list(dict.fromkeys(str(w) for group in (
        project.get("issues", []), model.get("issues", []), design.get("errors", []), design.get("warnings", []), results.get("warnings", [])
    ) for w in group))
    notes = [str(n) for n in project.get("conversion_notes", [])]
    name = project.get("name", "桥梁工程")
    source = project.get("source", {})
    summary = table(["规范及版次", "跨径（m）", "节点 / 梁单元", "工况 / 组合"], [(
        (design["standard"], profile.get("edition")), project.get("spans"), (len(model.get("nodes", [])), len(model.get("elements", []))),
        (len(design["load_cases"]), len(design["combinations"])))])
    summary += f'<p>{safe(project.get("description", "项目设计数据详见源文件与模型资料。"))}</p>'
    if source:
        summary += "<h3>输入资料追溯</h3>" + (table(["字段","输入源"],source.items()) if isinstance(source,dict) else f"<p>{safe(source)}</p>")
    evidence = project.get("project_evidence", [])
    if evidence:
        summary += "<h3>工程图纸与材料表核对记录</h3>"
        summary += table(["部位", "核查项", "原始记录", "单位", "文件 / 位置", "工程含义"], (
            (r.get("scope"),r.get("topic"),r.get("value"),r.get("unit"),(r.get("source"),r.get("locator")),r.get("meaning"))
            for r in evidence))
        summary += table(["文件编号", "原工程相对路径", "复核文件 SHA-256"], (
            (r.get("id"),r.get("file"),r.get("sha256")) for r in project.get("reviewed_files", [])))
    summary += "<h3>本次成果范围</h3>" + bullets(notes + warnings)
    counts = Counter(c["status"] for c in design["checks"])
    conclusion = table(["核查主题", "进度", "适用条件或下一步"], (
        (c["item"],c["status"],c["detail"]) for c in design["coverage"]))
    if counts:
        conclusion += "<p>本次关键验算状态分布：" + safe("，".join(f"{k} {n} 项" for k,n in counts.items())) + "。</p>"
    conclusion += "<p>工程总体结论待项目所在国参数、全部适用荷载、构件组合及专项验算完成后确定。</p>"
    sources = '<ul>' + ''.join(f'<li><a href="{safe(s["url"])}">{safe(s["title"])}</a></li>' for s in design["sources"]) + '</ul>'
    if profile.get("reference"):
        sources += f"<p>工程规则表依据：{safe(profile['reference'])}</p>"
    chapters = [
        ("basis", "设计依据与工程概况", summary),
        ("model", "有限元模型、连接与构造", _geometry(project,model)),
        ("actions", "作用、工况与荷载组合", _actions(design)),
        ("solver", "MIDAS 分析结果与图件", _results(results)),
        ("reference", "独立纵梁对算", _benchmark(results.get("benchmark"))),
        ("checks", "关键部位验算", _checks(design)),
        ("bearings", "支座连接与基础验算", _bearings_and_foundations(design)),
        ("coverage", "验算覆盖与结论", conclusion),
        ("sources", "依据与参考算例", sources),
    ]
    nav = "".join(f'<a href="#{key}">{title}</a>' for key,title,_ in chapters)
    content = "".join(f'<section id="{key}"><h2>{i:02d}　{title}</h2>{body}</section>' for i,(key,title,body) in enumerate(chapters,1))
    dt = datetime.now(timezone.utc).isoformat(timespec="seconds")
    return (f'<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>{safe(name)} · 结构计算书</title><style>{STYLE}</style></head>'
            f'<body><main><header><small>方案迈大师 · 结构计算书</small><h1>{safe(name)}</h1><p>{safe(design["standard"])}　|　计算与核查记录</p></header><nav>{nav}</nav>'
            f'{content}<footer>方案迈大师 · 报告生成时间 {safe(dt)}</footer></main></body></html>')

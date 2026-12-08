# -*- coding: utf-8 -*-
"""方案设计师 BDN 清单索引器（不加载任何厂商 DLL）。

从 <工程>.bdn 直接解析出：桥梁 → 桥幅 → 构件 清单，以及路线/结构线/墩线/观察者/
方案资料表等其它对象。

BDN 结构（实测）：
    外层 ZIP（*.bdn / *.sjf / *.acc / *.tsn / *.exp）或直接是 OLE 复合文档（旧工程）
      └─ 内层 *.bdn = OLE 复合文档
           └─ P1Manager 流 = MFC CArchive 对象图（参数化设计模型）

P1Manager 里已确认的编码（实证，非推测）：
  * 类标记：FF FF | schema(u16) | 名称长度(u16) | 类名 ASCII   —— 每个类只写一次
  * 对象头：18 00 00 00 | 序号(u32) | 对象ID(u32) | 00 | 01 00 00 00 | 0x00 * N
      N=13 → A 型（路线/结构线/桥幅/墩线/观察者/表格/图纸…），名称在 body+12
      N=8  → B 型（构件对象），body 直接是"长度前缀串"
  * 字符串：1 字节长度 + GBK 字节；长度 0xFF 时后跟 u16
  * 类引用：对象头前 2 字节 0x8000|idx（idx 为类表序号，类表顺序无法从文件侧还原，
      因此按"同 idx 分组 + 体前缀相似度"反推类名）
  * 桥梁表行（CBridgeTableItem 记录）：一行一座桥，行尾是桥幅映射串
      "左幅#左幅;右幅#右幅"（右侧非空）或 "单幅#"（右侧为空 → 桥幅对象名 = 桥名 + 左侧）

用法:
    python bdn_indexer.py <xxx.bdn> [--out 输出目录] [--verify 构件计算目录]

产物:
    <out>/bdn_index.json      结构化清单
    <out>/bdn_index.md        可读报告
"""
import argparse
import difflib
import io
import json
import os
import re
import struct
import sys
import zipfile
import collections

try:
    import olefile
except ImportError:  # pragma: no cover
    sys.stderr.write("需要 olefile：pip install olefile\n")
    raise

CLASS_NAME_RE = re.compile(rb"^[A-Za-z_][A-Za-z0-9_]{2,63}$")
OBJ_HDR = b"\x18\x00\x00\x00"
COMP_CFG_RE = re.compile(r"^\d+(-\d+)?#")
LOWER_KEYS = ("桥墩", "桥台", "基础", "系梁", "承台", "桩")

BRIDGE_FU_CLASS = "CP1_BridgeFu"
COMPONENT_TYPES = {
    "CP1_YXXL": "上部结构（预应力箱梁类）",
    "CP1_PilesAbut": "桩柱式桥台",
    "CP1_ThinWalledAbut": "薄壁桥台",
    "CP1_RibWallAbut": "肋板式桥台",
    "CP1_UTypeAbut": "U 型桥台",
    "CP1_CapWallPierFdn": "盖梁柱式墩+基础",
    "CP1_LCapWallPierFdn": "L 型盖梁柱式墩+基础",
    "CP1_TCapPierFdn": "T 型盖梁柱式墩+基础",
    "CP1_GroupPiersFdn": "群桩墩+基础",
    "CP1_HollowSlab": "空心板",
    "CP1_TGirder": "T 梁",
    "CP1_SBoxGirder": "箱梁（S）",
    "CP1_CxlBox": "悬臂箱梁",
    "CP1_SC001": "SC001 梁",
    "CP1_SC004": "SC004 梁",
    "CP1_SteelPlateGirder": "钢板梁",
    "CP1_HPD": "HPD 构件",
    "CP1_QSD": "QSD 构件",
}


# ---------------------------------------------------------------- 基础读取
def load_p1(src):
    """返回 (P1Manager 字节, 内层条目名, OLE 条目列表)。"""
    if zipfile.is_zipfile(src):
        z = zipfile.ZipFile(src)
        inner = [n for n in z.namelist() if n.lower().endswith(".bdn")][0]
        data = z.read(inner)
        if not olefile.isOleFile(io.BytesIO(data)):
            raise SystemExit("内层 %s 不是 OLE 复合文档" % inner)
        ole = olefile.OleFileIO(io.BytesIO(data))
    elif olefile.isOleFile(src):
        inner = os.path.basename(src)
        ole = olefile.OleFileIO(src)
    else:
        raise SystemExit("%s 既不是 ZIP 也不是 OLE 复合文档" % src)
    if not ole.exists(["P1Manager"]):
        raise SystemExit("OLE 中没有 P1Manager 流")
    entries = ["/".join(e) for e in ole.listdir(streams=True, storages=False)]
    return ole.openstream(["P1Manager"]).read(), inner, entries


def read_str(buf, off):
    """1 字节长度前缀串（0xFF → u16 长度）。返回 (bytes, next_off) 或 (None, off)。"""
    if off >= len(buf):
        return None, off
    b = buf[off]
    if b == 0xFF:
        if off + 3 > len(buf):
            return None, off
        (n,) = struct.unpack_from("<H", buf, off + 1)
        s = off + 3
    else:
        n = b
        s = off + 1
    if n == 0:
        return b"", s
    if s + n > len(buf):
        return None, off
    return buf[s:s + n], s + n


def decode_gbk(seg):
    try:
        return seg.decode("gbk")
    except UnicodeDecodeError:
        return None


def is_level1(seg):
    """GBK 一级汉字（常用字）+ 可打印 ASCII。用于过滤二进制噪声。"""
    i = 0
    cjk = 0
    while i < len(seg):
        b = seg[i]
        if b < 0x80:
            if b < 0x20 or b == 0x7F:
                return False
            i += 1
            continue
        if i + 1 >= len(seg):
            return False
        if not (0xB0 <= b <= 0xD7 and 0xA1 <= seg[i + 1] <= 0xFE):
            return False
        cjk += 1
        i += 2
    return cjk > 0


def is_printable(seg):
    """ASCII 可打印 + GBK 任意双字节（保留数字/符号）。"""
    i = 0
    while i < len(seg):
        b = seg[i]
        if b < 0x80:
            if b < 0x20 or b == 0x7F:
                return False
            i += 1
            continue
        if i + 1 >= len(seg) or not (0xA1 <= seg[i + 1] <= 0xFE):
            return False
        i += 2
    return True


def scan_strings(buf, start, end, level1_only=True, limit=4000):
    out = []
    p = start
    while p < end and len(out) < limit:
        seg, nxt = read_str(buf, p)
        if seg is None or not seg or len(seg) > 400:
            p += 1
            continue
        ok = is_level1(seg) if level1_only else is_printable(seg)
        if not ok:
            p += 1
            continue
        txt = decode_gbk(seg)
        if txt is None:
            p += 1
            continue
        out.append((p, txt))
        p = nxt
    return out


# ---------------------------------------------------------------- 标记扫描
def find_class_tags(raw):
    tags = []
    i = 0
    n = len(raw)
    while True:
        i = raw.find(b"\xff\xff", i)
        if i < 0 or i + 6 > n:
            break
        schema, ln = struct.unpack_from("<HH", raw, i + 2)
        if 0 < ln <= 64 and i + 6 + ln <= n:
            nm = raw[i + 6:i + 6 + ln]
            if CLASS_NAME_RE.match(nm):
                tags.append(dict(off=i, schema=schema, name=nm.decode("ascii"),
                                 end=i + 6 + ln))
        i += 2
    return tags


def find_objects(raw):
    objs = []
    i = 0
    n = len(raw)
    while True:
        i = raw.find(OBJ_HDR, i)
        if i < 0 or i + 40 > n:
            break
        seq, oid = struct.unpack_from("<II", raw, i + 4)
        if (raw[i + 12] == 0 and raw[i + 13:i + 17] == b"\x01\x00\x00\x00"
                and raw[i + 17:i + 25] == b"\x00" * 8
                and seq <= 100000 and 0 < oid <= 0x7FFFFFFF):
            z = 0
            p = i + 17
            while p < n and raw[p] == 0 and z < 64:
                z += 1
                p += 1
            objs.append(dict(off=i, seq=seq, oid=oid, zeros=z, body=p,
                             pre2=raw[i - 2:i].hex() if i >= 2 else ""))
        i += 4
    objs.sort(key=lambda o: o["off"])
    for k, o in enumerate(objs):
        o["end"] = objs[k + 1]["off"] if k + 1 < len(objs) else n
    return objs


def assign_classes(raw, objs, tags, window=800):
    """类判定：
    1) 头之前紧邻类标记 → 类名确定（该类首个实例）
    2) 否则按"同 pre2（类引用 0x8000|idx）分组"，用组内成员与各已知类实例的
       体前缀相似度（difflib）投票，定出该组的类
    """
    tag_end = {t["end"]: t for t in tags}
    for o in objs:
        t = tag_end.get(o["off"])
        o["cls"] = t["name"] if t else None
        o["cls_src"] = "类标记" if t else None

    tagged = [o for o in objs if o["cls"]]

    def sim(a, b):
        return difflib.SequenceMatcher(
            None, raw[a["body"]:a["body"] + window],
            raw[b["body"]:b["body"] + window]).ratio()

    grp = collections.defaultdict(list)
    for o in objs:
        if not o["cls"]:
            grp[o["pre2"]].append(o)

    for pre2, hs in grp.items():
        scores = collections.defaultdict(list)
        for h in hs:
            for t in tagged:
                scores[t["cls"]].append(sim(h, t))
        if not scores:
            continue
        avg = {k: sum(v) / len(v) for k, v in scores.items()}
        best = max(avg, key=avg.get)
        second = sorted(avg.values(), reverse=True)[1] if len(avg) > 1 else 0.0
        for h in hs:
            h["cls"] = best
            h["cls_src"] = ("体指纹推断 pre2=%s（相似度 %.2f，次优 %.2f）"
                            % (pre2, avg[best], second))
    for o in objs:
        if not o["cls"]:
            o["cls"] = "?"
            o["cls_src"] = "未解析（pre2=%s）" % o["pre2"]


# ---------------------------------------------------------------- 名称与归属
SKIP_PREFIX = ("设计方法库", "****上次设计方法", "****")


def variant_a_name(raw, body):
    """A 型：body+12 处是"长度前缀串"名称。"""
    seg, _nxt = read_str(raw, body + 12)
    if seg:
        txt = decode_gbk(seg)
        if txt and is_printable(seg) and len(txt) <= 120:
            return txt
    return None


def variant_b_name(raw, body, end):
    """B 型（构件）：跳过设计方法库路径与占位串，取第一个短串。"""
    design_method = None
    for _off, txt in scan_strings(raw, body, min(end, body + 4096),
                                  level1_only=False, limit=40):
        if txt.startswith("设计方法库"):
            if design_method is None:
                design_method = txt
            continue
        if txt.startswith(SKIP_PREFIX):
            continue
        if len(txt) <= 40:
            return txt, design_method
    return None, design_method


def type_from_method(design_method):
    """从"设计方法库\\<部位>\\<类型>\\..."路径提取构件部位与类型。"""
    if not design_method:
        return "", ""
    parts = design_method.split("\\")
    if len(parts) >= 3 and parts[0] == "设计方法库":
        return parts[1], parts[2]
    return "", ""


def side_pattern(name):
    b = name.encode("gbk")
    if len(b) >= 255:
        return b"\xff" + struct.pack("<H", len(b)) + b
    return bytes([len(b)]) + b


def attribute_side(raw, body, end, side_names):
    """在对象体内找"独立桥幅串"（长度前缀恰为桥幅名）。返回 {桥幅名: 次数}。"""
    found = {}
    for nm in side_names:
        c = raw.count(side_pattern(nm), body, end)
        if c:
            found[nm] = c
    return found


# ---------------------------------------------------------------- 桥梁表行
def parse_side_map(text):
    """桥幅映射串：每段 "左#右"，左非空且短；右可为空。

    返回 [(left, right)] 或 None。
    """
    if not text or len(text) > 200:
        return None
    if any(c in text for c in "\\= "):
        return None
    out = []
    for part in text.split(";"):
        if "#" not in part:
            return None
        left, _sep, right = part.partition("#")
        if not left or len(left) > 24 or len(right) > 24:
            return None
        if any(c in left for c in "#;/") or any(c in right for c in "#;/"):
            return None
        out.append((left, right))
    return out or None


def extract_bridge_rows(raw, tags):
    """识别"桥梁表"行（一行一座桥）。

    只有第一行前面带 CBridgeTableItem 类标记，后续行是同区的后续记录，
    因此按"区域 + 以桥幅映射串为界切段"处理。
    """
    rows = []
    for k, t in enumerate(tags):
        if t["name"] != "CBridgeTableItem":
            continue
        region_end = tags[k + 1]["off"] if k + 1 < len(tags) else len(raw)
        ss = scan_strings(raw, t["end"], region_end, level1_only=False, limit=6000)
        texts = [x[1] for x in ss]
        offs = [x[0] for x in ss]
        marks = [(i, parse_side_map(texts[i])) for i in range(len(texts))]
        marks = [(i, m) for i, m in marks if m]
        if not marks:
            continue
        seg_start = 0
        for i, pairs in marks:
            seg = texts[seg_start:i + 1]
            comp_cfg = [x for x in seg if COMP_CFG_RE.match(x)]
            name = None
            for x in seg:
                if ("\\" in x or x.startswith("****") or x.startswith("(")
                        or x.replace(".", "").replace("-", "").isdigit()
                        or len(x) > 60 or COMP_CFG_RE.match(x)
                        or parse_side_map(x)):
                    continue
                name = x
                break
            upper = [x for x in comp_cfg if not any(k in x for k in LOWER_KEYS)]
            lower = [x for x in comp_cfg if any(k in x for k in LOWER_KEYS)]
            sides = []
            for left, right in pairs:
                sides.append(right if right else (name or "") + left)
            rows.append(dict(cls=t["name"], off=offs[i], tag_off=t["off"],
                             bridge_name=name, side_map=texts[i],
                             side_pairs=pairs, sides=sides,
                             head=seg[:10], upper=upper, lower=lower,
                             component_cfg=comp_cfg))
            seg_start = i + 1
    return rows


def extract_subcalc_keys(raw, tags):
    """下构计算表行键（形如 "<桥名><桥幅>"）。"""
    keys = []
    for k, t in enumerate(tags):
        if t["name"] != "CSubCalcTableItem":
            continue
        end = tags[k + 1]["off"] if k + 1 < len(tags) else len(raw)
        for _o, txt in scan_strings(raw, t["end"], min(end, t["end"] + 40000),
                                    level1_only=False, limit=4000):
            if txt.endswith(("左幅", "右幅", "中幅", "单幅")) and "桥" in txt:
                keys.append(txt)
    return sorted(set(keys))


# ---------------------------------------------------------------- 主流程
def parse_cfg_count(s):
    """构件配置串计数："1#...;2-5#..." → 1 + 4 = 5。"""
    total = 0
    for part in s.split(";"):
        m = re.match(r"^(\d+)(?:-(\d+))?#", part.strip())
        if not m:
            continue
        a = int(m.group(1))
        b = int(m.group(2)) if m.group(2) else a
        total += max(0, b - a + 1)
    return total


def consistency_check(bridge):
    """桥梁表行的上/下部构造配置计数 vs 每个桥幅的实际构件数。"""
    cfg_upper = sum(parse_cfg_count(x) for x in bridge["upper"])
    cfg_lower = sum(parse_cfg_count(x) for x in bridge["lower"])
    rows = []
    for s in bridge["sides"]:
        comps = s["components"]
        act_upper = len([c for c in comps if c["part"] == "上部结构"])
        act_lower = len([c for c in comps if c["part"] and c["part"] != "上部结构"])
        act_none = len([c for c in comps if not c["part"]])
        rows.append(dict(side=s["name"],
                         cfg_upper=cfg_upper, act_upper=act_upper,
                         cfg_lower=cfg_lower, act_lower=act_lower,
                         unclassified=act_none,
                         ok=(cfg_upper == act_upper and cfg_lower == act_lower)))
    return rows


def audit_component_rule(raw, objs):
    """自检："对象头 N=8" 与 "体内首串为设计方法库路径" 是否一致（构件判定的两条独立依据）。"""
    rows = []
    for o in objs:
        seg, _nxt = read_str(raw, o["body"])
        first = None
        if seg:
            txt = decode_gbk(seg)
            if txt and is_printable(seg):
                first = txt
        has_dm = bool(first and first.startswith("设计方法库"))
        rows.append(dict(oid=o["oid"], off=o["off"], zeros=o["zeros"],
                         first=first, has_dm=has_dm, is_b=(o["zeros"] == 8)))
    mismatch = [r for r in rows if r["has_dm"] != r["is_b"]]
    return rows, mismatch


def build_index(src, verify_dir=None):
    raw, inner, entries = load_p1(src)
    tags = find_class_tags(raw)
    objs = find_objects(raw)
    assign_classes(raw, objs, tags)

    bridge_rows = extract_bridge_rows(raw, tags)
    subcalc_keys = extract_subcalc_keys(raw, tags)

    # 桥幅名：桥梁表行给出；再补上 CP1_BridgeFu 对象名（防漏）
    side_names = []
    for b in bridge_rows:
        for s in b["sides"]:
            if s and s not in side_names:
                side_names.append(s)
    for o in objs:
        nm = variant_a_name(raw, o["body"]) if o["zeros"] == 13 else None
        o["name"] = nm
        if o["cls"] == BRIDGE_FU_CLASS and nm and nm not in side_names:
            side_names.append(nm)

    fu_objs = [o for o in objs if o["zeros"] == 13 and o["name"] in side_names]
    sides = {o["name"]: o for o in fu_objs}

    for o in objs:
        if o in fu_objs:
            o["side_of"] = o["name"]
            o["design_method"] = None
            o["side_hits"] = {o["name"]: 1}
            continue
        if o["zeros"] == 8:  # B 型 = 构件
            nm, dm = variant_b_name(raw, o["body"], o["end"])
            o["name"] = nm
            o["design_method"] = dm
        else:
            o["design_method"] = None
        o["side_hits"] = attribute_side(raw, o["body"], o["end"], side_names)
        o["side_of"] = (next(iter(o["side_hits"])) if len(o["side_hits"]) == 1 else None)

    components = []
    for o in objs:
        if o["zeros"] != 8:
            continue
        part, kind = type_from_method(o.get("design_method"))
        components.append(dict(
            name=o["name"], oid=o["oid"], cls=o["cls"], cls_src=o["cls_src"],
            type=COMPONENT_TYPES.get(o["cls"], ""), part=part, kind=kind,
            side=o["side_of"], side_hits=o["side_hits"],
            design_method=o.get("design_method"),
            size=o["end"] - o["body"], off=o["off"]))

    side_list = []
    for nm in side_names:
        o = sides.get(nm)
        side_list.append(dict(
            name=nm, oid=(o["oid"] if o else None), off=(o["off"] if o else None),
            cls=(o["cls"] if o else None), cls_src=(o["cls_src"] if o else None),
            components=[c for c in components if c["side"] == nm]))
    side_list.sort(key=lambda s: (s["off"] is None, s["off"] or 0))

    # 桥 → 桥幅
    bridges = []
    used = set()
    for b in bridge_rows:
        bs = []
        for nm in b["sides"]:
            s = next((x for x in side_list if x["name"] == nm), None)
            if s:
                used.add(nm)
            bs.append(s or dict(name=nm, oid=None, off=None, cls=None,
                                cls_src=None, components=[]))
        bridges.append(dict(bridge_name=b["bridge_name"], side_map=b["side_map"],
                            side_pairs=b["side_pairs"], head=b["head"],
                            upper=b["upper"], lower=b["lower"],
                            component_cfg=b["component_cfg"],
                            off=b["off"], sides=bs))
    for br in bridges:
        br["consistency"] = consistency_check(br)
    orphan_sides = [s for s in side_list if s["name"] not in used]
    if orphan_sides:
        bridges.append(dict(bridge_name=None, side_map=None, side_pairs=[],
                            head=[], upper=[], lower=[], component_cfg=[],
                            off=None, sides=orphan_sides, orphan=True))

    others = []
    for o in objs:
        if o in fu_objs or o["zeros"] == 8:
            continue
        others.append(dict(name=o["name"], oid=o["oid"], cls=o["cls"],
                           cls_src=o["cls_src"], side=o["side_of"],
                           side_hits=o["side_hits"], off=o["off"],
                           size=o["end"] - o["body"]))

    idx = dict(
        source=os.path.abspath(src), inner_ole=inner, ole_entries=len(entries),
        p1manager_bytes=len(raw), class_tag_count=len(tags),
        classes=[t["name"] for t in tags], object_count=len(objs),
        bridges=bridges, sides=side_list, components=components,
        subcalc_keys=subcalc_keys, others=others, verify=None)

    # ---- 审计 ----
    _rows, mismatch = audit_component_rule(raw, objs)
    unattributed = [c for c in components if not c["side"]]
    in_sides = sum(len(s["components"]) for s in side_list)
    dup = [k for k, v in collections.Counter(
        c["name"] for c in components if c["name"]).items() if v > 1]
    idx["audit"] = dict(
        component_rule_checked=len(_rows),
        component_rule_mismatch=mismatch,
        components_total=len(components),
        components_in_sides=in_sides,
        components_unattributed=[dict(name=c["name"], oid=c["oid"],
                                      side_hits=c["side_hits"])
                                 for c in unattributed],
        duplicate_component_names=dup,
        side_attribution_complete=(in_sides == len(components)
                                   and not unattributed))

    if verify_dir:
        idx["verify"] = verify_against_exports(idx, verify_dir)
    return idx


def verify_against_exports(idx, verify_dir):
    """把清单里的构件名与已导出的 V4 JSON 文件名对照。

    桥幅从路径中"任一段命中已知桥幅名"判定（兼容 <桥幅>/... 与 <桥名>/<桥幅>/... 两种布局）；
    同名构件会合并成一条映射，重复名在 audit 里单独提示。
    """
    found = []
    for dp, _dn, fn in os.walk(verify_dir):
        for f in fn:
            if f.lower().endswith(".json"):
                rel = os.path.relpath(os.path.join(dp, f), verify_dir)
                found.append(rel.replace("\\", "/"))
    found.sort()
    side_names = {s["name"] for s in idx["sides"]}
    comp_names = {c["name"]: c for c in idx["components"] if c["name"]}
    rows = []
    for rel in found:
        stem = os.path.basename(rel)[:-5]
        segs = rel.split("/")[:-1]
        side = next((sg for sg in segs if sg in side_names), segs[0] if segs else "")
        hit = None
        for nm in comp_names:
            if stem == nm or stem.startswith(nm + "-"):
                hit = nm
                break
        rows.append(dict(file=rel, side=side, matched_component=hit,
                         expected_side=comp_names[hit]["side"] if hit else None))
    matched = [r for r in rows if r["matched_component"]]
    return dict(export_dir=os.path.abspath(verify_dir), json_files=rows,
                matched=len(matched), total=len(rows),
                side_consistent=len([r for r in matched
                                     if r["expected_side"] == r["side"]]))


def render_md(idx):
    L = []
    A = L.append
    A("# BDN 清单索引：%s" % os.path.basename(idx["source"]))
    A("")
    A("- 来源：`%s`" % idx["source"])
    A("- 内层 OLE：`%s`（%d 个流）；`P1Manager` %d 字节" % (
        idx["inner_ole"], idx["ole_entries"], idx["p1manager_bytes"]))
    A("- 类标记 %d 个；对象头 %d 个；桥梁 %d 座；桥幅 %d 个；构件 %d 个" % (
        idx["class_tag_count"], idx["object_count"],
        len([b for b in idx["bridges"] if not b.get("orphan")]),
        len(idx["sides"]), len(idx["components"])))
    A("")
    A("## 1. 桥梁 → 桥幅 → 构件")
    A("")
    for k, b in enumerate(idx["bridges"], 1):
        title = b["bridge_name"] or "(桥名未解析)"
        if b.get("orphan"):
            title = "(未归属到桥梁表行的桥幅)"
        A("### 桥 %d：%s" % (k, title))
        A("")
        if b["side_map"]:
            A("- 桥幅映射串：`%s`" % b["side_map"])
        if b["head"]:
            A("- 行内字段（原样）：%s" % " | ".join(b["head"]))
        if b["upper"]:
            A("- 上部构造配置：")
            for u in b["upper"]:
                A("  - `%s`" % u)
        if b["lower"]:
            A("- 下部构造配置：")
            for u in b["lower"]:
                A("  - `%s`" % u)
        A("")
        A("| 桥幅 | 对象ID | 构件 | 类 | 部位/类型 | 归属依据 |")
        A("|---|---|---|---|---|---|")
        for s in b["sides"]:
            if not s["components"]:
                A("| %s | %s | _(无)_ | | | |" % (s["name"], s["oid"]))
            for c in s["components"]:
                A("| %s | %s | %s | `%s` | %s | 体内独立桥幅串 %s |" % (
                    s["name"], s["oid"], c["name"] or "?", c["cls"],
                    ("%s/%s" % (c["part"], c["kind"])) if c["part"] else c["type"],
                    c["side_hits"]))
        A("")
        cons = b.get("consistency") or []
        if cons:
            A("配置计数自校验（桥梁表行 vs 实际构件对象）：")
            A("")
            A("| 桥幅 | 配置上部 | 实际上部 | 配置下部 | 实际下部 | 未分类 | 一致 |")
            A("|---|---|---|---|---|---|---|")
            for r in cons:
                A("| %s | %d | %d | %d | %d | %d | %s |" % (
                    r["side"], r["cfg_upper"], r["act_upper"],
                    r["cfg_lower"], r["act_lower"], r["unclassified"],
                    "是" if r["ok"] else "否"))
            A("")
    A("")
    A("## 2. 其它对象（非构件、非桥幅）")
    A("")
    A("| 类 | 名称 | 对象ID | 归属桥幅 | 体积 |")
    A("|---|---|---|---|---|")
    for o in idx["others"]:
        A("| `%s` | %s | %d | %s | %d |" % (
            o["cls"], (o["name"] or "").replace("|", "\\|")[:60], o["oid"],
            o["side"] or "-", o["size"]))
    A("")
    if idx["subcalc_keys"]:
        A("## 3. 下构计算表行键")
        A("")
        for k in idx["subcalc_keys"]:
            A("- `%s`" % k)
        A("")
    v = idx.get("verify")
    if v:
        A("## 4. 与已导出 V4 JSON 交叉验证")
        A("")
        A("- 导出目录：`%s`" % v["export_dir"])
        A("- JSON 文件 %d 个，匹配到构件 %d 个，桥幅一致 %d 个" % (
            v["total"], v["matched"], v["side_consistent"]))
        A("")
        A("| JSON 文件 | 目录桥幅 | 匹配构件 | 清单桥幅 | 一致 |")
        A("|---|---|---|---|---|")
        for r in v["json_files"]:
            A("| `%s` | %s | %s | %s | %s |" % (
                r["file"], r["side"], r["matched_component"] or "-",
                r["expected_side"] or "-",
                "是" if r["matched_component"] and r["expected_side"] == r["side"] else "否"))
        A("")
    A("## 说明与局限")
    A("")
    au = idx.get("audit") or {}
    if au:
        A("### 自检")
        A("")
        A("- 构件判定两条依据（对象头 N=8 / 体内首串为设计方法库）核对 %d 个对象，"
          "不一致 %d 个" % (au["component_rule_checked"],
                        len(au["component_rule_mismatch"])))
        for r in au["component_rule_mismatch"][:10]:
            A("  - oid=%d @0x%08x zeros=%d 首串=%r" % (
                r["oid"], r["off"], r["zeros"], (r["first"] or "")[:40]))
        A("- 构件 %d 个，其中落入桥幅 %d 个，未归属 %d 个%s" % (
            au["components_total"], au["components_in_sides"],
            len(au["components_unattributed"]),
            "（归属完整）" if au["side_attribution_complete"] else "（**有遗漏**）"))
        for c in au["components_unattributed"][:10]:
            A("  - 未归属：%s (oid=%d) 命中=%s" % (c["name"], c["oid"], c["side_hits"]))
        if au["duplicate_component_names"]:
            A("- 重名构件（会影响按名匹配）：%s" % "、".join(au["duplicate_component_names"]))
        A("")
    A("- 构件对象由对象头变体（8 个 0）识别，名称取自体内第一个非“设计方法库”串；"
      "部位/类型取自其设计方法库路径。")
    A("- 桥幅归属依据是构件对象体内出现的**独立桥幅串**（长度前缀恰为桥幅名）；"
      "若一个构件体内出现多个桥幅名则判为未归属。")
    A("- 类名：首个实例由类标记确定；其余实例按“类引用分组 + 体前缀相似度”推断，"
      "相似度见 JSON 的 `cls_src`，低相似度（<0.5）的推断仅供参考。")
    A("- “其它对象”的名称取自 body+12 的首个串，对墩线/观察者可能是**序号**"
      "（如 `0`/`1`/`A`/`B`）而非业务名称。")
    A("- 桥梁表行的列映射（序号/中心桩号/河名及桥名/孔数及孔径/交角/桥梁全长/桥梁宽度）"
      "**未与厂商程序核对**，本报告按“字段 1 = 桥名”处理，其余字段原样列出。")
    A("- 本索引器只读 BDN，不加载任何厂商 DLL；它给出的是**设计模型清单**，"
      "不含桥博 V4 分析模型（那需要 17 个构件模块运行时计算）。")
    return "\n".join(L) + "\n"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("bdn")
    ap.add_argument("--out", default=None,
                    help="输出目录；缺省为脚本上级目录的 _poc_work（绝不写回源工程目录）")
    ap.add_argument("--verify", default=None, help="构件计算目录（含 <桥幅>/2 静力计算/*.json）")
    args = ap.parse_args()
    if args.out:
        outdir = args.out
    else:
        outdir = os.path.join(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "_poc_work")
    os.makedirs(outdir, exist_ok=True)
    print("输出目录:", outdir)

    idx = build_index(args.bdn, args.verify)
    jpath = os.path.join(outdir, "bdn_index.json")
    mpath = os.path.join(outdir, "bdn_index.md")
    with open(jpath, "w", encoding="utf-8") as fh:
        json.dump(idx, fh, ensure_ascii=False, indent=1)
    with open(mpath, "w", encoding="utf-8") as fh:
        fh.write(render_md(idx))

    print("类标记 %d；对象 %d；桥梁 %d；桥幅 %d；构件 %d" % (
        idx["class_tag_count"], idx["object_count"], len(idx["bridges"]),
        len(idx["sides"]), len(idx["components"])))
    for b in idx["bridges"]:
        print("  桥：%s" % (b["bridge_name"] or "(未归属)"))
        for s in b["sides"]:
            print("     桥幅 %s (oid=%s)：%s" % (
                s["name"], s["oid"],
                "、".join(c["name"] or "?" for c in s["components"]) or "(无)"))
    v = idx.get("verify")
    if v:
        print("  交叉验证：JSON %d 个，匹配 %d，桥幅一致 %d" % (
            v["total"], v["matched"], v["side_consistent"]))
    au = idx.get("audit") or {}
    if au:
        print("  自检：构件判定不一致 %d/%d；构件 %d 个，落入桥幅 %d 个，未归属 %d 个；重名 %d" % (
            len(au["component_rule_mismatch"]), au["component_rule_checked"],
            au["components_total"], au["components_in_sides"],
            len(au["components_unattributed"]),
            len(au["duplicate_component_names"])))
    print("report ->", jpath)
    print("report ->", mpath)


if __name__ == "__main__":
    main()

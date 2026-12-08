"""Input adapters. Importing never changes a source file or starts the vendor program."""

import hashlib
import json
import math
from pathlib import Path

from .bridge_doctor import read_v4


def _unique_object(items):
    obj = {}
    for key, value in items:
        if key in obj:
            raise ValueError(f"JSON 字段重复：{key}")
        obj[key] = value
    return obj


def import_project(filename, data):
    name = Path(str(filename).replace("\\", "/")).name
    if name.lower().endswith(".bdn"):
        raise ValueError("请在方案设计师中生成桥博 V4 模型，并选择项目目录／构件计算／桥幅名称／2 静力计算中的 JSON。BDN 工程包没有公开的构件序列化定义。")
    if not isinstance(data, bytes):
        raise ValueError("导入需要文件字节")
    if len(data) > 64 * 1024 * 1024:
        raise ValueError("单个输入文件上限为 64 MiB")
    try:
        decoded = data.decode("utf-8-sig")
        encoding = "UTF-8"
    except UnicodeDecodeError:
        try:
            decoded = data.decode("gb18030")
            encoding = "GB18030"
        except UnicodeDecodeError:
            raise ValueError("输入应为 UTF-8 或 GB18030 编码的 JSON") from None
    def nonfinite(token):
        raise ValueError(f"JSON 数值不能为 {token}")

    def finite_decimal(token):
        val = float(token)
        if not math.isfinite(val):
            raise ValueError("JSON 数值超出浮点范围")
        return val

    try:
        raw = json.loads(decoded, object_pairs_hook=_unique_object, parse_constant=nonfinite,
                         parse_float=finite_decimal)
    except json.JSONDecodeError as exc:
        raise ValueError(f"JSON 第 {exc.lineno} 行、第 {exc.colno} 列：{exc.msg}") from None
    except RecursionError:
        raise ValueError("JSON 嵌套过深") from None
    if not isinstance(raw, dict):
        raise ValueError("项目根对象必须为 JSON 对象")
    if isinstance(raw.get("modelList"), list):
        try:
            p = read_v4(raw, name)
        except (IndexError, KeyError, TypeError, AttributeError) as exc:
            raise ValueError(f"桥博 V4 模型字段不完整：{exc}") from None
        source_format = "方案设计师 · 桥博 V4 JSON"
    elif raw.get("schema") == "designer-directory/1":
        p = raw
        for field in ("name","evidence_files","section_observations","qbim_objects","material_quantities"):
            if field not in p:
                raise ValueError(f"工程目录采集包缺少 {field}")
        if "survey_tracks" not in p and p.get("setting_out"):
            from .survey import survey_tracks
            p["survey_tracks"] = survey_tracks(p["setting_out"])
        p["issues"] = list(dict.fromkeys([*p.get("issues",[]),"目录出图数据仅供建模复核，尚缺完整分析模型"]))
        source_format = "方案设计师 · 工程目录采集"
    elif raw.get("schema") == "famidas/1":
        p = raw
        if not isinstance(p.get("name"), str) or not p["name"].strip():
            raise ValueError("工程名称不能为空")
        units = p.get("units")
        if not isinstance(units, dict) or units.get("length") != "m" or units.get("force") != "kN":
            raise ValueError("famidas/1 的长度与力单位必须为 m、kN")
        for key in ("spans", "materials", "sections", "supports", "reinforcement", "tendons", "load_cases"):
            if not isinstance(p.get(key), list):
                raise ValueError(f"{key} 必须为数组，无数据时填写 []")
        p.setdefault("issues", [])
        p.setdefault("connections", [])
        source_format = "方案迈大师 · 参数化交换文件"
    elif raw.get("schema") == "famidas-euro/1":
        p = raw
        if not isinstance(p.get("name"), str) or not p["name"].strip():
            raise ValueError("工程名称不能为空")
        units = p.get("units")
        if not isinstance(units, dict) or units.get("length") != "m" or units.get("force") != "kN":
            raise ValueError("famidas-euro/1 的长度与力单位必须为 m、kN")
        for key in ("nodes", "elements", "sections", "materials", "supports", "load_cases"):
            if not isinstance(p.get(key), list):
                raise ValueError(f"{key} 必须为数组")
        p.setdefault("issues", [])
        p.setdefault("connections", [])
        p.setdefault("conversion_notes", [])
        source_format = "方案迈大师 · 欧标转换域（V4 强度等效）"
    else:
        raise ValueError("无法识别模型格式。支持方案设计师导出的桥博 V4 modelList 及 famidas/1 工程。")
    p["source"] = {"filename": name, "format": source_format, "sha256": hashlib.sha256(data).hexdigest(),
                   "encoding": encoding}
    return p

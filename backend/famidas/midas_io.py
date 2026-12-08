"""Execute a server-generated plan on the connected, local Civil NX installation."""

import json
import math
import os
import threading
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from .midas_geometry import compare_section_props, independent_measurements


class MidasError(ValueError):
    """An operation failed, possibly after Civil accepted earlier operations."""


class _NoRedirect(HTTPRedirectHandler):
    # A credential for one server must never follow a redirect to another.
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _windows_connection():
    if os.name == "nt":
        import winreg
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\MIDAS\CVLwNX_CH\CONNECTION") as key:
                host, port, secure, token = [winreg.QueryValueEx(key, field)[0]
                                              for field in ("URI", "PORT", "HTTPS", "Key")]
            if (secure and isinstance(host, str) and host.lower().endswith((".midasit.cn", ".midasit.com"))
                    and 0 < int(port) <= 65535 and isinstance(token, str)):
                return f"https://{host}:{int(port)}/civil", token
        except (OSError, ValueError, TypeError):
            pass
    return "", ""


class MidasClient:
    def __init__(self, base_url=None, api_key=None):
        self.base_url = (base_url or os.getenv("MIDAS_BASE_URL", "")).strip().rstrip("/")
        self._api_key = (api_key or os.getenv("MIDAS_API_KEY", "")).strip()
        if not self.base_url and not self._api_key:
            self.base_url, self._api_key = _windows_connection()
        if not self.base_url or not self._api_key:
            raise MidasError("请从 Civil NX 的 API 设置填写 Base URL 和 MAPI-Key，并建立连接")
        parsed = urlsplit(self.base_url)
        local_http = parsed.scheme == "http" and parsed.hostname in {"localhost", "127.0.0.1", "::1"}
        if (not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment
                or not (parsed.scheme == "https" or local_http)):
            raise MidasError("Base URL 须为 Civil NX 设置中的 HTTPS 地址或本机 HTTP 地址")
        self._opener = build_opener(_NoRedirect())

    def request(self, method, path, body=None):
        if not path.startswith("/") or path.startswith("//"):
            raise MidasError("无效的 MIDAS API 路径")
        payload = json.dumps(body, ensure_ascii=False, allow_nan=False).encode() if body is not None else None
        req = Request(self.base_url + path, data=payload, method=method, headers={
            "Content-Type": "application/json; charset=utf-8", "Accept": "application/json",
            "MAPI-Key": self._api_key})
        try:
            with self._opener.open(req, timeout=900 if path == "/doc/anal" else 90) as response:
                data = json.load(response)
        except HTTPError as exc:
            try:
                detail = json.loads(exc.read(4096)).get("error", {}).get("message", "")
                detail = str(detail).replace(self._api_key, "[凭据]").replace("\n", " ")[:300]
            except (AttributeError, ValueError):
                detail = ""
            if path == "/ope/projectstatus" and exc.code == 400 and detail == "The project is not opened":
                return {"PROJECTSTATUS": {"DATA": [["Node", 0], ["Element", 0]],
                                          "DATA_LOAD": [["Static Load Case", 0]]}, "NO_DOCUMENT": True}
            raise MidasError(f"{method} {path} 返回 HTTP {exc.code} {detail}") from None
        except (URLError, TimeoutError, OSError, ValueError) as exc:
            raise MidasError(f"{method} {path} 未获得有效响应（{type(exc).__name__}）") from None
        if not isinstance(data, dict):
            raise MidasError(f"{path} 返回体不是 MIDAS JSON 对象")
        for key, value in data.items():
            if key.lower() in {"error", "errors"} and value:
                detail = value.get("message", "") if isinstance(value, dict) else str(value)
                detail = str(detail).replace(self._api_key, "[凭据]").replace("\n", " ")[:400]
                raise MidasError(f"{path} 返回 MIDAS 错误：{detail}")
        return data


def _project_counts(response):
    status = response.get("PROJECTSTATUS")
    if not isinstance(status, dict) or not isinstance(status.get("DATA"), list):
        raise MidasError("MIDAS 项目状态缺少 DATA 记录，无法判定当前文档")
    counts = {}
    for row in status["DATA"] + status.get("DATA_LOAD", []):
        try:
            name, count = str(row[0]), int(row[1])
        except (TypeError, ValueError, IndexError):
            raise MidasError("MIDAS 项目状态的计数字段无效") from None
        if count < 0:
            raise MidasError("MIDAS 项目状态的计数字段无效")
        counts[name] = count
    if "Node" not in counts or "Element" not in counts or "Static Load Case" not in counts:
        raise MidasError("无法识别项目状态中的节点、单元或工况计数")
    return counts


_DEFAULT_ROWS = {"Structure Type", "Loads to Mass"}


def _nonempty(counts):
    return [k for k, v in counts.items() if v > (1 if k in _DEFAULT_ROWS else 0)]


def probe_connection(client=None):
    try:
        client = client or MidasClient()
        counts = _project_counts(client.request("GET", "/ope/projectstatus"))
        return {"connected": True, "empty": not _nonempty(counts), "node_count": counts["Node"],
                "element_count": counts["Element"], "message": "已读取当前 Civil NX 项目状态"}
    except MidasError as exc:
        return {"connected": False, "empty": False, "message": str(exc)}


def _write_json(path, data):
    staging = path.with_suffix(".tmp")
    staging.write_text(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8")
    staging.replace(path)


def _resolve(body, directory, spec):
    if spec["path"] == "/doc/saveas":
        return {"Argument": str(directory / "model.mcb")}
    if spec.get("image"):
        return {"Argument": {**body["Argument"], "EXPORT_PATH": str(directory / spec["image"])}}
    return body


def _governing(spec, table):
    envelope = spec["envelope"]
    names = set(envelope["combinations"])
    load_column = table["HEAD"].index("Load")
    value_column = table["HEAD"].index(envelope["column"])
    best, winner = -1, None
    for row in table["DATA"]:
        match = re.fullmatch(r"(.*?)(?:\s*\((?:CB:)?(max|min|CB)\))?", str(row[load_column]), re.I)
        if not match or match[1].strip() not in names:
            continue
        try:
            value = abs(float(row[value_column]))
        except (TypeError, ValueError):
            continue
        if math.isfinite(value) and value > best:
            best, winner = value, (match[1].strip(), "min" if (match[2] or "").lower() == "min" else "max")
    return winner


def _validated_table(spec, response):
    argument = spec["body"]["Argument"]
    table = response.get(argument["TABLE_NAME"])
    if not isinstance(table, dict):
        raise MidasError(f"未收到结果表 {argument['TABLE_NAME']}")
    head, rows = table.get("HEAD"), table.get("DATA")
    if not isinstance(head, list) or not isinstance(rows, list) or not rows:
        raise MidasError(f"结果表 {argument['TABLE_NAME']} 为空或表头缺失")
    if any(c not in head for c in argument["COMPONENTS"]):
        raise MidasError(f"{argument['TABLE_NAME']} 缺少所请求的结果列")
    if any(not isinstance(row, list) or len(row) != len(head) for row in rows):
        raise MidasError(f"{argument['TABLE_NAME']} 数据行与表头不匹配")
    for field in ("FORCE", "DIST"):
        if str(table.get(field, "")).lower() != argument["UNIT"][field].lower():
            raise MidasError(f"{argument['TABLE_NAME']} 返回单位与请求不同")
    return table


def _captured_file(path):
    if not path.is_file():
        return False
    with path.open("rb") as stream:
        return stream.read(3) == b"\xff\xd8\xff"


_RUN_LOCK = threading.Lock()


def run_plan(plan, output_dir, client=None):
    """Run only a freshly compiled plan. Raises MidasError and journals partial receipts."""
    if plan.get("blockers"):
        raise MidasError("无法发布模型：" + "；".join(plan["blockers"]))
    client = client or MidasClient()
    if not _RUN_LOCK.acquire(blocking=False):
        raise MidasError("已有运行正在操作 Civil NX")
    try:
        return _run_locked(plan, Path(output_dir), client)
    finally:
        _RUN_LOCK.release()


def _run_locked(plan, output_dir, client):
    run_id = uuid.uuid4().hex
    directory = (output_dir / run_id).resolve()
    directory.mkdir(parents=True, exist_ok=False)
    result = {"run_id": run_id, "model_path": str(directory / "model.mcb"), "completed": [],
              "tables": {}, "images": [], "warnings": [], "started_at": datetime.now(timezone.utc).isoformat()}
    journal = directory / "run.json"
    _write_json(directory / "plan.json", plan)
    _write_json(journal, {"state": "running", **result})
    try:
        if not plan["requests"] or plan["requests"][0]["path"] != "/ope/projectstatus":
            raise MidasError("请求清单缺少空文档检查")
        for spec in plan["requests"]:
            path = spec["path"]
            body = _resolve(spec["body"], directory, spec)
            case_name = spec.get("case")
            if "envelope" in spec:
                winner = _governing(spec, result["tables"]["beam_forces"])
                if not winner:
                    result["warnings"].append(f"{spec['label']} 缺少可识别的组合结果")
                    continue
                case_name, side = winner
                args = body["Argument"]
                graphic = args["RESULT_GRAPHIC"]
                args["RESULT_GRAPHIC"] = {**graphic, "LOAD_CASE_COMB": {"TYPE":"CB", "NAME":case_name, "MINMAX":side}}
            try:
                response = client.request(spec["method"], path, body)
            except MidasError as exc:
                if not spec.get("image"):
                    raise
                result["warnings"].append(f"{spec['label']} 截图失败，{exc}")
                continue
            if path == "/ope/projectstatus":
                populated = _nonempty(_project_counts(response))
                if populated:
                    raise MidasError("当前 MIDAS 项目含已有记录（" + "、".join(populated[:4]) +
                                     "）。请先保存已有项目，在 Civil NX 新建空白文档")
            if path == "/ope/sectprop":
                _write_json(directory / "section-properties.json", response)
                compare_section_props(spec["expected"], response, geometry_only=plan.get("mode")=="geometry")
                if "measurements" in spec:
                    result["comparison"] = independent_measurements(spec["measurements"], response)
                    _write_json(directory / "comparison.json", result["comparison"])
                    if any(not row["passed"] for row in result["comparison"]):
                        raise MidasError("MIDAS 条带积分与 DXF 轮廓几何属性偏差超过 0.5%")
            if "table" in spec:
                table = _validated_table(spec, response)
                _write_json(directory / (spec["table"] + ".json"), table)
                result["tables"][spec["table"]] = table
            if spec.get("image"):
                target = directory / spec["image"]
                if not _captured_file(target):
                    result["warnings"].append(f"{spec['label']} 未在本机输出目录收到有效 JPEG")
                    continue
                result["images"].append({"name": spec["label"], "path": str(target), "case": case_name})
            result["completed"].append(f"{spec['method']} {path} · {spec['label']}")
            _write_json(journal, {**result, "state": "running", "tables": list(result["tables"])})
        if not Path(result["model_path"]).is_file():
            result["warnings"].append("Civil 的另存回执已收到，本机输出目录未见模型文件")
            result["model_path"] = None
        result["state"] = "complete"
        _write_json(journal, result)
        return result
    except (MidasError, OSError, TypeError, ValueError, KeyError) as exc:
        _write_json(journal, {**result, "state": "failed", "failed_step": spec["label"] if "spec" in locals() else "",
                              "error": str(exc), "tables": list(result["tables"])})
        raise MidasError(f"{exc}。运行记录 {journal}") from None

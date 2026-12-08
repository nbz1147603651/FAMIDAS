"""Loopback HTTP application. Source files and completed runs stay on this computer."""
from __future__ import annotations

import argparse
import json
import logging
import os
import shutil
import threading
import webbrowser
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, unquote, urlsplit

from .designer_directory import capture_directory
from .euro_convert import convert as euro_convert
from .latex_report import render_pdf, render_tex
from .midas import MidasClient, geometry_plan, isolated_section_plan, probe_connection, run_plan, write_geometry
from .model import build_model
from .report import render_report
from .section_export import section_dxf
from .source import import_project
from .survey import survey_csv, survey_dxf
from .workspace import ROOT, Workspace

LOG = logging.getLogger("方案迈大师")
ITEMS = ("sections","materials","supports","connections","reinforcement","tendons","nodes","elements")


def response_view(workspace, key, standard):
    project,model,rules,plan,results,run = workspace.analysis(key,standard)
    record = workspace.record(key)
    selected = {k:project.get(k) for k in ("name","description","source","spans","units","mesh","schema")}
    selected.update(id=key, filename=record["filename"],created=record["created"],
                    counts={k:len(model.get(k, project.get(k,[]))) for k in ITEMS})
    def take(rows, fields):
        return [{k:r[k] for k in fields if k in r} for r in rows]
    diagram = {
        "nodes":take(model["nodes"],("id","x","y","z","member","station_m")),
        "elements":take(model["elements"],("id","i","j","section","member")),
        "sections":take(model["sections"],("id","name","type","width_m","height_m","rings")),
        "supports":take(model.get("supports",[]),("id","name","node","node_id","station_m","restraint"))
    }
    plan_view = dict(blockers=plan["blockers"], requests=[
        {k:r.get(k) for k in ("method","path","label")} for r in plan["requests"]])
    return dict(project=selected,model=diagram,rules=rules,plan=plan_view,run=run,
                benchmark=results.get("benchmark"),table_names=list(results.get("tables",{})),
                image_count=len(results.get("images",[])),
                survey_tracks=len(project.get("survey_tracks",[])))


class Application(ThreadingHTTPServer):
    daemon_threads = True
    def __init__(self, address, directory):
        super().__init__(address, Handler)
        self.workspace = Workspace(directory)
        self.run_lock = threading.Lock()
        self.client = None
        self.connection = {"connected":False,"message":"尚未测试连接"}
        self._hydro = None

    @property
    def hydro(self):
        """Hydrology module service, created on first use so the structural
        workbench never touches the hydro workspace unless it is asked to."""
        if self._hydro is None:
            from .hydro.api import HydroService
            self._hydro = HydroService()
        return self._hydro

    def launch_run(self,key,standard):
        plan = self.workspace.prepare(key,standard)[3]
        if plan["blockers"]:
            raise ValueError("建模前需处理："+"；".join(plan["blockers"][:5]))
        if not self.run_lock.acquire(blocking=False):
            raise ValueError("另一项 MIDAS 分析正在运行")
        try:
            client = self.client
            if not self.connection.get("connected"):
                raise ValueError("请先在 MIDAS 连接页测试连接")
            uid = self.workspace.start_run(key,standard)
        except Exception:
            self.run_lock.release()
            raise
        def worker():
            try:
                output = self.workspace.directory / "runs" / uid
                output.mkdir(parents=True)
                result = run_plan(plan, output, client=client)
                self.workspace.finish_run(uid,result=result)
            except Exception as exc:
                self.workspace.finish_run(uid,error=str(exc))
            finally:
                self.run_lock.release()
        threading.Thread(target=worker,daemon=True).start()
        return {"run_id":uid,"status":"running"}

    def geometry_plan_for(self, key, standard, member):
        project, model, *_ = self.workspace.prepare(key, standard)
        if project.get("schema") == "designer-directory/1":
            sections = project.get("drawing_sections") or [
                s for s in project.get("sections", []) if s.get("type") == "polygon" and s.get("rings")]
            return isolated_section_plan(sections)
        return geometry_plan(project, model, member)

    def assemble_bridge(self, location):
        """Assemble every bridge found under a component calculation directory."""
        from .assembly.project import discover
        from .solver.midas_bridge import build_bridge_plan
        entries = discover(location)
        self.bridges = []
        for entry in entries:
            bridge = entry["bridge"]
            if bridge is None:
                self.bridges.append({"carriageway": entry["carriageway"], "bridge": None,
                                     "errors": entry["errors"]})
                continue
            plan = build_bridge_plan(bridge, {"standard": "EUROCODE",
                                              "load_cases": [], "combinations": []})
            bridge["blockers"] = plan["blockers"]
            bridge["assumptions"] = plan.get("assumptions", [])
            self.bridges.append({"carriageway": entry["carriageway"], "bridge": bridge,
                                 "errors": entry["errors"]})
        self.bridge_directory = location
        return {"bridges": self.bridge_view()["bridges"], "directory": location}

    def bridge_view(self):
        """The assembled bridges in the shape the workbench page reads."""
        from .systems import as_dict as system_view
        views = []
        for entry in getattr(self, "bridges", []):
            bridge = entry["bridge"]
            if bridge is None:
                continue
            views.append({
                "carriageway": entry["carriageway"],
                "nodes": len(bridge["nodes"]),
                "elements": len(bridge["elements"]),
                "sections": len(bridge["sections"]),
                "materials": len(bridge["materials"]),
                "members": bridge["members"],
                "bearing_links": bridge["bearing_links"],
                "alignment": bridge.get("alignment"),
                "bearing": bridge.get("bearing"),
                "system": system_view(bridge),
                "issues": bridge.get("issues", []),
                "assumptions": bridge.get("assumptions", []),
                "blockers": bridge.get("blockers", []),
                "errors": entry.get("errors", []),
            })
        return {"bridges": views, "directory": getattr(self, "bridge_directory", "")}

    def launch_geometry(self, key, standard, member):
        if not self.connection.get("connected"):
            raise ValueError("请先在 MIDAS 连接页测试连接")
        if not self.run_lock.acquire(blocking=False):
            raise ValueError("另一项 MIDAS 操作正在运行，请稍候")
        try:
            plan = self.geometry_plan_for(key, standard, member)
            if plan["blockers"]:
                raise ValueError("几何比对前需处理：" + "；".join(plan["blockers"][:5]))
            output = self.workspace.directory / "geometry"
            result = write_geometry(plan, output, client=self.client)
        finally:
            self.run_lock.release()
        comparison = result.get("comparison", [])
        message = f"几何比对完成，运行记录 {result['run_id']}。"
        if comparison:
            passed = sum(1 for row in comparison if row["passed"])
            message += f"截面计量 {passed}/{len(comparison)} 项通过（条带积分与轮廓偏差 ≤ 0.5%）。"
        if result.get("warnings"):
            message += "提示：" + "；".join(result["warnings"][:3])
        return {"message": message, "run_id": result["run_id"], "comparison": comparison}


class Handler(BaseHTTPRequestHandler):
    server: Application

    def send_bytes(self, data, content_type, status=200, filename=None):
        self.send_response(status)
        self.send_header("Content-Type",content_type)
        self.send_header("Content-Length",str(len(data)))
        self.send_header("X-Content-Type-Options","nosniff")
        self.send_header("Referrer-Policy","no-referrer")
        self.send_header("Cache-Control","no-store" if self.path.startswith("/api/") else "no-cache")
        if filename:
            self.send_header("Content-Disposition","attachment; filename*=UTF-8''"+quote(filename,safe=""))
        self.end_headers()
        self.wfile.write(data)

    def send_json(self, obj, status=200, filename=None):
        self.send_bytes(json.dumps(obj,ensure_ascii=False,allow_nan=False,default=str).encode(),
                        "application/json; charset=utf-8",status,filename)

    def send_file(self, path, content_type, filename=None):
        """Stream a file from disk so that large rasters never sit in memory."""
        path = Path(path)
        self.send_response(200)
        self.send_header("Content-Type",content_type)
        self.send_header("Content-Length",str(path.stat().st_size))
        self.send_header("X-Content-Type-Options","nosniff")
        self.send_header("Referrer-Policy","no-referrer")
        self.send_header("Cache-Control","no-store" if self.path.startswith("/api/") else "no-cache")
        if filename:
            self.send_header("Content-Disposition","attachment; filename*=UTF-8''"+quote(filename,safe=""))
        self.end_headers()
        with path.open("rb") as handle:
            shutil.copyfileobj(handle, self.wfile, 256 * 1024)

    def body(self):
        length = int(self.headers.get("Content-Length","0"))
        if not 0 < length <= 32 * 1024**2:
            raise ValueError("文件或请求必须介于 1 字节与 32 MiB 之间")
        return self.rfile.read(length)

    def dispatch(self, method):
        try:
            parts = urlsplit(self.path)
            query = {k:v[-1] for k,v in parse_qs(parts.query).items()}
            path = [unquote(p) for p in parts.path.split("/") if p]
            host = urlsplit("//"+self.headers.get("Host","")).hostname
            if host not in ("localhost","127.0.0.1","::1"):
                return self.send_json({"error":"本地工作台仅接受回环地址"},403)
            if method in ("POST","DELETE") and (self.headers.get("X-Famidas-Request") != "workbench"
                    or (self.headers.get("Origin") and urlsplit(self.headers["Origin"]).hostname != host)):
                return self.send_json({"error":"请求须来自本机工作台"},403)
            if path[:1] != ["api"]:
                if method != "GET":
                    raise KeyError("接口不存在")
                return self.static(path)
            return self.api(method,path[1:],query)
        except (BrokenPipeError,ConnectionResetError,ConnectionAbortedError):
            pass
        except KeyError as exc:
            self.send_json({"error":str(exc).strip("'")},404)
        except (ValueError,TypeError,UnicodeError,RuntimeError,OSError) as exc:
            self.send_json({"error":str(exc)},422)
        except Exception:
            LOG.exception("工作台请求失败")
            self.send_json({"error":"工作台处理失败，请查看本机服务日志。"},500)

    def static(self, path):
        base = (ROOT/"frontend/dist").resolve()
        file = base.joinpath(*(path or ["index.html"])).resolve()
        if not file.is_relative_to(base) or not file.is_file():
            return self.send_json({"error":"未找到页面或资源。首次开发请先构建前端。"},404)
        types = {".html":"text/html; charset=utf-8",".js":"text/javascript; charset=utf-8",
                 ".css":"text/css; charset=utf-8",".svg":"image/svg+xml",".png":"image/png",".ico":"image/x-icon"}
        self.send_bytes(file.read_bytes(),types.get(file.suffix,"application/octet-stream"))

    def api(self, method, path, query):
        ws = self.server.workspace
        standard = query.get("standard","EUROCODE").upper()
        if path[:1] == ["hydro"]:
            from .hydro.api import handle as hydro_handle
            return hydro_handle(self, method, path[1:], query)
        if method=="GET" and path==["bridge"]:
            return self.send_json(self.server.bridge_view())
        if method=="POST" and path==["bridge"]:
            data = json.loads(self.body())
            location = str(data.get("path","")).strip()
            if not location:
                raise ValueError("缺少构件计算目录路径")
            return self.send_json(self.server.assemble_bridge(location))
        if method=="GET" and path==["workspace"]:
            return self.send_json({**ws.catalog(),"connection":self.server.connection})
        if method=="POST" and path==["import"]:
            filename = Path(query.get("name","")).name
            if not filename:
                raise ValueError("缺少源文件名")
            key = ws.add(filename,self.body())
            return self.send_json({"id":key},201)
        if method=="POST" and len(path)==2 and path[0]=="samples":
            return self.send_json({"id":ws.add_sample(path[1])},201)
        if method=="POST" and path==["directory"]:
            data = json.loads(self.body())
            location = str(data.get("path","")).strip()
            if not location:
                raise ValueError("缺少方案设计师工程目录路径")
            captured = capture_directory(location)
            raw = json.dumps(captured,ensure_ascii=False,allow_nan=False).encode()
            return self.send_json({"id":ws.add(captured["name"]+"-目录采集.json",raw)},201)
        if path==["connection"] and method=="POST":
            data = json.loads(self.body())
            if self.server.run_lock.locked():
                raise ValueError("请等待当前 MIDAS 分析结束后再切换连接")
            url = str(data.get("url","")).strip()
            token = str(data.get("key","")).strip()
            self.server.client = None
            self.server.connection = {"connected":False,"message":"尚未连接"}
            client = MidasClient(url,token) if url or token else None
            info = probe_connection(client=client)
            self.server.connection = {"connected":bool(info.get("connected")),
                                      "message":str(info.get("message") or info.get("detail") or "连接测试结束")}
            if self.server.connection["connected"]:
                self.server.client = client
            return self.send_json(self.server.connection)
        if path[:1]!=["projects"] or len(path) not in (2,3):
            raise KeyError("接口不存在")
        key = path[1]
        action = path[2] if len(path)==3 else ""
        if method=="POST":
            if action=="run":
                return self.send_json(self.server.launch_run(key,standard),202)
            if action=="geometry":
                return self.send_json(self.server.launch_geometry(key,standard,query.get("member","")))
            if action=="euro-convert":
                row = ws.record(key)
                project = import_project(row["filename"],row["raw"])
                project.update(json.loads(row["overrides"]))
                options = json.loads(self.body()) if int(self.headers.get("Content-Length","0")) else {}
                en, info = euro_convert(project, build_model(project), options=options)
                raw = json.dumps(en,ensure_ascii=False,allow_nan=False).encode()
                return self.send_json({"id":ws.add(en["name"]+".json",raw),"info":info},201)
            if action=="profile":
                row = ws.record(key)
                obj = json.loads(self.body())
                if not isinstance(obj,dict) or set(obj) - {"equation","national_annex","gamma_g_sup","gamma_g_inf","xi","gamma_p"}:
                    raise ValueError("规范参数字段无效")
                from .euro import design
                project,model,_,_,_ = ws.prepare(key,"EUROCODE")
                updated = dict(project.get("design_profile",{}),**obj)
                trial = design({**project,"design_profile":updated},model,standard="EUROCODE")
                if trial["errors"]:
                    raise ValueError("；".join(trial["errors"]))
                overrides = {**json.loads(row["overrides"]),"design_profile":updated}
                return self.send_json({"id":ws.add(row["filename"],row["raw"],overrides)},201)
            raise KeyError("接口不存在")
        if not action:
            return self.send_json(response_view(ws,key,standard))
        if action=="source":
            row=ws.record(key)
            return self.send_bytes(row["raw"],"application/octet-stream",filename=row["filename"])
        project,model,rules,plan,results,_ = ws.analysis(key,standard)
        if action=="section.dxf":
            sid = query.get("id","")
            rows = model.get("sections") or project.get("sections",[])
            section = next((s for s in rows if str(s.get("id"))==sid), None)
            if section is None:
                raise ValueError("截面不存在")
            station = query.get("station_m")
            data = section_dxf(section, float(station) if station else None)
            return self.send_bytes(data,"application/dxf",filename=f"{project['name']}-截面{sid}.dxf")
        if action=="geometry.json":
            return self.send_json(self.server.geometry_plan_for(key,standard,query.get("member","")),
                                  filename="geometry.json")
        if action in ("survey.csv","survey.dxf"):
            tracks = project.get("survey_tracks",[])
            if action=="survey.csv":
                return self.send_bytes(survey_csv(tracks),"text/csv; charset=utf-8",
                                       filename=f"{project['name']}-放样表.csv")
            return self.send_bytes(survey_dxf(tracks),"application/dxf",
                                   filename=f"{project['name']}-放样轨迹.dxf")
        if action=="items":
            kind = query.get("kind")
            if kind not in ITEMS:
                raise ValueError("未知数据类型")
            rows = model.get(kind, project.get(kind,[]))
            offset = max(0,int(query.get("offset",0)))
            return self.send_json(dict(total=len(rows),rows=rows[offset:offset+25]))
        if action=="report":
            html = render_report(project,model,rules,results or None)
            return self.send_bytes(html.encode(),"text/html; charset=utf-8",
                                   filename=f"{project['name']}-计算书.html" if query.get("download") else None)
        if action in ("report.pdf","report.tex"):
            output = ws.directory / "reports" / key
            if action=="report.tex":
                tex = render_tex(project,model,rules,results or None,output)
                return self.send_bytes(tex.encode(),"application/x-tex; charset=utf-8",
                                       filename=f"{project['name']}-计算书.tex")
            pdf, _ = render_pdf(project,model,rules,results or None,output)
            return self.send_bytes(pdf,"application/pdf",filename=f"{project['name']}-计算书.pdf")
        downloads={"plan.json":plan,"model.json":model,"design.json":rules,"results.json":results}
        if action in downloads:
            return self.send_json(downloads[action],filename=action)
        raise KeyError("接口不存在")

    def do_GET(self):
        self.dispatch("GET")

    def do_POST(self):
        self.dispatch("POST")

    def do_DELETE(self):
        self.dispatch("DELETE")


def main():
    parser = argparse.ArgumentParser(description="方案迈大师 · 本地桥梁计算工作台")
    parser.add_argument("--port",type=int,default=8765)
    parser.add_argument("--data-dir",default=os.getenv("FAMIDAS_DATA_DIR",
                        str(Path(os.getenv("LOCALAPPDATA",Path.home()))/"Famidas")))
    parser.add_argument("--open",action="store_true")
    args=parser.parse_args()
    logging.basicConfig(level=logging.INFO)
    server=Application(("127.0.0.1",args.port),args.data_dir)
    address=f"http://127.0.0.1:{server.server_port}"
    LOG.info("工作台 %s　项目库 %s",address,server.workspace.directory)
    if args.open:
        webbrowser.open(address)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__=="__main__":
    main()

#!/usr/bin/env python3
"""
build_digest.py — 生成 Agent 速查文档（AGENT_DIGEST.md）。

内容全部来自已导出的页面（不新增外部知识），按主题聚合：
  - 快速上手（最短路径）
  - 认证与连接自检
  - URL 资源模型与 CRUD
  - JSON 数据格式规则
  - 资源目录索引
  - 语言示例与工程实践
"""
import json
import os
import re
from collections import defaultdict

OUT = r"D:\VScode_mac\FAMIDAS\midas-api"


def load():
    man = json.load(open(os.path.join(OUT, "manifest.json"), encoding="utf-8"))
    pages = {p["id"]: p for p in man["pages"]}
    cat = json.load(open(os.path.join(OUT, "_catalog.json"), encoding="utf-8"))
    return man, pages, cat


def md_of(p):
    return open(os.path.join(OUT, p["md"]), encoding="utf-8").read()


def strip_md(s):
    s = s.replace("**", "").replace("`", "").replace("~~", "")
    s = re.sub(r"^#{1,6}\s*", "", s, flags=re.M)
    s = re.sub(r"^\s*>\s*", "", s, flags=re.M)
    s = re.sub(r"^\s*[-*+]\s+", "", s, flags=re.M)
    return s.strip()


def body_of(p, drop_headings=True):
    """取页面正文（去掉元信息头）。"""
    md = md_of(p)
    lines = md.split("\n")
    out = []
    started = False
    for ln in lines:
        if not started:
            if ln.startswith("<!--") or ln.strip() == "" or ln.startswith("!["):
                continue
            if ln.startswith("- ") and ("来源页面" in ln or "目录位置" in ln or "页面 ID" in ln or "子页面" in ln):
                continue
            started = True
        out.append(ln)
    text = "\n".join(out)
    if drop_headings:
        text = re.sub(r"^#{1,6}\s*", "", text, flags=re.M)
    return text.strip()


def find_page(pages, needle):
    cands = [p for p in pages.values() if needle in p["title"]]
    if not cands:
        return None
    cands.sort(key=lambda p: len(p["title"]))
    return cands[0]


def main():
    man, pages, cat = load()
    by_id = pages

    def pid(needle):
        p = find_page(pages, needle)
        return p["id"] if p else None

    L = []
    A = L.append

    A("# MIDAS Civil NX Open API · Agent 速查手册")
    A("")
    A("> 本文件由 `midas-api/` 知识库（625 页 / 489 万字符 / 886 个媒体文件）自动汇总而成，")
    A("> 每条结论都可在 `pages/` 中找到对应原文页。所有链接均为同目录相对路径。")
    A("")
    A("---")
    A("")

    # ---- 目录
    A("## 0. 三分钟上手（最小可运行示例）")
    A("")
    A("来源页：[第一次尝试MIDAS CIVIL API](%s)"
      % next(p["md"] for p in pages.values() if "第一次尝试MIDAS CIVIL API" in p["title"]))
    A("")
    A("**前置条件**")
    A("")
    A("1. 安装 midas Civil NX，并持有带 Civil API 权限的产品密钥号。")
    A("2. 在 Civil NX 中新建项目 → 菜单栏 **工具 → API设置** → 建立连接。")
    A("   连接成功后图标变为「断开连接」；可在 API 设置里查看 Base URL 与 Mapi-key，")
    A("   并可勾选自动连接。")
    A("3. 请求必须带上标头 `MAPI-Key`，且 Civil 必须处于已连接状态。")
    A("")
    A("**最小请求形态**（JavaScript，可在浏览器 DevTools Snippet 里直接跑）")
    A("")
    A("```javascript")
    A("async function midasAPI(method, subURL, body) {")
    A("  const baseURL = \"\"   // 从 Civil 的「API设置」复制 Base URL")
    A("  const Mapi_Key = \"\"  // 从 Civil 的「API设置」复制 Mapi-key")
    A("  const opts = {")
    A("    method: method,")
    A("    headers: { \"Content-Type\": \"application/json\", \"MAPI-Key\": Mapi_Key }")
    A("  };")
    A("  if (method === \"POST\" || method === \"PUT\") opts.body = JSON.stringify(body);")
    A("  const res = await fetch(baseURL + subURL, opts);")
    A("  return await res.json();")
    A("}")
    A("")
    A("// 新建项目")
    A("console.log(await midasAPI(\"POST\", \"/doc/new\", \"{}\"));")
    A("")
    A("// 修改单位系统")
    A("console.log(await midasAPI(\"PUT\", \"/db/unit\", {")
    A("  \"Assign\": { \"1\": { \"FORCE\": \"KN\", \"DIST\": \"M\" } }")
    A("}));")
    A("")
    A("// 创建节点")
    A("console.log(await midasAPI(\"POST\", \"/db/node\", {")
    A("  \"Assign\": {")
    A("    \"101\": { \"X\": 0, \"Y\": 0, \"Z\": 1 },")
    A("    \"102\": { \"X\": 0, \"Y\": 0, \"Z\": 2 }")
    A("  }")
    A("}));")
    A("```")
    A("")
    A("返回值即服务器回执；不符合 REST 语义时会在回执里带报错信息。")
    A("")

    # ---- 连接自检
    p = find_page(pages, "如何自检服务器连接状态")
    A("---")
    A("")
    A("## 1. 认证与连接自检")
    A("")
    A("来源页：[如何自检服务器连接状态](%s)" % p["md"])
    A("")
    A("### 1.1 检查服务器是否可达")
    A("")
    A("- 从 Base URL 中**去掉端口号与产品信息**，追加 `/health`；")
    A("- 用 `GET` 发送请求，此时 Header **不需要** mapi-key；")
    A("- 期望状态码 `200` 且返回体含健康信息。")
    A("")
    A("### 1.2 验证 MAPI-Key 是否有效")
    A("")
    A("- **URL**：从产品信息的 Base URL 去掉端口号与产品信息，末尾追加 `/mapikey/verify`；")
    A("- **方法**：`GET`。")
    A("")
    A("回执字段含义：")
    A("")
    A("| 字段 | 含义 |")
    A("|---|---|")
    A("| `user` | 用户 ID |")
    A("| `program` | 产品信息（如 `civil`） |")
    A("| `connectionID` | 客户端唯一标识 |")
    A("| `keyVerified` | mapikey 是否有效 |")
    A("| `status` | 产品连接状态 |")
    A("")
    A("```json")
    A("{")
    A("  \"user\": \"chenghang\",")
    A("  \"program\": \"civil\",")
    A("  \"connectionID\": \"sxiq353MRw\",")
    A("  \"keyVerified\": true,")
    A("  \"status\": \"connected\"")
    A("}")
    A("```")
    A("")
    A("### 1.3 连不上时的排查顺序")
    A("")
    A("1. 检查网络：连接是否稳定；公司防火墙策略（防火墙 / 网关 / VPN）。")
    A("2. 刷新 MAPI-Key 后重试。")
    A("3. 仍失败则联系 MIDAS。")
    A("")

    # ---- Base URL / API Key
    p = find_page(pages, "Base URL and API-Key")
    A("---")
    A("")
    A("## 2. Base URL 与 MAPI-Key")
    A("")
    A("来源页：[Base URL and API-Key](%s)" % p["md"])
    A("")
    A("- **Base URL**：API 的根地址，所有端点都相对于它计算。")
    A("  不同产品、不同国家、不同服务器用的 base URL **都不一样**。")
    A("- **MAPI-Key**：MIDAS 对 API Key 的叫法，是随机的、**可刷新**的。")
    A("- API Key 一般放在 HTTP **请求标头(Header)** 或 **请求参数(parameter)** 中；MIDAS 用的是标头 `MAPI-Key`。")
    A("")
    A("### 2.1 关键安全事实（务必遵守）")
    A("")
    A("> **MAPI-Key和电脑IP有关，和模型无关。**")
    A(">")
    A("> 向服务器发送 API 指令时，如果填了**别人的** MAPI-Key，")
    A("> 就可以驱动**别人电脑上的** MIDAS 程序。")
    A("")
    A("因此：MAPI-Key 属于凭据，不得写入代码仓库、日志、截图或聊天记录。")
    A("")

    # ---- URL 资源模型
    p = find_page(pages, "JSON手册")
    A("---")
    A("")
    A("## 3. URL 资源模型与 CRUD")
    A("")
    A("来源页：[JSON手册](%s)" % p["md"])
    A("")
    A("### 3.1 URL 结构")
    A("")
    A("```text")
    A("base URL + Resource path")
    A("")
    A("Resource path = 1st path + 2nd path")
    A("```")
    A("")
    A("| 1st path | 2nd path | 含义 |")
    A("|---|---|---|")
    A("| `doc` | new, open, close, save, saveas … | 文档级动作 |")
    A("| `db` | unit, node, elem, sect, matl, cons … | 访问组成模型文件的各类数据库 |")
    A("| `post` | table | 文本后处理（表格） |")
    A("| `view` | capture, active, display… | 图形后处理（模型视图窗口） |")
    A("| `ope` | sectprop, uslc | 其他操作 |")
    A("")
    A("### 3.2 CRUD 映射")
    A("")
    A("| 动作 | HTTP 方法 |")
    A("|---|---|")
    A("| Create | `POST` |")
    A("| Read | `GET` |")
    A("| Update | `PUT` |")
    A("| Delete | `DELETE` |")
    A("")
    A("并非所有资源都支持全部 CRUD，取决于资源的表单与配置，需按资源选用。")
    A("")
    A("| path | 支持情况 |")
    A("|---|---|")
    A("| `doc` | 只允许 `POST`（它是「动作」） |")
    A("| `db` | 允许全部 CRUD |")
    A("| `post` | 读数据也用 `POST`（数据由产品生成并发送） |")
    A("| `view` | 同 `post` |")
    A("| `ope` | 视 2nd path 而定，`POST`/`GET` 选用 |")
    A("")
    A("**特殊约束**：`/db/unit`（单位系统）、`/db/styp`（结构类型）等是数据库中的**唯一值**，")
    A("不能创建也不能删除，只允许 `PUT`（改）与 `GET`（读）。")
    A("")

    # ---- JSON 规则
    A("---")
    A("")
    A("## 4. JSON 数据格式规则")
    A("")
    A("来源页：[JSON手册](%s)、[JSON (JavaScript Object Notation)](%s)"
      % (p["md"],
         next(x["md"] for x in pages.values() if x["title"].startswith("JSON (JavaScript"))))
    A("")
    A("### 4.1 四条硬性规则")
    A("")
    A("1. 使用 `POST`/`PUT` 时，第一个键是 `\"Argument\"`（doc / post / view / ope）")
    A("   或 `\"Assign\"`（db）。")
    A("2. 键通常以**大写字母**开头（第一个键除外）；特定情况下可能以小写 `b`、`i`、`n`、`v` 开头。")
    A("3. 键**不含空格**，用下划线分隔单词。")
    A("4. **区分大小写**。")
    A("")
    A("### 4.2 读取（GET）")
    A("")
    A("```json")
    A("{")
    A("  \"2ndPath\" : {")
    A("    \"Number\" : {Object} or [Array],")
    A("    ...")
    A("  }")
    A("}")
    A("```")
    A("")
    A("实际形态：")
    A("")
    A("```json")
    A("{")
    A("    \"NODE\": {")
    A("        \"1\": { \"X\": 0, \"Y\": 0, \"Z\": 0 },")
    A("        \"2\": { \"X\": 5, \"Y\": 0, \"Z\": 3.6 }")
    A("    }")
    A("}")
    A("```")
    A("")
    A("第一个键是被访问的资源路径；第二个键是**数字编号**，")
    A("该数字表示特定唯一标识符（节点、单元、材料、节段等），")
    A("或在有序数据中表示索引（如荷载组合）。")
    A("即使是唯一数据（如 `/db/unit`、`/db/styp`），其索引值也是 `\"1\"`。")
    A("")
    A("取单个对象：在 URL 末尾加编号，例如 `baseURL/db/node/2` 只取节点 2。")
    A("")
    A("### 4.3 写入（POST / PUT）")
    A("")
    A("第二个路径改用 `\"Assign\"`：")
    A("")
    A("```json")
    A("{")
    A("    \"Assign\": {")
    A("        \"1\": { \"X\": 0, \"Y\": 0, \"Z\": 0 },")
    A("        \"2\": { \"X\": 5, \"Y\": 0, \"Z\": 3.6 }")
    A("    }")
    A("}")
    A("```")
    A("")
    A("`doc` 类动作用 `\"Argument\"` 携带参数，值为文件路径，例如：")
    A("")
    A("```json")
    A("{ \"Argument\" : \"file_path\" }")
    A("```")
    A("")
    A("当不需要路径时（如 `new`、`close`），必须发送空对象 `\"{}\"`——")
    A("`POST`/`PUT` 的请求体中必须带数据。")
    A("")

    # ---- 捷径技巧
    p = find_page(pages, "获取JSON数据的捷径")
    A("---")
    A("")
    A("## 5. 实战技巧：用 GET 反推 PUT/POST 的 JSON")
    A("")
    A("来源页：[获取JSON数据的捷径](%s)" % p["md"])
    A("")
    A("很多命令靠 `PUT`/`POST` 驱动模型，手册里未必有现成 JSON。实操捷径：")
    A("")
    A("1. 在 MIDAS CIVIL 里**手动**完成该操作（例如创建节点）；")
    A("2. 用 `GET` 拿到服务器返回的 JSON；")
    A("3. 把这段 JSON 复制到请求 Body 里，把第一个键改成 `\"Assign\"`。")
    A("")
    A("另外，`info` 可以插在 `<baseURL>` 与 `db` 之间，用 `GET` 调")
    A("`baseURL/INFO/DB...` 来查数据库中键与值的类型说明。")
    A("")

    # ---- 资源目录
    A("---")
    A("")
    A("## 6. 资源目录（%d 个端点）" % len(cat))
    A("")
    A("完整表见 [API_CATALOG.md](API_CATALOG.md)；下面是按支持方法归类的概览。")
    A("")
    by_m = defaultdict(list)
    for r in cat:
        by_m[r["methods"]].append(r)
    order = ["Get, Post, Put, Delete", "Get, Post, Put", "Get, Put", "Get, Post, Put,Delete",
             "Get", "Post", "Get, Delete", "POST", ""]
    for m in order:
        rs = by_m.get(m)
        if not rs:
            continue
        A("### 支持方法：`%s`（%d 个）" % (m or "(未标注)", len(rs)))
        A("")
        A("| 资源 | 路径 | 页面 |")
        A("|---|---|---|")
        for r in rs:
            A("| %s | `%s` | [打开](%s) |"
              % (r["title"][:46], r["uri"][:64], r["md"]))
        A("")

    # ---- 语言与实践
    A("---")
    A("")
    A("## 7. 编程语言与工程实践")
    A("")
    A("| 主题 | 页面 | 说明 |")
    A("|---|---|---|")
    for needle, note in [
        ("Python", "Python 客户端示例与用法"),
        ("VBA with Excel", "用 VBA + Excel 驱动 API"),
        ("Grasshopper (Python)", "Grasshopper 联动；含插件"),
        ("midas官方GH插件", "官方 GH 插件安装与用法"),
        ("其它编程语言", "C/C++/C#/VB/Java/JS/TypeScript 等"),
        ("Jupyter前处理+后处理应用", "Jupyter 做前处理与后处理"),
        ("Apifox", "用 Apifox 调试单项 API"),
    ]:
        pp = find_page(pages, needle)
        if pp:
            A("| %s | [打开](%s) | %s |" % (pp["title"][:40], pp["md"], note))
    A("")
    A("已知问题案例：[部分梁单元丢失，节点号/单元号错乱](%s)"
      % next((x["md"] for x in pages.values() if "部分梁单元丢失" in x["title"]), ""))
    A("")

    # ---- 读取路径
    A("---")
    A("")
    A("## 8. Agent 如何检索本知识库")
    A("")
    A("```")
    A("midas-api/")
    A("├── AGENT_DIGEST.md      ← 本文件：入口与核心结论")
    A("├── API_CATALOG.md       ← %d 个端点的路径/方法/示例对照表" % len(cat))
    A("├── INDEX.md             ← 625 页完整层级索引")
    A("├── topics.csv           ← 扁平清单（depth/标题/面包屑/路径/字数）")
    A("├── manifest.json        ← 结构化清单 + 块类型统计 + 完整性核对结果")
    A("├── _report.md           ← 导出报告")
    A("├── pages/               ← 625 个页面 Markdown（正文）")
    A("├── media/               ← 886 个图片/视频/附件")
    A("└── _raw/                ← 625 份原始块 JSON（可回溯的底稿）")
    A("```")
    A("")
    A("检索建议：")
    A("")
    A("1. 先查 `API_CATALOG.md` 找端点 → 再按路径跳到对应 `pages/*.md`。")
    A("2. 精确查找某关键词：直接 `grep -r \"关键词\" midas-api/pages/`。")
    A("3. 查某个键值的类型定义：搜 `\"__TYPE__\"` 或 `\"__DESC__\"`（JSON Schema 风格）。")
    A("4. 需要原始依据时，回到 `_raw/<page_id>.json`。")
    A("")

    text = "\n".join(L) + "\n"
    with open(os.path.join(OUT, "AGENT_DIGEST.md"), "w", encoding="utf-8") as f:
        f.write(text)
    print("wrote AGENT_DIGEST.md", len(text), "chars")


if __name__ == "__main__":
    main()

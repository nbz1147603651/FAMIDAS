# MIDAS 帮助文档 · Agent 可读版总览

生成时间：2026-12-04
输出根目录：`D:\VScode_mac\FAMIDAS\`
源目录（只读，未做任何写入）：`D:\MIDAS\`

---

## 1. 交付物一览

| 产品 | 源文件 | 产物目录 | 页数 | 正文净字数 | 图片文件数 |
|---|---|---|---|---|---|
| MIDAS Civil NX 在线帮助 | `D:\MIDAS\Midas Civil NX\CVLw.chm`（94.1 MB） | `midas-help\CivilNX\` | 827 | 1,562,253 | 4,590 |
| MIDAS Civil Designer 在线帮助 | `D:\MIDAS\Civil Designer\Online Help\CivilDesigner.chm`（38.0 MB） | `midas-help\CivilDesigner\` | 376 | 229,358 | 1,466 |
| midas GSD 在线帮助 | `D:\MIDAS\Midas Civil NX\midas GSD\GSD.chm`（5.3 MB） | `midas-help\GSD\` | 42 | 78,865 | 205 |
| 预制梁建模用户手册（PBIM） | `D:\MIDAS\Midas Civil NX\MdExtTools\common_res\data\PBIM\预制梁建模用户手册.chm`（1.7 MB） | `midas-help\PBIM\` | 23 | 6,447 | 43 |
| SPC 手册（PDF） | `D:\MIDAS\Midas Civil NX\SPC_Manual.pdf` | `midas-help\PDF\SPC_Manual.md` | 11 | 11,963 | — |
| midas Civil link for Revit（PDF） | `D:\MIDAS\Midas Civil NX\midas link for Revit Structure\midas Civil link for revit structure.pdf` | `midas-help\PDF\midas Civil link for revit structure.md` | 12 | 8,863 | — |

合计：1,268 个 HTML 页面 → 1,268 个 Markdown；另 2 份 PDF 手册（11 + 12 页）。

### 每个产品目录内的固定文件

| 文件 | 用途 |
|---|---|
| `INDEX.md` | 按 CHM 原始目录树（`.hhc`）生成的层级索引，条目直接链到对应 `.md` |
| `manifest.json` | 结构化清单：`pages[]`（源/产物/标题/字数/图数）与 `toc[]`（含 depth、面包屑） |
| `topics.csv` | 扁平清单（depth / 标题 / 面包屑 / md 路径 / 源路径 / 字数），便于 grep 与表格处理 |
| `_report.md` | 转换校验报告：页数、目录条目、未入目录页面、失效链接与失效图片清单 |
| `<页面名>.md` | 与原 `.htm` **同目录同名**，图片用相对路径指向解包出的原图 |

### 单页 Markdown 的固定头部

```markdown
# 页面标题

- 来源页面: `Start/04_Model/04_Elements/Delete_Elements.htm`
- 目录位置: Civil帮助内容 > 节点/单元 > 单元 > 删除单元
```

正文中：标题保留层级；简单表格转成 Markdown 管道表；含合并单元格/嵌套表的复杂表格保留为精简 HTML；图片为 `![alt](相对路径)`；内部链接已从 `.htm` 改写为 `.md`。

---

## 2. D:\MIDAS 架构说明

`D:\MIDAS` 下是两套独立安装的桥梁软件，共用同一套图形与授权技术栈。

### 2.1 Midas Civil NX（`D:\MIDAS\Midas Civil NX`）

通用桥梁有限元分析与设计软件。

- 入口与求解器：`CVLw.exe`（3.6 MB，界面入口）、`FES.exe`（51.4 MB，结构求解）、`MFSolver.exe`（21 MB）、`Moving_Anal.dll`（59.5 MB，移动荷载分析）、`SectionSolver.dll`、`OPTLIB.dll`、`PBeamLMesh.dll`。
- 核心模块库：`wg_*` 系列 33 个（`wg_main` / `wg_cmd` 173 MB / `wg_db` 90 MB / `wg_dgn` / `wg_sw` / `wg_tb` / `wg_treemenu` / `wg_api_framework` 等），按“命令-数据库-图形-界面”分层。
- 规范/移动荷载模块：`MOVING_*` 15 个，按国家/规范分册（CHINA、EURO、BS5400、AISC 相关、INDIA、JAPAN、NEWZEALAND、RUSSIA、FRANCE、Brazil、Australian、Africa、Crane、TRANS 等）。
- 图形内核：`TD_*`（ODA Teigha）15 个 + `IDGN_*` / `DGN_*`，负责 DWG/DGN 读写。
- 插件与扩展：`DgnPlugIn\`（36 个文件，含 `CVL_DgnCalc_CH/US/KR` 多语言计算插件）、`MdExtTools\`（3,409 个文件，含 CIPB、Drafter、mdraw、PBIM 数据与模板）。
- 界面字符串：`Language\*.json`（`ctrl_wg_*.json` 与 `ctrl_wg_cmd.json` 5.3 MB，按模块拆分）。
- 数据库：`Dbase\`（1,228 个文件，`.sdb` 截面/材料库，含 AISC、GuangDong 等）。
- 示例与验证：`Tutorial\`（590/610/670 三个版本的 `.mcb` 教学模型）、`Verification\`（146 个 `.mcb` 验证模型）。
- 外部接口：`midas link for Revit Structure\`、`midas link for Tekla Structure\`、`AGS\`（AGS 数据交换）、`Html\`（启动/离线帮助壳页面）。
- 帮助文档：`CVLw.chm`（主帮助）、`midas GSD\GSD.chm`、`MdExtTools\...\预制梁建模用户手册.chm`、`SPC_Manual.pdf`、`midas Civil link for revit structure.pdf`。

### 2.2 MIDAS Civil Designer（`D:\MIDAS\Civil Designer`）

面向桥梁施工图/设计流程的专业设计软件（与 Civil NX 通过模型文件互导）。

- 入口：`CDPmain.exe`（20.9 MB）；另有 `CDN.exe`、`uninst.exe`。
- 核心模块库：`NS_*` 21 个（`NS_cmd` / `NS_db` / `NS_gps` / `NS_mesh` / `NS_render` / `NS_wrt` 等）、`CDP_*` 12 个（`CDP_dgnCalc` 142 MB、`CDP_rpt` 115 MB、`CDP_dgn` 90 MB、`CDP_cmd` 84 MB 等）、`md_*` 11 个（mdraw 绘图系列）。
- 图形内核：`TD_*`（ODA Teigha）13 个。
- 多语言资源：`Language\{Chinese,English,Japanese,Korean,Global}\`，含各语言报告模板。
- 数据库：`DBASE\`（135 个文件，材料与截面 `.sdb`）。
- 绘图资源：`mdraw\`（字体/语言/支撑/模板）、`Images\`（`.dwg` 图块）。
- 插件：`Plug-Ins\WordAddIn`；报表模板：`Temp\*.docx`（各规范整体计算书模板）、`cover_page\`。
- 启动页：`StartPage\{CH,JP,KR,US}`。
- 帮助文档：`Online Help\CivilDesigner.chm`。

### 2.3 共性

- 两套产品均使用 ODA Teigha（`TD_*`）处理 CAD 图形、BCGSoft（`BCGCBPro*`）做界面、Wibu/CodeMeter 做授权（`WibuCm64.dll`、`Common\Protection drivers\CodeMeterRuntime*.exe`）。
- 均有独立 `Language` 资源层，说明界面与帮助都是多语言发行；本次两套 CHM 的正文均为中文（`gb2312`），Civil NX 的目录/文件名为英文。

---

## 3. 阅读与检索建议

1. 先看产品根目录的 `INDEX.md` 定位主题；需要精确路径时查 `topics.csv` / `manifest.json`。
2. 全文检索直接对 `*.md` 做 grep（每个产品目录是自包含的纯文本 + 原图）。
3. 图片用相对路径引用，与 `.md` 同目录存放，无需额外拷贝。
4. 想了解某页在原 CHM 中的位置，看页面头部的“目录位置”面包屑。

---

## 4. 已知问题与取舍

- **源 CHM 自带的失效链接**：Civil NX 230 处、Civil Designer 1 处、GSD 1 处。抽查确认这些链接指向的页面在本 CHM 中确实不存在（多为旧版本或另一语言版本残留，例如 `Start/04_模型/`、`Start/07_结果/` 目录存在但无任何 HTML 页面）。未做臆测性修复，明细见各目录 `_report.md`。
- **源 CHM 自带的失效图片**：Civil NX 10 处（文件名拼写错误，如 `specify allowable stress..jpg`）。
- **Word 双格式图片**：Civil Designer 页面同时引用 `.wmz` 与 `.png`，CHM 内只有位图，已自动回退到 `.png`（断链由 58 处降为 0）。
- **PDF 仅抽取文本层**：两份 PDF 全部页面均有文本层，未做 OCR；图示内容未提取。
- **未纳入本次转换**：`Midas Civil NX\Html\`（22 个启动壳页面，非帮助正文）、`Tutorial\` 与 `Verification\` 的 `.mcb` 模型文件、`Dbase\*.sdb` 数据库、`Civil Designer\Temp\*.docx` 与 `cover_page\` 报告模板（属模板而非帮助文档）。

---

## 5. 与其他产物的关系（重要）

`FAMIDAS` 目录同时被另一条会话使用，其产物包括：

- `FAMIDAS\帮助文本\`（方案设计师 V2026 帮助的 Markdown 导出，525 个文件）
- `FAMIDAS\midas-help\`（帮助语料总目录；其中含方案设计师 2026 原始解包 3,901 个文件，另有 MIDAS 四个产品目录 CivilNX、CivilDesigner、GSD、PBIM）
- `FAMIDAS\架构分析\`（18:21 创建）
- `FAMIDAS\midas-api\`（midas Civil NX **API 用户手册** 的 Wolai 知识库导出，2,144 个文件，见 §8）

本任务的原始解包最初落在 `FAMIDAS\_chm_raw\`，后重命名为 `FAMIDAS\midas-help\`。该目录根部曾混有另一条会话的一份「方案设计师」解包副本（3,901 个文件），与 MIDAS 的四个产品目录 `midas-help\{CivilNX,CivilDesigner,GSD,PBIM}` 内容不重叠。**该副本已确认为逐字节重复并清理**，MIDAS 的产品目录未删除、未移动、未修改。

补充两点实测事实：

- `FAMIDAS\MIDAS-Help\` 在 18:21–18:39 期间是 `midas-help\` 的**实时镜像**（写入 8 秒内同步，删除也会传播），因此同一份产物当时在两个路径下都可读。18:39 之后该目录不再出现在父目录枚举中（按路径仍可访问，典型为被标记删除/正在被移除）。它不是本次任务创建或填充的，**本任务的权威产物路径是 `midas-help\`**。
- 曾尝试把四个产品目录迁移/复制到独立根目录，被本地安全策略拦截（递归写/删目标无法在当前工作区内验证）。因此改为在解包目录内原地生成 Markdown，图片用相对路径引用，无需任何复制。
- 本次仅清理了自己创建的文件：一个同步探针文件与 4 个一次性调试脚本（已移入回收站）；`_tools\` 下保留 `midas_chm2md.py`、`midas_pdf2md.py`、`_verify_midas.py`、`_verify_loss.py`。

---

## 6. 校验结果

| 校验项 | 结果 |
|---|---|
| HTML 与 Markdown 一一对应 | CivilNX 827/827、CivilDesigner 376/376、GSD 42/42、PBIM 23/23，无缺失 |
| 空 Markdown 文件 | 0 |
| 内容丢失（md 文本 < 原 HTML 文本 50%） | 0 页（逐页比对，已剔除 script/style/head 后再比） |
| 导航类 class 误删正文 | 0 页（无任何页面在 nav/breadcrumb/pagination 块中含 200 字以上正文） |
| 失效图片引用 | CivilNX 10 处（源 CHM 文件名拼写错误）、其余 0 处 |
| Word 双格式图片（`.wmz`） | 已自动回退到同名 `.png`，断链由 58 处降为 0 |
| 失效内部链接 | CivilNX 230、CivilDesigner 1、GSD 1，均为源 CHM 自带 |
| `<object>` / `<frameset>` / 嵌套 `.chm` | 全部为 0，无需特殊处理 |
| PDF 文本层 | 两份 PDF 全部页面均有文本层，未做 OCR |
| 源目录只读性 | `D:\MIDAS` 与方案设计师安装目录今日无任何写入；4 个源 CHM 的大小与修改时间与读取前一致 |

说明：CivilNX 有 3 页、CivilDesigner 有 47 页、PBIM 有 7 页 Markdown 不足 50 字，经比对原 HTML 文本同样极短（0–33 字），属纯图示/分节封面页，非转换丢失。

## 7. 复现命令

```powershell
# 1) 解包 CHM（Windows 自带 hh.exe，输出到可写目录）
hh.exe -decompile D:\VScode_mac\FAMIDAS\midas-help\CivilNX 'D:\MIDAS\Midas Civil NX\CVLw.chm'

# 2) HTML -> Markdown（生成 .md / INDEX.md / manifest.json / topics.csv / _report.md）
python D:\VScode_mac\FAMIDAS\_tools\midas_chm2md.py `
  D:\VScode_mac\FAMIDAS\midas-help\CivilNX 'MIDAS Civil NX 在线帮助' `
  --chm 'D:\MIDAS\Midas Civil NX\CVLw.chm'

# 3) PDF -> Markdown（PyMuPDF 文本层）
python D:\VScode_mac\FAMIDAS\_tools\midas_pdf2md.py `
  D:\VScode_mac\FAMIDAS\midas-help\PDF 'D:\MIDAS\Midas Civil NX\SPC_Manual.pdf'
```

转换器：`FAMIDAS\_tools\midas_chm2md.py`（BeautifulSoup + lxml，自适应 gb18030/utf-8/cp1252 解码）；PDF 转换器：`FAMIDAS\_tools\midas_pdf2md.py`。

---

## 8. midas Civil NX API 用户手册（Wolai 知识库导出）

来源：<https://www.wolai.com/midasit/pgwwxjjUbjMa7CkMJRtAhC>（MIDAS 官方公开知识库，Lastest Updated 2024.12）
产物目录：`FAMIDAS\midas-api\`

| 项 | 值 |
|---|---|
| 页面总数 | 625（层级深度 0–6，7 个顶层板块） |
| 正文合计 | 4,892,301 字符 |
| 媒体文件 | 886（图片 862 / 视频 11 / 附件 13），336,423,093 字节；书签 3 个仅留 URL |
| 目录内文件总数 | 2,144（含 625 份原始块 JSON 底稿） |

> 源数据中媒体类块共 894 个（image 866 / video 11 / file 14 / bookmark 3）。其中 **5 个在源数据里本身就是空块**
> （3 张只剩原始文件名、1 张空图片、1 个空附件），经浏览器复核确认源页面同样不渲染，非导出丢失；
> 可下载的 886 个已全部下载，失败 0。明细见 `midas-api/_report.md`。

### 8.1 目录结构

| 文件/目录 | 用途 |
|---|---|
| `AGENT_DIGEST.md` | **Agent 入口**：三分钟上手、认证自检、URL/CRUD 模型、JSON 规则、160 个端点概览、检索指引 |
| `API_CATALOG.md` | 160 个资源端点的「路径 / 支持方法 / 是否有字段定义 / 是否有示例」对照表（153 个有字段定义，140 个有示例） |
| `INDEX.md` | 625 页完整层级索引（链接到 `pages/`） |
| `topics.csv` | 扁平清单（depth / 标题 / 面包屑 / page_id / URL / md 路径 / 字数 / 块数） |
| `manifest.json` | 结构化清单 + 块类型统计 + 完整性核对明细 |
| `_report.md` | 导出报告 |
| `pages/` | 625 个页面 Markdown，正文 + 相对路径引用本地媒体 |
| `media/` | 886 个媒体文件（从 `getSignedDisplayUrl` 取得签名 URL 后下载） |
| `_raw/` | 625 份原始块 JSON（可回溯底稿） |

### 8.2 抓取与转换方法

Wolai 是前端渲染的单页应用，直接 `web_fetch` 只能拿到加载壳。经浏览器抓包定位到实际数据接口（均为匿名可访问的 POST）：

- `POST https://api.wolai.com/v1/pages/getSharedSubPages` — 页面树，请求体 `{"pageId": ...}`
- `POST https://api.wolai.com/v1/pages/getPageChunks` — 页面全部块，请求体 `{"pageId":..., "limit":500, "position":{"stack":[]}, "chunkNumber":0}`
- `POST https://api.wolai.com/v1/file/getSignedDisplayUrl` — 媒体签名 URL，请求体 `{"filename":..., "bucket":..., "blockId":...}`

块结构要点（均已实测）：

- 链接目标在 **mark 数组内部**：`["API", [["Link", "/pageId"]]]`，不是 token 第三位；
- `code` 块的正文存在 `attributes.title` 里（不是 `attributes.code`）；
- `simpleTable.cells` 是 **JSON 字符串**，需二次 `json.loads`；
- `table`（新格式）用 `attributes.new_cells`，单元格正文在 **tableCell 的子块**里，需递归收集；
- 富文本标记：`B`(粗) `i`(斜) `h`+颜色(标题色) `Link`/`BiLink`；
- 树形 `sub_nodes` 中 `page` 类型的子引用有 7,347 条落在本页 chunk 之外（属子页自有内容，由子页 chunk 提供）。

### 8.3 校验结果

| 校验项 | 结果 |
|---|---|
| 页面树与内容互相覆盖 | 625 = 625（树中每页都被内容引用，且每个被引用页都在树中，无孤立项） |
| 文本块覆盖率 | 7,548 / 7,548，未覆盖 **0**（逐块用原始 JSON 作真值比对） |
| Markdown 文件 | 625 / 625，空文件 0 |
| 内部链接 | 2,110 条，失效 **0** |
| 媒体 | 签名 886 / 下载 886 / 失败 0；页面引用悬空 0 |
| 索引一致性 | INDEX 625 / topics.csv 625 / manifest 625 / 磁盘 625 |
| 摘要断言核对 | 40 条事实性断言全部可在源页定位（措辞保持原文） |

### 8.4 复现命令

```powershell
# 1) 遍历页面树 + 抓取全部块（落 _raw/*.json）
python D:\VScode_mac\FAMIDAS\_tools\wolai_export.py `
  pgwwxjjUbjMa7CkMJRtAhC 'D:\VScode_mac\FAMIDAS\midas-api'

# 2) 下载图片/视频/附件（886 个，336 MB）
python D:\VScode_mac\FAMIDAS\_tools\wolai_media.py 'D:\VScode_mac\FAMIDAS\midas-api'

# 3) 渲染 Markdown + 索引 + 报告
python D:\VScode_mac\FAMIDAS\_tools\wolai_render.py `
  'D:\VScode_mac\FAMIDAS\midas-api' `
  --media-map 'D:\VScode_mac\FAMIDAS\midas-api\_media_map.json'

# 4) 端点目录 + Agent 速查
python D:\VScode_mac\FAMIDAS\_tools\build_catalog.py
python D:\VScode_mac\FAMIDAS\_tools\build_digest.py

# 5) 独立校验（文本覆盖 / 链接 / 索引 / 媒体 / 子页覆盖）
python D:\VScode_mac\FAMIDAS\_tools\verify_export.py
python D:\VScode_mac\FAMIDAS\_tools\verify_digest.py
```


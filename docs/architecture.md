# FAMIDAS 架构说明

方案迈大师 · 桥梁计算工作台的程序结构、模块职责与依赖规则。

本文是唯一的架构入口：新增模块前先读本文的分层规则，改动模块后同步更新
本文的模块表与 `docs/README.md` 的索引。

---

## 1. 这个程序是什么

一个**本机运行**的桥梁计算工作台。它读入方案设计师导出的工程数据，转换成
MIDAS Civil NX 可以执行的 API 请求，读取求解结果并按规范做验算，最后生成
计算书。

三条硬约束决定了其余所有设计：

1. **一切留在本机。** 数据不离开这台电脑；服务只监听回环地址，前端与后端
   同源。工程文件与运行结果都写在本地工作区。
2. **规范优先于便利。** 每一个数值都必须能追溯到规范条款；公式登记表
   （`core/formula.py`）把表达式、代入值、结果和条款号绑在一起。
3. **不猜测。** 缺少依据时程序返回「待补资料」，而不是给出一个看起来合理
   的数。

---

## 2. 仓库结构

```
FAMIDAS/
├── famidas/              后端包（唯一的导入根，见 §3）
├── frontend/             前端：React 19 + Vite 6 + TypeScript
│   ├── src/
│   └── dist/             构建产物，由 server.py 直接提供
├── tests/                pytest 测试
├── docs/                 设计文档与规范说明
│   └── prototype/        方案 B 的可点击原型（设计留档，非运行时）
├── examples/             示例工程
├── _tools/               逆向与数据提取脚本（不属于产品运行时）
├── help/ 帮助文本/ MIDAS知识总纲/ midas-help/ midas-api/
│                         文档语料与知识库（体积大，可由 _tools 重新提取）
├── output/ hydro_workspace/
│                         运行产物与工作区（可重新生成，不入库）
└── pyproject.toml        打包元数据与 pytest 配置
```

---

## 3. 导入根：只有一个

包位于仓库根的 `famidas/`，**所有导入一律写 `famidas.` 前缀**。

```python
from famidas.core.formula import Trace      # 正确
from backend.famidas.core.formula import Trace   # 错误：backend/ 已不存在
```

历史上 `backend/famidas/` 与仓库根 `famidas/` 两条路径并存，同一个文件会被
Python 加载成两个不同的模块对象：阶段类的基类来自一份拷贝，实现来自另一份
拷贝，`isinstance` 判断随即失效。`backend/` 目录已删除，这个状态不可能再
出现。`tests/test_import_root.py` 把这条不变量固定下来：

- 包可以从仓库根导入；
- `sys.modules` 中不存在同一模块的两个名字；
- `backend/` 目录不存在；
- 16 个水文阶段都能加载，且都是 `famidas.hydro.stage.Stage` 的子类。

---

## 4. 分层规则

依赖只能自上而下。**不允许反向依赖，也不允许跨层跳跃。**

```
        前端 (frontend/src)
             │  HTTP /api/*
             ▼
        接口层  famidas/server.py        ← 只有这一层处理 HTTP
             │
             ▼
        应用层  source → model → euro → verification → report
             │
             ▼
        领域层  assembly / ingest / solver / codes
             │
             ▼
        核  心  core/  units · formula · provenance · section_fibre
```

| 层 | 目录 | 职责 | 不得做 |
|---|---|---|---|
| 接口 | `famidas/server.py` | 路由、静态文件、请求体上限 | 放计算逻辑 |
| 应用 | `famidas/*.py`（根目录 23 个模块） | 组织一次完整业务：从读入到出报告 | 直接碰数据库或第三方库 |
| 领域 | `assembly/` `ingest/` `solver/` `codes/` | 桥梁工程的领域规则 | 依赖接口层 |
| 核心 | `core/` | 单位、公式登记、来源证据、截面纤维 | 依赖任何上层 |
| 扩展 | `hydro/` | 完整的水文子系统，按阶段编排 | 渗入结构计算的路径 |

`codes/` 是**规范的实现**，不是普通的工具函数：每一个函数对应一条规范
条款，函数名后注明条款号，参数与结果的单位在名字里写明。

---

## 5. 模块表

### 5.1 核心 `core/`（5 模块，891 行）

| 模块 | 职责 |
|---|---|
| `units.py` | 单位换算与数值校验。`finite` / `positive` 是所有进入验算内核的数值的唯一入口，`UnitError` 表示单位或数值不可接受 |
| `formula.py` | 公式登记表。`Formula` 携带表达式、条款与输入映射；`Trace` 记录一次计算的代入过程；`REGISTRY` / `get` / `by_standard` 是查询入口 |
| `provenance.py` | 来源证据。`Citation` 记录条款出处与是否已核实，`Evidence` 汇总一次验算的全部依据 |
| `section_fibre.py` | 截面纤维内核。`Section` / `SteelLayer` / `TendonLayer` 描述截面，`interaction_curve` / `utilisation` / `resisting_moment` 做应变协调分析 |

### 5.2 规范 `codes/`（8 模块，1029 行）

| 模块 | 覆盖范围 |
|---|---|
| `__init__.py` | 规范登记表。`resolve(standard, edition)` 返回规范包，`describe` 返回可读名称 |
| `eurocode/actions.py` | EN 1991 作用目录：ψ 与 γ 的唯一出处，MIDAS 荷载工况类型与车道几何 |
| `eurocode/g1.py` | EN 1992-1-1:2004（第一代）截面验算 |
| `eurocode/g2.py` | EN 1992-1-1:2023（第二代）截面验算：剪切、扭转、冲切 |
| `eurocode/foundation.py` | EN 1997-1 基础：单桩承载力、群桩折减与沉降、浅基础承载力；EN 1992-1-1 柱二阶效应 |
| `eurocode/__init__.py` | 两代欧标的注册表，`EDITIONS` 按版本号取包 |
| `aashto/__init__.py` | AASHTO LRFD 规则包 |
| `china/__init__.py` | JTG 3362-2018 规则包 |
| `bearings.py` | EN 1337 支座：刚度、剪切应变、转动限值、水平位移限值与服务性验算 |

`g2` 是当前基线；`g1` 保留是因为它是既有计算书所依据的一代，且本地有标准
原文可逐条核对。

### 5.3 应用层 `famidas/` 根目录（23 模块，4976 行）

| 模块 | 职责 |
|---|---|
| `server.py` | HTTP 服务。`Handler` 处理 `/api/*`，`Application` 持有工作区与 MIDAS 连接；`static()` 提供 `frontend/dist` |
| `source.py` | 把各类源文件读成统一的工程结构 |
| `model.py` | 工程结构 → 离散模型（节点、单元、截面、支座、连接） |
| `euro.py` | 规范求解入口。产出 `load_cases` / `combinations` / `checks` / `coverage` |
| `verification.py` | 从 MIDAS 结果表提取控制截面内力并逐项验算 |
| `section_checks.py` | 需要完整截面的验算：压弯包络、抗剪、冲切 |
| `report.py` `latex_report.py` | HTML 与 LaTeX/PDF 计算书 |
| `benchmark.py` | 三弯矩方程独立对算，用于核对 MIDAS 结果 |
| `midas.py` `midas_io.py` `midas_geometry.py` `midas_loads.py` | MIDAS API 交互：请求构造、回读、几何比对、荷载表 |
| `designer_directory.py` `drawing_geometry.py` `bridge_doctor.py` `geometry.py` | 方案设计师工程与图纸读取 |
| `project_codes.py` | 规范版本与出处 |
| `systems.py` | 结构体系识别：按方案设计师构件体系判定上部结构、桥墩、桥台与基础，并给出支座布置方案 |
| `survey.py` `section_export.py` | 放样表与截面 DXF 导出 |
| `workspace.py` | 本地工作区：项目登记、运行记录、样例 |

### 5.4 领域层（12 模块，1826 行）

- `assembly/`：把各构件导出合成为整桥模型，统一坐标并建立支座连接
  （`bridge.py` `project.py`）
- `ingest/`：材料解析、工作平面、方案设计师操作记录
  （`materials.py` `workplane.py` `designer_actions.py`）
- `solver/`：荷载表、组合生成、整桥 MIDAS 请求计划
  （`bridge_loads.py` `combinations.py` `bridge_run.py` `midas_bridge.py`
  `midas_actions.py`）

### 5.5 水文 `hydro/`（42 模块，11342 行）

独立子系统，按阶段编排，产物是 LaTeX 水文报告。

| 分组 | 阶段 | 内容 |
|---|---|---|
| `hydro/` | — | 流水线、契约、环境探测、存储、布局、数值 |
| `hydro/gis/` | S00–S05 | QGIS 侧：DEM、流域划分、出口、特征 |
| `hydro/hms/` | S06–S10 | HEC-HMS 侧：参数、降雨、工程、求解、DSS 提取 |
| `hydro/report/` | S11–S15 | 汇总、图件、排版、校验、发布 |

阶段之间只通过 `hydro/layout.py` 的 `STAGES` 和磁盘产物通信；阶段实现由
`hydro/pipeline.py` 按包相对导入加载，因此无论服务从哪里启动，加载到的都
是同一组类。

### 5.6 运行时脚本（不参与 Python 导入）

| 目录 | 解释器 | 说明 |
|---|---|---|
| `hydro/gis/scripts/` | QGIS 自带 Python 3 | 在 QGIS 运行时内执行，通过 JSON 参数文件与后端通信 |
| `hydro/hms/jython/` | HEC-HMS 自带 Jython 2.7 | **Python 2 代码**，由 HMS 执行；`print` 语句是语法的一部分，不可改成 Python 3 |

这两个目录不参与常规导入，也不应被 Python 3 工具链格式化。

---

## 6. 前端结构

```
frontend/src/
├── main.tsx              应用外壳：路由、数据获取、页面分发
├── domain.ts             接口类型与 API 客户端
├── WorkbenchPages.tsx    项目总览、导入、模型、荷载、连接、计算书
├── ModelView.tsx         模型预览（轴测/立面、截面图、支座）
├── components/
│   ├── Shell.tsx         导航栏、面包屑、连接状态
│   ├── ui.tsx            共享构件：卡片、状态标签、表格、页签、公式推导
│   ├── BridgePage.tsx    全桥建模：构件组成、坐标统一、支座刚度
│   └── ChecksPage.tsx    验算结果：结论、明细、公式推导、覆盖范围
├── hydro/                水文页面与其领域类型
└── styles/               样式分层：tokens → base → layout → components → workbench → hydro
```

约定：

- 类型与 API 客户端只写在 `domain.ts`；页面不直接 `fetch`。
- 状态标签只有五种：`ok` `warn` `fail` `info` `idle`。后端的各种措辞由
  `verdictOf()` 统一映射，页面不再各自判断。
- 配色、字号、间距只用 `styles/tokens.css` 里的变量，不写字面色值。
- 公式推导由 `ui.tsx` 的 `Trace` 组件渲染，数据来自后端 `check.trace`。

---

## 7. 开发与验证

```bash
# 安装依赖（前端）
cd frontend && npm install

# 构建前端（后端直接提供 frontend/dist，改前端后必须重建）
cd frontend && npm run build

# 运行测试
python -m pytest tests -q

# 启动工作台
python -m famidas.server --port 8765 --open
```

测试约定：

- 测试文件与被测模块同名：`tests/test_core.py` ↔ `core/`。
- 规范条款的测试要写明条款号与该条款给出的值。
- 不测实现细节，只测可观察的行为。

---

## 8. 改动本文的规则

- 新增或删除模块 → 同步更新 §5 的模块表。
- 新增一层依赖 → 先在 §4 说明理由。
- 发现规范实现的缺陷 → 在 `docs/规范规则与验算.md` 记录依据与修正。

---

## 9. 已知边界

以下内容**不在**当前实现范围内，需要时另作设计：

- MIDAS 侧只有 `/pm` 端点返回 φPn–φMn 包络，没有设计结果表或 docx 端点。
- 组合数上限 4096。
- 移动荷载包络走 `ope` 接口，跨车位极值不同源，相对挠度不能直接比较。
- 施工阶段与预应力损失未实现：MIDAS 有 `STAG` / `STCT` 端点，程序尚未发布。
- 承台、桩基与土的相互作用未建模：下部结构目前以固定边界代替，桩基承载力与沉降按 EN 1997-1 单独验算，不回写模型。
- 支座竖向压缩应变的限值、支座型号的试验参数、车道横向分配系数仍须由项目或厂家提供。

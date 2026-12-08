# 水文分析模块设计（DEM → 流域 → HEC-HMS 4.14 → DSS → LaTeX）

> 版本：1.0｜日期：2026-12-06｜状态：已评审，进入实施
> 依据：《Foča–Hum：原始 DEM → QGIS → HEC-HMS 完整操作指南 Rev.1》《Foča–Hum：QGIS 处理 DEM → HEC-HMS 自动分析 → LaTeX 水文报告（自动化操作手册）》
> 目标：只输入 **高精度 DEM + 桥梁坐标 + 必要水文数据**，产出可追溯的流域/水文数据与 LaTeX 报告；融入 FAMIDAS 工作台，作为独立模块。

---

## 1. 目标与边界

### 1.1 要做成什么

| 项 | 内容 |
|---|---|
| 最小输入 | ① DEM（一个或多个 GeoTIFF 分块，本机路径）② 桥位坐标表（CSV/SHP/GPKG，含 ID 与坐标）③ 必要水文数据（设计降雨依据、CN 依据、Lag 依据、时间控制） |
| 自动产出 | 地形与水文栅格、逐桥汇水区、最长流路、地形参数表、HMS 工程与计算结果、规范化时序、统计与包络、图件、LaTeX 报告 PDF、全链路清单与 QA |
| 使用方式 | 在现有工作台新增「水文分析」模块：新建/打开水文项目 → 填输入 → 分阶段执行（可断点续跑）→ 查看检查结果 → 导出报告 |
| 不做 | 不替代人工工程判断：出口核定、CN/Lag 采用依据、控制历时结论仍需人工确认（系统给候选与检查，不给"已率定"结论） |

### 1.2 「必要的水文数据」的准确定义

DEM 只能给出地形与几何。系统**不会**从 DEM 推断 CN、Lag、设计雨量。必须由用户给出（每项都要记录来源）：

| 数据 | 可接受形式 | 说明 |
|---|---|---|
| 设计降雨 | 公式 `P(T,D)=a·T^b·D^c·factor`，或直接给每个 T×D 的总雨量 | 公式参数与增量系数只乘一次；显式记录 `rain_policy` |
| 产流参数 | 统一 CN 值 / 逐桥 CN 表 / 土地覆盖+水文土壤组图层（CN 查表） | 统一值必须写来源；图层方式需提供查表 |
| 汇流参数 | 逐桥 Lag（min）表，或「Tc 公式 + Lag=0.6·Tc」并注明 Tc 方法 | 公式推导值标记为 `derived_uncalibrated`，不得称为率定值 |
| PRF / 基流 | 数值 / 方法 | 历史基线 PRF=484、基流 None 属项目假设，不作为通用默认 |
| 时间控制 | 起始时刻、计算窗口、计算步长、雨量步长 | 雨量步长与计算步长可不同 |

---

## 2. 事实基线（本机实测，2026-12-06）

| 事实 | 实测值 | 对设计的影响 |
|---|---|---|
| QGIS | `D:\Program Files\QGIS 4.2.3`，Python 3.12.14，GDAL 3.13.3，PROJ 9.8.1，**GRASS 8.5** | 手册写的 `grass7:` 不适用；实际提供者为 `grass:`，算法 ID 运行时发现，不写死 |
| GRASS 可用模块 | `grass:r.watershed`、`grass:r.water.outlet`、`grass:r.stream.extract`、`grass:r.thin`、`grass:r.to.vect`、`grass:r.fill.dir`、`grass:r.mapcalc.simple` | **`grass:r.accumulate` 不存在** → 最长流路不能依赖该附加模块 |
| QGIS 入口 | `bin\qgis_process-qgis.bat`、`bin\python-qgis.bat`、`bin\grass85.bat` | 必须在 QGIS 环境下运行；不要设置 `QT_QPA_PLATFORM=offscreen`（会导致进程异常退出） |
| HEC-HMS | `D:\Program Files\HEC\HEC-HMS\4.14`，入口 `HEC-HMS.cmd`（安装根目录，非 bin），自带 JRE 与 `jython-standalone-2.7.2.jar` | 脚本用 `-script`；Jython 2.7 语法（无 f-string/pathlib） |
| HMS 源码 | 安装目录内**无任何源码**（0 个 `.java/.py/.c/.cpp`、0 个 sources jar） | 见 §3 |
| HMS 示例 | `samples.zip` 含 castro / river_bend / tenk / tifton 四个完整示例工程（`.hms/.basin/.met/.control/.run/.gage/.dss`） | 作为 4.14 文件格式的权威参考（"锁定真实模板"） |
| DSS 工具 | 未安装 HEC-DSSVue；`hecdss` pip 包未安装 | DSS 读写统一走 **HMS 自带 Jython 的 `hec.heclib.dss.HecDss`**，无需额外安装 |
| LaTeX | `D:\texlive\2024`（xelatex、latexmk 在 PATH） | 报告用 latexmk -xelatex |
| 后端 | `backend/famidas`（标准库 HTTP 服务，SQLite 工作区），POST 体上限 **32 MiB**，`allow_nan=False` | DEM 走**本机路径接入**，不上传 |
| 前端 | `frontend`（React 19 + Vite 6 + TS），`/api` 代理到 `127.0.0.1:8765` | 新增页面沿用 hash 路由与现有组件风格 |
| 后端 Python | 3.13.2，已有 numpy / pandas / matplotlib / jinja2 / PyMuPDF / shapely；**无 GDAL/rasterio** | 栅格/矢量计算全部放进 QGIS Python；后端只做编排、校验、统计、出图与排版 |

---

## 3. 「充分吸收开源实现」的准确含义（必须向使用者讲清）

| 软件 | 许可与性质 | 本模块的复用方式 |
|---|---|---|
| QGIS / GRASS GIS / GDAL / PROJ / GEOS | 开源（GPL / MIT / LGPL） | **直接调用其实现**：PyQGIS `processing.run()` 执行 GRASS 与 GDAL 算法、GDAL/OGR 读写、QGIS 布局出图。不重写流向、汇流累积、河网、流域划分、坡度、矢量化等任何算法 |
| HEC-HMS 4.14 | **不是开源软件**。USACE 免费软件，`hms.TCU.txt` 明确禁止修改、反编译、反汇编、逆向；安装包不含源码 | **不能吸收源代码**。复用其官方扩展点：① 自带 Jython 脚本接口（`hms.model.Project.open/computeRun/close`、`hms.JythonHms`、`Hms.shutdownEngine`）② 版本锁定的组件文件格式（以 `samples.zip` 与实测工程为准）③ 自带求解器（SCS CN、SCS UH、Specified Hyetograph 等）④ 自带 DSS 库（`hec.heclib.dss.HecDss`） |
| HEC-DSS | USACE 免费软件 | 通过 HMS 自带 Jython 读写，不引入第三方封装 |

结论：**"最高程度复用"= 让 QGIS/GRASS 与 HEC-HMS 各自做它们最擅长且已被验证的事，本模块只做编排、契约、检查与排版。** 本模块自身新增的算法只有一处：最长流路的 D8 追踪（因为 `r.accumulate` 在本机不存在），实现见 §5 的 S05，并要求与汇流累积交叉校验。

---

## 4. 架构

### 4.1 三个隔离运行时 + 一个编排器

```
┌─────────────────────────── 后端 CPython 3.13（编排 / 契约 / 校验 / 排版）──────────────────────────┐
│  hydro/contracts  layout  envprobe  stage  pipeline  store  api                                  │
│  report/（数值核验、统计、matplotlib 图件、Jinja2→LaTeX→latexmk）                                  │
└───────┬───────────────────────────────┬───────────────────────────────────────┬───────────────────┘
        │ python-qgis.bat script.py     │ HEC-HMS.cmd -script script.py         │ latexmk -xelatex
        ▼                               ▼                                       ▼
┌─ QGIS Python 3.12 ─────────┐  ┌─ HEC-HMS 4.14 Jython 2.7 ──────────┐  ┌─ TeX Live 2024 ─┐
│ PyQGIS + processing        │  │ hms.model.Project / JythonHms      │  │ xelatex/latexmk │
│ GRASS 8.5 / GDAL 3.13 /    │  │ hec.heclib.dss.HecDss（读写 DSS）   │  │                 │
│ numpy（栅格后处理）         │  │ 求解器（SCS CN / SCS UH / 雨型）    │  │                 │
└────────────────────────────┘  └────────────────────────────────────┘  └─────────────────┘
```

- 进程边界即隔离边界：任何 GIS 崩溃、HMS 崩溃、TeX 崩溃都只影响单个阶段，可单独重跑。
- 跨进程只传**文件 + JSON/CSV 契约**，不共享内存、不共享解释器。
- 后端不 import 任何 GIS/HMS 库；QGIS/HMS 脚本不 import 后端包（通过参数文件与输出契约通信）。

### 4.2 模块划分（`backend/famidas/hydro/`）

```
hydro/
  __init__.py
  contracts.py      # 数据契约：项目配置、桥位表、参数表、工况表、清单、证据状态、校验
  layout.py         # 运行目录布局与路径助手（runs/<run_id>/NN_stage/…）
  envprobe.py       # 本机工具发现与能力检查（QGIS/GRASS/HMS/TeX/字体），结果缓存
  stage.py          # Stage 基类：plan/run/verify、清单写入、检查项、缓存键
  pipeline.py       # 编排器：模式、依赖图、断点续跑、失效传播、状态机
  store.py          # 水文项目与运行的 SQLite 存储（独立库文件，不污染现有 workspace.sqlite3）
  api.py            # HTTP 路由处理（由 server.py 转发，不改动现有路由语义）
  gis/              # QGIS 侧：runner + S00–S05 阶段 + PyQGIS 脚本（scripts/*.py）
  hms/              # HMS 侧：模板 + 工程生成 + Jython 脚本 + S06–S10 阶段
  report/           # 报告侧：S11–S15 阶段 + Jinja2 模板 + 图件
tests/test_hydro_*.py
frontend/src/hydro/  # 水文模块页面（HydroPages.tsx、hydroDomain.ts）
```

### 4.3 数据流（阶段依赖）

```
S00 资料登记 ─► S01 地形准备 ─► S02 流向/累积 ─► S03 出口核定 ─► S04 逐桥流域 ─► S05 地形特征
                                                                        │
S07 降雨工况 ─► S08 HMS 工程生成 ─► S09 HMS 计算 ─► S10 DSS 取数 ───────┤
                                                                        ▼
                        S06 参数采用 ─► S08 …            S11 数值核验 ─► S12 统计/表格
                                                                        ▼
                                              S13 图件/地图 ─► S14 LaTeX 编译 ─► S15 验收归档
```

---

## 5. 阶段表（每阶段的运行时光、接口、输出、检查与人工闸门）

编号沿用自动化手册的 S00–S15，便于与手册逐条对照。

| 阶段 | 运行时 | 主要接口/算法 | 关键输出 | 自动检查 | 人工闸门 |
|---|---|---|---|---|---|
| **S00 资料登记** | 后端 | 文件哈希、`gdalinfo -json`（经 QGIS 环境） | `inventory.json`、`data_register.csv` | 文件存在、哈希、DEM 为单波段数值高程、CRS/像元/NoData 可读、桥位表字段完整 | 缺失项确认（缺测、坐标不明） |
| **S01 地形准备** | QGIS | `gdal:buildvirtualraster`/`gdal:merge`、`gdal:warpreproject`、`gdal:fillnodata`（仅小空洞） | `dem_actual.tif`、`dem_hydro.tif`、`grid_manifest.json`、hillshade/等高线 | 目标 CRS 一致、网格原点/dx/dy 记录、外部 NoData 明确、覆盖包含全部桥位上游、**实际地形与水文地形分开保存** | 是否做水文地形修正（桥面/路堤/洼地）需依据 |
| **S02 流向/累积** | QGIS | `grass:r.watershed`（显式 `-s` 单流向 D8） | `flowdir_d8.tif`、`flowacc_d8.tif`、可选 `stream.tif`、算法日志 | 方向编码为 GRASS 1–8、累积非负或负值已解释、网格与 DEM 一致、整幅只算一次 | 负累积/边缘进水是否扩范围重算 |
| **S03 出口核定** | QGIS | 河网（`grass:r.stream.extract` 或 r.watershed stream）+ 出口吸附（自动结果只是**候选提案**：取搜索半径内最近的河网像元并记录全部候选的累积与距离） | `outlets.csv`（原点 + 计算点 + 偏移 + 理由）、核对图 | 每桥唯一 ID、吸附点落在目标水系像元、偏移量记录、**不跨汇流口/不吸到主河** | **必须人工核定**：出口代表支沟还是主河断面。手册的真实规则是「计算点置于正确沟道的高累积像元、同一沟内上下游连通」（B:533–534），吸附半径只是搜索范围、不是合格标准（B:537） |
| **S04 逐桥流域** | QGIS | `grass:r.water.outlet`（逐点循环）→ `gdal:polygonize` → 提取 DN=1 → dissolve | `basins.gpkg`、`subbasin_hms.shp`（字段 ≤10 字符） | 流域非空、未触边、像元面积与矢量面积一致、多部件有记录、SHP 配套文件齐全、**逐对流域叠加核查是否重叠**（重叠 → `needs_review`，嵌套流域在 HMS 里按独立子流域建模会重复计流量） | 面积与历史差异的解释 |
| **S05 地形特征** | QGIS | 面积（平面/椭球双口径）、**最长流路（本模块 D8 追踪，见下）**、端点高程、路径纵坡、`gdal:slope` 百分坡度 + 分区统计 | `gis_parameters.csv`、`longest_path.gpkg` | 路径连续且终点为出口、`Zup>Zout`、长度与累积距离一致、坡度单位明确（m/m 与 %） | 路径异常（如历史 M5/M12）需复核 |
| **S06 参数采用** | 后端 | 合并 GIS 几何参数 + 用户水文参数 → 采用表 | `parameters.csv`（含来源与状态） | 每桥每参数有来源；未知留空不填 0；GIS 几何参数**不得**覆盖采用参数 | **必须人工确认**：CN/Ia/Lag/PRF/基流采用值 |
| **S07 降雨工况** | 后端 + HMS Jython | 公式/显式雨量 → 增量序列 CSV → `HecDss` 写入输入 DSS | `rain_<scenario>.csv`、`rain_<scenario>.dss`、读回校验 | 区间数、总雨量、时标为区间末（PER-CUM）、无重复/缺失/负值、写入后读回一致 | 增量系数是否已含、历时范围是否适用 |
| **S08 工程生成** | 后端 | 按 4.14 格式生成 `.hms/.basin/.met/.control/.run/.gage`（模板来自 samples.zip 与实测工程） | 工程目录、`hms_parameter_diff.csv` | 元素名唯一、Run 引用正确、Gage/Met/Control 映射正确、**生成后回读逐字段比对** | 首次生成或模板变化需在 HMS 界面复核 |
| **S09 HMS 计算** | HMS Jython | `Project.open` → `computeRun` → `close` → `Hms.shutdownEngine`（逐工况顺序执行） | 输出 DSS、`hms_console.log`、退出码 | 日志无失败/缺数据、输出 DSS 为本次产物、每桥每工况有 FLOW | — |
| **S10 DSS 取数** | HMS Jython | `HecDss.get(pathname, True)` + `HecTime` → 原始 CSV | `flow_<bridge>_raw.csv`、`dss_catalog.csv` | pathname 精确匹配（选到 0 条或多条即失败）、类型/单位/间隔/时窗正确、缺测识别 | — |
| **S11 数值核验** | 后端 | 峰值/峰时/洪量（INST-VAL 梯形积分，秒）、水量平衡 `P≈Loss+Pe`、`V≈1000·A·Pe`、尾流、负值 | `qa_results.json`、`scenario_statistics.csv` | 结构/一致性/数值/复现四层检查；失败不得用旧结果替代 | 异常项处置 |
| **S12 统计/表格** | 后端 | 案例统计、历时包络、面积三列审计 | `scenario_statistics.csv`、`bridge_envelopes.csv`、报告用表数据 | 键唯一、证据状态完整、`peak_only` 不填峰时/洪量 | 控制历时结论 |
| **S13 图件/地图** | 后端 + QGIS | matplotlib 矢量 PDF；QGIS 布局导出流域图 | `figures/*.pdf`、地图 | 不平滑、不截峰、缺案例不画零 | — |
| **S14 LaTeX 编译** | 后端 + TeX | Jinja2（`StrictUndefined`）→ `latexmk -xelatex` | `report.tex`、`report.pdf`、编译日志 | 无未替换占位、无未定义引用、无缺字、图表引用存在 | 首次需人工通读 |
| **S15 验收归档** | 后端 | 生成发布清单与哈希 | `release_manifest.json` | 清单覆盖输入/配方/组件/日志/数据/图表/PDF 哈希；QA 的 PDF 哈希与交付一致 | 发布确认 |

### 5.1 最长流路（S05）的实现约定

因为本机没有 `grass:r.accumulate`，S05 用本模块自带的 D8 追踪（在 QGIS Python 中执行，numpy 实现）：

1. 读同源 `flowdir_d8.tif`（GRASS 编码 1=NE,2=N,3=NW,4=W,5=SW,6=S,7=SE,8=E）与 `flowacc_d8.tif`。
2. 以出口像元为终点，在其上游像元集合上做**最长路径动态规划**（按拓扑序从上游到下游累加路径长度，8 邻接对角步长按 `√2·dx` 计），得到与出口水力连通的最远上游像元及完整路径。
3. 路径转线、长度用 `length($geometry)`，端点采样 DEM 得 `Zup/Zout`，纵坡 `(Zup−Zout)/L`（m/m），另算 10–85% 区间坡度。
4. **交叉校验**：路径长度应与「出口累积像元数×像元面积」对应的面积自洽（面积一致），且路径上每一步的流向与 drainage 一致；若不一致则标记失败。

若日后 `r.accumulate` 可用（`grass:g.extension.manage` 安装），S05 优先使用它，并把本模块追踪结果作为对照；两者不一致时以人工复核为准并记录。

### 5.2 GRASS 累积的边界效应（实测，2026-12-06，合成 DEM 500×500，5 m）

`grass:r.watershed`（`-s` 单流向 + `-a` 正累积，单次运行）写出的**累积栅格不传播 DEM 最外一圈像元的贡献**：

- 按 `flowdir_d8.tif` 重算的 D8 树无环（250 000 像元全部处理），但有 76 938 个像元（30.8%）自算累积 **大于** GRASS 累积，且从不为小；
- 差值只在 1 984 个像元上「注入」，而它们**全部位于距 DEM 边界 0–1 格**；
- 机理示例：像元 `(1,1)` 的三个子像元 `(0,0)/(0,1)/(1,0)` 物理上都比它高、确实流向它，但 GRASS 给 `(1,1)` 的累积仍是 1（自算为 4）；
- 两个域出口像元被 GRASS 自己用**负流向**标记为「累积可能低估」，与该机理一致。

因此：

1. **面积口径不受影响**：HMS 输入面积取 S04 的 `area_geometry_km2`（`r.water.outlet` 流域含边界像元，与自算树一致，实测两者相差 < 2%）；S05 的 `area_from_cells_km2` 用自算树作交叉核对。
2. **S05 的交叉校验必须按成因分类**，不能一律判失败：
   - 差额能被边界圈解释（`boundary_cells > 0` 且 `acc_deficit ≤ boundary_cells` + 容差）→ `path_status = "suspicious"`（warn），理由写明「GRASS 累积不传播最外圈像元」并给出 `boundary_cells` / `acc_deficit`；
   - 差额无法由边界圈解释，或出现流向不一致、`Zup ≤ Zout`、路径起点不是源点等硬错误 → 保持 `failed`。
3. S02 的 `drainage_log.json` 在 `accumulation_convention` 中记录该实测行为（不改算法参数）。
4. 河网阈值与出口吸附用的「高累积像元」同样受此影响：紧贴 DEM 边界的像元累积被低估，不会成为河网像元，属可接受的边界效应。

### 5.3 HEC-HMS 4.14 的损失法写法（实测，2026-12-06）

手册要求子流域损失法用 **SCS Curve Number**（Rev1 指南第 1001 行；自动化手册第 961 行「Loss Method | SCS Curve Number | 不能误选 Gridded SCS CN」，963 行 Ia=0.2S≈17.848649 mm）。HEC-HMS 4.14 工程文件里该方法的**固定取值是 `LossRate: SCS`**：

```
     LossRate: SCS
     Percent Impervious Area: 0
     Curve Number: 74
     Initial Abstraction: 17.8486
```

- HMS 自己的运行日志把同一个方法称作 `SCS Curve Number loss method`；键名写成 `Loss Rate: SCS`（带空格）同样被接受，HMS 会规范化成 `LossRate: SCS`。三个参数键在 HMS 重写 `.basin` 时原样保留。
- **数值校核**（CN=74 → S=89.2432 mm，Ia=17.8486 mm）：降雨 71.0496 mm 时 HMS 输出 `PRECIP-EXCESS-CUM` = 19.8696 mm、`PRECIP-LOSS-CUM` = 51.1800 mm；降雨 160.5538 mm 时为 87.7984 mm 与 72.7554 mm。与 SCS 公式 Pe=(P−Ia)²/(P−Ia+S) 的独立手算值（19.870 mm / 87.80 mm）相差 < 0.01 mm。
- **阳性对照**：同一探测流程里 `Green and Ampt`、`Smith Parlange` 被接受，`Merriam`、`Holtan` 被拒绝（4.14 没有这两个方法）。说明探测能识别「官方示例工程里没有」的方法，否定结论不是探测盲区。
- **被拒绝的写法**（HMS 重写成 `LossRate: None` 并报 `WARNING 45232: no loss method is selected`）：`Curve Number`、`SCS Curve Number`、`Curve Number (SCS)`、`NRCS`、`NRCS Curve Number`、`CurveNumber`、`SCS CN`、`Curve Number Loss`、`SCS Loss`、`SCS Curve Number Loss`、`Curve Number Method`、`Deficit and Constant`、`Initial and Constant`。
- **不能用 `Deficit Constant` 代替曲线数法**：该方法（`Percolation Rate: 0`）给出的是 **Pe = P − Ia**，与 SCS 曲线数法不同。早期实现曾用它代替，导致 30 min 工况产流偏大 167.75%、180 min 偏大 62.54%（S11 的 `volume_vs_area_pe` 捕获了这一点）；现已改回 `LossRate: SCS`，S08 的检查断言采用的方法本身而不是某个替代方法。
- **PRF 无法交给 HMS**：4.14 的 SCS 单位线图没有 `Peak Discharge Factor` 键（写入会被丢弃），`hms_parameter_diff.csv` 以 `status=not_applicable` 如实记录。

---

## 6. 数据契约（跨阶段、跨进程的唯一约定）

所有契约都在 `hydro/contracts.py` 中定义并校验；阶段之间只认这些文件。

### 6.1 项目配置 `project.json`

```json
{
  "schema_version": "1.0",
  "project_id": "foca_hum",
  "name": "Foča–Hum 桥位水文",
  "crs": "EPSG:32633",
  "dem_inputs": ["D:/FOCA_Hydrology/00_Source/dem_01.tif"],
  "bridges_file": "D:/FOCA_Hydrology/00_Source/bridges.csv",
  "hydro": {
    "rainfall": {"mode": "formula", "formula": {"a": 5.818, "b_T": 0.177, "b_D": 0.455, "factor": 1.15},
                 "return_periods": [100, 500], "durations_min": [30, 60, 180, 360],
                 "dt_min": 5, "pattern": "uniform", "rain_policy": "formula_full_precision"},
    "loss": {"method": "SCS_CN", "cn_mode": "uniform", "cn": 74, "cn_source": "历史基线（Rev.0）",
             "ia": "auto_0.2S", "impervious_pct": 0},
    "transform": {"method": "SCS_UH", "lag_mode": "table", "prf": 484},
    "baseflow": {"method": "none"},
    "control": {"start": "2000-01-01T00:00:00", "duration_h": 36, "dt_min": 1}
  },
  "options": {"stream_threshold_km2": 0.02, "working_resolution_m": null,
              "outlet_snap_max_m": 50, "temp_dir": null}
}
```

### 6.2 桥位表 `bridges.csv`

```csv
bridge_id,hms_name,x,y,crs,active,outlet_role,river,chainage,x_snap,y_snap,review_status,reason
```

- `outlet_role`：`tributary`（支沟上游来水）或 `main`（主河断面总来水）。
- `x_snap/y_snap` 非空时表示**人工已核定出口**，S03 不再自动吸附（但仍记录偏移与检查）。

### 6.3 采用参数表 `parameters.csv`

```csv
bridge_id,hms_name,area_geometry_km2,area_hms_input_km2,area_basis,longest_path_m,path_status,
z_up_m,z_out_m,path_slope_m_m,basin_slope_pct,z_min_m,z_mean_m,z_max_m,
cn,ia_mm,impervious_pct,lag_min,prf,baseflow,parameter_source,review_status
```

规则：未知留空（不填 0）；`parameter_source` 取值 `gis_derived | user_input | inherited | derived_uncalibrated | pending`；`review_status` 取值 `pending | checked | needs_fix`。

### 6.4 工况表 `scenarios.csv`

```csv
scenario_id,T_year,D_min,rain_pattern,rain_total_mm,rain_policy,dt_rain_min,dt_compute_min,
start,end,basin_name,met_name,control_name,gage_name,run_name,evidence_status
```

### 6.5 阶段清单 `stage_manifest.json`（每阶段一份）

```json
{
  "stage": "S02_drainage", "run_id": "…", "started": "…", "ended": "…",
  "tool_versions": {"qgis": "4.2.3", "grass": "8.5", "gdal": "3.13.3"},
  "inputs": [{"path": "…", "sha256": "…"}],
  "params": {"…": "…"},
  "outputs": [{"path": "…", "sha256": "…", "bytes": 0}],
  "exit_code": 0, "logs": ["…"],
  "checks": [{"id": "flowdir_encoding", "status": "pass", "detail": "…"}],
  "cache_key": "…", "reused": false
}
```

`checks[].status` ∈ `pass | warn | fail | needs_review`。

### 6.6 规范化时序与统计

- 长表 `series.csv`：`run_id,scenario_id,bridge_id,datetime,elapsed_min,Q_m3s,units,data_type,source_file_sha256,pathname`
- 统计 `scenario_statistics.csv`：`run_id,scenario_id,parameter_set_id,T_year,D_min,rain_pattern,rain_policy,compute_dt_min,control_name,start,end,bridge_id,Qpeak_m3s,t_peak_min,V_m3,rain_mm,excess_mm,area_hms_input_km2,evidence_status,source_file_sha256`
- 证据状态 `evidence_status` ∈ `complete | peak_only | failed | not_run`（`not_run` ≠ 零流量；`peak_only` 的峰时与洪量必须为空）。

### 6.7 失效传播（改动后从哪里重算）

| 改动 | 失效阶段 |
|---|---|
| DEM / CRS / 网格 / 范围 / 水文地形修正 | S00–S05 全部，及依赖它们的 S06、S08–S15 |
| 出口位置 | S03–S05（该桥）、S06、S08–S15 |
| 河网阈值 | S03（河网与出口核对）；若出口不变则 S04 不失效 |
| CN / Ia / Lag / PRF / 基流 | S06、S08–S15 |
| 雨量 / 历时 / 雨型 / T | S07–S15 |
| 计算步长 / 时窗 | S08–S15 |
| 仅版式 / 小数位 / 文案 | S12–S15 |

---

## 7. 运行目录布局

```
<hydro_root>/                       # 默认 D:\VScode_mac\FAMIDAS\hydro_workspace，可用 FAMIDAS_HYDRO_DIR 覆盖
  hydro.sqlite3                     # 水文项目与运行记录
  projects/<project_id>/project.json
  runs/<run_id>/
    00_inventory/  01_terrain/  02_drainage/  03_outlets/  04_basins/  05_characteristics/
    06_parameters/ 07_rainfall/ 08_hms/ 09_results/ 10_data/ 11_qa/ 12_report/
    logs/  stage_manifests/
  _smoke/                           # 合成数据冒烟测试工作区
```

每个阶段只写自己的目录；跨阶段只读上游产物。旧运行目录永不覆盖，重跑产生新 `run_id`。

---

## 8. UI 集成

- 后端：新增 `/api/hydro/...` 路由，由 `hydro/api.py` 处理，`server.py` 仅做一次转发（不改动现有路由与语义）。
- 入口：侧栏新增「水文分析」；页面沿用现有 hash 路由与 `Panel/Notice` 组件风格。
- 页面：
  1. **水文项目**：新建/打开项目，登记 DEM 与桥位路径，填写水文数据（降雨、CN、Lag、控制）。
  2. **阶段执行**：显示 S00–S15 状态、每阶段检查项与日志，可单阶段重跑、查看清单。
  3. **结果与报告**：流域图、参数表、工况统计、包络、过程线图，导出 LaTeX/PDF 与发布清单。
- 长任务：沿用现有「后台线程 + 前端轮询」模式；水文任务串行执行（同一时间一个 run），避免并发写同一目录。
- 大文件：DEM/桥位走本机路径，不走上传（受 32 MiB 限制）。

---

## 9. 错误处理、可恢复性与测试

- **失败不静默**：阶段失败即停止后续依赖阶段；**绝不复用旧产物冒充新结果**。
- **可恢复**：每阶段有缓存键（输入哈希 + 参数 + 工具版本）；命中则复用并记录 `reused=true`，失效传播见 §6.7。
- **检查分层**：结构 → 输入一致性 → 数值一致性 → 复现性 → 工程合理性（后两层中需人工判断的标 `needs_review`，不伪装成布尔通过）。
- **测试**：
  - 单元：契约校验、目录布局、失效传播、降雨生成与读回、体积积分、LaTeX 转义。
  - 集成（合成数据）：用 GDAL 生成小合成 DEM（如 2 km×2 km、5 m、含两个汇水区）→ 走完 S00–S15，验证每阶段产物与检查；HMS 用最小工程（1–2 个子流域）验证计算与 DSS 取数。
  - 真实数据验收：待用户提供 Foča–Hum 原始 DEM 与桥位后执行，并与历史归档值做差异表（不覆盖历史）。

---

## 10. 分期实施

| 期 | 内容 | 完成标准 |
|---|---|---|
| 一期 | 骨架（契约/布局/探针/编排/存储）+ GIS S00–S05 + HMS S07–S10 + 报告 S11–S15 + UI 接入 | 合成 DEM 端到端跑通并产出 PDF；每阶段有清单与检查 |
| 二期 | 多工况矩阵（多 T × 多 D）、历时包络、敏感性（CN/Lag/时步）、地图自动出图 | 工况矩阵与包络自动生成，敏感性分组不混入基准 |
| 三期 | 真实数据验收、历史差异表、RAS 交接表（`Boundary_Handoff.csv`） | 与历史归档逐桥对照并解释差异；交接表字段齐全 |

---

## 11. 风险与未决项

| 风险 | 处置 |
|---|---|
| HMS 组件文件格式随版本变化 | 模板来自 4.14 的 `samples.zip` 与实测工程；生成后**回读比对**；模板版本变化即失效重做 S08 |
| HMS 计算"成功"但缺 FLOW | 成功条件 = 退出码 + 日志 + DSS 目录 + 每桥每工况 FLOW 存在且类型/单位/时窗正确；缺一即失败 |
| QGIS/GRASS 算法参数随版本变化 | 算法 ID 与参数在运行时发现（`qgis_process list` / `processing.algorithmHelp`），不写死 |
| 1 m 全域 DEM 的磁盘与内存 | 整幅流向/累积只算一次；临时目录可配置；先小范围试跑再全量 |
| 出口自动吸附误吸主河 | 限定同一水系、记录偏移、必须人工核定后才进入 S04 |
| CN/Lag 被误认为"由 DEM 得出" | 参数必须有来源；公式推导值标 `derived_uncalibrated`；报告明示 |
| 真实数据缺失 | 一期用合成 DEM 验证链路；真实数据到位后再验收，不以合成结果冒充项目结论 |

---

## 12. 实现补充（编码阶段定稿）

### 12.1 状态与闸门语义

| 状态 | 含义 | 下游能否依赖 |
|---|---|---|
| `complete` / `reused` | 通过全部检查 / 输入未变化而复用 | 可以 |
| `needs_review`（非阻断） | 阶段完成但带待核定项 | 可以，运行整体标 `needs_review` |
| `needs_review`（`stop_on_review=True`） | 等待人工核定（S03 出口、S06 参数） | 不可以，运行停在此处 |
| `failed` | 阶段异常或检查未通过 | 不可以，运行停止 |
| `needs_data` | 依赖的上游阶段没有成果 | 不可以，运行停止 |
| `interrupted` | 服务重启时仍在运行 | 需 `resume` |
| `blocked`（仅运行级） | 没有任何可执行的阶段（阶段实现未注册），什么都没算 | 不可以；绝不记为 `complete` |

- 运行级状态还必须区分「按请求提前停止」：`stop_after` 截断时状态可为 `complete`，但 `message` 写明「已按请求执行到 Sxx，其后的阶段未执行」。
- 前端规则：阶段看板为空时给出说明而不是空面板；「结果与报告」只在 S14（PDF）与 S15（发布清单）已满足时才给出对应链接。

- 核定：`POST /api/hydro/runs/<id>/acknowledge {stage, note}` 写入 `review_ack.json`（绑定该阶段的 `cache_key`）；输入一旦变化，核定自动失效。
- 重跑：`POST /api/hydro/runs/<id>/rerun {stage}` 删除该阶段及其下游目录并从该阶段重新执行（§6.7 的失效规则由编排器强制执行）。
- 继续：`POST /api/hydro/runs/<id>/resume` 从第一个未满足的阶段继续；已满足阶段按缓存键复用。

### 12.2 HTTP 路由（`/api/hydro`）

| 方法与路径 | 作用 |
|---|---|
| `GET /env` | 工具链探测结果 + 阶段实现情况（`available` / `missing` / `errors`） |
| `POST /env` | 重新探测（同时清空已缓存的阶段注册） |
| `GET /projects`｜`POST /projects` | 列出 / 创建（可带 `bridges_csv` 文本） |
| `GET /projects/<id>` | 项目配置 + 运行列表 |
| `POST /projects/<id>/run` | 启动运行（`{stop_after?}`），后台线程执行 |
| `GET /runs/<id>` | 运行状态、每阶段状态与检查、产物清单 |
| `POST /runs/<id>/resume`｜`rerun`｜`acknowledge` | 继续 / 从某阶段重跑 / 人工核定 |
| `GET /runs/<id>/manifest/<stage>` | 阶段清单 JSON |
| `GET /runs/<id>/file/<stage>/<path>` | 阶段产物（限制在该阶段目录内） |
| `GET /runs/<id>/report.pdf`｜`/release` | 报告 PDF / 发布清单 |

安全与体积：沿用工作台既有的回环地址校验与 `X-Famidas-Request: workbench` 头；DEM 与桥位文件走**本机路径**，不占 32 MiB 请求体。

### 12.3 命名与形状约定

- 显式雨量：`rainfall.depths = [{"T_year":100,"D_min":360,"rain_total_mm":220.08}, …]`。
- 工况命名：`scenario_id=T{T}_D{D:03d}`、`gage_name=P_T{T}_D{D:03d}`、`met_name=Met_T{T}_D{D:03d}`、`control_name=C_{duration_h}h_{dt_compute}min`、`run_name=R_T{T}_D{D:03d}`、`basin_name=Bridge_Basin`。
- 时序长表：`run_id` 为管线运行 id，`source_file_sha256` 为输出 DSS 文件哈希，`elapsed_min` 从 Control 起始时刻起算。
- 工作区默认 `D:\VScode_mac\FAMIDAS\hydro_workspace`，可用环境变量 `FAMIDAS_HYDRO_DIR` 覆盖；工具路径可用 `FAMIDAS_QGIS_HOME`、`FAMIDAS_HMS_HOME` 覆盖。

### 12.4 前端

- 新增 `frontend/src/hydro/hydroDomain.ts`（类型、表单→配置、请求助手）与 `frontend/src/hydro/HydroPages.tsx`（项目与输入 / 阶段执行 / 结果与报告三个页签）。
- `domain.ts` 的 `Page` 增加 `hydro`，`main.tsx` 增加侧栏入口与图标；水文页不显示结构模块的"当前项目"与"导出计算书"，其余页面零改动。
- 复用现有 `Panel` / `Notice` 组件与样式词汇表，仅在 `style.css` 末尾追加水文模块的少量类。

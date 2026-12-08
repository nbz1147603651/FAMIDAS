# Foča–Hum：QGIS 处理 DEM → HEC-HMS 自动分析 → LaTeX 水文报告

> **文档类型：完整操作手册与自动化实施说明｜手册版本：1.0｜日期：2026-12-06**  
> **适用项目：倪宝泽 / ZJIC，Foča–Hum 桥位水文分析。** 用户所说的 HSM，在本文统一写为软件正式名称 **HEC-HMS**。  
> **目标报告：本次上传的 `Foca-Hum_Hydrology_Rev3_EN_LaTeX.zip` 内英文 Rev.3 水文报告。** 手册版本与报告修订号分别管理。  
> 本手册结合当前对话、检索到的历史交流与记忆、旧操作指南、Q100/Q500 参数工作簿及最新 Rev.3 包编写。主线是 QGIS 完成地形和流域分析，HMS 负责产汇流计算，Python 负责组织工况与核验结果，LaTeX 负责排版。  
> **本次已检查附件结构、文本、CSV、表格和脚本，未使用你的原始 DEM 重新划流域，也未重跑 HEC-HMS。** “已验证的附件事实”“官方支持的接口”“需要在本机实现的模块”在文中分别说明。不能把本手册当作已交付并实测通过的一键软件。

## 阅读顺序与最先要做的事

- **了解已有基础：** 第 0～2 章。先确认 Rev.3 包实际包含什么、缺什么。
- **从 DEM 开始操作：** 第 3～8 章。每步按“输入—操作—输出—检查”执行。
- **把 QGIS 操作自动化：** 第 9 章。先保留本机成功参数，再批量运行。
- **建立与自动运行 HMS：** 第 10～12 章。先形成可复现的模板工程，再自动生成/更新参数并运行。
- **从结果生成报告：** 第 13～17 章。统一数据表、核验、绘图、生成 LaTeX、编译。
- **验收和实际实施：** 第 18～20 章及附录。明确修改后重算范围、交付内容和开发任务。

**你现在最适合的实施顺序：先打通 Rev.3 存档数据到报告的自动更新，再接入真实 HMS 工程，最后接入原始 DEM 的全链计算。** 这三个阶段使用同一套数据字段；第三阶段完成后，才能从新 DEM 和核定桥位重复生成新的计算与报告。

---

## 0. 历史信息如何继承：先把相互冲突的记录统一

### 0.1 采用依据的顺序

1. 当前提供的原始文件、实际工程参数和结果记录。
2. 与这些文件对应的项目报告和明确的用户决定。
3. 历史会话中可核对的执行记录。
4. 早期建议、样板设置和概括性记忆。

后来的原件可以修正早期建议；“以前建议这样做过”不等于“已按此完成”。涉及软件调用时，还要核对相应版本的官方文档。

### 0.2 本项目应固定的基线

| 项目 | 本手册采用的事实或规则 | 自动化处理 |
|---|---|---|
| 有效桥位 | M2、M4、M5、M6、M8、M10、M11、M12、M13、M14，共 10 处 | 配置文件明确列出，不按 M1～M10 自动生成 |
| M9 | 当前取消独立桥位计算 | 保存取消记录；不能解释为附近坡面完全不产流 |
| CRS | 后期 GIS 成果为 EPSG:32633 | 以源数据元数据和测绘资料核定；旧 3908 文件名不能作为重赋 CRS 的依据 |
| DEM | 历史曾用 10 m、5 m；后来称 1 m，日志曾出现约 1.0793 m | 读取实际 dx、dy；分辨率、原始采集精度、测量精度分列 |
| 模型结构 | Rev.3 对应 10 个独立支沟 Subbasin | 当前不添加虚构主河 Reach；概括性记忆里的 Muskingum 不代表已做主河演算 |
| 产汇流 | SCS Curve Number + SCS Unit Hydrograph，CN=74、PRF=484，无附加基流 | 作为历史复现版本；新依据另立参数版本 |
| 已有雨型 | 均匀降雨，Specified Hyetograph | Frequency Storm 作为不同方案；不能混入同一复现工况 |
| 时间设置 | Rev.3 雨量 5 min，流量记录 1 min，完整窗口 36 h | 早期输入工作簿曾建议 48 h；这是建议窗口，与实际 36 h 存档分开 |
| 频率范围 | Rev.3 为 T100、T500；记忆中另有 T50 安排 | 不虚构未提供的 T50 结果 |
| M5/M12 路径 | 原线分别仅约 1.651 m、33.202 m；历史分别借用 M4/M11 长度 | 新地形提取需重建；历史类比仍保留 provenance，不改称自动提取成功 |
| Q100 D360 | 缺完整 FLOW，保留旧峰值汇总 | 状态设为 `peak_only`，不生成虚假完整曲线 |
| Q500 D360 | Rev.3 已有完整 FLOW 导出 | 不能继续沿用旧稿“全部非 Q100 尚未核验”的笼统说法 |
| 原研究对照 | 旧 Kremenički 与 M2 对照；旧 CN 文字为 74，加权值为 74.758 | 旧方法复算和当前 HMS 模型分别存放 |

上述项目事实来自旧资料 [P1][P2][P3] 及本次附件 [P4]。后文对 Rev.3 包的判断以实际文件为依据。

### 0.3 三个需要继续保留的历史纠正

**第一，旧时间参数不能直接互换。** 原研究列有 `Tc=0.52 h`、`To=1.82 h`；HMS 的 Lag 有自己的定义。M2 历史采用约 109 min，是该轮参考和调整的记录，不等于把旧 Tc 换成分钟，也不能证明它已由实测洪水率定。其他桥位曾采用约 `3.02×Tc_proxy` 的经验转移，不是标准的 SCS 普适公式。

**第二，Q500 不能由 Q100 洪峰乘 1.32959 得到。** 该数是继承降雨关系中同历时的雨深比。SCS 损失计算为非线性，控制历时还可能改变，必须分别运行或读取对应工况。[P3][P4]

**第三，模型内部一致性与独立验证分开。** DSS、单位线、净雨和过程线相互一致，说明数值链一致；与实测洪水、独立测量边界或独立参数的验证是另一层证据。报告不能把接近机器精度的代数误差写成预测误差。

---

## 1. 对当前 Rev.3 LaTeX 包的实际检查

### 1.1 包内具备的内容

附件包含 **97 个文件**；最终 PDF 为 **43 页英文报告**，日期为 2026-10-23。关键文件如下。[P4]

| 真实文件/目录 | 当前作用 | 能否自动更新 |
|---|---|---|
| `main.tex` | 英文正文、公式、版式、图表调用 | 正文含大量写死的数值；不会自行读取 CSV |
| `data/geometry.csv` | 10 桥历史面积、流路、Lag、CN、坡度等 | 可作为历史参数表；不是原始 GIS 几何 |
| `data/rain_scenarios_rev3.csv` | 8 组雨量、公式值、DSS 实际总量及舍入差 | 需要数据生成模块更新 |
| `data/rain_T*_D*_5min.csv` | 8 个雨量文件，每个 432 个区间 | 可直接校验时段、总量与实际输入 |
| `data/hydro_T*_D*_1min.csv` | 7 个流量宽表，各含 10 桥 | 共 70 条完整序列，每条 2161 个瞬时记录 |
| `data/scenario_statistics.csv` | 80 行案例统计 | 70 行完整序列，10 行 Q100 D360 仅峰值 |
| `data/bridge_envelopes.csv` | 各桥在已算历时中的峰值包络与对应历时 | 应从完整案例统计和证据状态计算 |
| `data/arithmetic_checks.csv` | 70 条已有数值核验记录 | 当前包未提供生成这些记录的完整代码 |
| `data/report_values.json` | 汇总数值，部分采用位置数组 | 当前 `main.tex` 不读取它 |
| `data/*_rows.tex` | LaTeX 表格行片段 | `main.tex` 调用其中 13 个；更新 CSV 不会更新这些片段 |
| `figures/` | 流程线、比较图、地图和界面截图 | 当前为已经生成的静态文件 |
| `inputs/*.dss` | 8 个历史 DSS 文件 | 可恢复对应存档数据，不等于拥有完整 HMS 工程 |
| `inputs/Hidroloska studija-Hydrological analysis.pdf` | 原水文研究 | 保留原页码及旧方法对照 |
| `build.ps1` | 三次 XeLaTeX 编译并复制 PDF | 负责排版；未包含地形、HMS 和图表数据生成 |
| `scripts/check_data.py` | 对 36 个数据文件核验 SHA256 | 检查文件有没有变化，不检查新水文计算正确性 |
| `scripts/review_rev3_en.py` | PDF 渲染和日志检查 | 存在日志文件名不一致，实施时需修正 |

本次对包内 CSV 进行的核对显示：7×10 条流量序列均覆盖 0～2160 min，间隔 1 min；雨量时段数和实际总量与雨量汇总表一致，CSV 峰值与案例统计匹配。**这些是存档文件检查，不是本次重新从 DSS 提取全部记录，也不是本次运行 HMS。**

### 1.2 Q100 与 Q500 的完整性必须分开

| 重现期 | D30 | D60 | D180 | D360 | 完整 Q(t) 数 |
|---|---|---|---|---:|
| T100 | 10 桥完整 | 10 桥完整 | 10 桥完整 | 10 桥仅旧峰值 | 30 |
| T500 | 10 桥完整 | 10 桥完整 | 10 桥完整 | 10 桥完整 | 40 |

80 行统计不等于 80 条完整过程线。`peak_only` 案例的峰现时刻和洪量应为空，并附缺档说明；不得用 0、三角形估补或另一频率的曲线冒充原结果。

### 1.3 当前包尚未具备的端到端自动化能力

当前 ZIP 未包含原始 DEM、最终流域/出口 GIS 原件、完整 `.hms/.basin/.met/.control/.run/.gage` 工程，以及 DEM→GIS、DSS→CSV、CSV→图表/表格的全部生成脚本。

因此必须分别实现：

1. **GIS 生成链：** 原 DEM、核定出口 → 地形与流域成果。
2. **模型输入链：** 地形参数、采用参数、降雨 → 版本化 HMS 工程。
3. **计算与取数链：** 批量 HMS → DSS → 规范化时序及统计。
4. **报告生成链：** 规范化数据 → 图、表、动态正文 → XeLaTeX → PDF。

### 1.4 现有脚本要纠正的具体问题

| 现状 | 改法 |
|---|---|
| `build.ps1 -RefreshData` 只运行哈希检查，却称为刷新数据 | 改名 `VerifyArchive`，或真正调用取数与生成模块；不能宣称已刷新 |
| `review_rev3_en.py` 查找 `Foca-Hum_Hydrology_Rev3.log` | 从统一 jobname 读取实际 `Foca-Hum_Hydrology_Rev3_EN.log` |
| Python 路径写死为某个用户缓存目录 | 通过项目环境配置或 `.venv_report` 明确指定 |
| XeLaTeX 优先路径固定在 `D:/texlive/2024/…` | 探测或配置实际安装；记录版本，不要求无依据升级 |
| 修改 CSV 后 `check_data.py` 因旧哈希报错 | 旧存档清单用于保护源件；新成果通过数值核验后生成新清单，不覆盖旧清单来消除错误 |
| `main.tex` 中日期、峰值、案例数仍为常量 | 改为自动生成的宏/模板变量；图表与文字读取同一结果数据 |
| 旧 QA JSON 写 `HEC_HMS_rerun_performed=false` | 新运行由实际运行凭证决定；不能把旧布尔值原封不动复制到新报告 |

---

## 2. 目标结构、输入资料与文件协议

### 2.1 总流程

```mermaid
flowchart TD
    A[原 DEM、桥位与资料登记] --> B[QGIS 清理与水文网格]
    B --> C[流向、累积与河网]
    C --> D[核定出口与逐桥流域]
    D --> E[地形参数与采用参数]
    F[降雨依据与工况] --> G[HMS 模板与工况工程]
    E --> G
    G --> H[HEC-HMS 批量计算]
    H --> I[DSS 取数与时序核验]
    I --> J[统一统计、图件与表格]
    J --> K[LaTeX 动态正文与编译]
    K --> L[PDF 检查与完整归档]
    M[Rev.3 存档数据] --> I
```

Rev.3 存档入口用于恢复和检查已有报告；它不能替代 A～H 的新计算。

### 2.2 输入数据清单

| 输入 | 当前状态/用途 | 缺失时的处理 |
|---|---|---|
| 原始 DEM 分块和说明 | 新 GIS 分析必需；本次 ZIP 未附 | 从你本机现有项目接入，登记原始分辨率、坐标及高程基准 |
| 原始桥位、道路、河流对应 | 出口核对必需 | 可从测量/设计坐标、已核定 SHP/GPKG/KML 接入；不能从编号猜坐标 |
| 最终吸附点和流域 GIS | 可复用已有工作；ZIP 未附几何 | 有则先核对，避免重复划分；只有面积 CSV 不等于边界已恢复 |
| 土地覆盖、水文土壤组 | 空间化 CN 需要 | 复现历史 CN=74 时说明继承；不能仅凭 DEM 自动制造 CN |
| 雨量关系/原研究 | 本次包和旧工作簿可追溯 | 继承关系与新气象资料分版本 |
| 完整 HMS 工程 | 新计算所需；当前 ZIP 无完整工程 | 优先取本机原工程；确实缺失时按第 11 章重建一次 |
| 原 DSS、CSV、图表、报告 | 本次附件具备 | 作为不可覆盖的参考基线 |
| 当地设计水文/实测资料 | 参数核验和采用条件 | 没有则如实写证据限制，不自动称“已率定” |

### 2.3 推荐工作目录

以下路径为建议，不代表已在你的电脑上创建。可用其他空间充足的磁盘，但脚本内采用相对路径与统一根目录。

| 路径 | 内容 |
|---|---|
| `D:/Foca_AutoHydro/source/dem/` | 原始 DEM 与说明 |
| `source/bridges/` | 原始桥位、路线与设计资料 |
| `source/archive_rev3/` | 上传 Rev.3 包的原样解压副本，只读基线 |
| `config/project.json` | 项目、频率、历时、单位、路径等配置 |
| `config/bridges.csv` | 桥位和名称映射 |
| `config/parameters.csv` | 最终采用参数及来源 |
| `config/scenarios.csv` | 每个工况的完整定义 |
| `recipes/` | 本机核定的 QGIS 算法 JSON、`.model3` 和参数映射 |
| `templates/hms/` | 用指定 HMS 版本建立并验证的模板工程 |
| `templates/report/` | 从 Rev.3 提炼的英文 LaTeX 模板及静态文字 |
| `scripts/` | 本手册后续需要实现的生产脚本 |
| `runs/<run_id>/gis/` | 本次地形、水文 GIS、核对图与参数 |
| `runs/<run_id>/hms/` | 本次使用的 HMS 组件、输入和输出 |
| `runs/<run_id>/data/` | 规范化时序、统计和报告数据 |
| `runs/<run_id>/report/` | 本次生成的 tex、表格、图件和 build |
| `runs/<run_id>/qa/` | 数据检查、图件检查和运行清单 |
| `deliverables/<release_id>/` | 已核验的 PDF、源文件与完整计算归档 |
| `temp/` | 运行临时目录；不放 C 盘空间不足的位置 |

### 2.4 配置示例

下面为**需要实现的配置协议示例**，不是已有程序可以直接识别的文件。路径需按本机修改；`null` 项必须在相应运行阶段填写。

```json
{
  "schema_version": "1.0",
  "project_id": "Foca_Hum",
  "mode": "archive_report",
  "project_crs": "EPSG:32633",
  "active_bridges": ["M2", "M4", "M5", "M6", "M8", "M10", "M11", "M12", "M13", "M14"],
  "hms_version": "4.14",
  "qgis_executable": null,
  "hms_home": null,
  "dem_files": [],
  "outlets_file": null,
  "report_source": "source/archive_rev3/Foca-Hum_Hydrology_Rev3_EN",
  "storm_start": "2000-01-01T00:00:00",
  "time_basis": "synthetic_local_no_dst",
  "control_duration_h": 36,
  "rain_interval_min": 5,
  "compute_interval_min": 1,
  "return_periods": [100, 500],
  "durations_min": [30, 60, 180, 360],
  "rainfall_policy": "archive_actual",
  "area_policy": "explicit_per_case",
  "report_language": "en",
  "report_jobname": "Foca_Hum_Hydrology_Auto",
  "allow_peak_only_in_archive_report": true
}
```

- `archive_report`：只读取既有输入与结果，重新核验和出报告；不宣称重新计算。
- `run_hms`：从已有核定流域/参数生成工况并运行 HMS。
- `full_pipeline`：从 DEM 开始，执行 GIS、HMS 和报告全过程。

这些模式是拟建系统的命名。没有实现相应脚本前，不能把示例命令说成已可一键运行。

### 2.5 核心数据字段

**桥位表 `bridges.csv`：**

```csv
bridge_id,hms_name,basin_no,active,river,chainage,source_crs,x_raw,y_raw,x_snap,y_snap,snap_m,outlet_role,review_status,reason
```

**参数表 `parameters.csv`：**

```csv
parameter_set_id,bridge_id,area_geometry_km2,area_hms_input_km2,area_basis,longest_path_m,path_status,z_up_m,z_out_m,path_slope_m_m,basin_slope_pct,cn,ia_mm,impervious_pct,lag_min,prf,baseflow,parameter_source,review_status
```

**工况表 `scenarios.csv`：**

```csv
scenario_id,parameter_set_id,T_year,D_min,rain_pattern,rain_total_mm,rain_policy,design_factor_applied,rain_dt_min,compute_dt_min,start,end,basin_name,met_name,control_name,gage_name,hms_run_name,evidence_status
```

ID 使用字符串；雨量、面积、坡度等使用明确单位。未知值留空/JSON null，不用 0 代替。汇总按 ID 连接，不依赖图层行顺序、文件排序或 JSON 数组位置。

---

## 3. Windows 软件与运行环境：先解决脚本在哪个 Python 中执行

### 3.1 使用三套明确的运行环境

| 环境 | 任务 | 运行方式 |
|---|---|---|
| QGIS 自带环境 | GDAL、GRASS、Processing、PyQGIS、制图布局 | QGIS Python 控制台，或对应安装的 OSGeo4W/QGIS 启动环境 |
| HEC-HMS 自带环境 | 真实水文求解、官方 Jython/Java 调用 | HMS 安装目录中的 `hec-hms.cmd -script …` |
| 项目 CPython 环境 | 组织任务、读写 CSV/JSON、数据统计、绘图、报告模板、PDF 检查 | 你现有 PyCharm 关联项目 venv 即可 |

**PyCharm 是编辑与运行工具，不是 QGIS/HMS 运行库。** 普通 venv 不能仅靠 `pip install qgis` 获得可用 PyQGIS；普通 Python 也不能直接把 `from hms.model import Project` 当作已安装模块。由普通 Python 调用外部 QGIS/HMS 进程，是更容易隔离的组合方式。[S01][S02][S11][S12]

无需为了此流程强制安装 Anaconda。先沿用你已具备的 QGIS、HMS 4.14 和 PyCharm，记录实际版本。

### 3.2 环境登记

在 `qa/environment.json` 记录：

- Windows 版本、QGIS 版本、GDAL/GRASS 版本、GRASS 提供者是否可用。
- `qgis_process` 完整路径与运行配置/profile。
- HMS 版本、安装路径、其捆绑 Java 环境。
- CPython 版本、已验证的依赖版本、DSS 读取后端。
- XeLaTeX/TeX Live 或 MiKTeX 版本、字体。
- 运行日期、机器名称/任务编号、工作与临时目录。

HMS 4.14 的 Java/DSS 支持有版本变化，不能照搬旧教程中 4.4 的 DLL、外部 Java 和 classpath 路径。优先让该版 HMS 自己设置运行环境。[S12][S14]

### 3.3 QGIS 与 GRASS 先检查可用性

1. 打开 QGIS → **处理工具箱**，搜索 `r.watershed`、`r.water.outlet`、`r.stream.extract`。
2. 你此前已出现 GRASS 工具，无须无依据重新安装。
3. 如果缺失，先检查 Processing/GRASS 提供者、插件和本机安装组件；附加模块缺失与核心 GRASS 未安装是两回事。
4. 对外部运行，在对应 QGIS/OSGeo4W Shell 中检查：

```text
qgis_process --version
qgis_process list
qgis_process help native:buffer
```

若当前 Shell 找不到命令，先通过实际安装目录/启动脚本定位环境，不随意复制另一版本 DLL。[S01]

### 3.4 临时目录和磁盘空间

历史约 2.17 亿像元的 1 m 运算曾因 C 盘 `No space left on device` 失败。单个 Float32 数组约 0.87 GB；水文处理会生成多个数组及磁盘缓存。

在 QGIS **设置 → 选项 → 处理**，以及算法 **高级 → Algorithm Settings** 中检查临时目录。必要时通过正常 Windows 环境设置调整 `TEMP/TMP` 并重启 QGIS；保存日志中实际使用的路径。输出 GeoTIFF/GPKG 使用永久文件名。[S03]

首次按代表性区域试运行，记录实际磁盘峰值和耗时，再决定并发数量。不要同时启动十个全图高分辨率 GRASS 任务。工作范围仍须包含完整上游，不能为省空间只保留道路走廊。

### 3.5 普通 Python 与排版环境的一次性准备

在 PyCharm 的项目解释器设置中新建或选择专用虚拟环境；它与 QGIS/HMS 环境分开。也可在 Windows PowerShell 用实际已安装的 Python 创建，例如下面第一行路径须替换为你的 64 位 Python：[S44]

```powershell
& 'C:/实际Python安装目录/python.exe' -m venv 'D:/Foca_AutoHydro/.venv_report'
& 'D:/Foca_AutoHydro/.venv_report/Scripts/python.exe' -m pip install numpy matplotlib jinja2 pymupdf
```

这些包分别用于数值处理、绘图、模板与 PDF 检查；采用 `hecdss` 时按第 13.3 节另装固定版本，需要读 Excel 才增加相应读取依赖。QGIS/HMS 本体不通过这条 pip 命令安装。

本机小样和报告基准通过后，记录实际版本并保存依赖清单；以后重建同一环境使用该清单，不每次自动升级：

```powershell
& 'D:/Foca_AutoHydro/.venv_report/Scripts/python.exe' -m pip freeze | Set-Content -Encoding utf8 'D:/Foca_AutoHydro/requirements-report.txt'
```

无需先激活环境也能通过完整解释器路径运行，避免把包装进错误的 Python。迁移电脑时按清单重建环境，不直接复制 venv 文件夹。[S44]

排版环境先检查 `xelatex --version`、`latexmk --version`，以及第 15.1 节所列原字体/宏包；先验证原报告可编译。采用 TeX Live 或 MiKTeX 均以本机实际安装为准，缺少组件按其正常机制补齐；不要求沿用旧包写死的某个磁盘路径。

---

## 4. 原始 DEM 整理：坐标、拼接、范围、缺测与工作网格

### 4.1 原件接收与检查

**输入：** 原始 DEM、测绘说明、原始桥位与路线。

1. 保存原件和 SHA256；不在原件上覆盖处理。
2. 将 DEM 拖入 QGIS，右键 **属性 → 信息**，登记波段、数据类型、CRS、像元 dx/dy、范围、行列数、NoData。
3. 用识别工具点选山坡和谷底，确认读出的是数值高程；RGB 地形截图或 Hillshade 不能替代 DEM。
4. 查 DTM/DSM、采集日期、原始分辨率、高程单位和垂直基准。1 m 像元不等于 1 m 定位/高程精度；10 m 插值为 5 m 不会产生新的实测细节。
5. 确认桥位以上完整汇水区都在数据覆盖内；缺区域地形时，先补资料再划分。

**输出：** `Data_Register.csv`、原件清单、DEM 检查图。

### 4.2 坐标处理

- 复现后期成果时，工程及输出以核定的 `EPSG:32633` 为基线。
- QGIS **工程 CRS** 只影响显示等行为；**指定图层 CRS** 只改变坐标解释；**Warp/重投影导出** 才转换坐标。
- 源 CRS 缺失或矛盾时，查测绘资料和控制点，不能按图看起来在波黑就指定一个 EPSG。
- `EPSG:3908` 与 32633 不是别名；旧文件名带 3908 不构成修改当前坐标的依据。
- 高程 m/ft、正高/椭球高须另外核查；一般二维 Warp 不表示已经完成垂直基准转换。

**操作：** DEM 用 **栅格 → 投影 → Warp（重投影）**；矢量用 **导出 → 要素另存为**，指定真实目标 CRS。[S04]

### 4.3 分块拼接

**工具：** GDAL **Merge** 或 **Build Virtual Raster**。

| 参数 | 正确设置 |
|---|---|
| 输入 | 可兼容的相同 CRS、同一垂直基准和高程单位，已核查像元、格网及重叠区的高程分块 |
| Separate | 不勾选；目标是连续单高程波段 |
| 重叠区 | 明确优先数据源；检查接缝和高差，不依赖默认排列顺序 |
| NoData | 保留真实定义；不得把未覆盖处当有效 0 m |
| 类型 | 高程通常保留 Float32 或源数据必要精度 |
| 输出 | `DEM_Mosaic_SourceCRS.tif`，或临时 VRT 后统一 Warp |

VRT 引用源文件，迁移时要保留关联；供独立软件使用的最终地形输出实体 GeoTIFF。方向、累积、流域编号不能拼进同一个“DEM 多波段”。[S04][S05]

不同 CRS 分块不能直接 Merge/VRT 成为统一地形。先按规划重投影到目标网格，或采用明确执行重投影的步骤；Build VRT 的允许投影差异选项不等于完成重投影。

### 4.4 统一工作网格并减少重复重采样

Warp 时明确：目标 CRS、像元大小、输出范围、NoData、重采样方法和数据类型。

- 连续高程：通常可用 Bilinear；专门粗化时可评估 Average 对沟底和山脊的影响。
- 土地覆盖/土壤/类别编号：采用适合分类的数据处理，不能双线性插值成不存在的类别。
- 流向编码：不重投影插值；DEM 网格变动后重新计算流向和累积。
- 同一分析链必须具有相同 CRS、网格原点、dx/dy 和一致的空间范围规则。

保存 `grid_manifest.json`：CRS WKT、仿射变换、宽高、NoData、垂直单位、DEM 哈希和处理配方。只有像元尺寸相同，仍可能错半格。[S04][S05]

### 4.5 裁剪完整水文范围

1. 叠加较宽区域地形、道路和桥位，判断完整分水岭。
2. 建立 `Hydrology_AOI` 面，覆盖全部目标上游及边缘检查范围。
3. 使用 **Clip raster by mask layer**，保持核定网格，明确外部 NoData。
4. 初算后检查流域触边、边缘高累积进入及不自然直线分水岭；有问题则扩大范围或补资料。

固定 100 m/500 m/1 km buffer 不能证明上游完整。沿道路的水力模型范围也不能直接充当水文分析范围。

### 4.6 NoData 处理与地形质量图

内部空洞先查来源。小范围且有依据的缺测可用 **GDAL Fill nodata** 另存修补；最大搜索距离以像元计。大缺口和河床长条缺测应补测/补数据，不能大范围插值后当实测地形。

制作以下核查成果：

| 成果 | 操作 | 用途 |
|---|---|---|
| `DEM_Hillshade.tif` | GDAL Hillshade；米制水平/高程可用比例 1；315°/45°作为照明示例 | 检查沟谷、路堤、拼接缝 |
| `Contours.gpkg` | GDAL Contour，字段 ELEV；按原精度和可读性选间距，例如 5 m | 检查山脊、谷地，不据此推断测量精度 |
| 高程剖面 | **视图 → Elevation Profile**，加入 DEM，沿沟/跨接缝取线 | 判断桥面、尖峰、空洞及接缝台阶 |

原地形检查与后续流向检查结合，不能只凭卫片决定高程。离线影像可用于定位，但需要正确地理参考。[S04][S06]

### 4.7 实际地形与水文地形分开

保留：

- `DEM_Actual_32633.tif`：核定实际地形基底。
- `DEM_Hydro_Base.tif`：核定水文工作分辨率，例如经过比对的 5 m 或实际约 1 m。
- `DEM_Hydro_Conditioned.tif`：确实进行过有依据的水文修正时才生成。
- `Delta_Z.tif`：修正前后同网格高程之差，附改动原因。

GRASS `r.watershed` 不要求事先独立填洼；HMS 原生 GIS 则按它自己的 `Preprocess Sinks → Preprocess Drainage` 路线。两种软件的预处理步骤不能机械互换。[S07][S15]

桥面可能挡住 DEM 水路，但真实坝体、路堤和天然封闭洼地不能随意挖穿。自动开槽只在已有桥涵位置/水路资料支持时使用，并保存修正前后版本。人工改地形不是测量精度提升。

**本章检查通过条件：** 高程和坐标来源可追溯；网格明确；完整上游有覆盖；内部缺测已处理或明确列为问题；真实地形与水文修正成果可区分。

---

## 5. 同一轮计算流向与汇流累积

### 5.1 `r.watershed` 参数

**输入：** 本轮核定的水文 DEM。QGIS 处理工具箱搜索 `r.watershed`。

| 参数 | 设置与原因 |
|---|---|
| Elevation | 核定水文 DEM |
| Flow / overland flow 权重 | 留空，本轮使用每像元等权贡献 |
| Depression | 无经调查的真实封闭洼地处理方案时留空 |
| `-s` / SFD | 显式启用单流向 D8；默认 MFD 不能当作已经启用 D8 |
| Threshold | 最小外部源头流域规模；无 flow 权重时单位为像元数，也影响自动河网/分区详细程度。可用第 6 章面积换算确定初始规模，但不是桥位流域面积，也不等同于 r.stream.extract 的起始积累阈值 |
| Drainage | 永久保存为 `FlowDir_D8.tif` |
| Accumulation | 同一次保存为 `FlowAcc_D8.tif` |
| Stream / Basin | 可选保存；自动 Basin 不是最终按桥位划分的流域 |
| `-a` 强制正积累 | 初次不启用来隐藏边缘低估提示 |
| `-m` 磁盘交换 | 内存不足且临时磁盘足够时按需启用 |
| GRASS region/cellsize | 与参考 DEM 一致；检查实际日志，避免沿用其他网格 |

工具调用参数名以本机 help 和成功日志为准。**同一套 DEM 的方向和积累只算一次，再供所有桥位复用**；不要每个桥都重算整幅栅格。[S07]

### 5.2 流向编码检查

本路线使用 `r.watershed` 的 drainage：正值 `1=NE、2=N、3=NW、4=W、5=SW、6=S、7=SE、8=E`。不要与 Esri 的 1/2/4/8 编码、`r.fill.dir` 默认角度方向、另一轮 `r.stream.extract` direction 混用。[S07][S08][S37]

抽查已知主谷地和支沟，确认水路连续向核定出口，没有越岭、桥面绕流或接缝突变。像元值合法不等于流向物理合理。

### 5.3 累积量与负值

本路线未输入 flow 权重。按 `r.watershed` 定义，累积量为上游贡献像元数加当前像元 1。对未被边界低估的正值，可用 `accumulation × abs(dx×dy)` 换算格网内贡献面积。[S07]

负累积提示上游贡献可能受分析边界影响而被低估。先检查目标桥位上游的边缘、内部 NoData 和缺图；必要时补范围后重算。不能用 `abs()` 或强制正值把缺失上游当作已解决。

出口累积量与 drainage 追踪出的流域像元数是交叉检查，源头附近可能有算法细节差异；异常需查版本、边界和同源条件。另一个严格得多的检查是“流域 1 值像元面积与它的未简化 Polygonize 面积”，二者应在几何/数值处理容差内一致，不能混为同一检查。[S10]

**输出：** direction、accumulation、可选河网、算法原始参数 JSON、stdout/stderr/GRASS 日志、网格清单。QGIS 的这些栅格是分析与核查成果，不是必须逐个导入 HMS 的求解输入。

---

## 6. 河网提取：同时满足小桥定位与主河参考

### 6.1 面积阈值换算

对未加权的像元计数积累：

```text
cell_area_m2 = abs(dx * dy)
threshold_cells = ceil(threshold_area_km2 * 1000000 / cell_area_m2)
```

| 目标汇水面积 km² | 精确 1 m | 约 1.0793 m | 精确 5 m | 精确 10 m |
|---:|---:|---:|---:|---:|
| 0.01 | 10,000 | 8,585 | 400 | 100 |
| 0.02 | 20,000 | 17,170 | 800 | 200 |
| 0.05 | 50,000 | 42,923 | 2,000 | 500 |
| 0.20 | 200,000 | 171,691 | 8,000 | 2,000 |
| 0.50 | 500,000 | 429,226 | 20,000 | 5,000 |
| 1.00 | 1,000,000 | 858,452 | 40,000 | 10,000 |

约 1.0793 m 一列是解释性算例；生产脚本应使用未舍入 dx/dy。历史日志约为 1.07929485 m，不能为吻合表格强行取 1.0793。若原积累单位已是 m²、比汇水面积或带权值，以上像元公式不适用。

本表仅作面积到像元数的换算。同一数值用于 `r.watershed` 的源头分区规模和 `r.stream.extract` 的起始积累阈值，不保证产生同一河网；配方中分别命名、记录。

M11 约 0.06506 km²、M8 约 0.09300 km²、M5 约 0.10484 km²。桥位识别可先试局部 0.01～0.02 km² 的候选河网，再核查沟谷；这不是规范规定的万能阈值。区域主干可以用更大阈值作为制图参考，不能据此删除小桥产流面积。

### 6.2 优先保留同轮 `r.watershed` 河网

若已有对应阈值的 stream 栅格，叠加 Hillshade 和桥位检查。转线需要有效河网为前景、背景为真正 NULL/NoData；按需要用 `r.thin` 后 `r.to.vect`，类型选 line，保存 `Stream_D8.gpkg`。

若自行生成二值河网，QGIS 中可使用 **GRASS `r.mapcalc.simple`**，A 输入累积栅格，表达式示例：

```text
if(A >= 8000, 1, null())
```

8000 仅为示例。不要把此前 `if("layer@1" >= N, 1, NULL)` 当所有 QGIS 栅格计算器都通用的语法，也不要把背景 0 当有效线栅格直接转线。[S37]

### 6.3 直接使用 `r.stream.extract`

| 参数 | 首轮明确设置 |
|---|---|
| elevation | 与积累同轮 DEM |
| accumulation | 已核定同源积累；来源不明时留空内部计算，但标为另一套分析 |
| threshold | 本轮面积换算后的正确阈值 |
| mexp | 先取 0，避免额外引入坡度项 |
| stream_length | 先取 0，不预先删除短源头；单位是像元数量 |
| d8cut | 提供外部 accumulation 时不参与积累计算，不能把外部 MFD 改为 D8 |
| stream_vector | 保存线图层；若容器中有点/线，选择线 |
| direction | 另存 `FlowDir_StreamExtract`，不覆盖主线 `FlowDir_D8` |

第 7 章若仍用 `r.watershed` drainage，出口必须对准该 drainage 的水路，不能仅因它落在另一算法的河网上就认为正确。[S09]

### 6.4 河网检查与自动化边界

自动生成：阈值—分辨率—河线长度统计、桥位附近裁图、断裂/越岭候选提示。

工程核对：真实沟谷是否对应、桥涵是否通水、是否误连主河、阈值是否截断所需的小沟。自动程序可以提供候选点和异常图，不能把“大半径内累积最大点”无条件当作正确桥位出口。

保存 `network_config.json`，同时记录面积阈值和换算后的像元阈值。只删除参考矢量线不会修复底层 DEM 流向。

---

## 7. 桥位出口、逐桥流域与 HMS 交换文件

### 7.1 原桥位与水文计算出口分别保存

**原点 `Bridge_Raw`：** 真实测量/设计或已说明来源的点选位置。  
**计算点 `Bridge_Outlet`：** 为落在正确水路像元而核定的出口。保留原始坐标、计算坐标、偏移距离和理由。

操作：

1. 有 CSV 坐标表：**数据源管理器 → 分隔文本**，选 X/Y、真实源 CRS，再重投影导出。
2. 已有 SHP/GPKG/KML：加载并核对来源、坐标及桥位 ID。
3. 需要手绘：**图层 → 创建图层 → 新建 GeoPackage 图层**，Point、核定 CRS，建立第 2.5 节字段；编辑添加点并保存。
4. 用“要素另存为”建立独立出口图层；仅复制图层显示仍可能指向同一数据源。
5. 给每点唯一整数 `basin_no`，并与字符串 `bridge_id`、`hms_name` 对应。

### 7.2 出口吸附与核定

1. 叠加原点、路线、本地配准影像、Hillshade、同源累积/方向和河网。
2. 明确目标是支沟桥位上游来水，还是主河断面总来水。
3. 放大至像元尺度，把计算点置于正确沟道的高累积像元，最好取像元中心。
4. 在同一沟内检查上下游连通；记录是否位于汇流口上/下游。
5. 保存 `snap_m`、河名/支沟对应及核对图。

历史 50 m→100 m 是寻找河网时的尝试，不是合格标准。跨到主河即使只有几米也可能严重错误；为了接近旧面积而盲目增大吸附半径不可取。自动批次读取已经核定的出口，新的疑难点单独列出检查。

### 7.3 `r.water.outlet` 逐桥划分

**输入：** 同源 D8 drainage、该桥的 Easting/Northing、完整上游参考网格。

| 参数 | 设置 |
|---|---|
| Input drainage | `FlowDir_D8.tif` |
| Coordinates | `X_snap,Y_snap`，顺序 Easting, Northing，单位为数据 CRS 的米 |
| GRASS region / cellsize | 与流向及参考网格对应，不能仅取桥位附近小窗口 |
| Output | 每桥独立，例如 `Basin_M2.tif` |

先计算 M2 和小流域 M11，核对后运行其余桥。该工具接受一对出口坐标；把整个 10 点图层填入一个普通坐标参数，不会自动得到 10 个流域。逐点循环由 Batch、模型或外部程序实现。[S08]

### 7.4 栅格转面、提取流域、融合

1. **GDAL Polygonize**：输入流域栅格，Band 1，像元值字段设置为 `DN`。
2. 用 **Extract by expression** 提取 `"DN" = 1`，输出新的图层。手工界面也可先选择再“保存所选要素”，但只选中而继续对全图层融合是错误的。
3. 创建文本字段 `bridge_id`、`Name`；M2 的字段计算器表达式分别填 `'M2'`、`'S_M2'`。自动模型引用本次桥位变量，不写死 M2。
4. 按桥位 ID **Dissolve**，允许合法 MultiPolygon。
5. **Check validity**；确有错误才 Fix geometries，并比较修复前后面积、部件数和边界。
6. 保存永久 GPKG 母版。

D8 对角连通在四邻域 Polygonize 中可能拆成多个面；不能自动“只留最大面”。若换八邻域，仍要检查几何有效性与总面积。[S34]

### 7.5 几何与水文检查

逐桥输出以下检查结果：

- ID 唯一；出口对应正确；流域不为空，面积大于 0。
- 未被 DEM 边缘截断，负累积问题已解释。
- 流域中全部水路通向正确出口，没有误吸主河。
- 原始栅格中 1 值像元总面积与未简化矢量平面面积相符。
- 多部件、边缘外路径、几何修复变化有记录。
- 与旧版面积差异有解释，不能把固定 3%/5% 当作规范验收线。

### 7.6 独立与嵌套流域

当前可确认 10 个桥位按独立计算单元组织。地理上是否重叠、嵌套或控制同一来水，仍需实际出口和边界叠加核查；不能由没有 Reach/Junction 推断流域互不重叠。独立分析可以分别使用累计上游面积，但结果不能直接相加；若改为一个连通 HMS 网络，各 Subbasin 应代表不重复的增量产流区，并明确连接和河段演算。

**自动去重并非通用正确操作。** 不能因为两个独立控制点的流域嵌套就把上游面积删掉；也不能在连通模型里重复添加累计面积。

### 7.7 合并与导出

合并 10 个核定结果为 `Subbasin_HMS.gpkg`，每桥一条记录（允许合法多部件）。至少保留 `Name、bridge_id、Area_km2、grid_id、review_status`。

合并后先按第 8.1 节计算 `Area_km2`、完成检查，再导出交换文件。GPKG 母版保留完整字段名；SHP 版将超长字段预先映射为不超过 10 字符，例如 `review_status → review_st`，保存字段映射，避免依赖自动截断。

右键 **导出 → 要素另存为 → ESRI Shapefile**：

- 目标 CRS 为核定项目 CRS；确认导出全部所需要素。
- `Name` 用 `S_M2` 等唯一 ASCII 名，SHP 字段名控制在 10 字符以内。
- `.shp/.shx/.dbf/.prj` 一起交付，存在 `.cpg` 等也保留。
- 重新加载导出文件检查数量、名称、坐标和几何。

**直接交给 HMS：** 子流域 SHP、核定出口点、采用参数表、降雨序列；需要地形特征时另提供核定 GeoTIFF。方向和累积保留为追溯资料，不用强行转成 HMS 内部 GIS 栅格。

---

## 8. 从 GIS 到水文参数：面积、流路、坡度、CN 与 Lag

### 8.1 面积字段

在米制投影的流域图层字段计算器中，用：

```text
area($geometry) / 1000000
```

字段命名 `Area_km2`。`area($geometry)` 是图层 CRS 中的平面计算；`$area` 会受工程椭球和面积单位影响。不能把经纬度几何面积直接除 10⁶ 当 km²。[S29]

历史 M2 平面面积约 8.69997170 km²、椭球面积约 8.68672255 km²，属于量测口径差异。报告、HMS 输入和守恒核验必须说明采用哪一种。

### 8.2 面积必须分三列

| 字段 | 取得方式 | 作用 |
|---|---|---|
| `area_geometry_km2` | 本次核定 GIS 几何计算 | 描述流域空间范围 |
| `area_hms_input_km2` | 从实际 HMS 参数回读 | 计算与独立水量核验的输入依据 |
| `area_effective_diagnostic_km2` | 由单位线或 Q(t)/净雨反推 | 发现舍入/单位问题；不能当作已经读取输入的证据 |

Rev.3 的 T500 输出呈现四位小数面积特征，例如 M2≈8.7000、M11≈0.0651、M12≈0.2381 km²；由于原 Basin 未附，当前只能称“输出诊断与该舍入特征一致”。新自动化必须保存真正回读的输入面积，不能沿用模糊的单一 `Area` 字段。[P4]

### 8.3 最长水流路径

所需路径是沿流向连接到出口的完整最长路径。它不同于最长单段河线、全部河段之和、最高点至出口连线或可见主河中心线。

**已有线先检查：** 路径连续、对应同一出口、未跨分水岭；M5/M12 的历史短线需重建，不能因报告已有代用值而标记完成。

**可用工具路线一：GRASS Add-on `r.accumulate`。**

| 参数 | 采用规则 |
|---|---|
| direction | 同轮 `r.watershed` D8 drainage |
| format | `45degree`，对应本路线编码 |
| outlet | 已核定出口，首轮可一桥一次 |
| outlet_id_column | 整数 `basin_no` |
| id_column | 输出路径保存出口整数 ID 的字段名，例如 `basin_no`；与 outlet_id_column 配套 |
| longest_flow_path | 指定输出线 |
| 嵌套出口 | 需要完整累计路径时核对 `-a`，避免默认按上游出口截断 |

它是 Add-on，安装到 GRASS 不表示 QGIS Processing 一定已暴露该模块。缺工具时明确标记，不填 0，不用最长河段冒充。[S10]

核对每条路径的 `basin_no` 与桥位唯一关联。并列等长路径按一致规则记录/选择代表路径，不能把分叉线全融合后以总长度当最长流路。

**路线二：HMS 特征复核。** 将核定子流域导入单独检查 Basin，关联 DEM，完成 HMS 自己要求的地形预处理，使用 **Parameters → Characteristics → Subbasin** 检查最长流路及坡度。不要再次 Delineate 覆盖原 QGIS 流域。两套算法有差异时记录来源；可导出路径则回 QGIS 核验。[S36]

### 8.4 长度、高程和两种坡度

1. 在米制投影线图层，用 `length($geometry)` 得 `longest_path_m`。
2. 用 **Extract specific vertices** 提取 0/-1 端点，识别哪个为上游/出口。
3. 用 **Sample raster values** 采样核定 DEM，得到 `z_up_m`、`z_out_m`；异常处看剖面。
4. 用 **Zonal statistics** 统计流域 Zmin/Zmax/Zmean。
5. 路径端点平均纵坡：`(z_up-z_out)/L`，单位 m/m；如用 10–85 坡度，取从出口上行 10%、85% 位置高差除区间长度。
6. 流域平均地表坡度：GDAL **Slope** 中勾选 **Express slope as percent (instead of degrees)**，QGIS 3.44 参数名 `AS_PERCENT`；水平和高程都是米时单位比例 `SCALE=1`。保存后对流域做分区平均，单位标 `%`。默认未勾选时输出为度，不能直接填入百分坡度字段。

`0.02 m/m=2%=20‰`。流域平均坡度不能代替河道/路径纵坡；`(Zmax-Zmin)/L` 只能保留为起伏代理，不自动等于路径高差坡度。

若已有坡度是度，在 QGIS 栅格计算器逐像元转换：

```text
100 * tan("Slope_deg@1" * 0.0174532925199433)
```

再对百分坡度求平均。该式把度转成弧度；其他计算器的三角函数约定需另查，不能直接复制。[S06][S29][S36]

### 8.5 CN、初损和不透水区

复现历史：保留 CN=74 和采用依据。新建空间 CN 时：

1. 准备土地覆盖、水文土壤组及采用的 CN 对照表。
2. 统一 CRS，按流域裁剪/相交为地表—土壤组合面。
3. 通过明确的代码表赋 CN，记录年代、条件与表格来源。
4. 计算组合面积，按桥位汇总 `CN=sum(A_i CN_i)/sum(A_i)`。
5. 检查未分类面积和覆盖完整性，保留 `CN_Lookup.csv` 与组合分区。

采用 `Ia=0.2S` 时：

```text
S_mm = 25400 / CN - 254
Ia_mm = 0.2 * S_mm
Pe_mm = 0                                      if P_mm <= Ia_mm
Pe_mm = (P_mm - Ia_mm)^2 / (P_mm - Ia_mm + S_mm) otherwise
```

这里 P、Pe 是累计值。逐段净雨由相邻累计净雨之差得到，不能每 5 min 重新扣一次初损。CN=74 时 Ia≈17.84864865 mm。HMS 初损留空和填 0 不同；若单列直接连通不透水面积，综合 CN 的面积口径须避免重复计算。[S17]

### 8.6 Lag、PRF 与方法版本

HMS SCS UH 的 Lag 以 min 输入。常用初估 `Lag≈0.6Tc` 还需 Tc 方法及定义适用；不能把本项目历史 `3.02Tc_proxy` 当成标准。实际采用的历史 Lag 见附录 A；新路径和坡度得到后，应重新核对时间参数依据，而不是直接按长度比例自动缩放。[S18]

PRF=484、Baseflow=None、统一 CN74 都是历史模型假设。若改变，建立新的 `parameter_set_id`。DEM 本身不能决定这些参数的最终采用值。

### 8.7 本章交付

- 完整流路线与路径 QC。
- 流域高程/坡度统计。
- GIS 几何面积、HMS 计划输入面积及精度规则。
- 参数来源与采用表，包含历史继承/类比/新推导/待核查状态。
- 需要时保留空间 CN 计算资料。

**只有参数表中明确被采用的列进入 HMS；其它列作为解释与核查，不能因字段名相近自动覆盖。**

---

## 9. 把 QGIS 手工流程变成可重复批处理

### 9.1 首先保存本机成功参数

在本机 GUI 跑通 M2 和 M11，随后在 **处理 → 历史记录** 或算法窗口高级菜单，保存 **Copy as Python Command / Copy as qgis_process Command / Copy as JSON**。保留软件版本、算法 help 和运行日志。[S03][S28]

历史中指向临时文件或内存图层的参数，改为永久文件路径。不要只抄网页上的参数字典：GRASS 提供者 ID、枚举和 region 参数可能随安装变化。

### 9.2 设计三个模型阶段

在 **Processing → Model Designer** 创建模型，保存 `.model3`，暴露需要交付的输出，并执行 Validate Model。[S28]

| 模型 | 输入 | 内部处理 | 输出 |
|---|---|---|---|
| `dem_to_drainage.model3` | 核定 DEM、范围、网格、r.watershed 分区/河网详细程度阈值 | 已跑通的预处理 → 同轮 r.watershed | DEM、方向、积累、可选河网 |
| `outlet_to_basin.model3` | 方向、单出口坐标、桥位 ID、输出路径 | r.water.outlet → Polygonize → 提取 DN=1 → 赋 ID → Dissolve → 面积 | 一个桥位的完整流域与属性 |
| `basins_to_parameters.model3` 或 PyQGIS 脚本 | 全部流域、流路线、实际地形 | 合并、长度/高程/坡度、参数连接、QC | GPKG、SHP、参数 CSV、核对图 |

第一段对整幅参考范围执行一次；第二段逐桥执行；第三段汇总。不要把整幅 DEM 的计算放进每个桥的循环。

模型参数名由你在模型里定义。字段计算器中引用桥位 ID 时，从表达式编辑器选择实际模型变量，确认字符串引用正确；不能让十次执行仍写死 `M2`。

### 9.3 先使用 Batch

工具箱右键 `outlet_to_basin` → **Execute as batch process**：

1. 每行填一个桥位 ID、正确出口坐标和唯一输出文件。
2. 方向、范围等共享项可 Fill Down；出口坐标和 ID 不可误填相同。
3. 先运行 M2/M11 两行，对照手工结果。
4. 通过后加入其余 8 桥，保存 Batch 的配置 JSON。

**Batch 配置 JSON 与 qgis_process 单次调用的 JSON 不是同一种格式。** 不把批处理保存文件直接塞进命令行。[S28]

### 9.4 算法 ID 在运行时发现

在 QGIS Python 控制台可执行下面的发现代码。它只列出本机算法并打印说明，不执行 DEM 计算：

```python
from qgis.core import QgsApplication
from qgis import processing

registry = QgsApplication.processingRegistry()

def grass_algorithm(module):
    matches = [
        a.id() for a in registry.algorithms()
        if a.id().split(":", 1)[0] in {"grass", "grass7"}
        and a.id().split(":", 1)[-1] == module
    ]
    if len(matches) != 1:
        raise RuntimeError("Check GRASS provider: " + repr(matches))
    return matches[0]

for module in ("r.watershed", "r.water.outlet"):
    algorithm_id = grass_algorithm(module)
    print(algorithm_id)
    processing.algorithmHelp(algorithm_id)
```

`grass7:` 不一定证明当前安装的 GRASS 主版本是 7；不要凭名称猜版本。不应在需要 GRASS 提供者时盲目启用 `--no-python` 或 `--skip-loading-plugins`。[S01][S02]

### 9.5 `qgis_process` 的可实施调用方式

在已初始化 QGIS 环境的命令行中，用实际模型路径：

```text
qgis_process help "D:/Foca_AutoHydro/recipes/outlet_to_basin.model3"
qgis_process run "D:/Foca_AutoHydro/recipes/outlet_to_basin.model3" -
```

末尾 `-` 表示从标准输入读取 JSON；至少包含 `"inputs": {...}`。参数来自本机成功的 Copy as JSON，不自行猜 `GRASS_REGION_*` 和输出字段。[S01]

普通 CPython 可以用下列函数调用已经验证的模型，无需 `import qgis`。**这只是执行器示例；模型、参数 JSON 和水文 QC 仍需按前文建立。**

```python
import json
import subprocess
from pathlib import Path

def run_qgis(executable, model_path, payload, log_dir):
    log_dir = Path(log_dir)
    log_dir.mkdir(parents=True, exist_ok=False)
    request = json.dumps(payload, ensure_ascii=False, indent=2)
    (log_dir / "request.json").write_text(request, encoding="utf-8")
    result = subprocess.run(
        [str(executable), "run", str(model_path), "-"],
        input=request.encode("utf-8"),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )
    (log_dir / "stdout.log").write_bytes(result.stdout)
    (log_dir / "stderr.log").write_bytes(result.stderr)
    (log_dir / "exit_code.txt").write_text(str(result.returncode), encoding="ascii")
    if result.returncode != 0:
        raise RuntimeError("QGIS failed; inspect " + str(log_dir))
    return result.stdout
```

`executable` 指向实际 `.exe`，并继承匹配的 QGIS/OSGeo4W 环境。若安装依赖 `.bat` 启动器，先初始化相应 Shell；不把未配置环境的普通终端当作已准备好。生产编排器还需设置任务时限、输出检查和失败状态。

### 9.6 必须检查的运行结果

退出码为 0 后，继续检查栅格可读、非全 NoData、CRS/完整仿射变换一致、流域 ID 完整、面积与像元计数一致、出口和水路正确。

GDAL `-tap` 只按分辨率整数倍对齐边界，不保证与任意已有原点完全一致。方向/积累错格后从 DEM 重算，不能插值修齐。[S05]

保存 `processing_request.json`、`grid_manifest.json`、`gis_qc.csv`。已通过的成果才进入本次参数目录；一个桥失败，不能静默沿用上一版该桥的面。

---

## 10. 生成设计降雨：先确定依据，再生成时间序列

### 10.1 继承的公式及单位

历史工作簿和 Rev.3 使用的关系为：[P3][P4]

\[
P(T,D)=1.15\times5.818\,T^{0.177}D^{0.455}
\]

其中 `P` 为 mm，`T` 为年，`D` 为 min。`1.15` 是当前历史方案已采用的 15% 增量。基础关系、增量因子、公式值、实际输入总雨量应分列；不能在 Excel、生成脚本和 HMS 中各乘一次 1.15。

该关系属于继承的项目依据。T500 的外推适用性、设计采用条件与未来气候修正需要单独论证；不能把这个 15% 自动解释成已经完成 2100 年、某 SSP 或某全球气候模型的分析。设计暴雨的重现期也不无条件等于模拟流量的统计重现期。

### 10.2 复现存档与重新计算公式值，必须明确选一种

| 工况 | Rev.3 实际输入总雨量，mm | 按公式的总雨量，mm，约值 | 有雨的 5 min 区间数 |
|---|---:|---:|---:|
| T100 D30 | 71.05020 | 71.049615 | 6 |
| T100 D60 | 97.38960 | 97.393590 | 12 |
| T100 D180 | 160.54920 | 160.553785 | 36 |
| T100 D360 | 220.08024 | 220.084367 | 72 |
| T500 D30 | 94.47000 | 94.466847 | 6 |
| T500 D60 | 129.48960 | 129.493529 | 12 |
| T500 D180 | 213.46920 | 213.470682 | 36 |
| T500 D360 | 292.62240 | 292.621940 | 72 |

这是对附件 `rain_scenarios_rev3.csv` 和八个雨量 CSV 的整理。微小差异来自历史输入的舍入，不能把它们当成新的气候效应。[P4]

- `archive_actual`：直接保留附件实际增量序列，用于历史复现；不再重乘增量。
- `formula_full_precision`：按明确公式重新生成，不在计算前过早舍入，建立新参数/工况版本。

同一对照中不能悄悄改变雨深、面积和 Lag 后，把差异全部归因于重现期。

### 10.3 雨型和时间轴

当前基线采用 **均匀雨 + Specified Hyetograph**。降雨历时 D 与控制计算时长 36 h 分开；D360 表示前 6 h 有雨，不是模型只算 6 h。

常规 DSS 增量雨量采用 `PER-CUM`，以时段末标记。降雨从 00:00 开始，第一笔 5 min 雨深标记在 00:05；D360 的 72 笔有雨记录为 00:05～06:00。之后明确补无雨零值至次日 12:00，整个 36 h 共 **432 个区间**。不要多添加一笔 00:00 的完整 5 min 雨量。[S19][S25]

与之相比，覆盖两端的 1 min **瞬时流量**有 2161 个时标。432 笔雨量、2161 笔流量都可以正确，不能为统一行数而插入虚假数据。

在同一场景内保存：模型事件起点、时间类型、间隔、雨量单位、时区处理规则。这里的 2000-01-01 是假定设计事件时钟，不是真实发生日期，不随电脑所在时区或夏令时自动偏移。

### 10.4 可单独使用的均匀雨 CSV 生成函数

以下是普通 Python 3 标准库代码，负责生成、核验 CSV；**它本身不写 DSS、不建立 HMS 工程**。旧档复现优先直接读取已有序列；新生成时从工况表传入核定总雨量。

```python
import csv
import math
from datetime import datetime, timedelta
from pathlib import Path

def write_uniform_rain(csv_path, total_mm, duration_min,
                       dt_min=5, window_min=2160,
                       start="2000-01-01T00:00:00"):
    counts = (duration_min, dt_min, window_min)
    if any(type(x) is not int or x <= 0 for x in counts):
        raise ValueError("Durations and interval must be positive integers")
    if duration_min > window_min:
        raise ValueError("Storm exceeds control window")
    if duration_min % dt_min or window_min % dt_min:
        raise ValueError("Both durations must be divisible by rainfall interval")
    total_mm = float(total_mm)
    if not math.isfinite(total_mm) or total_mm < 0:
        raise ValueError("Invalid rainfall depth")
    t0 = datetime.fromisoformat(start)
    wet_count = duration_min // dt_min
    all_count = window_min // dt_min
    increments = [total_mm / wet_count] * wet_count
    increments += [0.0] * (all_count - wet_count)
    if not math.isclose(math.fsum(increments), total_mm,
                        rel_tol=1e-12, abs_tol=1e-10):
        raise ValueError("Rainfall total mismatch")
    target = Path(csv_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("x", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(["datetime_end", "end_min", "increment_mm"])
        for i, depth in enumerate(increments, start=1):
            end_min = i * dt_min
            stamp = t0 + timedelta(minutes=end_min)
            writer.writerow([stamp.isoformat(), end_min, format(depth, ".15g")])
    return {"interval_count": all_count, "wet_interval_count": wet_count,
            "total_mm": math.fsum(increments), "csv": str(target)}
```

写出后还要重新读取 CSV 检查一次总量与时标。函数使用排他创建，避免覆盖已有输入；路径存在时应使用新的运行目录。输出用于输入 DSS 或 HMS 表格映射；不把 CSV 改扩展名当作 DSS。

将函数定义保存后，需要调用才会生成文件。例如生成一条历史总量策略的 T500 D360 场景：

```python
summary = write_uniform_rain(
    "D:/Foca_AutoHydro/runs/job_001/data/rain_T500_D360.csv",
    total_mm=292.62240, duration_min=360,
)
print(summary)  # 432 total intervals; 72 wet intervals
```

### 10.5 工况矩阵与控制历时

基础矩阵为 `T100/T500 × D30/D60/D180/D360`，共 8 个雨量工况；每个对 10 个桥位计算，共 80 个桥位案例。旧包仅有 70 个完整案例，新的端到端计算应以 **80 条有效过程线**为完成条件。

对每个桥、每个 T 分别比较各 D 的洪峰。Rev.3 的 M2 已测试历时包络从 T100 的 D360 变为 T500 的 D180，说明不能统一认定“6 h 必然最大”。[P4]

4 个离散历时只能确定“已测试历时中的最大值”。需要确定控制暴雨时，应在较高峰值附近加密历时；若最大值位于扫描边界，还需按目的扩展范围。新增历时、非均匀雨型、CN/Lag 敏感性分别标识，不混入相同定义的基准组。

新增 D 必须在核定降雨关系适用范围内；超范围先取得或验证相应历时的设计雨深依据。不能把 6 h 雨量直接均摊成 12 h/24 h 雨量，也不能无说明地无限外推当前公式。

Frequency Storm 是另一种构造设计雨的方法，不是当前均匀雨的必需步骤。采用时须另列雨型、总历时、峰位置、资料和面积折减依据，再独立比较。[S39]

---

## 11. HEC-HMS 界面全部操作：形成可运行、可复制的模板

### 11.1 优先恢复已有工程

先从本机原工程取得完整目录，在新目录打开并检查。保留 `.hms`、实际引用的 Basin/Met/Control/Run/Gage 等组件、外部 DSS、地形/地图及辅助文件；扩展名清单不是全部依赖的保证。

若已有成功工程，核对后复用；若仅剩 DSS 和报告，按本章恢复一个新模板，并标注“根据现存资料重建”。不要把恢复工程写成已找回原工程。

### 11.2 新建工程、Basin 与地理计算元素

1. **File → New**：新建 `Foca_Hum_Template`，单位 **Metric**，保存到模板工作目录。
2. **Components → Basin Model Manager → New**：建立 `Bridge_Basin_Base`。
3. 选中 Basin，**GIS → Coordinate System**，读取核定 SHP 的 `.prj` 或等价 CRS 信息。
4. 如果需要地形关联，**Components → Terrain Data Manager → New**，选核定 DEM，设置真实垂直单位；在 Basin 选择该 Terrain。集中式模型已有流域面积和参数时，Terrain 不是运行产汇流方程的强制前提。
5. **GIS → Import Georeferenced Elements**：类型选 Subbasins，选 `Subbasin_HMS.shp`，名称字段选 `Name`。
6. 检查 Watershed Explorer 中存在 `S_M2、S_M4、S_M5、S_M6、S_M8、S_M10、S_M11、S_M12、S_M13、S_M14` 共 10 个真实 Subbasin。

**View → Map Layers** 只加载背景，不能代替计算元素导入。原有同名元素需要更新位置时，使用 **Georeference Existing Elements** 并按名称匹配，避免重复导入。[S15][S16]

### 11.3 固定本轮拓扑

Rev.3 的 10 个子流域分别代表各桥上游支沟来水，独立出流。不要为使图面看起来连通而把它们串成主河 Reach。独立累计面积可以重叠用于不同控制点的独立分析；未来要连通演算时另建增量子流域网络版本。

导入河线/面并不能自动证明连接关系正确。若未来加入 Reach/Junction，必须核定每个单元上下游关系、增量面积和演算参数，再重新验收模板；不能复用当前独立模型的结果叠加当作主河总流量。

### 11.4 逐元素录入采用参数

点击 Subbasin，在 Component Editor 及相应方法页录入；也可用 **Parameters** 下对应 Global Editor 批量检查。字段以实际版本界面为准。

| 参数 | 历史复现基线/操作 | 检查 |
|---|---|---|
| Area | 从采用参数表输入 km² | 比较 GUI 实际值；不要默认 SHP 导入已保持所需小数精度 |
| Canopy / Surface | 按核定模板；当前简化恢复方案不添加额外截留/洼蓄机制 | 这些方法会改变损失和产流，不能无记录新增 |
| Loss Method | SCS Curve Number | 不能误选 Gridded SCS CN |
| Curve Number | 历史采用 74 | 74.758 是旧加权对照值，不偷偷替换 |
| Initial Abstraction | 历史关系取 `Ia=0.2S` 时约 17.848649 mm | 核对界面填入值或其默认推导规则；更改 CN 时同步更新 |
| Impervious | 历史报告另列的直接连通不透水率为 0% | 道路影响已在综合 CN 假定中考虑，不等于地面没有道路 |
| Transform | SCS Unit Hydrograph | 输入对应桥的 Lag，单位 min |
| Peak Rate Factor | 484，历史基线 | 不把 484 直接代入公制 `0.208A/Tp` 系数位置 |
| Baseflow | None，历史方案 | 总流量与直接径流在此假设下相同 |

面积采用值需直接从实际 `.basin`/GUI 回读。当前附件缺原 `.basin`，不能用输出推断值替代“已确认的原输入”。恢复阶段应明确采用 GIS 精度面积还是需要追查的历史面积；两者不符时记录差异并比较结果。[P4][S17][S18]

### 11.5 建立 8 个雨量站

**Components → Time-Series Data Manager → Precipitation Gages → New**，为每个工况建立唯一名称，如 `P_T100_D030_Uniform`。

**手动基准路线：** 选择 Manual Entry，单位选增量 mm，时间间隔 5 min。Manager 中选中 Gage，点 **Add Window**；或在 Watershed Explorer 右键 Gage → **Create Time Window**。建立完整事件时窗后，**选中 Gage 下的时窗子节点 → Table**，按实际时间行粘贴。核对 00:05 的第一笔代表 00:00～00:05，雨止时刻正确，雨后为 0，总量正确。仅点 Gage 本身不等于已打开时序表。先用一个场景成功验证再批量。[S20]

**自动化路线：** 将第 10 章结果写为独立输入 DSS，在 Gage 的 Data Source 选择 **Single Record HEC-DSS**，指定正确 DSS Filename 和 DSS Pathname。写入接口见第 13 章。先在 DSSVue 检查时间、单位、类型及总量，避免手工复制大量表格。[S20][S25]

输入 DSS 与计算输出 DSS 分开；不能为清除旧计算结果而删除雨量输入。

### 11.6 建立气象模型并给每个 Subbasin 指派雨量

1. **Components → Meteorologic Model Manager → New**，如 `Met_T100_D030_Uniform`。
2. Precipitation 选 **Specified Hyetograph**。
3. 在 Meteorologic Model 的 Component Editor → **Basins** 页关联本轮 Basin。
4. 展开 Met 下的降雨/雨滴节点，在所有 Subbasin 的统一表格 **Gage Selection** 列，逐行选择本工况 Gage。
5. 对当前空间均匀设计雨，10 桥可使用同一 Gage；报告注明这一假设。
6. 本轮不启用 **Total Override / Depth Override**，直接使用 Gage 实际总量；不要把 T100 的某站误给 T500，或在 D60 仍指向 D360。
7. **Missing Data** 选 **Abort the Compute with an Error Message**，不把缺雨量默认当 0。其他气象过程按恢复方案记录状态，无依据时不新增。

以上对应 4.14 的气象模型与 Specified Hyetograph 界面；旧版独立子流域页面截图不应混作本版的统一指派表。[S43]

Specified Hyetograph 能把累计降雨插值到计算时步；5 min 输入配合 1 min 计算是可行设置，但不会增加原始雨量的观测分辨率。[S19]

### 11.7 建立 Control Specifications

**Components → Control Specifications Manager → New**，如 `C_36h_1min`：

| 字段 | 恢复/新计算起点 |
|---|---|
| Start Date / Time | `01Jan2000` / `00:00` |
| End Date / Time | `02Jan2000` / `12:00` |
| Time Interval | `1 Minute` |

这是根据现有输出时标制定的恢复设置，原控制文件仍应优先核对。既有 1 min 输出不能证明原控制文件的全部设置，也不能据 5 min 雨量反推 5 min 计算。

在相同雨量、参数和起止时刻下，对 M2 和快速响应小流域比较实际可选的较粗步长与 1 min，例如 5、2、1 min。4.14 常规 Control 下拉范围最小为 1 min，以此为本轮最细基准；不提供无依据的 30 s Control 设置。比较峰值、峰时和洪量，不把输出抽样变化当作计算步长变化。[S42]

36 h 必须覆盖完整退水；若仍有显著尾流，应延长计算和明确的无雨输入，不能人为截断后算完整洪量。

### 11.8 建立 8 个 Simulation Run

**Compute → Create Compute → Simulation Run**，逐一选择 Basin、Met、Control。例如：

| 场景 ID | Gage | Met | Run |
|---|---|---|---|
| T100_D030 | P_T100_D030_Uniform | Met_T100_D030_Uniform | R_T100_D030 |
| T100_D060 | P_T100_D060_Uniform | Met_T100_D060_Uniform | R_T100_D060 |
| T100_D180 | P_T100_D180_Uniform | Met_T100_D180_Uniform | R_T100_D180 |
| T100_D360 | P_T100_D360_Uniform | Met_T100_D360_Uniform | R_T100_D360 |
| T500_D030 | P_T500_D030_Uniform | Met_T500_D030_Uniform | R_T500_D030 |
| T500_D060 | P_T500_D060_Uniform | Met_T500_D060_Uniform | R_T500_D060 |
| T500_D180 | P_T500_D180_Uniform | Met_T500_D180_Uniform | R_T500_D180 |
| T500_D360 | P_T500_D360_Uniform | Met_T500_D360_Uniform | R_T500_D360 |

每个 Run 检查 Output DSS File、输出变量和间隔；保存 Precipitation、Loss、Excess、Outflow/FLOW 等所需结果，需要内部一致性复核时另保存单位线。先用 All 输出建立基准，再按实际可用选项确定 Selected 输出集合，不凭变量中文名猜 DSS pathname。

Run 的 **Ratio** 基线选 **None**，不再施加 Precipitation Ratio 或 Flow Ratio。**States** 页确认 Start States 不引用其他事件的旧状态；当前基线从本轮组件规定的初始条件开始。确需比值或继承状态时另建情景并记录依据。[S21]

4.14 的输出间隔默认等于计算间隔，也可以是其整数倍；若要原生 1 min FLOW，就不能把计算步长设为 5 min 再称为原生 1 min 结果。更改输出选项后需重新计算。[S21]

8 个 Run 可以共享一套**固定不变**的 Basin 和 Control。若改变面积、CN、Lag、雨型或控制条件，应复制相应组件并重连，或为工况复制完整工程。仅新建 Run 不会冻结共享组件。[S21]

### 11.9 手动计算、查看结果、保存基准

1. 保存项目，选择一个 Run，执行 Compute，查看 Message Log。
2. 在 Results 中检查 M2 与 M11 的 Graph、Summary Table、Time-Series Table；确认有入雨、净雨、洪峰和完整退水。
3. 同时在输出 DSS 检查 10 个桥均有正确 FLOW，而不是只看软件显示进度结束。
4. 保存 GUI 基准的工程、日志、DSS、版本、输入表和截图。截图用于说明，原始数值另存。
5. 先完成一个成功基准，再完成 8 个 Run；缺失的 Q100 D360 要优先补成新计算完整结果。

旧 Q100 D360 峰值与新算值可能不完全一致。差异须通过面积精度、雨深舍入、CN、Ia、Lag、PRF、时步、时间窗逐项追查；不能为了对齐峰值暗改参数。

---

## 12. 自动更新和运行 HMS：解决 GIS 与模型之间真正的接口

### 12.1 先区分“自动计算”与“自动更新模型”

官方脚本可以运行已经存在的 Run；它不会自动识别 QGIS CSV，更不会自动更新面积、CN 和 Lag。因此，完整链条必须有一个版本受控的模型输入适配层。

| 步骤 | 输入 | 产物 | 本手册提供的内容 |
|---|---|---|---|
| 模板验收 | 第 11 章成功工程 | 固定版本模板及 GUI 基准 | 可直接执行的界面步骤 |
| 参数映射 | `parameters.csv`、桥位名、模板 | 参数化的完整工程副本 | 必须实现并验证的规则 |
| 工况映射 | 雨量、场景表 | Gage/Met/Control/Run 的正确引用 | 必须实现并验证的规则 |
| HMS 求解 | 已存在且有效的 Run | 日志及 DSS | 官方支持的脚本入口 |
| 结果验收 | 本次 DSS 与输入清单 | 通过检查的数据集 | 第 13～14 章规则 |

### 12.2 实施项目专用模板适配器

建议类名 `Hms414TemplateAdapter` 只是待开发名称，**不是 HMS 官方 API，也不是本次已经交付的程序**。不要编造 `setLag()`、`addSubbasin()` 等未经核实的方法。[S11][S13][S38]

1. **锁定真实模板。** 保存 HMS 构建版本、完整文件、编码、所有组件名、元素清单、方法、引用关系和 SHA256。
2. **识别实际字段。** 在该版本 GUI 中一次只改一个元素的一个参数，保存前后副本并比较，确认 Area、CN、Ia、不透水率、Lag、PRF 位于哪个文件/元素块和单位。不凭记忆拼 `.basin` 语法。
3. **建立明确映射。** 用 `bridge_id → hms_name → 元素块` 一一对应；场景用 `scenario_id → Gage/Met/Control/Run` 对应。
4. **结构化更新。** 在任务副本中解析组件，要求每个目标恰好匹配一次，只改允许字段。拒绝全文替换 `74` 或按固定行号改值；同一数值可能还出现在其他元素、日期或路径中。
5. **检查依赖。** CN 与 Ia 同步，面积与采用口径一致；几何更新不能只改面积而保留误导性的旧边界。Gage 外部 DSS、时窗、Met 指派及输出路径都须同步。
6. **回读校验。** 再次解析生成文件，逐桥逐字段与输入参数表对照，输出 `hms_parameter_diff.csv`；未列入允许范围的拓扑/方法变化要中止。
7. **界面验收。** 第一次生成、版本升级或模板结构变化后，用 GUI 重开，检查 Global Editor、气象和控制，再运行基准与脚本比对。

首版适配器只支持固定 10 桥拓扑下的参数/工况变化。新 DEM 若改变单元数量或连接关系，先建立并验收新模板，不能让脚本猜测新网络。

公开 `JythonHms.SetLossRateValue()` 支持部分损失参数，例如 `SCSCurveNumber`、`SCSInitialAbstraction`、`PercentImperviousArea`，需先打开对应 Basin 并核对方法。它的存在并不覆盖面积、Lag、所有组件创建与地理更新；首版可统一采用已验证的模板适配路线。[S38]

### 12.3 官方 Jython 单 Run 计算脚本

以下为官方接口依据的最小示例；路径和 Run 应由已验收任务生成。**由 HMS 启动，不在普通 Python 3 或 QGIS 控制台运行。**[S11][S12][S13]

```python
# compute_one.py -- HEC-HMS embedded Jython
from hms.model import Project
from hms import Hms

project = None
try:
    project = Project.open("D:/Foca_AutoHydro/runs/job_001/hms/Foca_Hum.hms")
    project.computeRun("R_T100_D360")
finally:
    try:
        if project is not None:
            project.close()
    finally:
        Hms.shutdownEngine()
```

`Project.open()` 接收完整 `.hms` 路径；`computeRun()` 为 void 返回，不能写成 `if not project.computeRun(...):` 判失败。`close()` 会保存组件，所以只在运行副本上操作。不要混用另一套包装接口 `OpenProject(name, directory)` 与本对象接口。[S13][S38]

HMS 的 Jython 脚本避免 f-string、pathlib 等 Python 3 特性。这里的程序控制与文件整理可由外部 Python 3 完成，但 `import hms.model` 属于 HMS 环境。

### 12.4 从 Windows 启动

示例批处理中的安装目录必须改为实际位置；目标任务目录和工程应已存在。使用软件自带启动器，保留匹配的 Java/原生库环境，不手动拼出未经验证的 classpath。

```bat
@echo off
setlocal
set "FOCA_HMS_DIR=C:\Program Files\HEC\HEC-HMS\4.14"
set "FOCA_JOB_DIR=D:\Foca_AutoHydro\runs\job_001\hms"
cd /d "%FOCA_HMS_DIR%"
if errorlevel 1 exit /b 20
call hec-hms.cmd -script "%FOCA_JOB_DIR%\compute_one.py" > "%FOCA_JOB_DIR%\hms_console.log" 2>&1
set "FOCA_HMS_RC=%ERRORLEVEL%"
exit /b %FOCA_HMS_RC%
```

`-script` 使用普通 ASCII 连字符。安装位置不是文档中固定的历史路径；路径里有空格要正确引用。[S12]

### 12.5 批量工况的可靠组织方式

首版采用“一个场景、一个任务目录、一个工程副本、一个输出 DSS”，顺序计算。外部 Python 3 依场景表创建工作副本、执行适配器、启动固定批处理、保留日志，随后取数验收。

另一种做法是单工程预建 8 个 Run，固定所有共享参数后逐次 `computeRun(run_name)`。两种均可，但都不能让多个进程同时写同一工程、同一输出 DSS。计算前确认所有绝对输入引用已本地化；仅复制文件夹不保证引用随之改变。官方 Import Simulation Run 可带入组件及相关外部数据，可用于受控迁移。[S21]

不要无差别 `computeAll()`：工程里可能还有优化、深度面积分析等其他计算。也不要把 `CopyRunResults()` 复制成功当作本次求解完成，它可能只是复制旧结果。[S13][S38]

### 12.6 成功条件必须同时成立

- 本次输入、模板、场景和组件引用已保存并通过回读。
- 进程正常结束，日志无计算失败、取消或缺数据等未解决问题。
- 输出 DSS 为本次指定产物；不能从模板遗留文件偷取旧 FLOW。
- 预期 10 个元素均有本工况的 FLOW，类型、单位、首末时刻、间隔正确。
- 第 14 章的水量、峰值、时间和完整性检查通过。

**DSS 存在、修改时间变新、进程退出码为 0，都不能单独作为成功证明。** 历史 T100 D360 的缺 FLOW 说明必须检查数据内容。[P4]

---

## 13. DSS 自动读取与 CSV 标准化

### 13.1 先识别数据集，再导出

DSS pathname 有 A/B/C/D/E/F 六部分。先在 DSSVue 的 Catalog 检查实际路径，再建立配置映射；不能仅按“文件名包含 500”或“桥名出现在任意位置”选记录。

本项目旧档不同 T 的文件可能同用 `RUN:D180` 等 F 部分。因此数据身份至少包括：**源文件及 SHA256、场景 ID、元素名、参数/变量、时间间隔、Run 标识和有效时间窗**。D 部分为数据块日期，不是独立水文场景；跨日读取须覆盖完整数据集。[S23][S25]

Rev.3 的 `dss_catalog.csv` 有 2710 行目录记录，这不代表 2710 条独立洪水过程线。应把同一序列的多个日期块按规则归并读取，然后检查时标、重叠值和缺口。[P4]

### 13.2 路线 A：DSSVue 自带 Jython

先在 DSSVue 手动打开一个输出 DSS，筛选正确的桥位和 FLOW，查看表格/曲线、单位、数据类型和完整时间窗。之后把同样的选择写入自动导出配置。

命令行可把脚本路径直接传给 DSSVue；不要照搬 HMS 的 `-script` 参数：[S22]

```bat
"C:\实际安装目录\HEC-DSSVue.exe" "D:\Foca_AutoHydro\scripts\export_one.py"
```

以下为读取一个已核定 pathname 的最小官方接口示例。路径文字为示例，运行前必须用真实 Catalog 值替换。导出后仍须执行 13.4 和第 14 章检查。

```python
# export_one.py -- HEC-DSSVue Jython
import csv
from hec.heclib.dss import HecDss
from hec.heclib.util import HecTime

dss_path = "D:/Foca_AutoHydro/runs/job_001/hms/results.dss"
pathname = "/FOCA_HUM/S_M2/FLOW/01JAN2000/1MIN/RUN:R_T100_D360/"
csv_path = "D:/Foca_AutoHydro/runs/job_001/data/flow_M2_raw.csv"

dss = HecDss.open(dss_path, True)
try:
    series = dss.get(pathname, True)
    if series.getNumberValues() <= 0:
        raise RuntimeError("No values for the selected DSS dataset")
    times = series.getTimes()
    values = series.getValues()
    output = open(csv_path, "wb")
    try:
        writer = csv.writer(output)
        writer.writerow(["hec_time", "value", "units", "type", "pathname"])
        for i in range(series.getNumberValues()):
            stamp = HecTime(times.element(i))
            stamp.showTimeAsBeginningOfDay(True)
            writer.writerow([str(stamp.dateAndTime(4)), values[i],
                             str(series.getUnits()), str(series.getType()),
                             pathname])
    finally:
        output.close()
finally:
    dss.done()
```

`open(..., True)` 要求已有文件，防止拼错路径创建空 DSS；`get(..., True)` 请求完整时段。`getTimes()` 返回的时间要用 HecTime 处理，不能盲当 Unix 秒。先建立 CSV 父目录，并将源文件、场景及正式时间解析格式另存元数据。[S23][S24]

批量导出程序应按配置遍历 8 个工况 × 10 个桥，并输出每个选择的实际 pathname。选择到 0 条或多条不符合预期的逻辑数据集都要报错，不能随意取第一条。

### 13.3 路线 B：官方 `hecdss`，用于普通 Python 读写 DSS

HEC 官方有 `hec-dss-python` 项目，包名 `hecdss`。本次核对了发布版 **0.1.33** 的文档和发布包接口。它负责 DSS 读写，不能替代 HMS 求解器。[S26][S27]

建议在独立的 64 位 Python 环境完成小样测试，再锁定依赖版本；不要直接改变 QGIS 捆绑环境。该版 Windows 原生库为 x64。包元数据虽写 Python≥3.8，但源码使用标准库 `zoneinfo`，不能据此保证 3.8 可用；可选择项目可控的 64 位 Python 3.11 并实测。安装成功不等于 DLL 读写已验证。

在选定环境里安装固定版本，例如 Windows PowerShell：

```powershell
& 'D:/Foca_AutoHydro/.venv_report/Scripts/python.exe' -m pip install hecdss==0.1.33
```

该路径须换成实际环境；安装后运行下面的小样。通过后锁定整套依赖版本与原生库，不仅记录包名。

下面是 **15 min、总雨量 3 mm 的接口测试**，不是设计暴雨。接口名称已核对，仍需在你的 Windows 环境实测，并用 DSSVue复核时标。

```python
from datetime import datetime, timedelta
from pathlib import Path
import numpy as np
from hecdss import HecDss, RegularTimeSeries

target = Path("D:/Foca_AutoHydro/temp/rain_api_test.dss")
target.parent.mkdir(parents=True, exist_ok=True)
if target.exists():
    raise FileExistsError("Use a fresh test file")
t0 = datetime(2000, 1, 1, 0, 0)
rain_mm = [1.0, 2.0, 0.0]
times = [t0 + timedelta(minutes=5 * (i + 1)) for i in range(len(rain_mm))]
path = "/FOCA_HUM/GAGE_TEST/PRECIP-INC//5Minute/TEST_API/"
series = RegularTimeSeries.create(
    values=rain_mm, times=times, units="MM", data_type="PER-CUM",
    interval="5Minute", time_zone_name="", path=path,
)
with HecDss(str(target)) as dss:
    status = dss.put(series)
    if status != 0:
        raise RuntimeError("DSS write status: {}".format(status))
with HecDss(str(target)) as dss:
    check = dss.get(path, startdatetime=times[0],
                    enddatetime=times[-1], trim=False)
    if check is None or list(check.times) != times:
        raise RuntimeError("DSS round-trip timestamps differ")
    if len(check.values) != len(rain_mm) or not np.allclose(
            check.values, rain_mm, rtol=1e-10, atol=1e-10):
        raise RuntimeError("DSS round-trip rainfall differs")
    if check.units.upper() != "MM" or check.data_type.upper() != "PER-CUM":
        raise RuntimeError("DSS metadata differs")
    check.to_csv(str(target.with_suffix(".csv")))
```

测试通过后，把 `rain_mm` 和 `times` 换成第 10 章核验后的完整 432 区间输入，并写成每个场景唯一 pathname；写完必须读回比较。生产雨量另用新文件，不复用测试 Gage。

生产函数还要验证 values/times 长度相等、时间严格递增且所有相邻差均为核定间隔；不能只根据前两个时间点判定全序列合格。

取 FLOW 时同样使用 `dss.get(path, startdatetime=..., enddatetime=..., trim=False)` 指定完整时窗，再检查返回时标。实际目录可从 `get_catalog().rawCatalog` 获取。该接口按日期窗口读取跨块数据，不靠 pathname 中单个 D 日期判断已读完整。[S26][S27]

HMS 4.14 已不支持 DSS 6；遇到旧 DSS 先保留原件，再通过官方工具迁移为 DSS 7 并核对数据，不能直接改文件扩展名或在唯一原件上尝试转换。[S14]

### 13.4 导出后统一质量规则

| 检查项 | 规则 |
|---|---|
| 时间 | 解析实际 HecTime 或返回 datetime；转换到明确的模型事件时间 |
| 时间窗 | 与 Control 对应；跨日无缺口、重复时标或无解释的额外时段 |
| 间隔 | 雨量 5 min、FLOW 1 min 为当前基线；新工况从配置读取 |
| 类型 | `PER-CUM` 增量雨、`INST-CUM` 累计量、`INST-VAL` 瞬时流、`PER-AVER` 时段平均分开 |
| 单位 | 核对 mm、m³/s；若是英制则做明确转换并保留原单位 |
| 缺测 | 使用读取库/官方规则识别缺测；不能只检测 NaN，更不能把缺测当 0 |
| 值域 | 本模型雨量与直接出流应非负；负值调查来源，不直接裁零 |
| 重叠块 | 同时标重复记录须一致，否则失败；不能后读覆盖先读来掩盖冲突 |
| 尾流 | 判断时窗是否足够，不靠人为追加一个零点制造完整退水 |
| 新旧身份 | 每个结果绑定本次 Run/参数/输入清单；不能自动回退到旧 CSV |

### 13.5 一套规范数据，兼容旧报告的表格

生产数据推荐长表，每行一个时刻一个桥位：

```csv
run_id,scenario_id,bridge_id,datetime,elapsed_min,Q_m3s,units,data_type,source_file_sha256,pathname
```

元数据另存 `series_metadata.json`，包含模型版本、读取库版本、首末时刻、间隔、证据状态和校验摘要。不要只保留舍入到两位小数的展示表。

需要沿用 Rev.3 图表时，再从已核验长表派生 `hydro_T500_D180_1min.csv` 这种宽表：`elapsed_min,M2_m3s,...,M14_m3s`。不能从文件夹随意选择“最新 CSV”；按运行清单列出的路径读取。

证据状态建议统一为：

- `complete`：完整过程线通过本轮检查。
- `peak_only`：只有可追溯历史峰值，峰时与洪量为空。
- `failed`：本次计算/读取失败，不发布数值。
- `not_run`：未计算，不等于零流量。

与旧 `scenario_statistics.csv` 的 `summary_only` 等用词建立明确映射，保留 `evidence_raw`。旧档模式允许如实报告 T100 D360 的 `peak_only`；新的全流程计算不能因此免除补算要求。

---

## 14. 水文与数值校核：决定哪些结果可以进入报告

### 14.1 输入链先校核

每个案例保存 GIS 几何面积、HMS 实际输入面积、CN、Ia、不透水率、Lag、PRF、雨深、雨型、D、T、时步及来源。报告不能只显示一列 Area 却在不同章节使用不同精度。

| 面积字段 | 含义 | 证据 |
|---|---|---|
| `area_geometry_km2` | 本版 GIS 汇水边界的几何面积 | 矢量、栅格和计算口径 |
| `area_hms_input_km2` | 本次实际进入 HMS 的面积 | 生成工程回读及 GUI/组件核对 |
| `area_effective_diagnostic_km2` | 从输出体积/净雨或单位线诊断的面积 | 计算公式、输出来源；非独立输入证据 |

Rev.3 中 Q500 的部分有效面积与四位小数面积相符，例如 M2≈8.7000、M11≈0.0651、M12≈0.2381 km²。这支持“结果与该精度面积一致”的判断；缺少原 `.basin` 时仍不能称为“已读取确认的原输入”。[P4]

### 14.2 SCS 损失与净雨

对无另列不透水面积、采用 CN 的历史简化模型：[S17]

\[
S=\frac{25400}{CN}-254,\qquad I_a=0.2S
\]

\[
P_e(P)=\begin{cases}
0,&P\le I_a,\\
\dfrac{(P-I_a)^2}{P-I_a+S},&P>I_a.
\end{cases}
\]

这里 P、Pe 是**累计深度，单位 mm**。对每个时段，先累计降雨，再计算累计净雨，最后差分得到该时段净雨。不能把每一笔 5 min 雨量代入公式并每次重新扣初损。

若输入了不同的 Ia，按实际 Ia 而非强行 0.2S 复算；若直接连通不透水率、Canopy、Surface 或基流变化，相应调整核验方程。检查 `降雨 = 损失 + 净雨` 的定义和时间范围一致，不把不同累计/增量变量混加。

### 14.3 峰值、峰时、洪量

对 `INST-VAL` 流量：

\[
Q_p=\max_i Q_i,\qquad
V=\sum_i\frac{Q_i+Q_{i+1}}{2}\,(t_{i+1}-t_i)
\]

积分中的时间差须用 **秒**；m³/s × s 得 m³。峰时保存事件起点后的 min 及日期时间；并列最大值默认取首个时刻，同时记录并列范围。

对 `PER-AVER`，应按每个记录所代表的实际区间计算 `ΣQavg×区间秒数`，不能不加区分地套梯形积分。DSS 类型、时间约定和缺测规则以官方定义为准。[S25]

对当前独立子流域、无额外储水和基流、完整退水的模型，理论直接径流体积为：

\[
V_{expected}=1000\,A_{HMS}\,P_e
\]

其中 A 是实际输入 km²，Pe 是 mm。相对偏差 `100×(V−Vexpected)/Vexpected`，分母为零时另用绝对误差，不产生无穷或 NaN。

**不能先用 `A=V/(1000Pe)` 反算面积，再把同一 V 代回做“独立水量平衡验证”。** 这只能说明代数自洽。缺原面积时应降低证据级别，保留诊断，待恢复实际输入后再做独立对照。

### 14.4 单位线与卷积复核的边界

若单位线确为对 1 mm、指定脉冲时长的响应，单位为 m³/s/mm，则完整单位线有：

\[
\int u(t)\,dt=1000A\quad[\mathrm{m^3/mm}]
\]

按与单位线相同的计算间隔取得增量净雨 `pe[j]`，离散叠加为 `Q[k]=Σpe[j]×u[k−j]`，索引及初始时刻以实际存储约定校对。该形式的 u 已是单位深度有限脉冲响应，不能再无依据额外乘一次时间步。[S18][P4]

先将 5 min **总雨**累计，并在事件起点设置累计雨量 0；按 HMS 规则把累计总雨线性插值到 1 min 计算时标。随后依据实际 CN、Ia 计算这些时标的累计净雨，再差分得到 1 min 增量净雨，最后与相同脉冲时长的单位线卷积。不能对已计算的 5 min 净雨直接均分/插值；非线性损失使两者不同。单位线脉冲长度也不是设计暴雨总历时 D。[S19]

这类复核可以发现时标、单位、输入错配。其极小数值误差不能证明 CN/Lag 或设计洪峰与真实洪水同样精确。若只有部分输出，列出实际完成的检查，不复制旧报告的“全部通过”。

### 14.5 工况统计和历时包络

生成 `scenario_statistics.csv` 时，按 `run_id + scenario_id + bridge_id` 唯一；scenario_id 在该运行内必须对应完整、唯一的场景定义。与第 2.5 节场景表按键连接，保留雨型、雨量策略、计算步长和起止时间，避免敏感性场景撞键。建议字段为：

```csv
run_id,scenario_id,parameter_set_id,T_year,D_min,rain_pattern,rain_policy,compute_dt_min,control_name,start,end,bridge_id,Qpeak_m3s,t_peak_min,V_m3,rain_mm,excess_mm,area_hms_input_km2,evidence_status,source_file_sha256
```

固定参数版本、T、雨型、雨量策略、计算步长和控制时窗，仅比较 D 的变化，逐桥求最大洪峰并保存 D、峰时、该案例洪量和证据。时步/参数敏感性另分组。`V_at_peak_case` 是控制洪峰案例的洪量；另求的 `Vmax` 可能出现在另一 D，不能混成一列。

旧档包络包含 `peak_only` 时，明确标为“含历史峰值汇总的已测试历时包络”；如 M2 的 T100 D360 被选中，仍不能填入其峰时/洪量。新计算得到完整 D360 后更新证据，而不是继续保留旧状态或强行匹配旧值。

### 14.6 自动检查与工程判断分层

| 层次 | 典型检查 | 失败时 |
|---|---|---|
| 数据结构 | ID、单位、类型、时标、行数、唯一性、完整场景 | 停止统计与出正式结果 |
| 输入一致性 | GIS→参数→HMS 回读、雨量实际总量、组件映射 | 修正输入后重算 |
| 数值一致性 | 净雨、水量、尾流、单位线/卷积，适用时 | 查数据定义、时步、面积和窗口 |
| 复现性 | 相同模板 GUI 与脚本的全序列、峰值、峰时、洪量 | 查运行环境和输入差异 |
| 工程合理性 | 分水岭/出口、流路、参数适用性、历时和时步敏感性 | 更新依据、模型或边界 |
| 外部验证 | 实测雨洪、历史洪水、可靠独立研究 | 说明观测和方法差异，不能用内部代数检查替代 |

数值容差写入 `qa_policy.json`，区分输入舍入、浮点误差、离散积分和工程比较。容差值应经基准测试确定，不把示例的 `1e-10` 或随意的 1% 当作设计规范标准。工程判断不宜伪装成只有一个布尔值的“全自动正确”。

---

## 15. 把现有 Rev.3 改造成可更新的 LaTeX 报告

### 15.1 保留既有报告结构，替换数据生产方式

附件使用 A4、11 pt、英文 `report` 文类、XeLaTeX、TeX Gyre Termes/Heros；正文 11 章、附录 3 章，原成品 43 页。参考文献目前在 `thebibliography` 内，不需要凭空增加 BibTeX/Biber 步骤。[P4]

新数据可能改变页数，43 页是原版事实，不是新报告必须维持的数字。可保留既有视觉样式，优先解决数据来源与正文同步。

### 15.2 章节—数据—生成物对应表

| 既有章节 | 权威输入 | 应自动生成/同步的内容 |
|---|---|---|
| 封面、摘要、修订记录 | 项目元数据、运行清单、已验证汇总 | 日期、修订号、场景数、桥数、关键峰值、计算/存档模式 |
| 1 项目背景与范围 | 路线、桥位对应、项目依据 | 桥位清单、位置图；工程背景由人核定 |
| 2 区域水文与研究依据 | 原研究及采用降雨关系 | 资料表、来源、适用范围；不由 DEM 自动编造气象事实 |
| 3 流域与地形 | 本轮 GPKG、DEM、地形统计 | geometry、terrain 两表，流域总图、M2 详图 |
| 4 软件与模型框架 | 实际模板/工程清单 | 方法、拓扑、软件版本、组件关系；截图要与本轮一致 |
| 5 设计暴雨与工况 | 实际雨量 CSV、公式元数据、场景表 | 两频率雨量表、雨型与输入总量图 |
| 6 损失与汇流参数 | 实际输入参数、净雨、单位线、采用依据 | Lag 表、损失图、M2 算例、CN 敏感性表/图 |
| 7 建模和计算流程 | 本轮运行配置与日志 | 实际组件名、计算时步、输出间隔、取数方式 |
| 8 M2 与原研究对照 | 原研究对应桥、相同 T/D 的统计 | 同频同历时比较表/图、差异解释 |
| 9 桥位洪水结果 | 完整时序、案例统计、包络、QA | Q100/Q500 表、包络、历时图、过程线、面积审计 |
| 10 工程应用 | 水文结果及实际具备的水力/工程资料 | 适用工况、限制与后续接口；不能新增不存在的水位/冲刷结果 |
| 11 结论 | 与摘要相同的结果对象 | 洪峰、控制历时、缺档状态、主要限制自动同步 |
| 附录 A 完整案例 | 仅 `complete` 案例 | 峰值、峰时、洪量，行数由数据得出 |
| 附录 B 其他桥 Q500 曲线 | 已核验时序 | 各桥四历时图；缺案例时明确标识 |
| 附录 C 原研究指标 | 原研究表格、桥涵对应说明 | 原研究数据及页码，不按相同编号强配现桥 |

复核 CN 敏感性时，若只用 SCS 公式重算净雨和体积，就只能报告该层结果；要报告洪峰敏感性，必须再经单位线/完整 HMS 变换计算。

### 15.3 13 个真实表格片段必须全部接入

| 既有文件，均位于 `data/` | 生成依据 |
|---|---|
| `geometry_rows.tex` | GIS 面积、采用长度、来源、Lag；区分实际与类比 |
| `terrain_rows.tex` | 高程及百分坡度统计 |
| `rain100_rows.tex` | T100 实际雨量与设计依据 |
| `rain500_rows.tex` | T500 实际雨量与设计依据 |
| `lag_rows.tex` | 采用 Lag、计算/继承依据 |
| `sensitivity_rows.tex` | 明确方法的 CN 等敏感性结果 |
| `m2_comparison_rows.tex` | M2 同频同历时与原研究比较 |
| `q100_rows.tex` | T100 各桥各历时及证据状态 |
| `q500_rows.tex` | T500 各桥各历时及证据状态 |
| `envelope_rows.tex` | 每桥各 T 的已测试历时洪峰包络 |
| `area_audit_rows.tex` | GIS/实际输入/输出诊断面积及证据 |
| `complete_rev3_rows.tex` | 只含完整过程线案例；新修订可改中性文件名并同步调用 |
| `old_rows.tex` | 原研究桥涵估计，保持独立来源 |

表格列序须与 `main.tex` 对应的表头一致。生成程序不仅要写行内容，还应检查预期列数、桥位排序、单位、脚注与缺失值显示。

### 15.4 改造 `report_values.json` 的位置数组

将旧 JSON 中难以辨认的数组映射为具有字段名的 `report_payload.json`。不要凭第 3 列或第 7 项永久代表某个指标。建议结构：

```json
{
  "metadata": {
    "report_revision": "NEW_REVISION",
    "data_run_id": "job_001",
    "analysis_mode": "archive_report",
    "hms_rerun_performed": false,
    "report_language": "en"
  },
  "counts": {
    "active_bridges": 10,
    "expected_bridge_cases": 80,
    "complete_hydrographs": 70,
    "peak_only_cases": 10
  },
  "peaks": {
    "M2": {
      "T500": {
        "Qpeak_m3s": 103.84871873128493,
        "D_min": 180,
        "evidence_status": "complete"
      }
    }
  }
}
```

以上为存档模式的结构示例。计数由数据计算；新计算的布尔值由实际执行记录生成。JSON 用 `null` 表示缺失，禁止非标准 `NaN`；缺失值不能先转换为 0 再绘图或计算包络。

---

## 16. 自动生成表格、动态正文和图件

### 16.1 每次生成的统一入口

拟实现 `generate_report_data.py`，按运行清单读取已通过校核的输入，依次完成：

1. 检查数据 schema、ID、场景数和证据状态。
2. 计算所有案例统计、包络、比较指标与必要派生量。
3. 写出规范 CSV 和具名字段 JSON。
4. 生成 13 组表格行与正文数值宏。
5. 重绘正文实际使用的图件，记录源数据和生成参数。
6. 输出本次 `report_input_manifest.json`，列出每个表/图依赖的数据哈希。

这个脚本名是待实施模块，附件没有该程序。首次阶段可以只接入 Rev.3 CSV；后续将数据入口换成新 DSS 导出的同结构数据，不另建第二套统计公式。

### 16.2 数值统一：原始精度、展示精度分别处理

内部运算保持导出精度；只在展示时格式化。例如面积 6 位小数、流路 2 位小数、洪峰 2～3 位小数、体积按表格用途统一。具体位数写成格式策略，不代表测量精度。

同一峰值在摘要、正文、表和图注引用同一指标；不再手工抄四次。完整性说明也由状态生成。例如旧档模式应明确“70 条完整过程线；T100 D360 10 个案例只有历史峰值”，新算齐全时则自动更新。

### 16.3 最小改造：生成 LaTeX 宏

在 `main.tex` 导言区添加：

```latex
\input{data/auto_values.tex}
```

由脚本生成示例宏：

```latex
\newcommand{\ActiveBridgeCount}{10}
\newcommand{\CompleteHydrographCount}{70}
\newcommand{\MtwoPeakTfive}{103.85}
\newcommand{\MtwoPeakDurationTfive}{180}
```

把摘要、算例、结论中相应常数替换为这些宏。普通 `\newcommand` 的宏名不要含数字/下划线，例如 `\Q500_M2` 不能直接当作所想的完整命令名。日期、报告编号、页眉版本、模型版本和数据状态也要统一生成，不能只更新表格。

### 16.4 需要条件段落时使用 Jinja2

Jinja2 可以生成 tex。为减少与 LaTeX 花括号冲突，采用自定义分隔符，并启用 `StrictUndefined`，让漏字段立即失败。[S31]

```python
from jinja2 import Environment, FileSystemLoader, StrictUndefined

env = Environment(
    loader=FileSystemLoader("templates/report"),
    undefined=StrictUndefined,
    block_start_string="((*", block_end_string="*))",
    variable_start_string="((", variable_end_string="))",
    comment_start_string="((#", comment_end_string="#))",
    autoescape=False,
    keep_trailing_newline=True,
)
```

模板可以写：

```latex
\newcommand{\CompleteHydrographCount}{(( counts.complete_hydrographs ))}
((* if metadata.hms_rerun_performed *))
The model was rerun for the cases documented in the run manifest.
((* else *))
This report reprocesses archived results; no new HEC-HMS run was performed.
((* endif *))
```

关闭 HTML 自动转义不等于不需要转义 LaTeX。来自 CSV 的桥名、路径、说明等普通字符串要处理 `\ { } $ % & # _ ~ ^`；数学公式和可信模板代码与普通数据字段分开管理。一个可复用的普通文本转义函数是：

```python
def latex_escape_text(value):
    text = str(value)
    mapping = {
        "\\": r"\textbackslash{}", "{": r"\{", "}": r"\}",
        "$": r"\$", "%": r"\%", "&": r"\&", "#": r"\#",
        "_": r"\_", "~": r"\textasciitilde{}",
        "^": r"\textasciicircum{}",
    }
    return "".join(mapping.get(char, char) for char in text)
```

不对已经转义的文本反复转义；数字先检查有限性，再格式化。生成后扫描未替换的 `((...))`、占位词及跨版本残留说明。模板化工程结论时只填已有事实和经核定规则，不能让自动文字替你创造设计结论。

### 16.5 图件生成清单

| 图件 | 数据 | 必须保留的信息 |
|---|---|---|
| 雨深/雨强图 | 实际输入序列、公式汇总 | T、D、单位、均匀雨假定、公式与实际值区别 |
| 损失划分 | 累计雨、损失、净雨 | 累计/增量定义，不混用轴 |
| 各桥 Q(t) | 已核验完整时序 | 时间单位、Q 单位、T/D、参数版本、图例 |
| 洪峰—历时 | 同一桥同 T 的案例统计 | 离散测试历时；缺项不画成零 |
| T100/T500 包络 | `bridge_envelopes.csv` | 各自控制 D、峰值证据，不暗示同 D |
| M2 对照 | 同频同历时新旧数据 | 面积/参数/方法差异；旧峰值不假配新曲线 |
| CN 敏感性 | 对应分析产生的表 | 明确是净雨/洪量还是重跑后的洪峰 |
| 流域地图 | 本轮 QGIS 工程与图层 | 比例尺、北箭、CRS、桥/出口、边界和源数据版本 |

使用 Matplotlib 输出矢量 PDF，例如 `fig.savefig(target, format="pdf", bbox_inches="tight")`，保留明确的图幅和字号；栅格底图则按需要指定分辨率。由数据采样连线，不做会抬高/压低洪峰的平滑，不截掉峰值；图上仅展示较短时段时说明完整积分仍用全时窗。[S32]

T100 D360 缺完整 FLOW 时，不生成它的完整曲线。可在曲线图说明缺档，或单独显示历史峰值参考标记；不能把 T500 曲线缩放后称作 T100 D360 实际输出。

### 16.6 QGIS 自动地图

先在 QGIS 的 **项目 → 新建打印布局** 制作总图与桥位详图，固定图层、符号、桥号、比例尺、图例和数据来源。详图可使用 Atlas，以核定流域或桥位图层为覆盖对象；地图范围留足上下文，不能为填满页面裁掉边界。

保存 `.qgz` 和布局模板 `.qpt`。自动运行时将图层引用更新为本次成果，核对 CRS、空图层和地图范围，再使用官方 `QgsLayoutExporter` 导出 PDF/PNG。[S35]

在已加载并检查的 QGIS 工程内，最小导出示例为：

```python
from qgis.core import QgsProject, QgsLayoutExporter

layout = QgsProject.instance().layoutManager().layoutByName("Catchment_Overview")
if layout is None:
    raise RuntimeError("Required QGIS print layout is missing")
exporter = QgsLayoutExporter(layout)
result = exporter.exportToPdf(
    "D:/Foca_AutoHydro/runs/job_001/report/figures/catchments.pdf",
    QgsLayoutExporter.PdfExportSettings(),
)
if result != QgsLayoutExporter.Success:
    raise RuntimeError("QGIS layout export failed")
```

该示例不会自行加载工程、更新数据源或创建输出目录，这些由已实现的地图模块完成。没有原始 GIS 时，可以在存档报告保留原 JPG 并注明其版本；不能把旧地图当作新 DEM 的成果。

---

## 17. 编译、检查和归档 LaTeX 报告

### 17.1 先验证旧包可以原样编译

在报告工作副本中检查 XeLaTeX、原字体和宏包。创建 `build` 目录后，原入口命令为：

```text
xelatex -interaction=nonstopmode -halt-on-error -output-directory=build -jobname=Foca-Hum_Hydrology_Rev3_EN main.tex
```

按需重复至交叉引用稳定；原 `build.ps1` 连跑 3 次。原版没有 `.bib`，无需添加无依据的文献工具步骤。当前模板不需要为普通图表开启 shell-escape。

这一步仅证明排版环境能够工作。PDF 能生成，不能证明 CSV、图件和正文已更新，更不能证明水文计算完成。

### 17.2 推荐用 latexmk 管理编译依赖

latexmk 可以按需要重复调用 LaTeX，处理依赖和交叉引用。[S30] 在已经完成数据/图表生成的报告目录使用：

```text
latexmk -xelatex -interaction=nonstopmode -halt-on-error -outdir=build -jobname=Foca_Hum_Hydrology_Auto main.tex
```

所有输入路径按该报告目录解析。不要在旧的 build 中混用新修订号又继续检查旧 log；每个 `run_id` 有独立 report/build 更清晰。

以下 PowerShell 可作为**只负责编译的脚本**保存；它不会提取 DSS，也不会更新统计。前提是 tex、图和数据均已生成且核验通过。

```powershell
param(
    [Parameter(Mandatory=$true)][string]$ReportDir,
    [string]$JobName = 'Foca_Hum_Hydrology_Auto',
    [string]$Latexmk = 'latexmk'
)
$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest
if ($JobName -notmatch '^[A-Za-z0-9_-]+$') { throw 'Invalid job name.' }
Push-Location -LiteralPath $ReportDir
try {
    if (-not (Test-Path -LiteralPath 'main.tex')) { throw 'main.tex missing.' }
    New-Item -ItemType Directory -Force -Path 'build' | Out-Null
    $compileArgs = @('-xelatex', '-interaction=nonstopmode', '-halt-on-error',
                     '-outdir=build', "-jobname=$JobName", 'main.tex')
    & $Latexmk @compileArgs
    if ($LASTEXITCODE -ne 0) { throw 'LaTeX compilation failed.' }
    $pdfPath = Join-Path 'build' ($JobName + '.pdf')
    $logPath = Join-Path 'build' ($JobName + '.log')
    if (-not (Test-Path -LiteralPath $pdfPath)) { throw 'PDF missing.' }
    if (-not (Test-Path -LiteralPath $logPath)) { throw 'Log missing.' }
    Write-Output $pdfPath
} finally {
    Pop-Location
}
```

PDF 后续经 17.3～17.5 验收后再复制到正式交付目录。此编译脚本不在失败时继续发布旧 PDF。

### 17.3 修正现有检查脚本

`review_rev3_en.py` 应接收本轮 **ReportDir、JobName、QaDir**，从同一组参数生成 `build/<jobname>.pdf` 与 `build/<jobname>.log`。原脚本同时写死了 PDF、log 和基于脚本位置的项目目录，不能只修 log 而继续检查旧 PDF。QA 记录包含 run_id、PDF/log 实际路径及哈希、报告输入清单哈希。

每轮使用独立 QA 目录，创建页面目录时使用 `mkdir(parents=True, exist_ok=True)`；不得混入旧报告多余页图或 contact sheet。

`check_data.py` 保留为 **存档完整性检查**：旧数据应匹配旧 manifest。新的数据经科学/数值校验后生成新的 manifest；不能修改旧 manifest 以让不明改动通过，也不能把哈希匹配称为已验证水文学正确。

### 17.4 数据—正文—PDF 三向检查

- 从统一数据对象列出关键指标，检查表格、摘要、算例、结论与图注一致。
- 单独检查 T100 D360 的状态与页内说明；有完整新结果后删除过时缺档文字。
- 检查 M5/M12 是否仍采用类比，还是已重建路径；正文必须与本次参数来源一致。
- 扫描未定义引用/文献、缺字体字符、LaTeX 错误；对 overfull 等版面问题逐项处理。
- 核对图文件清单与实际引用，避免 LaTeX 仍引用旧文件名而新图从未进入 PDF。
- 检查目录、页码、标题、单位、上下标、Foča 字符、表格跨页和图例。
- PDF 文本抽取可以辅助查数字与标签，但不能替代视觉审读；断行和字体可能影响简单字符串匹配。

PyMuPDF 可抽取 PDF 文字并把每页渲染成图供审查。首版模板转换后检查所有页面；后续至少检查所有改动内容、跨页表、图和摘要结论，页数发生变化时扩大检查范围。[S33]

### 17.5 生成本轮 QA 与发布清单

本轮重新写 `data_checks.json`、`pdf_checks.json`、`visual_review.json`，记录检查类型、实际输入、通过/失败、未解决项、时间及软件版本。不能复制旧包中 `passed=true` 作为新检查。

原审查脚本只输出指标，并未以异常指标自动返回失败。发布程序应另设门槛：编译错误、缺字、未定义引用/文献、无法读取本轮 PDF/log 均失败；overfull、低文本页等进入人工处置清单。解决失败项、完成必要视觉处置，并确认 QA 的 PDF 哈希与待交付文件一致后才发布。退出码 0 或成功渲染页面均不能单独代表通过。

发布清单至少包括：源 DEM/桥位/参数/雨量的哈希，QGIS 配方与网格，HMS 版本和实际组件，Run 日志，DSS 数据集身份，CSV、表、图、tex、PDF 的哈希，以及本轮是否实际运行 HMS。

输入不全而只生成存档报告时，在封面后或方法范围中明确说明；完整计算报告只有在对应计算和数据验收完成后采用该名称。

---

## 18. 一键流程应怎样组织：阶段、依赖和重算范围

### 18.1 待实现的阶段清单

下列文件名是开发任务约定；除明确引用的附件文件外，不表示当前 ZIP 已包含这些程序。应按阶段实现并验收，再由统一入口调用。

| 阶段 | 建议模块 | 必要输入 | 通过后的输出 |
|---|---|---|---|
| S00 资料登记 | `inventory_inputs.py` | 配置、原件 | 数据登记、哈希、缺件清单 |
| S01 地形准备 | `prepare_dem` 模型/脚本 | 原 DEM、CRS/网格/AOI | 工作 DEM、地形 QA、网格清单 |
| S02 流向积累 | `dem_to_drainage.model3` | 水文 DEM、成功配方 | 同源 D8 与积累 |
| S03 核定出口 | `validate_outlets.py` + QGIS 核图 | 原桥点、水路、核定出口 | 出口表、偏移与检查图 |
| S04 逐桥流域 | `outlet_to_basin.model3` + 循环 | drainage、单点坐标/ID | 10 桥流域母版与 SHP |
| S05 特征参数 | `extract_characteristics` | 流域、DEM、路径、CN 资料 | `gis_parameters.csv`、路径问题清单 |
| S06 采用参数 | `resolve_parameters.py` | GIS 结果、历史/新采用规则 | `parameters.csv`，带来源与状态 |
| S07 降雨工况 | `generate_rainfall.py` | 公式/存档雨量、场景配置 | 时序、雨量 DSS、读回检查 |
| S08 工程生成 | `build_hms_cases.py` | 核定模板、参数和工况 | 独立工程、引用与参数差异清单 |
| S09 HMS 计算 | `run_hms.py` + Jython | 已验收工程和 Run | 日志、本次 DSS |
| S10 DSS 取数 | `extract_dss.py` 或 DSSVue 脚本 | 精确数据集映射 | 原始导出、规范时序、元数据 |
| S11 数值核验 | `validate_results.py` | 输入、时序、必要单位线 | QA、完整/仅峰值/失败状态 |
| S12 统计与表格 | `summarise_results.py` | 验证通过的数据 | 案例、包络、比较、13 表、数值宏 |
| S13 图与地图 | `make_figures.py`、`export_maps.py` | 同一统计和 GIS 版本 | 带版本的 PDF/PNG 图 |
| S14 文本与编译 | `render_report.py`、编译脚本 | payload、模板、表、图 | tex 与候选 PDF |
| S15 验收归档 | `verify_release.py` | 全链清单、候选 PDF | 完整交付包及复现说明 |

第 S03 出口核定和 S06 参数采用包含工程判断。自动化可以识别异常并生成待核对清单；已有核定点和规则则可重复使用，不必每次人工重做。

### 18.2 统一入口的接口约定

建议最终实现如下命令接口；**这些命令是交付目标，当前尚无相应 `pipeline.py`，直接复制运行会找不到文件。**

```text
python scripts/pipeline.py --config config/project.json --mode archive_report
python scripts/pipeline.py --config config/project.json --mode run_hms
python scripts/pipeline.py --config config/project.json --mode full_pipeline
```

真实实现中，先校验配置，明确本次 `run_id` 与绝对根目录，再按依赖调用阶段。程序接口返回结构化状态，例如 `completed`、`failed`、`needs_data`、`needs_review`；失败时不继续用旧产物替代。

QGIS、HMS、DSSVue 和 LaTeX 分别用各自正确启动器/运行环境；普通 Python 只组织进程、检查产物和处理规范数据，不把所有库强塞进同一解释器。PyCharm 可作为主控项目编辑器，无需因为这项工作强制改用 Anaconda。

### 18.3 每阶段最少保存的运行凭证

`stage_manifest.json` 至少包含：阶段名、开始/结束时间、输入/配置/软件版本与哈希、实际参数、输出清单、退出码、日志路径、校验结果、是否复用缓存及原因。

缓存依据应包含所有实质依赖，而不是只看输出文件存在或日期较新。相同输入可以复用已验证 GIS 成果；参数变化时必须使依赖阶段失效。旧存档模式的成功不能被当作新计算模式的成功。

### 18.4 修改后从哪里重算

| 改动 | 至少重做 |
|---|---|
| DEM、垂直单位、CRS、工作网格或水文修正变化 | GIS 流向至报告全部相关阶段，重新核定出口 |
| 水文分析范围变化 | 流向/累积、出口、流域及依赖参数，随后 HMS 和报告 |
| 桥位出口移动 | 该出口流域、流路和采用参数，受影响 HMS 与报告；全域同源 drainage 可在未变时复用 |
| 仅参考河网提取阈值变化 | 重做该参考河网及出口核对；若出口或水文配方随之变动，继续重做依赖分析 |
| CN、Ia、不透水率、Lag、PRF 变化 | 参数与模板映射、HMS、取数、统计、图文 |
| 降雨总量、雨型、D/T 或增量规则变化 | 雨量生成/读回、工况、HMS 及后续 |
| 计算时步、起止时间或输出间隔变化 | Control/输出设置、HMS、时序与统计；更新对应输入覆盖 |
| 数据类型/时标读取错误 | 从可靠原 DSS 重新提取和统计；必要时补输出重算 |
| 数值展示小数位、文字或版式变化 | 重新生成相关 tex/图并编译检查；不必无意义重跑水文 |
| HMS/QGIS/GRASS/读取库升级 | 先做版本兼容基准，再决定复用范围；模板适配器和原生库重新验收 |

### 18.5 性能安排

1 m 全域 DEM 的成本主要来自像元数和中间文件。先检查完整范围，再用少量代表桥验证 1 m/5 m 工作网格差异，不把“1 m 一定最好”当结论。

整幅 DEM 的流向/累积只算一次；逐出口阶段复用。先顺序计算确认正确，之后才评估多任务并行；每个任务有独立工程和结果目录。SSD 临时空间不足、Windows QGIS 环境缺失或 DLL 冲突，应在启动检查时报出具体原因，不能让后续报告继续使用残留数据。

---

## 19. 故障排查与完整验收表

### 19.1 按现象定位问题

| 现象 | 优先检查 | 正确处置 |
|---|---|---|
| QGIS 搜不到 GRASS 算法 | 安装是否带 GRASS、Processing/provider 是否加载、运行环境 | 修复对应环境，重查实际算法 ID；不编造不存在的固定 ID |
| C:/Temp 满、算法中断 | 临时目录、磁盘空间、像元数量、磁盘交换设置 | 换到有空间的目录；确认有效输出，不把临时半成品当成果 |
| 河网过稀，小流域找不到线 | 分辨率、阈值单位、最小桥位面积 | 按面积重算阈值；核对同源积累和地形，不直接扩大吸附半径 |
| 汇水面积异常巨大 | 是否吸到主河、汇流口下游、坐标错误 | 回到原点/出口核图，再划分 |
| 流域面积异常小或触边 | 上游缺图、方向错码、region 太小、桥面阻流 | 修正数据/范围和流向来源后重算 |
| M5/M12 最长流路仍只有几米 | 路径算法、输出对象、连接、出口 ID | 重新提取完整路径；类比值单独标识 |
| 自动运行后数值没变 | 参数只写 CSV 未进 `.basin`、Run 仍指向旧 Met | 回读组件和引用清单，重新生成并计算 |
| Script 找不到 hms/qgis 模块 | 使用了错误解释器 | HMS 脚本由 HMS 启动，QGIS 由配套环境运行 |
| DSS 只有雨量没有 FLOW | 计算是否失败、输出选项、Run 与结果文件 | 查日志并重算；文件存在不算成功 |
| 流量时间错开 5 min 或跨日少一截 | EOP、D 数据块、读取窗口、累计/增量 | 按实际类型和完整时窗重读；不手动拖曲线对齐 |
| 洪量差 60 倍 | 积分把分钟当秒 | 按实际时差换成秒 |
| 洪量看似完美但面积来源不明 | 是否用同一 V/Pe 反算 A 再验 V | 列为内部诊断，补实际输入证据 |
| 新 PDF 仍是旧数字 | CSV 是否真正生成 `_rows.tex`、宏和图 | 检查整条生成链与 `main.tex` 实际引用 |
| 编译失败“File not found” | 工作目录、大小写、图文件扩展名、输出目录 | 按运行目录解析依赖，重建缺件 |
| 检查脚本找不到 log | jobname 是否与 `_EN`/新版本一致 | 统一 jobname 配置，检查实际编译日志 |
| 表格破版、Undefined control sequence | LaTeX 文本转义、列数、宏名和字体 | 修生成规则，不手工改最终 PDF |

### 19.2 GUI/GIS 与参数验收

- [ ] 原 DEM、测绘说明、桥位坐标可追溯，未把图片当作高程。
- [ ] CRS 与高程单位分别核定，完整上游覆盖已检查。
- [ ] 实际 dx/dy、网格原点、NoData、GRASS region 有记录。
- [ ] drainage 与 accumulation 同源 D8，负值及缺图问题已解决或明确列出。
- [ ] 小桥河网阈值合理，10 个核定出口均有原点、偏移及检查图。
- [ ] 每桥单独划分，提取 1 值后融合，合法多部件未被误删。
- [ ] 累计流域/增量流域与模型拓扑一致。
- [ ] 面积、流路、高程和两种坡度单位清楚；M5/M12 状态真实。
- [ ] CN、Ia、Lag、PRF 具有来源，不能由 DEM 自动填造。
- [ ] SHP 名称与 HMS 元素一一对应，采用参数表已回读入模。

### 19.3 HMS 与数值验收

- [ ] 已建立实际版本的成功模板，并完成 GUI/脚本基准对照。
- [ ] 8 个雨量场景、10 个桥位有明确映射；T100/T500 不串站。
- [ ] 15% 因子仅应用一次，实际雨量总和与采用策略一致。
- [ ] 5 min 雨量按区间末标记；计算/输出时步与完整窗口已核定。
- [ ] 每个新计算工况都取得 10 条正确 FLOW，首末时标与缺测检查通过。
- [ ] 实际输入面积和输出诊断面积分列；水量核验无循环论证。
- [ ] 统计使用正确流量类型与秒单位；包络在同一参数/雨型/时步条件下比较。
- [ ] 未使用旧 DSS/CSV 代替失败工况；新算齐全应有 80 条完整过程线。
- [ ] 存档模式保留 70 完整 +10 仅峰值的真实状态，不声称补算完成。

### 19.4 报告与归档验收

- [ ] 摘要、正文、13 组表格、图件、算例和结论由同一规范数据生成。
- [ ] 英文专业措辞、单位、历史依据和新结果范围一致。
- [ ] 未把内部代数一致性写成实测率定精度。
- [ ] 未凭水文洪峰推造水位、桥面净空、冲刷或沿河淹没结果。
- [ ] 本次 log/PDF 来自同一 jobname，引用和版面检查已完成。
- [ ] 新 QA 由实际检查生成，旧清单与新清单分别保存。
- [ ] 交付包含完整工程、计算依据、可读数据、图文源码和复现命令。

---

## 20. 按你现有资料，实际实施的三轮任务

### 20.1 第一轮：Rev.3 存档数据 → 自动更新同版式报告

**现有资料足以开始。** 复制附件作为只读基线，先按第 17 章确认排版环境；随后实现 CSV→统计→13 表→正文宏→图件→编译→检查。

这一轮先不改变任何历史水文参数。目标是：修改一个受控数据副本后，相关表、图、摘要和结论全部一致更新；恢复原数据后，关键数值回到原基线。实际计算指标优先对照，不能把不同 TeX 版本造成的 PDF 字节差异一律判为数据错误。

**交付：** 报告模板、生成脚本、依赖锁定、规范 schema、存档 QA、生成的英文 PDF 与源码。保留 T100 D360 仅峰值说明。

### 20.2 第二轮：真实 HMS 工程 → DSS → 同一报告入口

接入你本机已有完整 HMS 工程，或按第 11 章恢复模板。记录真实面积/参数和全部组件引用，先 GUI 基准再脚本基准；实现参数适配器、工况生成和 DSS 精确提取。

优先补齐 T100 D360，再完成同一参数版本的 8 工况全套计算。若新算与历史不一致，输出差异表，查明参数、时间和数值精度来源，不覆盖原记录。

**交付：** 可复现 HMS 模板、参数/雨量更新程序、8 个运行清单、80 条完整过程线、完整统计和由其生成的新修订报告。

### 20.3 第三轮：原始 DEM → QGIS → HMS → LaTeX

接入原 DEM、桥位和既有 GIS 成果；按第 3～9 章保留成功配方并实现三组 QGIS 模型/循环。先核定代表桥和全域地形，再开展其余桥；M5/M12 路径问题在这一轮应被明确解决或继续如实列为未解决。

GIS 参数不能直接覆盖采用参数而不检查来源。输出先经 S06 规则形成核定参数，再进 HMS。最后执行全链，验证每个报告指标能追溯到具体 DEM/桥位、参数、降雨、Run 和结果记录。

**交付：** 从原始文件和配置可重跑的工程目录、完整自动化入口、所有计算与报告成果，以及仍需工程判断的项目清单。

### 20.4 可直接交给开发人员的任务说明

> 为 Foča–Hum 实现 QGIS→HEC-HMS 4.14→DSS→LaTeX 自动化。按本手册分三轮交付，先从提供的 Rev.3 CSV 自动生成报告，再接 HMS，最后接 DEM。保留原件，使用唯一运行目录。QGIS 操作来自本机成功 Processing 历史与 `.model3`；不假定所有版本固定 `grass7:`。HMS 先验收真实模板，再实现面积/CN/Ia/Lag 等字段的版本化适配、组件引用和回读；使用官方 Jython 运行已定义 Run。DSS 精确匹配并读取完整时窗，按 Type 处理雨量/流量；失败不得沿用旧结果。使用一个数据对象生成 13 组表格、动态正文、所有引用图件和 QA。复现阶段保留 70 条完整过程线与 T100 D360 的 10 个峰值记录；新计算补齐 80 条完整过程线。最终交付可运行代码、环境说明、输入/输出 schema、必要基准检查、完整模型及 LaTeX 源码和 PDF。不得声称缺失原件已恢复、工程参数已率定或区域水力模型已完成。

---

## 附录 A. 历史几何和采用参数台账

下表来自附件 `data/geometry.csv`，为显示做了舍入。计算复现读取完整 CSV；它记录历史 GIS 统计和采用值，不能代替缺失的 GIS 边界或原 HMS 输入文件。[P4]

| 桥位 | GIS 平面面积 km² | 原路径文件长度 m | 历史采用长度 m | Lag min | 长度依据/问题 |
|---|---:|---:|---:|---:|---|
| M2 | 8.699971698 | 7391.672 | 7391.672 | 109 | 历史地形路径 |
| M4 | 0.262033341 | 1852.570 | 1852.570 | 27 | 历史地形路径 |
| M5 | 0.104840128 | 1.651 | 1852.570 | 26 | 原路径异常；按用户当时决定类比 M4 |
| M6 | 5.428996034 | 4032.144 | 4032.144 | 55 | 历史地形路径 |
| M8 | 0.093001480 | 1832.906 | 1832.906 | 25 | 历史地形路径 |
| M10 | 0.916412524 | 1907.423 | 1907.423 | 26 | 历史地形路径 |
| M11 | 0.065059566 | 1872.285 | 1872.285 | 26 | 历史地形路径 |
| M12 | 0.238071813 | 33.202 | 1872.285 | 26 | 原路径异常；按用户当时决定类比 M11 |
| M13 | 0.218971319 | 1017.999 | 1017.999 | 17 | 历史地形路径 |
| M14 | 1.138773636 | 2184.852 | 2184.852 | 30 | 历史地形路径 |

CN=74、PRF=484 为上述历史参数版本。M5、M6、M12 历史有多部件，不能仅因部件数大于 1 就删除小面；应检查水文连通、对角像元、边界与面积。

M2 对照的原 Kremenički 研究列面积 9.02 km²、长度 6020 m、平均坡度 17.17%、Tc=0.52 h、To=1.82 h、旧 Q100=74.38 m³/s。旧平均坡度的定义与现地形平均地表坡度需核对，不能当作同一物理量直接替换。旧 CN 文字值 74 与加权 74.758 都应保留说明；新模型面积不能为了匹配旧洪峰改回 9.02。[P3][P4]

## 附录 B. Rev.3 已测试历时洪峰包络

这张表是**附件历史结果的回归检查基线**，不是本次新计算或设计采用审批。单位 m³/s；除原仅一位小数记录外显示三位小数。计算应使用源 CSV 的完整精度。[P4]

| 桥位 | T100 已测试历时峰值 | 对应 D/min | T500 已测试历时峰值 | 对应 D/min |
|---|---:|---:|---:|---:|
| M2 | 70.7* | 360 | 103.849 | 180 |
| M4 | 3.312 | 60 | 5.273 | 60 |
| M5 | 1.351 | 60 | 2.147 | 60 |
| M6 | 57.867 | 180 | 84.615 | 180 |
| M8 | 1.222 | 60 | 1.938 | 60 |
| M10 | 11.809 | 60 | 18.770 | 60 |
| M11 | 0.838 | 60 | 1.333 | 60 |
| M12 | 3.068 | 60 | 4.877 | 60 |
| M13 | 3.349 | 60 | 5.224 | 60 |
| M14 | 13.596 | 60 | 21.746 | 60 |

`*` M2 的 T100 D360 只有历史峰值汇总，没有完整过程线。其余未成为包络的 T100 D360 案例同样缺 FLOW；不能因为最终包络选中了 D60 就把该桥所有测试案例标成完整。

## 附录 C. 原生 HMS GIS、卫片和后续 RAS 的范围

### C.1 只有需要替代 QGIS 划分时，才改走原生 HMS GIS

可用 QGIS 准备连续、投影和单位正确的 GeoTIFF 与出口，然后在 HMS 建立 Terrain/Basin，按 **Preprocess Sinks → Preprocess Drainage → Identify Streams → 定义 Break Points → Delineate Elements → 检查/合并 → 计算 Characteristics** 的原生顺序操作。[S15][S36][S40]

这是一条替代划分路线；不能把 QGIS 的 flow direction/accumulation 文件直接冒充 HMS 的内部中间数据。若只是给已有 QGIS 子流域计算特征，按第 8.3 节处理，不再次自动划分覆盖边界。

### C.2 离线影像可改善绘图体验

使用合法取得且地理定位正确的本地正射影像/GeoTIFF，必要时创建 overviews，通常比移动视图反复请求 Web Map 更适合持续核图。普通 JPG 没有坐标时先地理配准；仅有 JPG 文件或世界文件也要确认其 CRS，不能以外观对齐代替核对。[S41]

卫片用于辨认沟道、道路和出口，不能替代 DEM 高程。手绘河中心线可作为参考；严格最长流路应按流向与出口计算。

### C.3 本轮成果与沿主河道路洪水模拟的衔接

本手册生成桥位支沟来水及其来源完整的 Q(t)。主河区域淹没还需要主河上游来水、沿程其他侧向来水、下游边界、河床/建筑物与水力模型；不能把 10 条支沟流量简单相加就宣称已算主河洪水。

后续输出 `Boundary_Handoff.csv`，列出每条 Q(t) 对应的真实出口坐标、代表的汇水范围、T/D/雨型、参数版本、时间起点和单位。检查是否把同一流域重复作为侧向流入，或把已演算至出口的过程线放到远上游再重复演算。沿道路淹没深度、流速、桥位水位和冲刷不属于当前 HMS 支沟报告已经得到的结果。

## 附录 D. 从历史交流继承的纠正清单

| 早期表述或容易误解之处 | 本手册采用的纠正 |
|---|---|
| 所有过程已自动化 | 当前包具备存档结果和排版脚本，缺少完整生产链；逐模块实施 |
| 1 m 就代表测量精度 1 m | 像元大小、原始采集分辨率和测量精度分开 |
| Stream_Detail_8k 永远代表同一河网 | 无权重时按真实像元面积换算，区分工具 threshold 含义 |
| 给全部出口一次运行 r.water.outlet | 一次一对坐标，批处理/模型实现循环 |
| 吸附更远一定更正确 | 先确认支沟/主河、汇流口和正确流向像元 |
| Multipart 只保留最大面 | 保留合法 D8 连通面，检查来源后决定 |
| M5/M12 路径已经从 DEM 得到 | 历史原线异常，采用类比；新流程需重建 |
| CN 与 Lag 全部由 DEM 直接得到 | CN 需地表/土壤依据；Lag 需适用方法与参数来源 |
| Muskingum 是当前模型必要步骤 | 现有 10 桥独立 Subbasin；连通河段另建版本 |
| 5 min 雨量意味着 5 min 计算 | 雨量、计算、输出间隔分别配置和记录 |
| Q500=1.32959×Q100 | 该比值属于同历时雨量；需分别产汇流和历时分析 |
| D360 都没有 FLOW | 当前只确认 T100 D360 缺完整 FLOW；T500 D360 完整 |
| 输出反推面积就是原录入面积 | 分列 GIS、实际输入、输出诊断三种证据 |
| 保存了 Run 就冻结全部输入 | Run 引用共享组件；参数变化须版本化并检查引用 |
| CSV 更新后重编译报告即可 | 必须同步生成表、图、正文、算例和结论 |
| 旧哈希/QA 通过等于新水文结果正确 | 旧清单保护原件，新结果另做数值、工程和报告核验 |
| 15% 已完成未来气候评估 | 只是历史采用的增量；不虚构未来模型情景 |

本手册已纳入本次能检索、能核对的相关项目记忆与原件。没有取得的历史完整消息、原 DEM、GIS 几何和原模型参数，不以推测填补为“已确认事实”。

---

## 资料来源、版本与核对范围

### 项目原件与历史资料

- **[P1]** [Foca_Hum_QGIS_HEC-HMS4.14_水文模拟操作指南.docx](https://chatgpt.com/library?file_id=libfile_df49c82872a88191b2a747e59b11744a&account_id=personal)。用于追溯早期工作路线和建议；与后期原件冲突时以后期证据修正。
- **[P2]** [Foča-Hum_桥位水文仿真报告_Rev0.docx](https://chatgpt.com/library?file_id=libfile_a52bc22e073881918fad637c9719ed21&account_id=personal)。用于核对桥位、CRS/网格、面积口径、M5/M12、历史参数与缺档情况。
- **[P3]** [Foca_Q100_Q500_Original_Method_and_HMS_Setup.xlsx](https://chatgpt.com/library?file_id=libfile_b1dab5b0ff0881918d3b8b41ea481469&account_id=personal)。核对原方法参数、降雨关系、不同重现期、时间窗口建议与 HMS 设置逻辑。
- **[P4]** [Foca-Hum_Hydrology_Rev3_EN_LaTeX.zip](https://chatgpt.com/library?file_id=libfile_fde3_f-5990456f6a2c8191ab333a98648cd843_f256521954bc8191aeda5eca29c2d4a7&account_id=personal)。本次上传附件；直接审读其中 main.tex、CSV/JSON、表格片段、两个检查脚本、build.ps1、源文件清单和 PDF。原研究依据保存在包内 `inputs/Hidroloska studija-Hydrological analysis.pdf`；具体引用应继续保留原研究页码。
- **相关历史交流与记忆**：核对 DEM 分辨率变化、GRASS 使用与磁盘失败、桥位取消/类比、Q100/Q500、PyCharm、卫片和后续 RAS 目标。只采用与本项目直接相关、可检索且不与原件冲突的信息；无关项目和私人信息未纳入。

**本次实际验证范围：** 静态审读附件与接口；独立核对存档 CSV 的行数、时标、雨量总和、洪峰/峰时/积分体积及清单；10 个 Python 代码块通过语法检查，均匀雨生成函数与附件 8 组输入逐组比对通过，LaTeX 普通文本转义样例通过。Jinja 模板执行、外部软件接口和整条编译链仍需在目标环境验证。没有在用户 Windows 上执行 QGIS/GRASS/HMS/DSSVue，也没有从原 DEM 重做工程或从 DSS 独立重建全部存档数值。

### QGIS、GDAL 与 GRASS 官方依据

- **[S01]** [QGIS 3.44：Using processing from the command line](https://docs.qgis.org/3.44/en/docs/user_manual/processing/standalone.html) — `qgis_process`、算法帮助、JSON 输入和运行环境。
- **[S02]** [QGIS 3.44：PyQGIS Introduction](https://docs.qgis.org/3.44/en/docs/pyqgis_developer_cookbook/intro.html) — QGIS 运行环境、Python 控制台和独立程序。
- **[S03]** [QGIS 3.44：Processing Toolbox](https://docs.qgis.org/3.44/en/docs/user_manual/processing/toolbox.html)；[History Manager](https://docs.qgis.org/3.44/en/docs/user_manual/processing/history.html) — 成功算法参数、历史与工具输出。
- **[S04]** [USACE：Preparing Terrain Data for HEC-HMS using QGIS](https://www.hec.usace.army.mil/confluence/hmsdocs/hmsguides/gis-tools-and-terrain-data/gis-tutorials-and-guides/preparing-terrain-data-for-hec-hms-using-qgis)；[QGIS 3.44：Raster projections / Warp](https://docs.qgis.org/3.44/en/docs/user_manual/processing_algs/gdal/rasterprojections.html) — 地形投影、准备与输出。
- **[S05]** GDAL：[gdalbuildvrt](https://gdal.org/en/stable/programs/gdalbuildvrt.html)、[gdal_merge](https://gdal.org/en/stable/programs/gdal_merge.html)、[gdalwarp](https://gdal.org/en/stable/programs/gdalwarp.html)、[gdalinfo](https://gdal.org/en/stable/programs/gdalinfo.html) — 拼接、重投影、网格与元数据检查。
- **[S06]** QGIS 3.44：[GDAL Raster analysis](https://docs.qgis.org/3.44/en/docs/user_manual/processing_algs/gdal/rasteranalysis.html)、[Raster extraction](https://docs.qgis.org/3.44/en/docs/user_manual/processing_algs/gdal/rasterextraction.html)、[Elevation Profile](https://docs.qgis.org/3.44/en/docs/user_manual/map_views/elevation_profile.html) — Slope/Hillshade、NoData、等高线和剖面。
- **[S07]** [GRASS：r.watershed](https://grass.osgeo.org/grass-stable/manuals/r.watershed.html) — D8/MFD、累积、负值与分区阈值。
- **[S08]** [GRASS：r.water.outlet](https://grass.osgeo.org/grass-stable/manuals/r.water.outlet.html) — 单出口划分及流向输入。
- **[S09]** [GRASS：r.stream.extract](https://grass.osgeo.org/grass-stable/manuals/r.stream.extract.html) — 起始积累阈值、外部累积、河网输出。
- **[S10]** [GRASS Add-on：r.accumulate](https://grass.osgeo.org/grass-stable/manuals/addons/r.accumulate.html) — 流向格式、完整最长流路、出口和输出 ID、嵌套出口。
- **[S28]** QGIS 3.44：[Model Designer](https://docs.qgis.org/3.44/en/docs/user_manual/processing/modeler.html)、[Batch Processing](https://docs.qgis.org/3.44/en/docs/user_manual/processing/batch.html) — `.model3`、验证、批次参数和输出。
- **[S29]** [QGIS 3.44：Expression functions](https://docs.qgis.org/3.44/en/docs/user_manual/expressions/functions_list.html) — 平面/椭球面积和长度、字段表达式。
- **[S34]** [GDAL：gdal_polygonize](https://gdal.org/en/stable/programs/gdal_polygonize.html) — 像元值、四/八邻域和面要素。
- **[S35]** [QGIS 3.44：Map rendering and printing](https://docs.qgis.org/3.44/en/docs/pyqgis_developer_cookbook/composer.html) — Print Layout、QgsLayoutExporter 与 Atlas。
- **[S37]** GRASS：[r.fill.dir](https://grass.osgeo.org/grass-stable/manuals/r.fill.dir.html)、[r.mapcalc](https://grass.osgeo.org/grass-stable/manuals/r.mapcalc.html)、[r.thin](https://grass.osgeo.org/grass-stable/manuals/r.thin.html)、[r.to.vect](https://grass.osgeo.org/grass-stable/manuals/r.to.vect.html) — 方向编码、NULL 背景、薄化与矢量化。
- **[S41]** [QGIS 3.44：Georeferencer](https://docs.qgis.org/3.44/en/docs/user_manual/managing_data_source/georeferencer.html)；[GDAL：gdaladdo](https://gdal.org/en/stable/programs/gdaladdo.html) — 本地影像配准与概览。

### HEC-HMS 与 HEC-DSS 官方依据

- **[S11]** [HEC-HMS 4.14：Scripting](https://www.hec.usace.army.mil/confluence/hmsdocs/hmsum/4.14/scripting) — 官方脚本入口与 API。
- **[S12]** [USACE：Running HEC-HMS with Jython](https://www.hec.usace.army.mil/confluence/hmsdocs/hmsguides/basic-model-setup/hec-hms-project-management-improvements/running-hec-hms-with-jython) — Project 调用和程序启动；示例旧版安装路径不可直接套用。
- **[S13]** [HEC-HMS：Project Java API](https://www.hec.usace.army.mil/software/hec-hms/javadoc/hms/model/Project.html) — open、computeRun、close 等实际方法。
- **[S14]** [HEC-HMS 4.14 Release Notes](https://www.hec.usace.army.mil/confluence/hmsdocs/hmsum/4.14/release-notes/v-4-14-0-release-notes) — Java/DSS 版本和输出功能变化。
- **[S15]** [HEC-HMS 4.14：GIS Menu](https://www.hec.usace.army.mil/confluence/hmsdocs/hmsum/4.14/geographic-information/gis-menu) — Terrain 预处理、元素划分与地理关联。
- **[S16]** [USACE：Creating New Basin Model Elements by Importing GIS Features in Shapefiles](https://www.hec.usace.army.mil/confluence/hmsdocs/hmsguides/gis-tools-and-terrain-data/gis-tutorials-and-guides/creating-new-basin-model-elements-by-importing-gis-features-in-shapefiles) — 计算元素导入、Name 字段和连接。
- **[S17]** [USACE：SCS Curve Number Loss Model](https://www.hec.usace.army.mil/confluence/hmsdocs/hmstrm/canopy-surface-infiltration-and-runoff-volume/infiltration/scs-curve-number-loss-model) — 累计净雨、初损、CN 与直接连通不透水面积。
- **[S18]** [USACE：SCS Unit Hydrograph Model](https://www.hec.usace.army.mil/confluence/hmsdocs/hmstrm/transform/scs-unit-hydrograph-model) — Lag、Tc 初估、PRF 和单位线。
- **[S19]** [USACE：Specified Hyetograph](https://www.hec.usace.army.mil/confluence/hmsdocs/hmstrm/meteorology/precipitation/specified-hyetograph) — 总雨累计序列及计算步长插值。
- **[S20]** [HEC-HMS 4.14：Time-Series Data](https://www.hec.usace.army.mil/confluence/hmsdocs/hmsum/4.14/shared-component-data/time-series-data) — 雨量站、时窗、手动输入与 DSS 来源。
- **[S21]** [HEC-HMS 4.14：Simulation Runs](https://www.hec.usace.army.mil/confluence/hmsdocs/hmsum/4.14/hydrologic-simulation/simulation-runs) — 组件组合、输出、比例、状态和运行导入。
- **[S22]** [HEC-DSSVue：Executing Scripts](https://www.hec.usace.army.mil/confluence/dssdocs/dssvueum/scripting/executing-scripts) — 脚本命令行入口。
- **[S23]** [HEC-DSSVue：Reading and Writing to HEC-DSS Files](https://www.hec.usace.army.mil/confluence/dssdocs/dssvueum/scripting/reading-and-writing-to-hec-dss-files)；[Using HecDssCatalog](https://www.hec.usace.army.mil/confluence/dssdocs/dssvueum/scripting/using-hecdsscatalog-to-see-dss-pathnames) — 数据集读取、完整时段与目录。
- **[S24]** [HEC-DSS Java：Retrieval of Time Series Data](https://www.hec.usace.army.mil/confluence/dssdocs/dssjavaprogrammer/time-series-data/retrieval-of-time-series-data) — 容器 getter 和 HecTime 处理。
- **[S25]** [HEC-DSS：Time Series Conventions](https://www.hec.usace.army.mil/confluence/dssdocs/dssvueum/introduction/time-series-conventions)；[Time Series Data](https://www.hec.usace.army.mil/confluence/dssdocs/dsscprogrammer/time-series-data) — EOP、数据类型、缺测和块结构。
- **[S26]** [HEC 官方 GitHub：hec-dss-python](https://github.com/HydrologicEngineeringCenter/hec-dss-python) — 普通 Python 的 DSS 读写库及示例。
- **[S27]** [PyPI：hecdss 0.1.33](https://pypi.org/project/hecdss/0.1.33/) — 固定发布版与文件；本次结合发布包源码核对 API 和原生库边界。
- **[S36]** USACE：[Basin Characteristics 技术定义](https://www.hec.usace.army.mil/confluence/hmsdocs/hmstrm/geographic-information-system-gis/basin-characteristics)；[4.14 Basin Characteristics](https://www.hec.usace.army.mil/confluence/hmsdocs/hmsum/4.14/geographic-information/basin-characteristics) — 特征的计算条件、路径与坡度。
- **[S38]** [HEC-HMS：JythonHms Java API](https://www.hec.usace.army.mil/software/hec-hms/javadoc/hms/model/JythonHms.html) — 包装接口、损失参数更新与结果复制边界。
- **[S39]** [USACE：Frequency Storm](https://www.hec.usace.army.mil/confluence/hmsdocs/hmstrm/meteorology/precipitation/frequency-storm) — 不同于均匀雨的频率设计暴雨方法。
- **[S40]** [USACE：Preprocessing Terrain Data to Delineate Subbasin and Reach Elements](https://www.hec.usace.army.mil/confluence/hmsdocs/hmsguides/gis-tools-and-terrain-data/creating-a-georeferenced-model-using-hec-hms-gis-tools/preprocessing-terrain-data-to-delineate-subbasin-and-reach-elements) — HMS 原生 GIS 替代路线。
- **[S42]** [HEC-HMS 4.14：Control Specifications](https://www.hec.usace.army.mil/confluence/hmsdocs/hmsum/4.14/projects-and-control-specifications/control-specifications) — 控制时窗、模型时钟及 1 min～1 day 时间间隔范围。
- **[S43]** HEC-HMS 4.14：[Precipitation](https://www.hec.usace.army.mil/confluence/hmsdocs/hmsum/4.14/meteorology-description/precipitation)；[Meteorologic Models](https://www.hec.usace.army.mil/confluence/hmsdocs/hmsum/4.14/meteorology-description/meteorologic-models) — Gage Selection、总量覆盖、Missing Data 和 Basins 关联。

### 自动制图与 LaTeX 生成依据

- **[S30]** [CTAN：latexmk](https://ctan.org/pkg/latexmk) — LaTeX 编译依赖及重复调用管理。
- **[S31]** [Jinja：API](https://jinja.palletsprojects.com/en/stable/api/) — 自定义分隔符与 StrictUndefined。
- **[S32]** [Matplotlib：savefig](https://matplotlib.org/stable/api/_as_gen/matplotlib.pyplot.savefig.html) — 图件输出格式与尺寸。
- **[S33]** [PyMuPDF：Images recipes](https://pymupdf.readthedocs.io/en/latest/recipes-images.html) — PDF 页面渲染与可视检查。
- **[S44]** [Python 3.11：venv](https://docs.python.org/3.11/library/venv.html) — 独立解释器、完整路径调用与依赖环境重建。

**版本说明：** 官方链接核对日期为 2026-12-06；QGIS 操作以 3.44 文档体系说明，HMS 以本项目 4.14 固定版本说明。用户本机版本、提供者和参数名以实际日志为准。接口示例有文档依据，不代表已经在用户机器上完成部署。报告自动化应保留上述证据边界，并随真实原件与运行结果更新。







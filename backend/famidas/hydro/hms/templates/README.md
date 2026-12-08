# HEC-HMS 4.14 组件文件模板

这些文件是 **HEC-HMS 4.14 组件文件的原始片段**，用来固定 FAMIDAS 生成的
`.hms` / `.basin` / `.met` / `.gage` / `.control` / `.run` 的语法。

`backend/famidas/hydro/hms/project_writer.py` 按这些片段实现写文件函数；片段本身
不被程序读取，程序不依赖模板目录的存在——这样模板可以永远保持"原始证据"，
而写文件逻辑仍然可以用纯函数做单元测试。

## 来源

全部片段取自 **HEC-HMS 4.14 安装目录中的 `samples.zip`**（官方示例工程，未做任何
修改）。本机的副本解压在
`hydro_workspace/_smoke/hms/samples/samples/`（验证用产物，非交付物）。

| 模板文件 | 来源文件 | 说明 |
| --- | --- | --- |
| `project_hms414.tpl` | `samples/castro/castro.hms` | 工程索引：Project / Precipitation / Basin / Control |
| `basin_hms414.tpl` | `samples/castro/Castro_1.basin` | Subbasin 与 Junction 段；损失方法 `Initial+Constant`、汇流 `Snyder` |
| `met_hms414.tpl` | `samples/castro/GageWts.met` | `Weighted Gages` 气象模型、Gage 段、每个子流域的权重段 |
| `gage_hms414.tpl` | `samples/castro/castro.gage` | 雨量站：`Data Source Type: External DSS` + `Pathname` + `Variant` 时间窗 |
| `control_hms414.tpl` | `samples/castro/Jan73.control` | 计算窗口与 `Time Interval` |
| `run_hms414.tpl` | `samples/castro/castro.run` | 一次模拟运行（`Basin` / `Precip` / `Control` / `DSS File`） |

其它示例工程补足了本模板集没有覆盖的写法：

* `samples/river_bend/Minimum_Facility.basin` —— `Transform: SCS` + `Lag` +
  `Unitgraph Type: STANDARD` + `Baseflow: None`（FAMIDAS 的 SCS 单位线图写法）；
* `samples/tenk/Tenk_1.basin` —— `LossRate: Initial+Constant`；
* `samples/tifton/Tifton.basin` —— `LossRate: Soil Moisture Account`。

## 版本

片段里的 `Version: 4.14` 是 HEC-HMS 的格式版本号；`project_writer.HMS_VERSION`
必须与之一致，否则 HEC-HMS 会按旧格式解析文件。

## 实测确认的写法

以下写法**不在**官方示例里，是本机打开生成工程后比对出来的：

* `.gage` 必须有 `Last Modified Date:` / `Last Modified Time:`。缺这两行时
  HEC-HMS 4.14 在打开工程时抛
  `java.time.DateTimeException: Invalid value for EpochDay ... -365243219163`。
* `.gage` 的 `Pathname` 的 D 段（数据块日期）留空（`.../PRECIP-INC//10MIN/OBS/`），
  与 `castro.gage` 一致；HEC-DSS 会把超过一天的记录拆成多个数据块日期。
* `.met` 的 `Subbasin:` 段必须写**流域元素名**（`S_M2`），写流域模型名会让每个
  元素都没有降雨。
* 气象模型的 `Precipitation Method` 只接受 `Weighted Gages`、`Specified Average`、
  `Standard Project Storm`、`Gridded Precipitation`；`Specified Hyetograph`
  会被 HEC-HMS 改写成 `No Precipitation` 并报 `ERROR 15252`
  （"meteorologic model does not include a precipitation method"）。
  这不是参数块不完整：带完整 `Precip Method Parameters` 段与 `Hyetograph:`
  段的写法同样被拒，而同一次探测里的阳性对照 `Specified Average`、
  `Weighted Gages` 都被保留。**官方四个示例工程里根本没有 `Specified
  Hyetograph`**——名为 "Tifton Hyetograph" 的示例气象模型用的其实是
  `Specified Average`。FAMIDAS 的设计雨量是逐雨量站的 DSS 时序，因此仍用
  `Weighted Gages`。
* 雨量站的 `Data Source Type` 只接受 `External DSS`；`Single Record HEC-DSS`
  会被改写成 `Manual Entry`。
* 子流域的损失法 **SCS 曲线数法在 HEC-HMS 4.14 里的写法是 `LossRate: SCS`**。
  HEC-HMS 自己的运行日志把同一个方法称作
  `SCS Curve Number loss method`，所以 `SCS` 不是缩写歧义，而是该版本的
  固定取值。其参数键是 `Curve Number`、`Initial Abstraction`、
  `Percent Impervious Area`，HMS 重写 `.basin` 时三者都原样保留。
* 键名写成 `Loss Rate: SCS`（带空格）同样被接受，HMS 会把它规范成
  `LossRate: SCS`。
* **被拒绝的取值**（实测：HMS 重写后的 `.basin` 变成 `LossRate: None`，
  运行日志写 `WARNING 45232: ... no loss method is selected in subbasin
  "S_B1".`）：`Curve Number`、`SCS Curve Number`、`Curve Number (SCS)`、
  `NRCS`、`NRCS Curve Number`、`CurveNumber`、`SCS CN`、`Curve Number Loss`、
  `SCS Loss`、`SCS Curve Number Loss`、`Curve Number Method`、
  `Deficit and Constant`、`Initial and Constant`、`Merriam`、`Holtan`。
* **被接受的取值**（实测）：`SCS`（= SCS Curve Number）、`Green and Ampt`、
  `Smith Parlange`、`Deficit Constant`、`Initial+Constant`、
  `Soil Moisture Account`。
  上面的结论带有**阳性对照**：探测流程同时测了四个官方示例工程里没有的
  损失法，`Green and Ampt` 与 `Smith Parlange` 被接受，说明探测本身有效；
  `Merriam` 与 `Holtan` 被拒绝，是因为 HEC-HMS 4.14 根本没有这两个方法。
* `Deficit Constant` 的参数键（实测被保留）：
  `Initial Deficit`、`Maximum Deficit`、`Percolation Rate`、`Recovery Factor`。
  该方法给出的是 **Pe = P − Ia**，与 SCS 曲线数法
  Pe = (P − Ia)²/(P + 0.8S) 不同，因此 FAMIDAS **不再**用它代替曲线数法。
* **SCS 曲线数法的数值校核**（CN = 74、Ia = 17.8486 mm、S = 89.2432 mm）：
  降雨 71.0496 mm 时 HMS 输出 `PRECIP-EXCESS-CUM` = 19.870 mm、
  `PRECIP-LOSS-CUM` = 51.180 mm；降雨 160.5538 mm 时为 87.798 mm 与
  72.755 mm，与 SCS 公式一致（±0.01 mm）。
  HMS 4.14 用的是 Pe = (P − Ia)²/(P − Ia + S)，与教科书的
  (P − Ia)²/(P + 0.8S) 在 **Ia = 0.2S** 时完全相等；采用参数表的 Ia 正是
  0.2S（`ia_mm = 0.2 × S ≈ 17.848649 mm`）。
* **输出 DSS 里的损失与产雨记录**（S10 发布到 `series.csv`）：
  `//S_B1/PRECIP-EXCESS/…` 与 `//S_B1/PRECIP-LOSS/…` 的类型是 `PER-CUM`、
  单位 `MM`，记录的是**每个时段的增量**，所以它们的**总和**就是总产雨与
  总损失；同名的 `PRECIP-EXCESS-CUM` / `PRECIP-LOSS-CUM` 类型是 `INST-CUM`，
  存的是**running total**，不能求和。这两组记录是水量平衡 P ≈ Loss + Pe 的
  唯一独立观测，报告侧的 `water_balance_p_loss_pe` 与
  `hms_excess_matches_formula` 两项检查就靠它们。
* **HEC-HMS 4.14 的 SCS 单位线图没有峰值流量系数（PRF）这个键**。
  实测在 `Transform: SCS` 下试过 `Qpeak`、`Peak Discharge Factor`、
  `Peak Flow`、`Qpeak Factor`、`Peak Discharge` 五个键，HMS 重写 `.basin`
  时全部丢弃；官方示例 `samples/river_bend/Minimum_Facility.basin`
  （`Transform: SCS`）也只有 `Lag` 与 `Unitgraph Type: STANDARD` 两个键。
  PRF 只能留在参数表里，无法交给 HMS；`hms_parameter_diff.csv` 用
  `status=not_applicable` 如实记录这一事实。


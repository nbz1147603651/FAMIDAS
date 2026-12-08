# 方案设计师 BDN 直接解析可行性判定

> 结论先行：**清单级可解析（但需自写 `CArchive` 解析器），V4 JSON 不可直接解析。**
> 判定依据全部为实测，脚本与原始日志见 `D:\VScode_mac\FAMIDAS\_tools\`。

## 1. BDN 的物理结构（实测）

`20260901.bdn`（1,967,196 B）= 外层 ZIP（5 条目，全部 deflate）→ 内层 `20260901.bdn` 为 OLE 复合文档（67 条目）。

| 外层条目 | 解压后大小 | 说明 |
|---|---|---|
| `20260901.bdn` | 2,185,728 | OLE 复合文档，工程本体 |
| `20260901.sjf` | 957,914 | 标准库（零件库） |
| `20260901.acc` | 2,774,550 | 标准库 |
| `20260901.tsn` | 4,646,450 | 标准库 |
| `20260901.exp` | 246,784 | 标准库 |

内层 OLE 关键条目：

- `P1Manager`（1,643,142 B）—— **参数化设计模型对象图**，MFC `CArchive` 格式。
  开头字节 `84 00 00 00 | 09 "201504091" | 02 00 | FF FF | 01 00 | 0C 00 "CP1_RoadLine"`，
  即 `0xFFFF` + schema(u16) + 类名长度(u16) + 类名。
  - **真正的类标记只有 17 个**，每个类恰好一次（schema 全为 1）——MFC 首次序列化某类时写类标记，
    之后用类引用。字节对 `0xFFFF` 在流里出现 4751 次，**其余 4734 次是二进制数据的巧合**，不是类标记。
  - 17 个类：`CP1_RoadLine`、`CP1_StructLine`、`CP1_Observer`、`CP1_BridgeFu`、`CP1_PierLine`、
    `CP1_YXXL`、`CP1_ThinWalledAbut`、`CP1_PilesAbut`、`CP1_MatSumTab`、`CP1_BridgePosGraph`、
    `CP1_PileCoordTab`、`CP1_BeamLayout`、`CP1_GWAWGraph`、`CP1_Thickness`、`CP1_PileCapacity`、
    `CP1_GLTab`、`CP1_Price`。
  - `0x7FFF` 出现 31 处（符合"类引用"形态）；`0x8000|idx` 形态的对象引用**未能验证**
    （流内含高位 u16 有 156,539 个，与二进制噪声无法区分）——引用语义按 MFC 惯例理解，**标注为未验证**。
  - **清单级提取有抓手**：`CP1_BridgeFu` 类标记在 `0x00046f09`，其后 300 字节内的 GBK 串依次是
    `左幅`、`左幅`、`左幅外侧`、`左幅内侧` —— 桥幅对象紧跟类标记，名称可直接定位。
    （全流 `左幅` 678 次、`右幅` 558 次、`金银岛中桥` 84 次、`柬埔寨湄公河大桥` 106 次。）
- `模板对象列表/模板对象列表`（490,252 B）—— 模板对象属性表（"属性/取值"两列，纯可读）。
- `图纸_20774` / `图纸_20777` / `编辑_*` / `纵梁骨架_*` / `纵梁钢束_*` / `横梁骨架_*` / `横向钢束_*` —— 按构件对象 ID 分流。
- `方案资料-桥梁表` / `桥幅配置表` / `墩台参数表` / `支反力表` / `下构计算表` —— **仅 185~229 B**，
  内容是"方案资料单表格视图"视图定义，**不含数据**，不能当清单来源。
- `项目-新项目(2)-*`（14 条目）—— **不能据此断定存在第二个工程项目**：
  其中 13 条与顶层同名条目**逐字节相同**，仅 `项目设置-建模视图` 不同（501 B vs 645 B）；
  且 `P1Manager` 中 `新项目` / `新项目(2)` 出现 **0 次**。更可能是历史遗留的按项目名分键的视图定义。

## 2. 决定性证据：V4 分析模型不在 BDN 里

脚本 `_tools/bdn_v4_probe.py`：把 BDN 全部 **582 个数据块 / 10.07 MB**（外层 ZIP 条目 + 内层每个 OLE 流）
逐块扫描 V4/DB4 特征串。

**（1）特征串扫描结果**

| 特征串 | 命中 |
|---|---|
| `modelList` / `modelRelations` / `bridgeModel` / `constructionList` / `materialDefine` / `sectionList` / `tendons` / `stiffeningribs` / `drillHoleInfo` / `earthquakeList` / `pierInfo` / `knockList` | **0** |
| `DB4Model` / `DB4Project` / `ModelScript` / `db4projectDir` / `bExportEIndex` / `bExportReport` / `slaveGJ` / `fuBanPos` | **0** |
| `静力计算模型` / `水平力分配模型` / `抗震模型` | **0** |
| `默认计算资料` | 3（`P1Manager`）—— 这是**输入配置名**，不是模型 |

**（2）取值回查（以 `左幅\2 静力计算\等高通用箱梁1.json` 为样本）**

输入参数 —— 在 BDN 里大量命中：

| 类别 | 值 | 命中 |
|---|---|---|
| 材料牌号 | `HPB300` / `HRB400` / `RRB400` / `HRB500` / `C50` | 27 / 45 / 18 / 36 / 1439 |
| 钢束材料 | `D15.2-7（1860）` | 331 |
| 钢束型号 | `18D15` | 188 |
| 构件名 | `等高通用箱梁1` | 108 |
| 梁段名 | `S0` | 7 |

派生分析量 —— **全部 0 命中**：

| 类别 | 值 | 命中 |
|---|---|---|
| 边界条件名 | `边界条件1-1` / `1-2` / `2-1` / `2-2` | 0 |
| 支座名 | `支座1` / `支座2` | 0 |
| 支座类型 | `一般支座` | 0 |
| 桥博截面模板 | `常规空间砼主梁` | 0 |
| 验算类型 | `现浇全预应力梁` / `钢筋砼梁` | 0 |
| 参考坐标系 | `整体坐标系` | 0 |
| 钢束在桥博侧的命名 | `N1@0710-BS` / `N2@0710-BS` / `N3@0710-BS` | 0 |
| 桥博截面名 | `箱梁截面` | 0 |

（`梁底`、`支座` 这类**通用词**有命中，属参数字典用词，不构成反证。
样本模型规模：`modelList` 3 个模型，`nodesInGJ` 分别为 33 / 60 / 60。）

**（3）V4 生成逻辑在哪里（精确口径）**

`_tools/install_v4_logic_scan.py` 扫安装目录 7,851 个文件 / 3.43 GB：特征串
`UpdateDBModel` / `DB4Model` / `DB4Project` / `writeJsonAs` / `静力计算模型` 等
出现在 **27 个文件**中，全部是编译产物（`.dll` / `.pyd` / `.exe`），**无任何 `.lua/.txt/.xml/.cfg/.json` 命中**。

再用 `poc_abi_probe.py exports` 逐 DLL 核对"导出 vs 仅导入"，**真正实现并导出 `UpdateDBModel` 的只有 14 个 DLL、18 个符号**
（清单见 `_tools/_updateDBModel_exporters.txt`）：

| DLL | 导出的实现 |
|---|---|
| `GWAbut.dll` | `CP2_Abutment`、`CP2_PilesAbut`、`CP2_ThinWalledAbut`、`CP2_UTypeAbut` |
| `GWGroupPiers.dll` | `CP2_CapWallPierFdn`、`CP2_GroupPiersFdn` |
| `GWCxlBoxGirder.dll` | `P2_CxlBox` |
| `GWHollowSlab.dll` | `CP2_HollowSlab` |
| `GWHPD.dll` | `CP2_HPD` |
| `GWLCapWallPierFdn.dll` | `CP2_LCapWallPierFdn` |
| `GWQSD.dll` | `CP2_QSD` |
| `GWSBoxGirder.dll` | `CP2_SBoxGirder` |
| `GWSC004Girder.dll` | `CP2_SC004` |
| `GWSteelPlateGirder.dll` | `CP2_SteelPlateGirder` |
| `GWTCapPierFdn.dll` | `CP2_TCapPierFdn` |
| `GWTGirder.dll` | `CP2_TGirder` |
| `GWYXXL.dll` | `CP2_YXXL` |
| `GWP2Manager.dll` | `CP2Obj`（基类默认实现） |

⇒ **17 个构件类实现 + 1 个基类默认实现 = 18**，与"17 个构件插件"完全吻合。
其余 9 个含该字符串的文件（如 `GWBase.dll`、`GWSC001Girder.dll`、`GWResult*.dll` 等）**只是导入/引用**，
`GWBase.dll` 的导出名表中 `UpdateDBModel` 匹配数为 0。

## 3. 判定

| 目标 | 能否直接解析 BDN | 原因 |
|---|---|---|
| 项目 / 桥梁 / 桥幅 / 构件 的**名称、类型、层级** | **能（有抓手，未完成实现）** | 都在 `P1Manager` 的 `CArchive` 对象图里，17 个类标记可定位（`CP1_BridgeFu` 后紧跟 `左幅`）。但需自写 `CArchive` 解析器：类标记 / 类引用已确认，**对象引用语义与各 `CP1_*` 类的字段布局未验证**，且厂商枚举口径（`GetAllQiaoName` 等）无法从文件侧核对 |
| 构件的**设计参数**（材料、钢束型号、梁段、模板属性） | **能** | 命中充分，部分还有可读属性表（`模板对象列表`） |
| **桥博 V4 JSON**（节点/单元/截面/材料/钢束/支座/荷载/施工阶段/组合） | **不能** | BDN 存的是**参数化设计模型**；V4 是 13 个构件 DLL 中 17 个 `CP2_*::UpdateDBModel` 运行时**算出来的派生分析模型**（样本里 33/60 个节点、边界条件编号、支座编号、桥博截面模板、验算类型、桥博侧钢束命名全部不在 BDN 中）。要直接产出 JSON 等于重写这 17 个构件模块的映射逻辑 |

⇒ 之前"清单级可行、模型级不建议"的结论修订为：
**清单级已实证有抓手（但需写 `CArchive` 解析器，字段布局待逆向）；模型级不是"数据缺失"而是"派生计算"，无法从文件直接读出。**

## 4. 复现

```powershell
$py = 'D:\SoftwareInstall\Python\python.exe'
$bdn = 'D:\VScode_mac\FAMIDAS\_poc_work\20260901.bdn'
$json = 'D:\WorkDocuments\ZJIC\B.PROJECTS\17.柬埔寨湄公河大桥\20260828校审记录单与图纸改动\20260901金银岛中桥\20260901\构件计算\左幅\2 静力计算\等高通用箱梁1.json'
$inst = 'D:\Program Files\Tonghao\方案设计师V2026企业版'

# 1) BDN 结构 + 类标记 + GBK 串清单
& $py -X utf8 -u 'D:\VScode_mac\FAMIDAS\_tools\bdn_inventory.py' $bdn 'D:\VScode_mac\FAMIDAS\_poc_work'

# 2) V4 特征串扫描 + 输入/派生量回查（决定性）
& $py -X utf8 -u 'D:\VScode_mac\FAMIDAS\_tools\bdn_v4_probe.py' $bdn $json 'D:\VScode_mac\FAMIDAS\_poc_work'

# 3) 类标记 / 桥幅名称 / 第二项目 / 引用标记核实
& $py -X utf8 -u 'D:\VScode_mac\FAMIDAS\_tools\_verify_claims.py' $bdn

# 4) 安装目录里找可读的 V4 生成逻辑
& $py -X utf8 -u 'D:\VScode_mac\FAMIDAS\_tools\install_v4_logic_scan.py' $inst

# 5) 逐 DLL 核对 UpdateDBModel 是导出还是导入
& $py -X utf8 'D:\VScode_mac\FAMIDAS\_tools\poc_abi_probe.py' exports "$inst\GWSBoxGirder.dll" 'UpdateDBModel'
```

> 注意：PowerShell 5.1 用 `>` 重定向会写成 UTF-16，且 `| Select-Object -First N` 会杀掉 python 进程；
> 请用 `2>&1 | Out-File -Encoding utf8` 落盘后再读。

## 5. 产物

| 文件 | 内容 |
|---|---|
| `_tools/bdn_inventory.py` | BDN 结构 / 类标记 / GBK 串清单 |
| `_tools/bdn_v4_probe.py` | V4 特征串扫描 + 输入/派生量回查 |
| `_tools/install_v4_logic_scan.py` | 安装目录 V4 生成逻辑定位 |
| `_tools/_verify_claims.py` | 类标记 / 桥幅名称 / 第二项目 / 引用标记核实 |
| `_tools/_updateDBModel_exporters.txt` | 14 个 DLL 导出的 18 个 `UpdateDBModel` 符号 |
| `_tools/_bdn_inventory.log` / `_bdn_v4_probe.log` / `_install_v4_logic_scan.log` / `_verify_claims.log` | 原始输出 |
| `_poc_work/bdn_inventory.json` / `_poc_work/bdn_v4_probe.json` | 结构化结果 |

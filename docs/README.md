# 文档索引

按用途排列。新增文档时放进对应分组，并在本表登记。

## 架构与运行

| 文档 | 内容 |
|---|---|
| [architecture.md](architecture.md) | **架构入口**：分层规则、模块表、导入根约定、开发与验证方式 |
| [规范规则与验算.md](规范规则与验算.md) | 规范作用域、输入字段约定与验算依据 |

## 工作台界面

| 文档 | 内容 |
|---|---|
| [ui-workbench-design.md](ui-workbench-design.md) | 工作台 UI 布局与交互逻辑设计（方案 B） |
| [prototype/](prototype/) | 方案 B 的可点击原型（设计留档，非运行时） |
| [ui-layout-analysis.md](ui-layout-analysis.md) | 改版前的界面实测分析（历史记录，问题已修复） |

## 数据接入

| 文档 | 内容 |
|---|---|
| [designer-import.md](designer-import.md) | 方案设计师与 MIDAS 的数据对照 |
| [方案设计师-BDN清单索引器.md](方案设计师-BDN清单索引器.md) | BDN 清单索引器的用法 |
| [方案设计师-BDN直接解析可行性判定.md](方案设计师-BDN直接解析可行性判定.md) | BDN 直接解析的可行性判定 |
| [方案设计师-V4导出-PoC结论与调用顺序.md](方案设计师-V4导出-PoC结论与调用顺序.md) | V4 导出 PoC 结论与调用顺序 |

## 计算与建模

| 文档 | 内容 |
|---|---|
| [构件计算-可算性与BDN批量方案.md](构件计算-可算性与BDN批量方案.md) | 构件计算目录的可算性与批量读取方案 |
| [金银岛中桥-V4自动计算可行性方案.md](金银岛中桥-V4自动计算可行性方案.md) | 金银岛中桥的 V4 自动计算方案 |
| [金银岛中桥-图纸核对.md](金银岛中桥-图纸核对.md) | 金银岛中桥图纸与材料核对 |
| [金银岛中桥-上部图纸总册核对.md](金银岛中桥-上部图纸总册核对.md) | 上部图纸总册核对 |

## 水文模块

| 文档 | 内容 |
|---|---|
| [hydro-module-design.md](hydro-module-design.md) | 水文模块设计：DEM → 流域 → HEC-HMS → DSS → LaTeX |
| [hydro-manual-analysis.md](hydro-manual-analysis.md) | 两份水文手册的对照分析 |
| [Foca_Hum_QGIS_HMS_LaTeX_全流程自动化操作手册.md](Foca_Hum_QGIS_HMS_LaTeX_全流程自动化操作手册.md) | 全流程自动化操作手册（Rev.0），对应代码实现 |
| [Foca_Hum_DEM_QGIS_HEC-HMS_完整操作指南_Rev1.md](Foca_Hum_DEM_QGIS_HEC-HMS_完整操作指南_Rev1.md) | 完整操作指南（Rev.1），含官方说明修订与 HEC-RAS 衔接 |

---

## 目录之外的资料

以下目录不在 `docs/` 内，因为它们是语料或产物，不是设计文档：

| 目录 | 内容 |
|---|---|
| `帮助文本/` | 方案设计师帮助的 agent 可读导出（全文 + 目录 + 索引 + 单页） |
| `MIDAS知识总纲/` | MIDAS 产品文档汇总成的知识总纲 |
| `midas-help/` `midas-api/` | MIDAS 帮助语料与接口抓取结果（体积大，可由 `_tools` 重新提取） |
| `架构分析/` | 方案设计师二进制导出符号与模块清单 |
| `_tools/` | 逆向与数据提取脚本，不属于产品运行时 |
| `output/` `hydro_workspace/` | 运行产物与工作区，可重新生成 |

# FAMIDAS 工作台 · 整体 UI 布局与交互分析

分析时间：2026-12-06 22:50–23:05（基于 `frontend/src` 当前状态，21 个源文件，约 2200 行）
基线：`main.tsx` 22:31:49 / `dist` 22:32:12（另一会话最后一次改动）
方法：只读盘点（文件与选择器证据）+ 浏览器计算样式实测（`getComputedStyle`）

> 本文只做分析，未修改任何源码。所有带 `实测` 标记的数值来自运行中的工作台（`http://127.0.0.1:8765`）。

> **历史记录。** 本文分析的是 2026-12-06 的界面状态，所述问题（遗留 `src/style.css` 覆盖、双层样式、空目录）均已处理；
> 当前的界面结构与组件划分见 [architecture.md](architecture.md) 与 [ui-workbench-design.md](ui-workbench-design.md)。

---

## 0. 一句话结论

仓库里同时存在**两套并行且互相压制**的 UI 体系：新的令牌化体系（`src/styles/` 四层 + `components/ui.tsx` + `components/Shell.tsx`）与遗留体系（`src/style.css` 压缩行 + `WorkbenchPages.tsx` 自带的 `Panel/Notice` + `HydroPages.tsx` 自带的 `DataTable`）。遗留层在 `main.tsx:14` **最后导入**，同特异度下胜出，导致：骨架出现 196 px 死带、令牌值被覆盖、同一页面里新旧组件混用、两套断点并行。

---

## 1. 布局骨架：196 px 死带（实测）

| 测量项 | 实测值 | 来源 |
|---|---|---|
| `.app` 栅格列 | `196px 1069px` | `styles/layout.css:3-7` + `tokens.css` `--rail-width:196px` |
| `.rail` 实际宽度 | `183px`（`getBoundingClientRect`） | 遗留 `style.css:1` `aside{width:183px}` 覆盖新层 |
| `main` 左偏移 | `margin-left: 183px` | 遗留 `style.css:1` `main{margin-left:183px}` |
| 侧栏右缘 → 内容左缘 | **196 px 空白带** | 栅格 196 偏移 + 遗留 margin 183 二次偏移 |

**根因**：骨架同时存在「grid 定位」与「margin 定位」两套机制。栅格已把 `main` 放进第 2 列，遗留的 `margin-left` 又整体推一次；`aside` 的固定宽度小于栅格轨道，缝隙再加 13 px。

**影响**：所有 10 个页面的有效内容宽度被无条件削掉 196 px；在 1280 px 视口下正文实际只剩 ~900 px。

---

## 2. 令牌体系：定义了一套，用的是另一套

| 变量 | 新令牌（tokens.css） | 实际生效（实测） | 来源 |
|---|---|---|---|
| `--ink` | `#182438` | `#10223d` | 遗留 `style.css:1` `:root` 覆盖 |
| `--surface-page` | `#f4f6fa` | html 背景 `#f6f8fb` | 遗留 `:root{background:…}` |
| `--rail-width` | `196px` | 未被 `.rail` 使用（宽度硬写 183px） | 遗留 `aside{width:183px}` |
| `--border/--muted/--blue` | — | 仍在用 | 与新令牌 `--line/--ink-muted/--accent` **同义异名** |

后果：改令牌看不见效果（因为被覆盖或未引用），改旧变量又会在对方的新体系里失效。**两套命名同时存在于同一 `:root`**。

---

## 3. 组件体系：双轨 + 同名导出

| 能力 | 新体系（`components/ui.tsx`） | 遗留实现 | 线上实况 |
|---|---|---|---|
| 卡片 | `Card` (`:11`) | `WorkbenchPages.Panel` (`:10`) | 全桥建模页 12 个 `.card` / 0 个 `.panel`；水文页 3 个 `.panel` / 0 个 `.card` |
| 提示 | `Notice` (`:88`) | `WorkbenchPages.Notice` (`:13`，同名导出) | 水文页导入的是**遗留**那个 |
| 表格 | `DataTable` (`:141`) + `Column` | `HydroPages` 本地 `DataTable` (`:153`)、`WorkbenchPages` 手写 `<table>` ×3 | 三套并存 |
| 指标 | `Metrics` (`:61`) | `ModelView.tsx:69` 手写 `.metrics` | 同一张新卡片内用着旧 `.metrics` |
| 标签页 | `Tabs` (`:177`，带 `role`/`aria-selected`） | 页面里直接写 `className="selected"` | 实测 `aria-selected = null`；`components.css:331` 的 `[aria-selected='true']` **永不生效** |

**实测的具体错位**：`BridgePage.tsx:138-144` 的 5 个指标，被遗留 `.metrics` 的固定 4 列规则挤到第二行（实测 `grid-template-columns` 为 4 列、items 为 5）。

---

## 4. 交互逻辑：哪些是真问题

### 真问题（有明确行为缺陷）

1. **无字段级错误归因**：后端 `contracts.py` / `numerics.py` 的 `ContractError` 只能整条进入全局横幅（`main.tsx:134`）；`main.tsx:106` 的 `scrollIntoView` 挂在 `.content` 容器上，滚不到出错字段。
2. **危险操作无二次确认**：`WorkbenchPages.tsx:50`「转换为欧标工程」、`BridgePage.tsx:132`「写入 MIDAS」都会改变工程状态或外部系统，只有水文模块有 `ConfirmButton`。
3. **数字解析无 NaN 守卫**：`hydroDomain.ts:98/125/131` 的 `Number(...)` 会把非法输入静默变成 `NaN`/`0` 写进 `project.json`。
4. **起始时刻无格式约束**：`HydroPages.tsx:98` 用 `type="text"` 而非 `datetime-local`。
5. **孤儿页与文案错配**：`sections` 在 `domain.ts:14/21/33` 有定义但无导航项，`hints.sections`（截面/惯性矩/回读）与实际渲染的 `ModelPage` 不符；`checks` 与 `model` 共用组件。
6. **死代码冒充基础**：`ui.tsx` 的 `Tabs`/`Trace`、`verdictOf`（导入未用）、`components.css` 的 `.field/.field-row/.link-button/.grid-2/.grid-3`、`main.tsx:16-20` 的 `icons` 映射、`Shell.tsx:65` 的 `count`——全部无使用者。

### 只是「看着别扭」（不必动）

- 结果页信息密度高、表格多：属于内容取舍，不是结构缺陷。
- 窄屏下侧栏收起、表格横向滚动：实测 1024 / 700 px 均正常。

---

## 5. 输入布局：26 个字段没有契约

`HydroPages.tsx:52-105` 的 `ProjectForm` 共 26 个字段（16 项必填，5 项条件必填），现状：

| 维度 | 现状 | 缺口 |
|---|---|---|
| 标签与帮助文案 | 全部是 JSX 内联字面量 | 无字段词典；状态词表反而抽了字典（`hydroDomain.ts:35-60`） |
| 校验 | 仅 HTML5 原生约束 | 领域校验全在后端，前端无兜底 |
| 错误呈现 | 整体字符串进全局横幅 | 无法定位到字段 |
| 条件必填 | 靠渲染分支切换字段 | 无统一机制，用户看不到「为什么这个字段出现了」 |
| 单位与量纲 | 写在标签括号里 | 无结构化单位（如 `CN`、`min`、`km²`）散落各处 |
| 路径输入 | DEM 用 textarea 多行、桥位同时提供「内容」与「文件路径」两种入口 | 两种入口的优先级与互斥关系未说明 |

---

## 6. 顾问意见（已逐条采纳并落实）

1. **「等待对方结束」必须可判定**：对方进程全部退出 + `frontend/src` 与 `frontend/dist` 连续 10 分钟无改动；动工前重读对方文件，以其最终版本为基线。
2. **推导性结论必须实测**：`183px` 死带、`rail` 196/183、`--ink` 覆盖、5 指标换行、`aria-selected` 失效——已全部用 `getComputedStyle` / `getBoundingClientRect` 实测确认（见第 1、2、3 节）。
3. **不得直接删除 `style.css`**：`.hydro-*` 全在其中（第 5–68 行），`.panel/.two-panels/.metrics/.facts` 也在用；删除会让水文页与工作台页裸奔。正确做法是**拆分并迁移**，不是删除。
4. **报告真实测试数**；空目录与报告语言仍待决。

---

## 7. 重构方案（分批，每批可独立验证与回滚）

前提：基线 = 另一会话结束后的 `main.tsx`/`Shell.tsx`/`ui.tsx`/`styles/*`；**不再新增第二套体系**。

### 第 0 批 · 基线与止损（不改视觉）
- 记录对方最终版本文件清单与哈希；`npm run build` 通过
- 十个页面 + 三档视口（1280/1024/700）截图基线，作为后续每批的比对基准

### 第 1 批 · CSS 双轨收敛（单一真相源）
- `style.css` 拆解：骨架与共享类迁入 `styles/`（令牌化），`.hydro-*` 迁入新增的 `styles/hydro.css`
- 删除 `main.tsx:14` 的 `import './style.css'`
- 消除 `main{margin-left}` 与 `aside{width}` 的重复定位，栅格成为唯一定位机制
- 令牌值归一（`--ink` 等以新令牌为准），`--border/--muted/--blue` 替换为 `--line/--ink-muted/--accent`
- 断点只保留 1180 / 980 / 760（现两套：1180/980/760 与 1450/1000/1100/760）
- 验收：全页截屏与基线逐页比对；1280/1024/700 三档；构建通过

### 第 2 批 · 组件收敛（`components/ui.tsx` 为唯一实现）
- `DataTable` 扩展 `labels / chip / unit / 首列粘性` 能力，吸收 `HydroPages` 本地版与 `WorkbenchPages` 手写表格
- `WorkbenchPages.Panel/MiniTable/Notice` 改用 `Card/DataTable/Notice`，删除同名 `Notice`
- 标签页统一到 `ui.tsx` 的 `Tabs`（`role="tablist"`/`aria-selected`）
- 删除死代码：未接入的 `Tabs/Trace/verdictOf`、无使用者的 CSS 类、`main.tsx` 的 `icons`、`sections` 孤儿路由（并修正 `hints` 文案）
- 验收：构建 + 逐页交互回归 + 组件渲染无差异

### 第 3 批 · 表单与校验契约（前端为主，后端少量配合）
- 新增 `Field / FieldRow / FormSection` 组件：标签 + 单位 + 说明 + 必填标记 + 错误位
- 建立**字段词典**（前端标签/单位/说明 ↔ 后端 `contracts.py` 字段名一一对应）
- 前端轻量校验层：必填、数值范围、`NaN` 守卫、历时整除步长、时刻格式
- 后端 `ContractError` 结构化为 `{field, message}`，前端定位到具体字段并聚焦
- 起始时刻改 `datetime-local`；条件必填统一由字段元数据表达
- 危险操作统一走 `ConfirmButton`：写入 MIDAS、转换为欧标工程、删除项目/运行
- 验收：新增字段级校验测试 + 全页表单回归

### 第 4 批 · 新人上手与结论先行（前后端配合）
- 水文页四步流程条（准备数据 → 保存 → 运行 → 核定与结果）+ 首次使用卡片 + 术语解释（CN/Ia/Lag/PRF/基流/控制历时）
- 阶段看板区分「本次已执行」与「复用上次成果」（后端 stage state 增加字段）
- 结果页结论摘要前置（每桥控制洪峰 + 候选历时 + 证据状态），图件内嵌预览（S13 增出 PNG）
- 验收：合成 DEM 全链回归 + 三档视口截屏

**每批统一验收三件套**：构建通过 + 全页/三档截图比对 + 相关测试通过。仓库非 git，批次边界用「文件清单 + 构建产物 + 截图集」记录，便于回滚。

---

## 8. 等待条件（可判定）

同时满足以下三条才允许动第 1 批：

1. 另一会话的进程（其 `pytest` / `dotnet test`）全部退出；
2. `frontend/src` 与 `frontend/dist` 的最新修改时间连续 10 分钟不变；
3. 动工前重读 `main.tsx`、`Shell.tsx`、`ui.tsx`、`styles/*`，以其最终版本为基线。

---

## 9. 仍待决定

- **报告语言与结构**：中文 `ctexart` 紧凑 10 节（现状）／英文 `report` 文类 11 章 + 3 附录 + 13 表（手册 B:210）。

---

## 10. 布局基线（第 0 批的机器可比对基准）

采集方式：在运行中的工作台逐页切换 hash，用 `getBoundingClientRect` / `getComputedStyle` 采集几何量。视口 1280 × 720。

| 页面 | 死带 px | 内容左缘 | 内容右缘 | 有效正文宽 | `.card` | `.panel` | 表格 | 横向溢出 |
|---|---|---|---|---|---|---|---|---|
| 项目总览 | 196 | 379 | 1265 | 886 | 0 | 2 | 0 | 无 |
| 数据导入 | 196 | 379 | 1265 | 886 | 0 | 4 | 0 | 无 |
| 全桥建模 | 196 | 379 | 1265 | 886 | 12 | 0 | 4 | 无 |
| 模型检查 | 196 | 379 | 1265 | 886 | 0 | 2 | 0 | 无 |
| 荷载与组合 | 196 | 379 | 1265 | 886 | 0 | 3 | 2 | 无 |
| 验算结果 | 196 | 379 | 1265 | 886 | 0 | 2 | 0 | 无 |
| 计算书 | 196 | 379 | 1265 | 886 | 0 | 3 | 1 | 无 |
| MIDAS 连接 | 196 | 379 | 1280 | 901 | 0 | 2 | 0 | 无 |
| 水文分析 | 196 | 379 | 1265 | 886 | 0 | 3 | 0 | 无 |

要点：

1. **死带 196 px 是全局的**，九个页面数值完全一致——不是个别页面的问题。
2. **有效正文宽度 886 px**，而栅格本应给出 1069 px（`196px 1069px`）。每页白白损失 183 px。
3. **组件分布**：旧 `.panel` 出现在 8 个页面（共 21 处），新 `.card` 只在「全桥建模」一个页面（12 处）。两套体系同时在线。
4. 当前**没有**横向溢出与元素越界——布局是「稳定但浪费」，所以第 1 批改动可以以「有效正文宽度回到 1069 px、死带归零」作为可验证的验收指标，而不是靠肉眼比对。
5. 水文分析页在本表采集时无运行选中，故表格数为 0；结果页表格的溢出情况以 `frontend/src/hydro/HydroPages.tsx` 的参数表（12 列）为准，需在第 1 批单独复验。

---

## 11. 第 1 批的精确迁移映射（已算好，待批准后执行）

遗留 `style.css` 共 **240 条规则**（第 1–4 行全站层 175 条 + 第 5–68 行水文层 65 条）、5 个自定义属性、断点 1450/1000/760 与 1100/760。逐条判定如下。

### 11.1 分类

| 类别 | 数量 | 代表选择器 | 处置 |
|---|---|---|---|
| **A 新层已有等价物 → 删除** | 约 60 | `aside`、`nav button`、`.connect-nav`、`.top-connect`、`nav .active`、`.titlebar*`、`.evidence-section`、`main{margin-left}`、`:root` 的 5 个变量 | 直接删；栅格与令牌接管 |
| **B 新层没有、markup 仍在用 → 迁移保留** | 约 55 | `.drop`、`.steps/.samples`、`.request-list`、`.blueprint`、`.canvas-*`、`.cross-section`、`.axis`、`.bridge-drawing`、`.preview`、`.two-panels`、`.text-button`、`.instructions`、`.pager`、`.status-label`、`.mono`、`.fields` | 迁入新文件 `styles/workbench.css`，选择器不变、变量换成令牌 |
| **B′ 新层只覆盖一部分 → 合并** | 约 10 | `.records`（新层 `components.css:475-528` 已有 `details/summary/pre/record-body`，但遗留还管 `summary small`、`details>.text-button`）、`.settings` | 已有部分以新层为准，剩余部分迁入 `styles/workbench.css` |
| **C 新旧同名双份 → 以新层为准，删旧** | 约 30 | `.btn`、`.metrics`、`.facts`、`.tabs`、`.notice`、`table/th/td`、`.table-scroll`、`.chip`、`.project-select` | 删旧规则；差异部分逐条并入新层 |
| **D 水文专属 → 迁入 `styles/hydro.css`** | 65 | `.hydro-*` 全部 | 迁移并把 `--border/--muted/--blue` 换成 `--line/--ink-muted/--accent` |

### 11.2 三个必须显式处理的冲突

1. **`.chip` 的两套变体**：遗留水文层定义了 12 个状态名（`pass/complete/reused/ok/checked`、`warn/peak_only/interrupted/suspicious`、`fail/failed/needs_data/needs_fix`、`needs_review/running`、`blocked/pending/not_run`），新层只有 5 个规范裁决（`ok/warn/fail/info/idle`）。`components/ui.tsx:50` 的 `verdictOf()` 正是这个映射函数，但它**当前无人调用**——迁移时应把它接上，水文状态名统一映射到 5 个裁决，之后 `.chip` 只需保留一套变体。
2. **`.metrics` 的列规则**：遗留为固定 4 列（导致 5 指标换行），新层为 `auto-fit`。删旧即修好。
3. **`.tabs` 的选中态**：遗留用 `.tabs .selected`，新层用 `[aria-selected='true']`。第 2 批把页面统一到 `ui.tsx` 的 `Tabs` 后，删旧规则。

### 11.3 断点归一

保留新层的 1180 / 980 / 760。遗留的 1450（宽屏留白）、1000（侧栏收窄）、1100（水文表单单列）三条按**等效宽度重新挂到新断点**：1450→1180，1000→980，1100→1100（保留，因水文表单双列在 1100 以下会挤压）。

### 11.4 验收指标（可机器判定）

- 死带从 196 px 归零；正文有效宽度从 886 px 回到 1069 px（九页全部一致）。
- `getComputedStyle(main).marginLeft === '0px'`。
- `--ink` 实测值变为 `#182438`（新令牌）。
- `.chip` 变体只剩 5 个规范裁决。
- 构建通过；九页几何基线重新采集并与第 10 节逐项比对。

---

## 12. 第 1 批执行记录（已完成）

### 12.1 做了什么

| 项 | 结果 |
|---|---|
| 遗留 `style.css` | 240 条规则 → 删 75 条（新层已拥有）、迁移 116 条（`styles/workbench.css`）、6 条状态词表（`styles/status.css`）、57 条水文专属（`styles/hydro.css`） |
| 令牌重映射 | `--border→--line`、`--muted→--ink-muted`、`--blue→--accent`、`--ink→--ink-strong`；另把 37 个与令牌取值完全相同的硬编码色值改为令牌引用 |
| 断点归一 | 遗留 1450 → 1180、1000 → 980；1100 与 760 保留 |
| 入口调整 | `main.tsx` 的 `import './style.css'` 换成 `workbench / status / hydro` 三个导入 |
| 遗留文件 | 内容已全部分配，`frontend/src/style.css` 删除（构建仍通过） |
| 迁移工具 | `hydro_workspace/_smoke/css_migrate.py`（可重跑、可审阅的确定性迁移脚本） |

### 12.2 验收结果（九页逐一实测）

| 指标 | 迁移前 | 迁移后 |
|---|---|---|
| 死带（侧栏右缘→内容左缘） | 196 px | **0 px** |
| `main` 左偏移 | 183 px | **0 px** |
| 正文有效宽度（1280 视口） | 886 px | **1069 px** |
| `--ink` 实测值 | `#10223d`（遗留） | **`#182438`（令牌）** |
| 指标行（5 项） | 固定 4 列 → 第 5 项换行 | **自适应 6 列，不换行** |
| 页面横向溢出 | 无 | 无 |
| 水文结果页 13 列参数表 | 被裁切，需横向滚动 | **完整显示，4 张表均无横向滚动** |

窄屏复验：1024 px 侧栏粘性（196 px）、正文 809 px、无溢出；700 px 侧栏转抽屉（200 px）、正文 681 px、无溢出。

### 12.3 本批未做（留给后续批次）

- 组件双轨未收敛：`WorkbenchPages` 仍用遗留 `Panel/Notice`，水文页仍用遗留 `Notice`，表格仍有三套实现，标签页仍靠 `className="selected"`。
- `.chip` 的 12 个状态名仍与 5 个规范裁决并存（`verdictOf()` 已就位但未接入）。
- `sections` 孤儿路由与 `icons` 等死代码未清理。
- 表单仍是 26 个内联标签、无字段词典、无字段级错误归因；危险操作仍有缺确认的（写入 MIDAS、转换为欧标工程）。
- 面积三列审计的「说明」列仍偏窄（每行折 3 行），属第 3/4 批的表格密度问题。

---

## 13. 第 2 批执行记录（已完成）

### 13.1 组件归一

| 项 | 之前 | 之后 |
|---|---|---|
| 卡片 | `WorkbenchPages.Panel` + `ui.Card` 两套 | 只有 `ui.Card`（九页 `.panel` 计数归零） |
| 提示 | `WorkbenchPages.Notice` + `ui.Notice` 同名导出 | 只有 `ui.Notice`，按语义给 `tone`（fail/warn/info） |
| 表格 | `ui.DataTable` + 水文本地版 + 手写 `<table>` ×3 | 只有 `ui.DataTable`（源码中手写表格归零） |
| 事实表 | `MiniTable` 手写 | `ui.Facts` |
| 标签页 | 各页 `className="selected"` | `ui.Tabs`（`role="tablist"` + `aria-selected`），全站同一语义 |
| 状态芯片 | 12 个状态名各自一套 CSS | `ui.Chip` + `verdictOf()` → 5 个规范裁决（`ok/warn/fail/info/idle`） |

`ui.DataTable` 扩展了 `unit`（单位进表头）、`labels`（字段词典）、`chip`（状态标签）、`sticky`（首列粘性）四类列定义，替代水文本地表格的全部能力。

### 13.2 顺带清掉的

- `status.css` 删除：芯片只剩五个裁决，规则由 `components.css` 统一拥有。
- `main.tsx` 的 `icons` 映射（从未被引用）、`sections` 孤儿路由（无导航项、提示文案与实际渲染不符）一并删除。
- `.two-panels` 改为共享的 `.grid-2`（断点由 760 px 提前到 980 px）。
- 失效的 `.hydro-table` 规则删除（表格已由共享组件渲染）；`.panel label` 等表单规则上提为共享 `label` 规则。

### 13.3 验收结果

| 指标 | 结果 |
|---|---|
| 九页 `.panel` 元素 | **0**（之前 21 处） |
| 源码中手写 `<table>` / `.tabs` | **0 / 0** |
| 标签页语义 | `aria-selected` 正确（每页 1 个选中） |
| 状态芯片类名 | 仅 `chip ok` / `chip warn` / `chip idle` |
| 死带 / 正文宽度 | 0 px / 1069 px（九页一致，未回退） |
| 参数表 13 列 | 容器内横向滚动 59 px，首列粘性（`position:sticky` + 白底），页面不溢出 |
| 窄屏 1024 px | 侧栏粘性、正文 809 px、表格在容器内滚动、页面不溢出 |
| 窄屏 700 px | 侧栏抽屉、正文 681 px、表格在容器内滚动、页面不溢出 |

### 13.4 全量回归

逐文件执行 `pytest`（13 个文件）：**239 通过 / 3 跳过 / 0 失败**，总耗时约 2 分钟。此前整目录并行跑极慢，是两个 pytest 与 QGIS/LaTeX 并发争用所致，并非测试本身耗时。



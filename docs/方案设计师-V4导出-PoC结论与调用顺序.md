# 方案设计师 V2026 —— 桥博 V4 导出最小 PoC：ABI / 调用顺序 / 阻断点

> 目标：读取 `20260901.bdn`，枚举全部桥梁并导出桥博 V4 JSON，同时验证**授权、ABI、调用顺序**。
> 结论：**ABI 与调用顺序已在静态层面完全打通（有反汇编与现有 JSON 双重证据）；动态执行被本机环境阻断。**
> 产物目录：`D:\VScode_mac\FAMIDAS`（`_tools/` 脚本、`docs/` 本文档）。安装目录与 MIDAS 目录全程只读。

---

## 0. 一句话结论

| 验证项 | 状态 | 依据 |
|---|---|---|
| **ABI** | ✅ 已打通（静态） | 导出符号精确修饰名 + MFC 序号导入的绕法 + `DB4Project`/`DB4Model` 尺寸 + 虚表偏移 |
| **调用顺序** | ✅ 已完整还原 | `GWBase.dll+0x0058b060` 反汇编；并用已导出的 JSON（`name="demo"`）交叉验证 |
| **授权** | ❌ 未验证 | 无法在本机加载厂商 DLL，`LoadFile` 是否被登录/许可拦截未知 |
| **实际导出** | ❌ 未执行 | 厂商 DLL 初始化在本会话死锁（UIA/MSAA 通道异常），且当前账户无管理员权限、应用要求管理员 |

**最关键的一条结论**：V4 JSON 的生成**无法用导出符号从外部复刻**——编排函数内部调用了 6 个未导出函数，
必须走厂商自己的入口（`CP2_*::GetCalculateObj` → 外部可用 `DoCalculate` / `DoRun`，参数为 `CalcThreadData*`）。
也就是说 **V4 JSON 是"构件计算"流程的副产品**，不是一个独立的"导出"接口。

---

## 1. ABI 结论

### 1.1 本机 MFC 的坑（必须先知道）

- `C:\Windows\System32\mfc140.dll` / `mfc140u.dll` 的**导出名字表被整体剥离**：
  `NumberOfFunctions=14028`，但 `NumberOfNames=0`、`AddressOfNames=0` —— **只能按序号导入**。
- 厂商 DLL 对 MFC 的导入也**全部是序号**（`GWP1Manager.dll` 有 513 个 MFC 序号导入）。
- 后果：**不能按名字 `GetProcAddress` 取任何 MFC 符号**（`CString` 构造/析构、`CStringArray`、`CObArray` 都取不到）。
- 厂商 DLL 依赖的是 **ANSI 版 `mfc140.dll`**（不是 `mfc140u.dll`），因此 `CString` 是
  `CStringT<char, StrTraitMFC_DLL<char, ChTraitsCRT<char>>>`，**字符串按系统 ACP=936（GBK）编码**。

### 1.2 可行解法：从真实 CString 引导出真实字符串管理器

1. 调用一个**无参且按值返回 CString** 的厂商导出（隐藏返回指针在 RCX）：
   `?GetExeStrCH@@YA?AV?$CStringT@DV?$StrTraitMFC_DLL@DV?$ChTraitsCRT@D@ATL@@@@@ATL@@XZ`
   （`GWP1Manager.dll` 内，同类还有 `GetGWSystemPath` / `GetGWProjectName` 等 20+ 个）。
2. 读返回的 `m_pszData`，其**数据头在 `m_pszData - 24`**（x64）：

   | 偏移（相对 m_pszData） | 字段 |
   |---|---|
   | −24 | `IAtlStringMgr* pStringMgr` |
   | −16 | `int nDataLength` |
   | −12 | `int nAllocLength` |
   | −8 | `long nRefs` |
   | 0 | 字符数据（NUL 结尾） |

3. `pStringMgr` 的虚表 5 槽即 `IAtlStringMgr`：
   `[0] Allocate(nChars, nCharSize)`、`[1] Free(pData)`、`[2] Reallocate(...)`、`[3] GetNilString()`、`[4] Clone()`
   —— **按地址调用**（都在 `mfc140.dll` 映像内），即可分配出**完全真实**的 CString 数据块；
   之后自己填 `nDataLength` 与字符数据，8 字节的 CString 对象里放 `m_pszData` 即可。
4. 引用计数：我们持有 1 个引用且永不释放 → 任何拷贝/析构都不会让 `nRefs` 归零 → 不会触发 `Free`，安全。

> 该技术已在 `_tools/poc_host.py` 中实现（`bootstrap` / `learn_cstring` / `cs_new`），
> **但因 DLL 无法加载，尚未实测**。

### 1.3 避开 MFC 容器：枚举接口全部用 `std::vector` 形态

MSVC `std::vector` 布局为 `{_Myfirst, _Mylast, _Myend}`（24 字节），零初始化即合法空 vector；
`vector<CString>` 元素是 8 字节 CString，`vector<CP1Obj*>` 元素是指针。

| 功能 | 符号（模块） |
|---|---|
| 全部桥梁（返回 `vector<CString>`） | `?GetAllQiaoName@CP1Manager@@QEAA?AV?$vector@V?$CStringT@...@@@std@@XZ`（GWP1Manager） |
| 全部桥幅名（自由函数） | `?GetAllBridgeFuNames2@@YAXAEAV?$vector@V?$CStringT@...@@@std@@@Z` / `...3@@Z` |
| 某桥 → 桥幅名 | `?GetBridgeFuByQiao@CP1Manager@@QEAAXAEBV?$CStringT@...@@AEAV?$vector@V?$CStringT@...@@@std@@@Z` |
| 某桥 → 桥幅对象 | `?GetBridgeFuP1ByQiao@CP1Manager@@QEAAXAEBV?$CStringT@...@@AEAV?$vector@PEAVCP1Obj@@V?$allocator@PEAVCP1Obj@@@std@@@std@@@Z` |
| 按桥梁名取构件（自由函数） | `?GetAllP1ObjByQLName@@YAXAEAV?$vector@PEAVCP1Obj@@...@@AEAV?$CStringT@...@@W4GWCOMPONENTTYPE@@@Z` |
| 按名取构件 | `?GetP1ObjByName@CP1Manager@@QEAAPEAVCP1Obj@@AEBV?$CStringT@...@@Z` |
| 构件名 / 桥幅对象名 / 类型 | `?GetName@CP1Obj@@UEAA?AV?$CStringT@...@@XZ`、`?GetBridgeFuObjName@CP1Obj@@UEAA?AV...`、`?GetP1Type@CP1Obj@@UEAA?AW4GWCOMPONENTTYPE@@XZ` |
| 载入工程 | `?LoadFile@CP1Manager@@QEAAHAEBV?$CStringT@...@@Z` |
| 取管理器单例 | `?GetP1Manager@@YAPEAVCP1Manager@@XZ` |
| 对外包装入口（语义未知） | `?LoadBDNFile@@YAHAEBV?$CStringT@...@@HH@Z`（WraperP1manager.dll，两个 `int` 语义未查明） |

> 注意：按值返回 `CString` / `std::vector` 的函数，MSVC x64 用**隐藏返回指针**作为第一个实参（RCX），
> 成员函数的 `this` 退到 RDX。`poc_host.py` 已按此实现。

### 1.4 `DB4Project` / `DB4Model` 尺寸（无需猜堆分配）

厂商代码里两者都是**栈对象**：

- `DB4Model` 在 `[rsp+0x1a0]`（`GWBase+0x0058b09b` 处 `lea rcx,[rsp+0x1a0]; call DB4Model::DB4Model()`）
- `DB4Project` 在 `[rsp+0x130]`（`GWBase+0x0058b280`）
- 二者起点相距 `0x70` ⇒ **`sizeof(DB4Project) ≤ 112` 字节**（外部宿主按 112~256 字节预留即可，无需 `operator new` 大小）

### 1.5 关键虚表偏移

| 偏移 | 含义 | 证据 |
|---|---|---|
| `CP2Obj` vtable **+0x1b8** | `UpdateDBModel(ModelScript::DB4Model*)` | `GWBase+0x0058b18a: call [rax+0x1b8]`，`rdx=&DB4Model` |
| `CP0Obj` vtable **+0x130** | 按键取配置值（此处键为 `"db4projectDir"`） | `GWBase+0x0058afa7: call [rax+0x130]`，`r8=CString("db4projectDir")` |

---

## 2. 调用顺序（完整还原）

**函数**：`GWBase.dll` RVA `0x0058b060`
**签名（推断）**：`void F(CP2Obj* A /*rcx*/, int type /*edx*/, CP2Obj* B /*r8*/)`
**调用者**：`?GetCalculateObj@CP2_SubStruct@@UEAAXAEAV?$vector@PEAVCTHCalcGTBase@@...`（`0x005c1d8f`）
与 `?GetCalculateObj@CP2_SuperStruct@@...`（`0x005d9cb1`）

```
1  DB4Model model;                                   // 栈 [rsp+0x1a0]
2  model.flag@+0x20 = ( GetP1Manager()
                         ->GetCalcInfo(CString("默认计算资料"))->field[+0x30] != 0 );
3  model.类型名 = { "静力计算模型", "水平力分配模型", "抗震模型" }[type];   // type = 0/1/2
4  A->内部函数(0x58a6c0)(model);                      // 未导出
5  if (type == 0)  B->UpdateDBModel(model);           // vtable+0x1b8（静力才走）
6  model.名称@+0x28 = B->GetName();
7  构造/校验输出目录（不存在则跳到收尾）
8  DB4Project proj( std::string("demo") );            // 栈 [rsp+0x130]，≤112 字节
9  proj.addModel(model);
10 proj.+0x18 = <输出文件名（不含扩展名）>;           // type==0 与 type!=0 两条分支
11 CP0Obj* p0 = B->GetP0Obj();
12 写入：内部函数(0x58af40)(A, p0, &proj)
        ├─ dir = p0->vtable[0x130]( "db4projectDir" )   // 配置项给出目录
        ├─ path = dir + "\" + proj.+0x18 + ".json"
        └─ proj.writeJsonAs( std::string(path) );
13 proj.~DB4Project();  model.~DB4Model();
```

### 证据地址（`GWBase.dll`）

| 地址 | 内容 |
|---|---|
| `0x0058b09b` | `call DBModelScript::DB4Model::DB4Model()` |
| `0x0058b0b5` / `0x0058b0c3` | `GetP1Manager()` / `CP1Manager::GetCalcInfo(const CString&)` |
| `0x0058b0fc` / `0x0058b11c` / `0x0058b13c` | 三种模型类型名分支（GBK 常量） |
| `0x0058b18a` | `call [rax+0x1b8]` = `UpdateDBModel` |
| `0x0058b19d` / `0x0058b2eb` | `GWP2Manager::CP2Obj::GetName()` |
| `0x0058b280` | `call DB4Project::DB4Project(const std::string&)`，实参常量 `"demo"` |
| `0x0058b2a4` | `call DB4Project::addModel(const DB4Model&)` |
| `0x0058b456` / `0x0058b46f` | `CP2Obj::GetP0Obj()` → `call 0x58af40`（写盘辅助函数） |
| `0x0058b033` | `call DB4Project::writeJsonAs(std::string)` |
| `0x0058b47d` | `call DB4Project::~DB4Project()` |

### 字符串常量（GBK）

| RVA | 内容 | 用途 |
|---|---|---|
| `0xA60150` | `默认计算资料` | `GetCalcInfo` 参数 |
| `0xA60160` | `静力计算模型` | type=0 |
| `0xA60170` | `水平力分配模型` | type=1 |
| `0xA60180` | `抗震模型` | type=2 |
| `0xA6018C` | `单梁` | 输出目录名片段 |
| `0xA60194` | `demo` | `DB4Project` 构造参数 |
| `0xA600D0` | `db4projectDir` | 输出目录配置键 |
| `0xA600CC` / `0xA600E0` | `\` / `.json` | 路径拼接 |

### 与现有导出 JSON 的交叉验证 ✅

`...\20260901\构件计算\左幅\2 静力计算\等高通用箱梁1.json` 的顶层结构正是：

```json
{ "modelList": [ ... 3 项 ... ], "modelRelations": [ ... 2 项 ... ], "name": "demo" }
```

- `name = "demo"` ← 与 `DB4Project("demo")` 完全吻合；
- 说明 `writeJsonAs` 输出的就是 `modelList / modelRelations / name` 三键结构；
- `modelRelations` 并非由 `addModelRelation` 产生（`GWBase` **没有**导入该符号），而是 `addModel` 内部派生。

---

## 3. 阻断点（本机环境）

### 3.1 厂商 DLL 初始化死锁（主阻断）

`LoadLibraryExW("GWP1Manager.dll")` **卡死**（CPU 冻结，窗口"未响应"）。线程栈证据链：

```
python313 → _ctypes → KERNEL32!LoadLibraryExW → ntdll(loader)
  → ACADLL.dll → TD_Ge_25.12_15.dll → THDWAccessory.dll → THGridControl.dll
    → mfc140.dll（创建窗口）→ USER32/win32u
      → UIAutomationCore.dll → combase.dll → RPCRT4.dll  ← 阻塞在跨进程 COM 调用
```

- 触发源已定位：`ToolkitPro1840vc150x64.dll`（Codejock 界面库）**动态加载 `oleacc.dll`** 并调用
  `AccessibleObjectFromWindow`；MSAA 会桥接到 `UIAutomationCore.dll`，而**本会话的 UIA 通道本身异常**：
  `CoCreateInstance(CLSID_CUIAutomation)` 直接返回 `E_NOINTERFACE`。
- 已逐项排除（均无效）：
  1. 后台线程泵消息 / 主线程泵消息 / 工作线程 STA + 主线程泵消息（4 种变体）
  2. 清理测试遗留的卡死窗口后重试
  3. 独立桌面（`CreateDesktopW` 返回 `ERROR_NOACCESS=998`，权限不足）
  4. 进程内把 `user32!CreateWindowExW/A` 改成直接返回 NULL
  5. 进程内把 `ole32/combase!CoCreateInstance(Ex)` 改成返回 `E_NOINTERFACE`
  6. 进程内把 `oleacc!AccessibleObjectFromWindow` 等 5 个 + `UIAutomationCore!Uia*` 7 个导出改成直接返回
  → 说明阻塞点在 UIA **服务入站请求的内部代码**里，导出层补丁打不到。
- 可正常加载的模块：`DBModelScript.dll`（0.0s）、`THCommon.dll`（3.9s）；
  卡死：`GWP1Manager.dll`、`GWP2Manager.dll`、`GWBase.dll`。

### 3.2 权限

- `bridgeDesigner.exe` 的清单是 `requestedExecutionLevel level="requireAdministrator"`；
  从当前 shell 启动会被 UAC 拦下（实测 `Start-Process` 报"操作被用户取消"）。
- 当前账户 `NI\11476` **不在 Administrators 组**（仅 Users / docker-users / INTERACTIVE 等），
  ⇒ **本会话无法提权**，也无法用计划任务"最高权限"绕过。

### 3.3 排除的旁路

- `JsonData4Python.pyd`（2.5 MB）：只依赖 `LibraryFileData.dll` + `mfc140u.dll` + `python38.dll`，
  **完全不导入** `GWP1Manager` / `DBModelScript`；其 RTTI（`BridgeDeckSelectExp`、`LCapBeamMaterialSetInfo`、
  `ExpandFundationSteel_Std`、`CT_QIAODUN` 等）是**标准库/零件库数据**结构 ⇒ **不是 BDN→V4 通道**。
  且本机无 Python 3.8（只有 3.13 与 uv 的 3.12）。
- 应用内插件路线（改 `config/plugin.cfg`）：违反"安装目录只读"约束，已排除。
- 命令窗口（帮助 `2.1.11`）：输入 `?` 可列全部命令，但那是**视图内对象编辑命令**（如 `RD`、`TS`、`U`、`R`），
  未发现工程级"导出 V4"命令。

---

## 4. 下一步路线

| 路线 | 做法 | 前置条件 |
|---|---|---|
| **A. 宿主脚本（推荐）** | 在**能正常初始化厂商 DLL 的环境**（交互桌面 + 管理员权限）运行<br>`python D:\VScode_mac\FAMIDAS\_tools\poc_host.py stage1 "<bdn路径>"`<br>先跑 `python poc_host.py probe` 验证 CString 引导 | 需要一个可提权的会话 |
| **B. GUI 自动化** | 先以管理员身份启动方案设计师并打开工程，再由我用桌面自动化逐桥幅触发"生成桥博V4静力计算模型" | 需要用户先启动应用 |
| **C. 继续深挖** | 若能提供可提权环境，我接着做：阶段1（枚举+授权验证）→ 阶段2（`DoCalculate` 路径 + 与 GUI 导出 JSON 做 diff）→ 阶段3（批量） | 同 A |

> 补充：`20260901.bdn` 的 6 份 V4 JSON（左幅/右幅 × 箱梁/桥台）**已经存在**于
> `...\20260901\构件计算\{左幅,右幅}\2 静力计算\`；缺的是**程序化**枚举与导出能力（对 `FOCA.bdn` 这类多桥工程才见价值）。

---

## 5. 产物清单（`D:\VScode_mac\FAMIDAS\_tools\`）

| 文件 | 作用 |
|---|---|
| `poc_host.py` | **阶段1 宿主**：加载 → `GetP1Manager` → CString 引导 → `LoadFile` → 枚举桥/桥幅/构件（已写好，未能实跑） |
| `poc_orch.py` | 反汇编定位：IAT 解析 / 调用点扫描 / 上下文反汇编 / 字符串引用 |
| `poc_abi_probe.py` | 原始 PE 导出名表 + 导入模块表（不依赖 pefile 的名字表解析） |
| `poc_inspect.py` | 跨进程线程检查器：RIP/RSP + 栈回溯定位卡死模块 |
| `poc_load2.py` | 加载变体（对照 / 后台泵 / 主线程泵 / STA 工作线程） |
| `poc_load3.py` | 进程内补丁变体（禁窗口创建 / 禁 COM / 禁 MSAA+UIA） |
| `poc_env.py` | 环境诊断（未响应窗口 / UIA 客户端 / 独立桌面） |
| `poc_waitchain.py` | 等待链诊断（本机 kernel32 未导出该 API，未生效） |
| `_pydeps/` | 本地安装的 capstone（未改动系统 Python） |

## 6. 复现命令

```powershell
# 1) 探测：加载 + CString 引导 + 自检（会卡在 LoadLibrary，本机必然超时）
python 'D:\VScode_mac\FAMIDAS\_tools\poc_host.py' probe

# 2) 阶段1：载入 + 枚举（需在可正常初始化的环境执行）
python 'D:\VScode_mac\FAMIDAS\_tools\poc_host.py' stage1 `
  'D:\WorkDocuments\ZJIC\B.PROJECTS\17.柬埔寨湄公河大桥\20260828校审记录单与图纸改动\20260901金银岛中桥\20260901.bdn'

# 3) 还原调用顺序（已完成，可复现）
python 'D:\VScode_mac\FAMIDAS\_tools\poc_orch.py' ctx `
  'D:\Program Files\Tonghao\方案设计师V2026企业版\GWBase.dll' 0058b033 0x260 0x500

# 4) 定位卡死模块
python 'D:\VScode_mac\FAMIDAS\_tools\poc_inspect.py' <卡死进程pid>
```

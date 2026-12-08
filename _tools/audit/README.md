# 结构审计工具

三个可重复运行的检查，用来回答「代码里有没有孤立模块和死代码」。

| 脚本 | 作用 |
|---|---|
| `final_dead_audit.py` | 找出定义后从未被引用的公开符号（函数、类）。单遍扫描整个仓库，一次匹配所有候选名 |
| `find_unused_imports.py` | 找出可以删除的 import。排除 `from __future__` 与再导出（别人从本模块 import 的名字） |
| `frontend_graph.py` | 前端模块图：谁 import 了谁，哪些导出没有被使用 |

## 用法

```bash
python _tools/audit/final_dead_audit.py
python _tools/audit/find_unused_imports.py
python _tools/audit/frontend_graph.py
```

结果写到仓库根的 `.audit/`（已加入 `.gitignore`），不进入版本库。

## 演示数据

验算页要有结论，需要 MIDAS 的结果；没有求解器时可以用本地构造的结果表：

```bash
python _tools/audit/seed_demo_result.py            # 写入合成结果
python _tools/audit/clear_seeded_runs.py            # 用完清除
```

合成结果只用于走查界面，**不是计算结论**，演示结束必须清除。

## 判定口径

- **同一个文件里的引用也算引用**：只定义不调用的函数会被报出来。
- **文档与测试里的引用也算引用**：一个公式在规范文档里被提到，说明它是规范表面，
  不是死代码。
- **再导出不报**：如果别的模块从本模块 import 某个名字，它就是对外接口。
- **运行时脚本不参与导入分析**：`famidas/hydro/gis/scripts/`（QGIS Python 3）与
  `famidas/hydro/hms/jython/`（Jython 2.7）由各自的运行时加载，不走 Python 导入。

## 注意

工具报出的是**候选**，不是判决。删之前要确认两件事：这个函数是不是规范条款的
实现（`famidas/codes/` 下的函数多数是），以及它是不是还没接线的功能。

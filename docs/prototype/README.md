# 方案 B 可点击原型（设计留档）

这是工作台 UI 的**设计原型**，不是运行时代码。真正被服务的前端在
`frontend/`，构建产物由 `famidas/server.py` 提供。

## 它是什么

`docs/ui-workbench-design.md` 是设计规格（方案 B：阶段树 + 预览/属性两栏
+ 问题清单 + 底部流程条），本目录是它的可点击实现，用来在写 React 之前把
交互逻辑走通。

| 文件 | 内容 |
|---|---|
| `index.html` | 入口，双击即可打开 |
| `js/app.js` | 外壳：顶栏、阶段树、问题清单、运行中心、路由与快捷键 |
| `js/stages.js` | 建模 9 阶段 + 水文 3 阶段的阶段树 |
| `js/model.js` | 模型与全桥数据 |
| `js/geom.js` | 几何与图形计算 |
| `js/hydro.js` | 水文模块接入实例 |
| `js/data.js` | 演示数据 |
| `js/dom.js` | 极简 DOM 工具 |
| `styles.css` | 原型的视觉样式 |

## 与前端的关系

原型里的外壳逻辑（阶段树、问题清单、流程条、对话框、快捷键、路由）已经在
`frontend/src/components/Shell.tsx` 与 `frontend/src/main.tsx` 中以 React
实现；原型保留下来是为了对照交互意图，不是第二套运行时。

原型中的写入求解与水文运行为**模拟**，没有接真实的 MIDAS。

## 打开方式

直接双击 `index.html`，或在本目录执行：

```bash
python -m http.server 8766 --bind 127.0.0.1
```

然后访问 <http://127.0.0.1:8766/>。

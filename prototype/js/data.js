/* 演示数据与选型库（原型）。数值仅用于演示交互，不代表任何真实工程。 */
(function () {
  'use strict';
  const FW = window.FW;

  FW.MATERIALS = ['C30', 'C40', 'C50', 'C55', 'Q345', 'Q370'];

  /* --- 截面模板 --------------------------------------------------------- */

  const BOX_PARAMS = [
    { k: 'topW', label: '顶板宽', unit: 'm', def: 12.6 },
    { k: 'cant', label: '悬臂长', unit: 'm', def: 2.25 },
    { k: 'topT', label: '顶板厚', unit: 'm', def: 0.28 },
    { k: 'botW', label: '底板宽', unit: 'm', def: 6.0 },
    { k: 'botT', label: '底板厚', unit: 'm', def: 0.25 },
    { k: 'webT', label: '腹板厚', unit: 'm', def: 0.5 },
    { k: 'H', label: '梁高', unit: 'm', def: 2.4 },
    { k: 'haunch', label: '梗肋尺寸', unit: 'm', def: 0.6 },
  ];

  FW.TEMPLATES = [
    { id: 'box1', name: '单箱单室', use: '上部', params: BOX_PARAMS },
    { id: 'box2', name: '单箱双室', use: '上部', params: BOX_PARAMS.map((p) => (p.k === 'topW' ? { ...p, def: 13.4 } : p.k === 'botW' ? { ...p, def: 7.0 } : p)) },
    { id: 'tbeam', name: 'T 梁', use: '上部', params: [
      { k: 'flangeW', label: '翼缘宽', unit: 'm', def: 2.4 },
      { k: 'flangeT', label: '翼缘厚', unit: 'm', def: 0.22 },
      { k: 'webT', label: '腹板厚', unit: 'm', def: 0.2 },
      { k: 'H', label: '梁高', unit: 'm', def: 2.0 },
    ] },
    { id: 'hollow', name: '空心板', use: '上部', params: [
      { k: 'W', label: '板宽', unit: 'm', def: 1.24 },
      { k: 'H', label: '板高', unit: 'm', def: 0.8 },
      { k: 'holeD', label: '孔径', unit: 'm', def: 0.5 },
      { k: 'holeN', label: '孔数', unit: '个', def: 2, step: 1 },
    ] },
    { id: 'rect', name: '矩形', use: '下部', params: [
      { k: 'w', label: '宽', unit: 'm', def: 6.4 },
      { k: 'h', label: '高', unit: 'm', def: 2.2 },
    ] },
    { id: 'circle', name: '圆形', use: '下部', params: [{ k: 'd', label: '直径', unit: 'm', def: 1.6 }] },
  ];
  FW.template = (id) => FW.TEMPLATES.find((t) => t.id === id);
  FW.defaultParams = (id) => {
    const t = FW.template(id);
    return t ? Object.fromEntries(t.params.map((p) => [p.k, p.def])) : {};
  };

  /* --- 上部结构选型 ----------------------------------------------------- */

  FW.STRUCT_TYPES = [
    { id: 'pc-box-cont', name: '预应力混凝土连续箱梁', system: 'continuous', span: [30, 120], girders: 1, tpl: 'box1', note: '支点梁高大于跨中梁高，全桥一联' },
    { id: 'pc-box-simple', name: '预应力混凝土简支箱梁', system: 'simple', span: [20, 60], girders: 1, tpl: 'box1', note: '每跨独立，墩顶处断开' },
    { id: 'pc-t-simple', name: '装配式简支 T 梁', system: 'simple', span: [20, 50], girders: 5, tpl: 'tbeam', note: '多片梁 + 湿接缝 + 横隔梁' },
    { id: 'pc-hollow-simple', name: '装配式空心板', system: 'simple', span: [8, 25], girders: 8, tpl: 'hollow', note: '多片板，铰接' },
    { id: 'steel-box', name: '钢箱梁', system: 'continuous', span: [40, 150], girders: 1, tpl: null, todo: true, note: '待实现：尚无钢箱梁截面模板' },
  ];
  FW.structType = (id) => FW.STRUCT_TYPES.find((t) => t.id === id);

  /* --- 下部结构选型 ----------------------------------------------------- */

  FW.SUB_PARAMS = {
    h: { label: '墩高 / 台高', unit: 'm' },
    colD: { label: '柱径', unit: 'm' },
    colN: { label: '柱数', unit: '根', step: 1 },
    wallT: { label: '顺桥向厚度', unit: 'm' },
    capW: { label: '盖梁宽（横桥向）', unit: 'm' },
    capH: { label: '盖梁高', unit: 'm' },
    capT: { label: '盖梁厚（顺桥向）', unit: 'm' },
  };

  FW.SUB_TYPES = [
    { id: 'pier-double-col', kind: 'pier', name: '双柱式墩', col: true, params: ['h', 'colD', 'colN', 'capW', 'capH', 'capT'] },
    { id: 'pier-single-col', kind: 'pier', name: '独柱墩', col: true, params: ['h', 'colD', 'colN', 'capW', 'capH', 'capT'] },
    { id: 'pier-thin', kind: 'pier', name: '薄壁墩', wall: true, params: ['h', 'wallT', 'capW', 'capH', 'capT'] },
    { id: 'pier-box', kind: 'pier', name: '箱形墩', wall: true, params: ['h', 'wallT', 'capW', 'capH', 'capT'] },
    { id: 'abut-seat', kind: 'abut', name: '座板式桥台', params: ['h', 'wallT', 'colD', 'colN', 'capW', 'capH'] },
    { id: 'abut-gravity', kind: 'abut', name: '重力式桥台', params: ['h', 'wallT', 'capW', 'capH'] },
    { id: 'abut-rib', kind: 'abut', name: '肋板式桥台', params: ['h', 'wallT', 'colD', 'colN', 'capW', 'capH'] },
  ];
  FW.subType = (id) => FW.SUB_TYPES.find((t) => t.id === id);

  FW.defaultSub = (kind) => (kind === 'abut'
    ? { type: 'abut-seat', params: { h: 6, wallT: 1.2, colD: 1.2, colN: 2, capW: 11.6, capH: 1.2, capT: 1.6 }, foundation: 'pile', pileD: 1.2, pileL: 18, pileN: 2, footW: 6, footH: 1.5 }
    : { type: 'pier-double-col', params: { h: 14, colD: 1.6, colN: 2, capW: 11.2, capH: 1.6, capT: 1.8 }, foundation: 'pile', pileD: 1.5, pileL: 22, pileN: 2, footW: 6.5, footH: 2.0 });

  /* --- 支座 ------------------------------------------------------------- */

  FW.BEARINGS = [
    { id: 'ELASTOMERIC', name: '板式橡胶支座', desc: '约束三向平动，转动由橡胶层提供有限刚度', def: { area: 0.12, t: 0.045, G: 900, E: 500000 } },
    { id: 'GUIDED', name: '导向支座', desc: '约束横向与竖向，允许纵向滑移', def: { area: 0.16, t: 0.06, G: 900, E: 500000 } },
    { id: 'POT', name: '球型（盆式）支座', desc: '水平自由，仅约束竖向', def: { area: 0.25, t: 0.08, G: 900, E: 500000 } },
    { id: 'FIXED', name: '固定支座', desc: '约束三向平动，允许转动', def: { area: 0.25, t: 0.08, G: 900, E: 500000 } },
  ];
  FW.bearingFamily = (id) => FW.BEARINGS.find((b) => b.id === id);

  /** 与 backend/famidas/codes/bearings.py 相同的刚度公式。 */
  FW.bearingStiffness = (family, b) => {
    const Kh = (b.G * b.area) / b.t;
    const Kv = (b.E * b.area) / b.t;
    const side = Math.sqrt(b.area);
    const Kr = (b.E * (side ** 4 / 12)) / b.t;
    if (family === 'FIXED') return [Infinity, Infinity, Infinity, 0, 0, 0];
    if (family === 'GUIDED') return [0, Kh, Kv, 0, Kr, 0];
    if (family === 'POT') return [0, 0, Kv, 0, 0, 0];
    return [Kh, Kh, Kv, Kr, Kr, Kr];
  };

  /* --- 荷载库 ----------------------------------------------------------- */

  FW.LOAD_CATALOG = [
    { id: 'SW', name: '结构自重', cat: 'permanent', type: 'self_weight', supported: true, auto: true, desc: '按 γ = 1.0 由程序自动施加', psi: [1, 1, 1] },
    { id: 'SDL', name: '二期恒载（铺装、护栏）', cat: 'permanent', type: 'uniform', supported: true, psi: [1, 1, 1],
      params: [
        { k: 'value', label: '线荷载集度', unit: 'kN/m' },
        { k: 'range', label: '作用范围', options: [['all', '全桥'], ['span1', '第 1 跨'], ['span2', '第 2 跨'], ['span3', '第 3 跨']] },
      ] },
    { id: 'PS', name: '预应力', cat: 'permanent', type: 'prestress', supported: false, psi: [1, 1, 1], why: '整桥路径会跳过预应力工况，需要钢束线形与张拉定义' },
    { id: 'LM1', name: '汽车荷载（LM1 车道）', cat: 'variable', type: 'moving', supported: false, psi: [0.4, 0.4, 0.2], why: '整桥路径尚未接入移动荷载',
      params: [{ k: 'lanes', label: '车道数', unit: '条', step: 1 }] },
    { id: 'T', name: '整体温度', cat: 'variable', type: 'temperature', supported: true, psi: [0.6, 0.5, 0.2],
      params: [{ k: 'value', label: '升降温', unit: '°C' }] },
    { id: 'TG', name: '梯度温度', cat: 'variable', type: 'gradient_temperature', supported: false, psi: [0.6, 0.5, 0.2], why: '需要竖向温差分布定义' },
    { id: 'SET', name: '支座沉降', cat: 'permanent', type: 'settlement', supported: true, psi: [1, 1, 1],
      params: [{ k: 'dz', label: '沉降量', unit: 'm' }] },
    { id: 'W', name: '风荷载', cat: 'variable', type: 'wind', supported: false, psi: [0.6, 0.2, 0], why: '尚无风荷载值生成器' },
    { id: 'E', name: '地震作用', cat: 'accidental', type: 'seismic', supported: false, psi: [0, 0, 0], why: '尚无反应谱与抗震组合' },
    { id: 'CR', name: '混凝土收缩徐变', cat: 'permanent', type: 'creep', supported: false, psi: [1, 1, 1], why: '尚无徐变系数与施工阶段定义' },
  ];
  FW.loadInfo = (id) => FW.LOAD_CATALOG.find((l) => l.id === id);
  FW.CAT_LABEL = { permanent: '永久作用', variable: '可变作用', accidental: '偶然作用' };

  /* --- 规范与组合系数 --------------------------------------------------- */

  FW.STANDARDS = {
    EUROCODE: {
      name: 'Eurocodes · 公路桥', families: ['ULS', 'SLS-CHAR', 'SLS-FREQ', 'SLS-QP'],
      factors: [['gammaG', 'γG 永久作用'], ['gammaQ', 'γQ 可变作用'], ['psi0', 'ψ0'], ['psi1', 'ψ1'], ['psi2', 'ψ2']],
      def: { gammaG: 1.35, gammaQ: 1.5, psi0: 0.6, psi1: 0.5, psi2: 0.2 },
    },
    AASHTO: {
      name: 'AASHTO LRFD', families: ['Strength I', 'Service I'],
      factors: [['gammaG', 'γDC 恒载'], ['gammaQ', 'γLL 活载']],
      def: { gammaG: 1.25, gammaQ: 1.75, psi0: 1, psi1: 1, psi2: 1 },
    },
    CHINA: {
      name: 'JTG 3362-2018', families: ['基本组合', '标准组合'],
      factors: [['gamma0', 'γ0 结构重要性'], ['gammaG', 'γG'], ['gammaQ', 'γQ'], ['psi0', 'ψ 频遇/准永久']],
      def: { gamma0: 1.1, gammaG: 1.2, gammaQ: 1.4, psi0: 0.75, psi1: 0.75, psi2: 0.4 },
    },
  };

  /* --- 项目 ------------------------------------------------------------- */

  function sub(id, name, kind, over) {
    return Object.assign({ id, name, source: 'import', colSection: 'S3', footSection: 'S4' }, FW.defaultSub(kind), over || {});
  }

  /** 方案设计师目录导入后的预填数据。 */
  FW.designerProject = () => ({
    meta: {
      name: '示例 · 3×50 m 连续箱梁', standard: 'EUROCODE', unit: 'kN,m', note: '',
      source: { format: '方案设计师工程目录', file: '示例/构件计算/2 静力计算', sha: '9f2c41ab…7e3d', at: '2026-12-05 17:06' },
    },
    sections: [
      { id: 'S1', name: '跨中箱梁', kind: 'template', tpl: 'box1', material: 'C50', source: 'import',
        params: { topW: 12.6, cant: 2.25, topT: 0.28, botW: 6.0, botT: 0.25, webT: 0.5, H: 2.4, haunch: 0.6 } },
      { id: 'S2', name: '支点箱梁', kind: 'template', tpl: 'box1', material: 'C50', source: 'import',
        params: { topW: 12.6, cant: 2.25, topT: 0.5, botW: 6.0, botT: 0.6, webT: 0.6, H: 3.2, haunch: 0.9 } },
      { id: 'S3', name: '墩柱', kind: 'template', tpl: 'circle', material: 'C40', source: 'import', params: { d: 1.6 } },
      { id: 'S4', name: '承台', kind: 'template', tpl: 'rect', material: 'C30', source: 'import', params: { w: 6.4, h: 2.2 } },
    ],
    super: { type: 'pc-box-cont', spans: [50, 50, 50], girders: 1, spacing: 0, deckW: 12.6, rootH: 3.2, midH: 2.4, segment: 2.5, midSection: 'S1', rootSection: 'S2', source: 'import' },
    subs: [
      sub('P0', '0# 桥台', 'abut'),
      sub('P1', '1# 墩', 'pier', { params: { h: 14, colD: 1.6, colN: 2, capW: 11.2, capH: 1.6, capT: 1.8 } }),
      sub('P2', '2# 墩', 'pier', { params: { h: 16, colD: 1.6, colN: 2, capW: 11.2, capH: 1.6, capT: 1.8 } }),
      sub('P3', '3# 桥台', 'abut'),
    ],
    bearings: { mode: 'unified', unified: { family: 'ELASTOMERIC', area: 0.12, t: 0.045, G: 900, E: 500000 }, bySeat: {}, source: 'import' },
    loads: [
      { id: 'SW', enabled: true, source: 'auto', params: {} },
      { id: 'SDL', enabled: true, source: 'manual', params: { value: 22.5, range: 'all' } },
      { id: 'PS', enabled: true, source: 'import', params: {} },
      { id: 'LM1', enabled: true, source: 'manual', params: { lanes: 3 } },
      { id: 'T', enabled: true, source: 'manual', params: { value: 25 } },
      { id: 'TG', enabled: false, source: 'import', params: {} },
      { id: 'SET', enabled: true, source: 'manual', params: { dz: 0.01 } },
      { id: 'W', enabled: false, source: 'manual', params: {} },
      { id: 'E', enabled: false, source: 'manual', params: {} },
      { id: 'CR', enabled: false, source: 'import', params: {} },
    ],
    combos: { factors: {}, selected: {}, custom: [], source: 'auto' },
    results: null,
  });

  /** 桥博 V4 导入后的预填数据（另一套结构形式，用于演示「导入只是预填」）。 */
  FW.v4Project = () => ({
    meta: {
      name: '示例 · 3×30 m 装配式 T 梁', standard: 'CHINA', unit: 'kN,m', note: '',
      source: { format: '桥博 V4 模型 JSON', file: '示例/桥博V4.json', sha: '41c0d7e2…b8a1', at: '2026-12-05 19:20' },
    },
    sections: [
      { id: 'S1', name: 'T 梁', kind: 'template', tpl: 'tbeam', material: 'C50', source: 'import', params: { flangeW: 2.4, flangeT: 0.22, webT: 0.2, H: 2.0 } },
      { id: 'S2', name: '墩柱', kind: 'template', tpl: 'circle', material: 'C40', source: 'import', params: { d: 1.4 } },
      { id: 'S3', name: '承台', kind: 'template', tpl: 'rect', material: 'C30', source: 'import', params: { w: 5.6, h: 2.0 } },
    ],
    super: { type: 'pc-t-simple', spans: [30, 30, 30], girders: 5, spacing: 2.4, deckW: 12.5, rootH: 2.0, midH: 2.0, segment: 2.0, midSection: 'S1', rootSection: 'S1', source: 'import' },
    subs: [
      sub('P0', '0# 桥台', 'abut', { colSection: 'S2', footSection: 'S3' }),
      sub('P1', '1# 墩', 'pier', { colSection: 'S2', footSection: 'S3', params: { h: 10, colD: 1.4, colN: 2, capW: 11.0, capH: 1.5, capT: 1.6 } }),
      sub('P2', '2# 墩', 'pier', { colSection: 'S2', footSection: 'S3', params: { h: 11, colD: 1.4, colN: 2, capW: 11.0, capH: 1.5, capT: 1.6 } }),
      sub('P3', '3# 桥台', 'abut', { colSection: 'S2', footSection: 'S3' }),
    ],
    bearings: { mode: 'unified', unified: { family: 'ELASTOMERIC', area: 0.09, t: 0.04, G: 900, E: 500000 }, bySeat: {}, source: 'import' },
    loads: [
      { id: 'SW', enabled: true, source: 'auto', params: {} },
      { id: 'SDL', enabled: true, source: 'import', params: { value: 18, range: 'all' } },
      { id: 'PS', enabled: true, source: 'import', params: {} },
      { id: 'LM1', enabled: false, source: 'import', params: { lanes: 3 } },
      { id: 'T', enabled: true, source: 'import', params: { value: 20 } },
      { id: 'SET', enabled: true, source: 'import', params: { dz: 0.008 } },
      { id: 'W', enabled: false, source: 'manual', params: {} },
      { id: 'E', enabled: false, source: 'manual', params: {} },
    ],
    combos: { factors: {}, selected: {}, custom: [], source: 'auto' },
    results: null,
  });

  /** 空白项目：所有环节都未填。 */
  FW.blankProject = () => ({
    meta: { name: '未命名项目', standard: 'EUROCODE', unit: 'kN,m', note: '', source: null },
    sections: [],
    super: { type: null, spans: [], girders: 1, spacing: 0, deckW: 12, rootH: 2.4, midH: 2.4, segment: 2.5, midSection: '', rootSection: '', source: 'manual' },
    subs: [],
    bearings: { mode: 'unified', unified: { family: 'ELASTOMERIC', area: 0.12, t: 0.045, G: 900, E: 500000 }, bySeat: {}, source: 'manual' },
    loads: [{ id: 'SW', enabled: true, source: 'auto', params: {} }],
    combos: { factors: {}, selected: {}, custom: [], source: 'auto' },
    results: null,
  });

  FW.IMPORT_SOURCES = [
    { id: 'designer', name: '方案设计师工程目录', desc: '读取出图目录中的截面、放样表、钢束、材料与图纸证据', build: FW.designerProject },
    { id: 'v4', name: '桥博 V4 模型 JSON', desc: 'JTG 2018 的截面、构件与荷载工况', build: FW.v4Project },
  ];

  FW.PROJECTS = [
    { id: 'demo', name: '示例 · 3×50 m 连续箱梁' },
    { id: 'v4', name: '示例 · 3×30 m 装配式 T 梁' },
  ];

  /* --- 水文阶段 --------------------------------------------------------- */

  FW.HYDRO_STAGES = [
    ['S00_inventory', '资料登记'], ['S01_terrain', '地形准备'], ['S02_drainage', '流向与汇流累积'],
    ['S03_outlets', '出口核定'], ['S04_basins', '逐桥流域'], ['S05_characteristics', '地形特征'],
    ['S06_parameters', '参数采用'], ['S07_rainfall', '降雨工况'], ['S08_hms_project', 'HMS 工程生成'],
    ['S09_hms_run', 'HMS 计算'], ['S10_dss_extract', 'DSS 取数'], ['S11_validate', '数值核验'],
    ['S12_summarise', '统计与表格'], ['S13_figures', '图件'], ['S14_report', 'LaTeX 编译'], ['S15_release', '验收归档'],
  ];
})();

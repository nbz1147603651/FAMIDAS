/* 派生状态：校验、问题清单、阶段状态、整桥几何、组合、请求计划。
 *
 * 交互逻辑的核心约定：阶段状态不是手填的，而是每次渲染由项目数据算出来的，
 * 所以它不会过期；问题分三级——阻塞（挡写入）、假设（可继续但须核对）、待补（缺东西）。
 */
(function () {
  'use strict';
  const FW = window.FW;
  const D = FW.dom;
  const h = D.h;
  const icon = D.icon;
  const btn = D.btn;
  const qty = D.qty;
  const now = () => new Date().toLocaleTimeString('zh-CN', { hour12: false });

  FW.MODULES = {
    model: {
      id: 'model', title: '桥梁建模', icon: 'bridge',
      stages: [
        { id: 'project', title: '项目与数据', icon: 'folder', hint: '项目基本信息、数据来源与导入预填。导入只是预填，之后每个环节都可以手工改。' },
        { id: 'sections', title: '截面', icon: 'section', hint: '用参数化模板或坐标轮廓定义截面，面积、形心与惯性矩实时计算。' },
        { id: 'super', title: '上部结构', icon: 'bridge', hint: '选择结构类型，布置跨径、主梁与纵断面，生成主梁几何。' },
        { id: 'subs', title: '下部结构', icon: 'box', hint: '逐墩位选择墩台类型与尺寸，并指派墩柱与承台截面。' },
        { id: 'bearings', title: '支座', icon: 'bearing', hint: '统一或逐座选型，刚度按 K = G·A / t 实时计算。' },
        { id: 'loads', title: '荷载', icon: 'load', hint: '从荷载库启用工况并填写参数；后端暂无生成器的工况会明确标出，不会悄悄丢掉。' },
        { id: 'combos', title: '组合', icon: 'combo', hint: '按规范生成组合，可改系数、筛选、勾选写入范围或自定义。' },
        { id: 'write', title: '写入与求解', icon: 'send', hint: '检查前置条件，预览请求计划，确认后写入 Civil NX 并求解。' },
        { id: 'checks', title: '验算与计算书', icon: 'shield', hint: '查看验算覆盖、利用率与公式推导，预览或导出计算书。' },
      ],
    },
    hydro: {
      id: 'hydro', title: '桥涵水文', icon: 'waves',
      stages: [
        { id: 'input', title: '项目与输入', icon: 'folder', hint: 'DEM、桥位坐标、设计降雨与产汇流参数。' },
        { id: 'run', title: '执行', icon: 'play', hint: '16 个阶段依次执行；需要人工核定处会暂停，等待确认。' },
        { id: 'result', title: '成果与报告', icon: 'file', hint: '洪峰、历时包络、面积审计、图件与报告。' },
      ],
    },
  };

  FW.SEV = {
    block: { label: '阻塞', verdict: 'fail', icon: 'error' },
    assume: { label: '假设', verdict: 'warn', icon: 'alert' },
    todo: { label: '待补', verdict: 'idle', icon: 'info' },
  };

  /* --- 支座取值 --------------------------------------------------------- */

  function bearingOf(p, key) {
    const b = p.bearings;
    const src = b.mode === 'per-seat' ? b.bySeat[key] || b.unified : b.unified;
    return { family: src.family, area: Number(src.area), t: Number(src.t), G: Number(src.G), E: Number(src.E) };
  }
  FW.bearingOf = bearingOf;

  /* --- 整桥几何 --------------------------------------------------------- */

  function buildBridge(p) {
    const sp = p.super;
    const type = FW.structType(sp.type);
    const spans = (sp.spans || []).map(Number).filter((v) => Number.isFinite(v) && v > 0);
    const xs = [0];
    spans.forEach((s) => xs.push(xs[xs.length - 1] + s));
    const n = spans.length;
    const L = xs[n] || 0;
    const simple = type ? type.system === 'simple' : false;
    const rootH = Number(sp.rootH) || 0;
    const midH = Number(sp.midH) || 0;
    const supDepth = xs.map((x, j) => (simple || j === 0 || j === n ? midH : rootH));
    const depthAt = (x) => {
      if (!n) return midH;
      let i = 0;
      while (i < n - 1 && x > xs[i + 1]) i++;
      const s = (x - xs[i]) / spans[i];
      const dL = supDepth[i];
      const dR = supDepth[i + 1];
      return s <= 0.5 ? midH + (dL - midH) * (1 - 2 * s) ** 2 : midH + (dR - midH) * (2 * s - 1) ** 2;
    };
    const seg = Number(sp.segment) || 2.5;
    const nodes = [];
    for (let i = 0; i < n; i++) {
      const m = Math.max(1, Math.round(spans[i] / seg));
      for (let k = i === 0 ? 0 : 1; k <= m; k++) nodes.push({ x: xs[i] + (spans[i] * k) / m });
    }
    const elems = [];
    for (let k = 0; k < nodes.length - 1; k++) {
      const xm = (nodes[k].x + nodes[k + 1].x) / 2;
      const d = depthAt(xm);
      elems.push({ i: k, j: k + 1, x: xm, depth: d, section: simple || d < (rootH + midH) / 2 ? sp.midSection : sp.rootSection });
    }
    const gap = 0.12;
    let subNodes = 0;
    let subElems = 0;
    let fixed = 0;
    const subs = xs.map((x, j) => {
      const s = p.subs[j];
      if (!s) return { missing: true, id: 'P' + j, name: j + '#', x, j, depth: supDepth[j] };
      const t = FW.subType(s.type) || { kind: 'pier' };
      const pr = s.params || {};
      const capH = Number(pr.capH) || 0;
      const h = Number(pr.h) || 0;
      const footH = Number(s.footH) || 0;
      const cols = Math.max(1, Math.round(Number(pr.colN) || 1));
      const piles = s.foundation === 'pile' ? Math.max(1, Math.round(Number(s.pileN) || 1)) : 1;
      subNodes += 2 + cols + piles;
      subElems += 1 + cols + piles;
      fixed += 1;
      return {
        id: s.id, name: s.name, kind: t.kind, wall: !!t.wall, x, j, depth: supDepth[j], gap, params: pr, h, capH,
        capT: Number(pr.capT) || 1.6, capW: Number(pr.capW) || 8,
        colD: t.wall ? Number(pr.wallT) || 1 : Number(pr.colD) || 1, colN: cols, wallT: Number(pr.wallT) || 1,
        foundation: s.foundation, pileD: Number(s.pileD) || 1, pileL: Number(s.pileL) || 0, pileN: piles,
        footW: Number(s.footW) || 6, footH, source: s.source,
        zBottom: -supDepth[j] - gap - capH - h - footH - (s.foundation === 'pile' ? Number(s.pileL) || 0 : 0),
      };
    });
    const g = Math.max(1, Math.round(Number(sp.girders) || 1));
    const girderW = type && type.tpl === 'tbeam' ? 2.4 : type && type.tpl === 'hollow' ? 1.24 : 6;
    const spacing = Number(sp.spacing) || 0;
    const seats = [];
    subs.forEach((sb) => {
      if (sb.missing) return;
      for (let k = 0; k < g; k++) {
        const key = sb.id + '#' + (k + 1);
        const b = bearingOf(p, key);
        seats.push({
          key, sub: sb.id, subName: sb.name, x: sb.x, k, y: g > 1 ? (k - (g - 1) / 2) * spacing : 0,
          depth: sb.depth, gap, family: b.family, params: b, stiffness: FW.bearingStiffness(b.family, b),
        });
      }
    });
    return {
      xs, spans, n, L, simple, depthAt, maxDepth: Math.max(rootH, midH), nodes, elems, subs, seats,
      girders: g, girderW, spacing, deckW: Number(sp.deckW) || 0, subNodes, subElems, fixed,
    };
  }
  FW.buildBridge = buildBridge;

  /** 跨径布置变化后，补齐或裁掉下部结构，保证墩位数 = 跨数 + 1。 */
  FW.syncSubs = function (p) {
    const n = p.super.spans.length;
    const out = [];
    for (let j = 0; j <= n; j++) {
      const kind = j === 0 || j === n ? 'abut' : 'pier';
      let s = p.subs[j];
      if (!s) {
        s = Object.assign({ id: 'P' + j, name: j + '# ' + (kind === 'abut' ? '桥台' : '墩'), source: 'auto', colSection: '', footSection: '' }, FW.defaultSub(kind));
      }
      out.push(s);
    }
    p.subs = out;
  };

  /* --- 荷载与组合 ------------------------------------------------------- */

  function loadRows(p) {
    return p.loads.map((row) => Object.assign({}, FW.loadInfo(row.id), row, { params: row.params || {} }));
  }
  FW.loadRows = loadRows;

  function factorsOf(p) {
    const std = FW.STANDARDS[p.meta.standard] || FW.STANDARDS.EUROCODE;
    return Object.assign({}, std.def, p.combos.factors || {});
  }
  FW.factorsOf = factorsOf;

  /** 由已启用且可写入的工况生成组合。 */
  function buildCombos(p) {
    const stdId = p.meta.standard;
    const f = factorsOf(p);
    const cases = loadRows(p).filter((l) => l.enabled && l.supported);
    const G = cases.filter((c) => c.cat === 'permanent');
    const V = cases.filter((c) => c.cat === 'variable');
    const out = [];
    const add = (family, leading, terms) => out.push({ name: family + (leading ? '-' + leading : '-G'), family, leading, terms });
    const g = (list, k) => list.map((c) => ({ case: c.name, id: c.id, factor: k }));
    if (stdId === 'EUROCODE') {
      V.forEach((v) => {
        const others = V.filter((o) => o !== v);
        add('ULS', v.id, [...g(G, f.gammaG), { case: v.name, id: v.id, factor: f.gammaQ }, ...others.map((o) => ({ case: o.name, id: o.id, factor: +(f.gammaQ * Math.min(f.psi0, o.psi[0])).toFixed(3) }))]);
        add('SLS-CHAR', v.id, [...g(G, 1), { case: v.name, id: v.id, factor: 1 }, ...others.map((o) => ({ case: o.name, id: o.id, factor: Math.min(f.psi0, o.psi[0]) }))]);
      });
      if (V.length) {
        add('SLS-FREQ', V[0].id, [...g(G, 1), ...V.map((v) => ({ case: v.name, id: v.id, factor: Math.min(f.psi1, v.psi[1]) }))]);
        add('SLS-QP', V[0].id, [...g(G, 1), ...V.map((v) => ({ case: v.name, id: v.id, factor: Math.min(f.psi2, v.psi[2]) }))]);
      }
      if (!V.length) add('ULS', '', g(G, f.gammaG));
    } else if (stdId === 'AASHTO') {
      V.forEach((v) => {
        add('Strength I', v.id, [...G.map((c) => ({ case: c.name, id: c.id, factor: c.id === 'SDL' ? 1.5 : f.gammaG })), { case: v.name, id: v.id, factor: f.gammaQ }]);
        add('Service I', v.id, [...g(G, 1), { case: v.name, id: v.id, factor: 1 }]);
      });
      if (!V.length) add('Strength I', '', G.map((c) => ({ case: c.name, id: c.id, factor: c.id === 'SDL' ? 1.5 : f.gammaG })));
    } else {
      V.forEach((v) => {
        const others = V.filter((o) => o !== v);
        add('基本组合', v.id, [...g(G, +(f.gamma0 * f.gammaG).toFixed(3)), { case: v.name, id: v.id, factor: +(f.gamma0 * f.gammaQ).toFixed(3) }, ...others.map((o) => ({ case: o.name, id: o.id, factor: +(f.gamma0 * f.gammaQ * f.psi0).toFixed(3) }))]);
        add('标准组合', v.id, [...g(G, 1), { case: v.name, id: v.id, factor: 1 }, ...others.map((o) => ({ case: o.name, id: o.id, factor: f.psi0 }))]);
      });
      if (!V.length) add('基本组合', '', g(G, +(f.gamma0 * f.gammaG).toFixed(3)));
    }
    (p.combos.custom || []).forEach((c, i) => {
      out.push({ name: c.name || '自定义-' + (i + 1), family: '自定义', leading: '', terms: c.terms.map((t) => ({ case: t.case, id: t.id, factor: t.factor })), custom: true, index: i });
    });
    return out;
  }
  FW.buildCombos = buildCombos;

  FW.comboIncluded = (p, combo) => !(p.combos.selected && p.combos.selected[combo.name] === false);

  /* --- 请求计划 --------------------------------------------------------- */

  function buildPlan(p, br, combos) {
    const reqs = [];
    const add = (table, method, path, count, label) => {
      if (count > 0) reqs.push({ table, method, path, count, label });
    };
    const cases = loadRows(p).filter((l) => l.enabled && l.supported);
    // 顺序与 backend/famidas/solver/midas_bridge.py 的 TABLE_ORDER 及 bridge_run.py 一致。
    add('核对空白文档', 'GET', '/ope/projectstatus', 1, '确认 Civil NX 中是空白文档');
    add('新建项目', 'POST', '/doc/new', 1, '新建 MIDAS 项目');
    add('另存模型', 'POST', '/doc/saveas', 1, '保存为本次运行的独立模型');
    add('UNIT', 'PUT', '/db/unit', 1, '单位制');
    add('MATL', 'POST', '/db/matl', new Set(p.sections.map((s) => s.material).filter(Boolean)).size, '材料');
    add('SECT', 'POST', '/db/sect', p.sections.length, '截面');
    add('SECF', 'POST', '/db/secf', p.sections.length, '截面特性');
    add('NODE', 'POST', '/db/node', br.nodes.length + br.subNodes, '节点');
    add('ELEM', 'POST', '/db/elem', br.elems.length + br.subElems, '梁单元');
    add('ELNK', 'POST', '/db/elnk', br.seats.length, '支座连接');
    add('CONS', 'POST', '/db/cons', br.fixed, '基础约束');
    add('NSPR', 'POST', '/db/nspr', br.seats.length, '支座弹簧');
    add('STLD', 'POST', '/db/stld', cases.length, '荷载工况');
    add('BODF', 'POST', '/db/bodf', 1, '结构自重');
    add('BMLD', 'POST', '/db/bmld', cases.filter((c) => c.type === 'uniform').length, '梁单元荷载');
    add('ETMP', 'POST', '/db/etmp', cases.filter((c) => c.type === 'temperature').length, '温度荷载');
    add('SDSP', 'POST', '/db/sdsp', cases.filter((c) => c.type === 'settlement').length, '支座位移');
    add('LCOM-GEN', 'POST', '/db/lcom-gen', combos.length, '荷载组合');
    add('保存', 'POST', '/doc/save', 1, '保存模型');
    add('分析', 'POST', '/doc/anal', 1, '运行 Civil 分析');
    add('结果表', 'POST', '/post/table', 3, '内力 / 位移 / 反力');
    return reqs;
  }
  FW.buildPlan = buildPlan;

  /* --- 求解结果（演示数据） --------------------------------------------- */

  FW.mockResults = function (p, br, combos) {
    const stations = [];
    const w = (br.girders * 26 + 22) * 1.35 + 18;
    const caseName = combos.length ? combos[0].name : 'ULS-G';
    br.spans.forEach((span, i) => {
      [0, 0.25, 0.5, 0.75, 1].forEach((s) => {
        const x = br.xs[i] + span * s;
        const shape = 4 * s * (1 - s);
        const end = s === 0 || s === 1;
        const m = (end ? -0.62 : shape * (s === 0.5 ? 1 : 0.72)) * ((w * span * span) / 8) / 1000;
        const v = (end ? 0.5 : 0.5 - s) * w * span / 2 / 10;
        stations.push({ span: i + 1, x, m: m * 1000, v: v * 10, uz: end ? 0 : -shape * (span / 50) ** 2 * 38 });
      });
    });
    const reactions = br.subs.filter((s) => !s.missing).map((s) => ({ name: s.name, x: s.x, fz: w * (br.L / br.subs.length) * 1.05 }));
    const util = [
      { item: '正截面抗弯（跨中）', ratio: 0.71, clause: 'EN 1992-2 §6.1' },
      { item: '斜截面抗剪（支点）', ratio: 0.58, clause: 'EN 1992-2 §6.2' },
      { item: '正常使用挠度', ratio: 0.43, clause: 'EN 1990 A2 §A2.4.1' },
      { item: '支座压缩与剪切', ratio: 0.36, clause: 'EN 1337-3 §5.2' },
      { item: '墩柱偏压承载力', ratio: 0.52, clause: 'EN 1992-1-1 §6.1' },
    ];
    const coverage = [
      { item: '主梁承载能力', status: 'ok', detail: '按组合包络验算，5 个控制截面' },
      { item: '正常使用极限状态', status: 'ok', detail: '挠度与裂缝宽度' },
      { item: '支座与墩台', status: 'warn', detail: '支座反力与选型参数尚未联动校核' },
      { item: '抗震与偶然作用', status: 'idle', detail: '未启用地震作用，无相应验算' },
      { item: 'AASHTO / JTG 承载力验算', status: 'idle', detail: '后端尚未实现' },
    ];
    return { caseName, stations, reactions, util, coverage, at: new Date().toLocaleTimeString('zh-CN', { hour12: false }) };
  };

  /* --- 派生 ------------------------------------------------------------- */

  const ringCache = {};

  function sectionGeometry(s) {
    const sig = s.kind === 'polygon' ? 'poly:' + s.poly : s.tpl + ':' + JSON.stringify(s.params);
    if (ringCache[s.id] && ringCache[s.id].sig === sig) return ringCache[s.id];
    let out;
    try {
      const r = FW.geom.ringsOf(s);
      out = { sig, rings: r.rings, dims: r.dims, props: FW.geom.props(r.rings), error: null };
    } catch (e) {
      out = { sig, rings: null, dims: null, props: null, error: { key: e.key || 'poly', message: e.message } };
    }
    ringCache[s.id] = out;
    return out;
  }
  FW.sectionGeometry = sectionGeometry;

  FW.derive = function (p) {
    const errors = {};
    const issues = [];
    const err = (fk, msg) => {
      if (!errors[fk]) errors[fk] = msg;
    };
    const add = (stage, sev, title, detail, fk, fix) => issues.push({ stage, sev, title, detail, fk: fk || null, fix: fix || null });
    const num = (v) => (v === null || v === undefined || v === '' ? NaN : Number(v));

    /* 项目 */
    if (!String(p.meta.name || '').trim()) {
      err('project||meta.name', '项目名称必填');
      add('project', 'block', '项目未命名', '项目名称用于计算书、运行记录与 MIDAS 文档名。', 'project||meta.name');
    }

    /* 截面 */
    const geo = {};
    p.sections.forEach((s, i) => {
      const base = 'sections|' + s.id + '|';
      if (!String(s.name || '').trim()) {
        err(base + 'name', '截面名称必填');
        add('sections', 'block', '第 ' + (i + 1) + ' 个截面未命名', '名称会出现在单元截面指派与计算书中。', base + 'name');
      }
      if (!s.material) {
        err(base + 'material', '请选择材料');
        add('sections', 'block', '「' + (s.name || '未命名截面') + '」未选材料', '写入 MIDAS 时每个截面必须关联材料。', base + 'material');
      }
      const g = sectionGeometry(s);
      geo[s.id] = g;
      if (g.error) {
        const fk = base + (g.error.key === 'poly' ? 'poly' : 'params.' + g.error.key);
        err(fk, g.error.message);
        add('sections', 'block', '「' + (s.name || '未命名截面') + '」几何不合法', g.error.message, fk);
      } else if (!g.props) {
        err(base + (s.kind === 'polygon' ? 'poly' : 'params.H'), '轮廓面积为 0');
        add('sections', 'block', '「' + (s.name || '未命名截面') + '」面积为 0', '请检查轮廓坐标顺序或模板尺寸。', base + 'poly');
      }
    });

    /* 上部结构 */
    const sp = p.super;
    const type = FW.structType(sp.type);
    const spans = sp.spans || [];
    if (!type) {
      err('super||type', '请选择上部结构类型');
      add('super', 'block', '未选择上部结构类型', '结构类型决定跨径适用范围、梁片数与几何生成方式。', 'super||type');
    } else if (type.todo) {
      err('super||type', '该类型尚无截面模板');
      add('super', 'block', '「' + type.name + '」尚不可用', type.note, 'super||type');
    }
    if (type && !type.todo) {
      if (!spans.length) {
        err('super||spans', '至少布置一跨');
        add('super', 'block', '未布置跨径', '跨径布置决定墩位数与主梁节点。', 'super||spans');
      }
      spans.forEach((v, i) => {
        const x = num(v);
        if (!Number.isFinite(x) || x <= 0) {
          err('super||spans', '第 ' + (i + 1) + ' 跨跨径必须大于 0');
          add('super', 'block', '第 ' + (i + 1) + ' 跨跨径无效', '跨径必须是大于 0 的数值。', 'super||spans');
        } else if (x < type.span[0] || x > type.span[1]) {
          add('super', 'assume', '第 ' + (i + 1) + ' 跨超出建议跨径', qty(x, 2) + ' m 不在「' + type.name + '」建议范围 ' + type.span[0] + '–' + type.span[1] + ' m 内。', 'super||spans');
        }
      });
      const girders = num(sp.girders);
      if (!Number.isInteger(girders) || girders < 1) {
        err('super||girders', '梁片数须为不小于 1 的整数');
        add('super', 'block', '梁片数无效', '梁片数必须是不小于 1 的整数。', 'super||girders');
      }
      if (type.girders > 1) {
        const spacing = num(sp.spacing);
        if (!Number.isFinite(spacing) || spacing <= 0) {
          err('super||spacing', '梁间距必须大于 0');
          add('super', 'block', '梁间距无效', '多片梁必须给出梁间距。', 'super||spacing');
        } else if (Number.isFinite(girders) && girders > 1 && num(sp.deckW) < (girders - 1) * spacing) {
          err('super||deckW', '桥面宽不足以布置 ' + girders + ' 片梁');
          add('super', 'block', '桥面宽不足', '桥面宽必须不小于 (梁片数 − 1) × 梁间距。', 'super||deckW');
        }
      }
      ['rootH', 'midH', 'segment'].forEach((k) => {
        const x = num(sp[k]);
        const label = { rootH: '支点梁高', midH: '跨中梁高', segment: '节段长' }[k];
        if (!Number.isFinite(x) || x <= 0) {
          err('super||' + k, label + '必须大于 0');
          add('super', 'block', label + '无效', label + '必须是大于 0 的数值。', 'super||' + k);
        }
      });
      if (type.system === 'continuous' && num(sp.rootH) > 0 && num(sp.midH) > 0 && num(sp.rootH) < num(sp.midH)) {
        add('super', 'assume', '支点梁高小于跨中梁高', '连续梁通常支点梁高大于跨中梁高，请确认是否为等高梁。', 'super||rootH');
      }
      const byId = Object.fromEntries(p.sections.map((s) => [s.id, s]));
      [['midSection', '跨中截面', 'midH'], ['rootSection', '支点截面', 'rootH']].forEach(([k, label, hk]) => {
        const s = byId[sp[k]];
        if (!s) {
          err('super||' + k, '请指派' + label);
          add('super', 'block', '未指派' + label, '主梁单元必须关联截面才能写入 MIDAS。', 'super||' + k);
          return;
        }
        const g = geo[s.id];
        if (g && g.props && s.kind === 'template') {
          const H = num(s.params.H);
          if (Number.isFinite(H) && Number.isFinite(num(sp[hk])) && Math.abs(H - num(sp[hk])) > 0.01) {
            add('super', 'assume', label + '梁高与纵断面不一致', '「' + s.name + '」梁高 ' + qty(H, 2) + ' m，纵断面为 ' + qty(num(sp[hk]), 2) + ' m。', 'super||' + k);
          }
        }
      });
      const total = spans.reduce((a, v) => a + (Number.isFinite(num(v)) && num(v) > 0 ? Math.max(1, Math.round(num(v) / (num(sp.segment) || 2.5))) : 0), 0);
      if (total > 1500) add('super', 'assume', '主梁单元数过多（' + total + '）', '可增大节段长；单元过多会显著拉长求解时间。', 'super||segment');
    }

    /* 下部结构 */
    const byId = Object.fromEntries(p.sections.map((s) => [s.id, s]));
    p.subs.forEach((s, j) => {
      const base = 'subs|' + s.id + '|';
      const t = FW.subType(s.type);
      if (!t) {
        err(base + 'type', '请选择墩台类型');
        add('subs', 'block', s.name + ' 未选择类型', '每个墩位都要有墩台类型。', base + 'type');
        return;
      }
      t.params.forEach((k) => {
        const x = num(s.params[k]);
        const meta = FW.SUB_PARAMS[k];
        if (!Number.isFinite(x) || x <= 0) {
          err(base + 'params.' + k, meta.label + '必须大于 0');
          add('subs', 'block', s.name + '：' + meta.label + '无效', meta.label + '必须是大于 0 的数值。', base + 'params.' + k);
        }
      });
      if (s.foundation === 'pile') {
        [['pileD', '桩径'], ['pileL', '桩长']].forEach(([k, label]) => {
          const x = num(s[k]);
          if (!Number.isFinite(x) || x <= 0) {
            err(base + k, label + '必须大于 0');
            add('subs', 'block', s.name + '：' + label + '无效', label + '必须是大于 0 的数值。', base + k);
          }
        });
      }
      [['colSection', '墩柱截面'], ['footSection', '承台截面']].forEach(([k, label]) => {
        if (!byId[s[k]]) {
          err(base + k, '请指派' + label);
          add('subs', 'block', s.name + ' 未指派' + label, '下部结构单元必须关联截面才能写入 MIDAS。', base + k);
        }
      });
    });
    if (p.subs.some((s) => s.source === 'auto')) {
      add('subs', 'assume', '部分墩位是自动补齐的默认值', '跨径布置变化后，程序按默认墩台补齐；请逐个核对类型与尺寸。', null);
    }

    /* 整桥几何 */
    const br = buildBridge(p);

    /* 支座 */
    if (br.seats.length) {
      const b = p.bearings;
      const seatsToCheck = b.mode === 'per-seat'
        ? br.seats.map((seat) => ({ seat, val: b.bySeat[seat.key] || b.unified }))
        : [{ seat: { key: '', subName: '全桥' }, val: b.unified }];
      seatsToCheck.forEach(({ seat, val }) => {
        const base = 'bearings|' + (seat.key || 'unified') + '|';
        if (!FW.bearingFamily(val.family)) {
          err(base + 'family', '请选择支座类型');
          add('bearings', 'block', seat.subName + ' 支座类型无效', '请选择支座族。', base + 'family');
          return;
        }
        [['area', '有效承压面积'], ['t', '橡胶层总厚'], ['G', '剪切模量 G'], ['E', '压缩模量']].forEach(([k, label]) => {
          const x = num(val[k]);
          if (!Number.isFinite(x) || x <= 0) {
            err(base + k, label + '必须大于 0');
            add('bearings', 'block', seat.subName + ' 支座：' + label + '无效', label + '必须是大于 0 的数值。', base + k);
          }
        });
      });
      if (b.mode === 'unified') {
        add('bearings', 'assume', '全桥共用同一支座参数', '共 ' + br.seats.length + ' 个支座使用同一组参数；连续梁通常需要中间墩固定、其余滑动。', null, { label: '改为逐座选型', action: 'perSeat' });
      }
      const fixedSeats = br.seats.filter((s) => s.family === 'FIXED').length;
      if (fixedSeats === 0) {
        add('bearings', 'block', '未设置固定支座', '没有固定支座时结构是机构，求解会得到无界位移。', null, { label: '套用常用布置', action: 'preset' });
      } else if (!br.simple && fixedSeats > 1) {
        add('bearings', 'assume', '有 ' + fixedSeats + ' 个固定支座', '连续梁设置多个固定支座会约束温度变形，请确认。', null);
      }
    }

    /* 荷载 */
    const rows = loadRows(p);
    const active = [];
    rows.forEach((l) => {
      if (!l.enabled) return;
      const base = 'loads|' + l.id + '|';
      if (!l.supported) {
        add('loads', 'todo', '「' + l.name + '」不会写入', l.why || '后端暂无该工况的生成器。', null);
        return;
      }
      const defs = (FW.loadInfo(l.id) || {}).params || [];
      let bad = false;
      defs.forEach((def) => {
        if (def.options) return;
        const x = num(l.params[def.k]);
        if (!Number.isFinite(x)) {
          bad = true;
          err(base + 'params.' + def.k, def.label + '必填');
          add('loads', 'block', '「' + l.name + '」缺少' + def.label, def.label + '是必填数值。', base + 'params.' + def.k);
        } else if (def.k !== 'value' && x <= 0) {
          bad = true;
          err(base + 'params.' + def.k, def.label + '必须大于 0');
          add('loads', 'block', '「' + l.name + '」' + def.label + '无效', def.label + '必须大于 0。', base + 'params.' + def.k);
        }
      });
      if (!bad) active.push(l);
    });
    if (rows.some((l) => l.enabled) && !rows.some((l) => l.enabled && l.cat === 'variable')) {
      add('loads', 'assume', '未启用任何可变作用', '只有永久作用时，组合只有恒载项；请确认是否遗漏车辆、温度等作用。', null);
    }

    /* 组合 */
    const combos = buildCombos(p);
    const included = combos.filter((c) => FW.comboIncluded(p, c));
    const activeIds = new Set(active.map((l) => l.id));
    (p.combos.custom || []).forEach((c, i) => {
      const base = 'combos|custom' + i + '|';
      if (!String(c.name || '').trim()) {
        err(base + 'name', '组合名称必填');
        add('combos', 'block', '自定义组合未命名', '请填写组合名称。', base + 'name');
      } else if (combos.filter((x) => x.name === c.name).length > 1) {
        err(base + 'name', '组合名称重复');
        add('combos', 'block', '自定义组合名称重复', '「' + c.name + '」与已有组合同名。', base + 'name');
      }
      c.terms.forEach((t, k) => {
        if (!activeIds.has(t.id)) {
          err(base + 'terms', '引用了未启用的工况');
          add('combos', 'block', '自定义组合引用了未启用的工况', '「' + (c.name || '自定义组合') + '」引用了未启用或不可写入的工况。', base + 'terms');
        }
        if (!Number.isFinite(num(t.factor))) {
          err(base + 'terms', '系数必须是数值');
          add('combos', 'block', '自定义组合系数无效', '「' + (c.name || '自定义组合') + '」第 ' + (k + 1) + ' 项系数不是数值。', base + 'terms');
        }
      });
    });
    if (!included.length) {
      add('combos', 'block', '没有要写入的组合', '至少勾选一个组合；没有组合时 MIDAS 无法求解。', null);
    } else if (included.length > 4096) {
      add('combos', 'assume', '组合数 ' + included.length + ' 超过 4096', '组合过多会显著拉长求解时间，建议减少可变作用或改用包络。', null);
    }

    /* 写入与验算 */
    const plan = buildPlan(p, br, included);
    if (!p.results) add('checks', 'todo', '尚未求解', '完成一次「写入与求解」后，这里才有验算结果与计算书。', null, { label: '前往写入与求解', action: 'goWrite' });

    /* 阶段状态 */
    const empty = {
      project: false,
      sections: !p.sections.length,
      super: !sp.type || !spans.length,
      subs: !p.subs.length,
      bearings: !br.seats.length,
      loads: !rows.some((l) => l.enabled && !l.auto),
      combos: !combos.length,
      write: !p.results,
      checks: !p.results,
    };
    const status = {};
    FW.MODULES.model.stages.forEach((st) => {
      const own = issues.filter((i) => i.stage === st.id);
      status[st.id] = own.some((i) => i.sev === 'block') ? 'block' : own.length ? 'warn' : empty[st.id] ? 'idle' : 'ok';
    });

    const counts = {
      block: issues.filter((i) => i.sev === 'block').length,
      assume: issues.filter((i) => i.sev === 'assume').length,
      todo: issues.filter((i) => i.sev === 'todo').length,
    };
    const sources = { import: 0, manual: 0, template: 0, auto: 0 };
    p.sections.forEach((s) => { sources[s.source] = (sources[s.source] || 0) + 1; });
    p.subs.forEach((s) => { sources[s.source] = (sources[s.source] || 0) + 1; });
    p.loads.forEach((l) => { sources[l.source] = (sources[l.source] || 0) + 1; });

    return { errors, issues, status, counts, geo, br, rows, active, combos, included, plan, sources, type };
  };

  /** 左栏阶段树下的条目。 */
  FW.treeItems = function (stage, ctx) {
    const p = ctx.p;
    const d = ctx.d;
    const sel = ctx.ui.sel;
    const dot = (sev) => (sev === 'block' ? 'fail' : sev ? 'warn' : 'ok');
    const own = (fk) => d.issues.find((i) => i.fk === fk);
    const mark = (id) => (id === sel.section ? { selected: true } : {});
    if (stage === 'sections') {
      return p.sections.map((s) => ({
        id: s.id, name: s.name || '未命名', ...mark(s.id),
        dot: dot(own('sections|' + s.id + '|name') || own('sections|' + s.id + '|material') || d.issues.find((i) => i.stage === 'sections' && i.fk && i.fk.startsWith('sections|' + s.id + '|')) || (d.geo[s.id] && d.geo[s.id].error ? 'block' : null)),
      }));
    }
    if (stage === 'subs') {
      return p.subs.map((s) => ({
        id: s.id, name: s.name, selected: s.id === sel.sub,
        dot: dot(d.issues.find((i) => i.stage === 'subs' && i.fk && i.fk.startsWith('subs|' + s.id + '|')) || (s.source === 'auto' ? 'assume' : null)),
      }));
    }
    if (stage === 'bearings') {
      return d.br.seats.map((seat) => {
        const b = FW.bearingOf(p, seat.key);
        return { id: seat.key, name: seat.subName + (d.br.girders > 1 ? ' · ' + (seat.k + 1) + '#' : ''), selected: seat.key === sel.seat, dot: b.family === 'FIXED' ? 'ok' : 'idle' };
      });
    }
    if (stage === 'loads') {
      return d.rows.filter((l) => l.enabled).map((l) => ({
        id: l.id, name: l.name, selected: l.id === sel.load,
        dot: !l.supported ? 'warn' : dot(d.issues.find((i) => i.fk && i.fk.startsWith('loads|' + l.id + '|'))),
      }));
    }
    if (stage === 'combos') {
      const fam = FW.STANDARDS[p.meta.standard].families.concat(['自定义']);
      return fam.map((f) => ({ id: f, name: f, dot: 'idle', family: true, selected: ctx.ui.comboFamily === f }));
    }
    return [];
  };

  /* --- 模块清单：桥梁建模 ------------------------------------------------
   * 外壳只认清单里的钩子，不判断「是不是建模模块」。 */

  const SEL_KEY = { sections: 'section', subs: 'sub', bearings: 'seat', loads: 'load' };
  const model = FW.MODULES.model;
  model.selectKey = (stage) => SEL_KEY[stage] || null;
  model.render = (stageId, ctx) => FW.stageRender[stageId](ctx);
  model.status = (stageId, ctx) => ({ status: ctx.d.status[stageId], issues: ctx.d.issues.filter((i) => i.stage === stageId) });
  model.issues = (ctx) => ctx.d.issues;
  model.tree = (stageId, ctx) => FW.treeItems(stageId, ctx);
  model.treeActions = (stageId) => (stageId === 'sections' ? [{ label: '新建截面', icon: 'plus', onClick: () => FW.act.addSection('box1') }] : []);
  model.selectItem = (stageId, item, ctx) => {
    if (item.family) ctx.ui.comboFamily = item.id;
    else {
      const key = SEL_KEY[stageId];
      if (key) ctx.ui.sel[key] = item.id;
    }
  };
  model.locate = (issue) => {
    const parts = String(issue.fk || '').split('|');
    return { stage: issue.stage, item: parts[1] && parts[1] !== 'unified' ? parts[1] : null };
  };
  model.topFields = (ctx) => {
    const p = ctx.p;
    return [
      h('label.top-field', h('span.lbl', '项目'),
        h('select', { 'data-fk': 'top|project', 'aria-label': '当前项目', onchange: (e) => FW.act.switchProject(e.target.value) },
          FW.PROJECTS.map((x) => h('option', { value: x.id, selected: x.id === FW.state.projectId }, x.name)),
          FW.state.projectId === 'blank' ? h('option', { value: 'blank', selected: true }, p.meta.name || '未命名项目') : null)),
      h('label.top-field.std', h('span.lbl', '规范'),
        h('select', { 'data-fk': 'top|standard', 'aria-label': '设计规范', onchange: (e) => FW.act.mutate(() => { p.meta.standard = e.target.value; p.combos.factors = {}; p.combos.selected = {}; }, 'top-standard') },
          Object.keys(FW.STANDARDS).map((k) => h('option', { value: k, selected: k === p.meta.standard }, FW.STANDARDS[k].name)))),
    ];
  };
  model.headActions = () => {
    const dirty = FW.state.dirty;
    return [
      h('span.save-state' + (dirty ? '.dirty' : ''), h('i'), dirty ? '未保存 · ' + dirty + ' 处修改' : '已保存'),
      btn('导入预填…', { icon: 'upload', onClick: () => FW.act.openImport() }),
      btn('保存', { icon: 'save', variant: dirty ? 'primary' : undefined, disabled: !dirty, onClick: () => FW.act.save() }),
      dirty ? btn('放弃修改', { icon: 'undo', onClick: () => FW.act.confirmRevert() }) : null,
    ];
  };
  model.runCards = (ctx) => ctx.ui.modelRuns.slice().reverse().map((r) => FW.act.runCard(r));
  model.activeRuns = (ctx) => ctx.ui.modelRuns.filter((r) => r.status === 'running').length;
  model.tick = () => {
    const S = FW.state;
    const run = FW.act.currentRun();
    if (!run || run.status !== 'running') return false;
    const cur = run.steps.find((s) => s.status === 'running');
    if (!cur) {
      const next = run.steps.find((s) => s.status === 'pending');
      if (next) { next.status = 'running'; next.started = Date.now(); } else {
        run.status = 'complete';
        run.ended = now();
        const d = FW.derive(S.project);
        S.project.results = FW.mockResults(S.project, d.br, d.included);
        FW.act.toast('写入与求解完成，结果已回读');
      }
      return true;
    }
    if (Date.now() - cur.started > 380) { cur.status = 'done'; return true; }
    return false;
  };
})();

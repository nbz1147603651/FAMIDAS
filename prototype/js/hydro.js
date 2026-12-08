/* 桥涵水文模块：输入、16 阶段执行、成果与报告。
 * 它是「扩展模块框架」的第一个实例：只声明自己的阶段与内容，外壳、运行中心、
 * 问题清单、确认与反馈都由 app.js 统一提供。 */
(function () {
  'use strict';
  const FW = window.FW;
  const D = FW.dom;
  const { h, icon, card, chip, notice, btn, seg, table, facts, metrics, empty, field, qty } = D;

  const TOOLS = [
    { name: 'QGIS', version: '3.34.4', path: 'C:/Program Files/QGIS 3.34.4', ok: true },
    { name: 'GRASS r.watershed', version: '8.3', path: 'qgis_process', ok: true },
    { name: 'HEC-HMS', version: '4.14', path: 'C:/Program Files/HEC/HEC-HMS/4.14', ok: true },
    { name: 'Jython', version: '2.7.3', path: 'HEC-HMS 自带', ok: true },
    { name: 'LaTeX（latexmk / xelatex）', version: 'TeX Live 2025', path: 'C:/texlive/2025/bin/windows', ok: true },
  ];

  const STAGE_META = {
    S00_inventory: { duration: 500, reused: true, outputs: ['inventory.json', 'inputs_sha256.json'], checks: [['S00-INV-01', 'pass', 'DEM 与桥位文件已登记，哈希已记录']] },
    S01_terrain: { duration: 900, outputs: ['terrain.tif', 'terrain_stats.json'], checks: [['S01-DEM-01', 'pass', 'DEM 读取成功，范围与分辨率已记录'], ['S01-DEM-02', 'pass', '无 NoData 空洞']] },
    S02_drainage: { duration: 1100, outputs: ['flow_dir.tif', 'flow_acc.tif', 'streams.gpkg'], checks: [['S02-DRN-01', 'pass', '汇流累积与河网提取完成'], ['S02-DRN-02', 'pass', '河网阈值 0.02 km²']] },
    S03_outlets: { duration: 900, review: 'S03-OUT-02 出口已吸附到最近河网像元（距离 18.4 m），须人工核定', outputs: ['outlets.gpkg', 'snap_report.csv'], checks: [['S03-OUT-01', 'pass', '2 个桥位均落在流域内'], ['S03-OUT-02', 'needs_review', '出口吸附距离 18.4 m，须人工核定']] },
    S04_basins: { duration: 1100, outputs: ['basins.gpkg', 'basin_area.csv'], checks: [['S04-BAS-01', 'pass', '逐桥流域划分完成'], ['S04-BAS-02', 'pass', '流域之间无重叠']] },
    S05_characteristics: { duration: 800, outputs: ['characteristics.csv'], checks: [['S05-CHR-01', 'pass', '最长流路与坡度已计算'], ['S05-CHR-02', 'warn', 'M2 最长流路 3.1 km，坡度 0.21']] },
    S06_parameters: { duration: 800, review: 'S06-PAR-03 CN 72 来自历史基线、Lag 取逐桥表，须核定后采用', outputs: ['adopted_parameters.csv'], checks: [['S06-PAR-01', 'pass', 'SCS-CN 与 SCS-UH 参数齐备'], ['S06-PAR-02', 'pass', 'Ia = 0.2 S'], ['S06-PAR-03', 'needs_review', '参数来源须人工核定']] },
    S07_rainfall: { duration: 1200, outputs: ['scenarios.csv', 'rain_summary.json'], checks: [['S07-RAIN-01', 'pass', '8 个 T×D 组合的雨量过程已生成'], ['S07-RAIN-02', 'pass', '计算窗口可被雨量步长整除']] },
    S08_hms_project: { duration: 700, outputs: ['project.hms', 'basin.met', 'control.control'], checks: [['S08-HMS-01', 'pass', 'HMS 工程文件已生成'], ['S08-HMS-02', 'pass', '流域与气象要素一一对应']] },
    S09_hms_run: { duration: 1500, outputs: ['run.log', 'results.dss'], checks: [['S09-RUN-01', 'pass', '16 个案例全部计算完成'], ['S09-RUN-02', 'pass', '无 HMS 报错']] },
    S10_dss_extract: { duration: 1200, outputs: ['peaks.csv', 'hydrographs.csv'], checks: [['S10-DSS-01', 'pass', 'DSS 取数完成'], ['S10-DSS-02', 'pass', '峰值未截断']] },
    S11_validate: { duration: 900, outputs: ['qa_results.json', 'scenario_statistics.csv'], checks: [['S11-QA-01', 'pass', '雨量一致性 ≤ 1e-6'], ['S11-QA-02', 'pass', '体积-面积偏差 ≤ 5 %'], ['S11-QA-03', 'needs_review', '面积口径偏差须工程判断']] },
    S12_summarise: { duration: 800, outputs: ['report_payload.json', 'tables/*.csv'], checks: [['S12-SUM-01', 'pass', '统计表与包络表已生成']] },
    S13_figures: { duration: 700, outputs: ['figures/*.pdf', 'figures_manifest.json'], checks: [['S13-FIG-01', 'pass', '6 张矢量图件齐全'], ['S13-FIG-02', 'pass', '哈希与清单一致']] },
    S14_report: { duration: 900, outputs: ['report.pdf', 'build/report.log'], checks: [['S14-REP-01', 'pass', 'LaTeX 编译成功'], ['S14-REP-02', 'pass', '数值全部取自 report_payload.json']] },
    S15_release: { duration: 600, outputs: ['release_manifest.json', 'qa_summary.json'], checks: [['S15-REL-01', 'pass', '发布清单已生成'], ['S15-REL-02', 'pass', '产物哈希已记录']] },
  };

  FW.HYDRO_STATUS = { pending: '待执行', running: '执行中', complete: '完成', reused: '复用', failed: '失败', needs_review: '待核定', needs_data: '缺少上游成果', interrupted: '已中断', blocked: '未执行' };
  const HYDRO_VERDICT = { pending: 'idle', running: 'info', complete: 'ok', reused: 'ok', failed: 'fail', needs_review: 'warn', needs_data: 'fail', interrupted: 'warn', blocked: 'idle' };
  FW.HYDRO_CHECK = { pass: '通过', warn: '提示', fail: '未通过', needs_review: '待核定' };

  FW.hydroInitial = () => ({
    env: { tools: TOOLS, problems: [], stages: { order: FW.HYDRO_STAGES.map((s) => s[0]), available: FW.HYDRO_STAGES.map((s) => s[0]), missing: [], errors: {} } },
    envOpen: false,
    projects: [{ id: 'foca_hum', name: 'Foča–Hum 桥位水文', updated: '2026-12-06 22:24' }],
    projectId: 'foca_hum',
    runs: [],
    run: null,
    note: '',
    stopAfter: '',
    saved: true,
    results: null,
    draft: {
      projectId: 'foca_hum', name: 'Foča–Hum 桥位水文', crs: 'EPSG:32633',
      demText: 'D:/FOCA_Hydrology/00_Source/dem_01.tif\nD:/FOCA_Hydrology/00_Source/dem_02.tif',
      bridgesText: 'bridge_id,x,y,crs,active,outlet_role\nM2,500000,4800000,EPSG:32633,1,tributary\nM4,500320,4800410,EPSG:32633,1,main',
      bridgesFile: '',
      rainMode: 'formula', fA: '9.2', fBT: '0.18', fBD: '0.62', fFactor: '1', depthsText: '',
      periods: '100,500', durations: '30,60,180,360', dtMin: '5',
      cn: '72', cnSource: '历史基线 Rev.0 / 土地覆盖查表', impervious: '2',
      lagMode: 'table', lagText: 'M2,109\nM4,27', tcMethod: 'kirpich', lagFactor: '0.6', prf: '484',
      start: '2000-01-01T00:00', durationH: '36', dtCompute: '1',
      threshold: '0.02', workingRes: '', snapMax: '50',
    },
  });

  /* --- 输入校验（对应 backend/famidas/hydro/contracts.py） ---------------- */

  FW.hydroValidate = function (H) {
    const d = H.draft;
    const errors = {};
    const issues = [];
    const err = (k, msg, sev) => {
      const fk = 'hydro|input|' + k;
      if (!errors[fk]) errors[fk] = msg;
      issues.push({ sev: sev || 'block', title: msg, fk });
    };
    const numList = (t) => String(t || '').split(/[\s,;]+/).filter(Boolean).map(Number);
    if (!/^[A-Za-z0-9_.-]{1,64}$/.test(d.projectId || '')) err('projectId', '项目 ID 只能包含字母、数字、下划线、点和短横线（1–64 位）');
    if (!String(d.demText || '').trim()) err('demText', '至少给出一个 DEM 文件路径');
    if (!String(d.bridgesText || '').trim() && !String(d.bridgesFile || '').trim()) err('bridgesText', '桥位坐标与桥位文件至少给一个');
    const periods = numList(d.periods);
    if (!periods.length || periods.some((v) => !Number.isInteger(v) || v < 1)) err('periods', '重现期必须是非空正整数列表');
    const durations = numList(d.durations);
    if (!durations.length || durations.some((v) => !Number.isInteger(v) || v < 1)) err('durations', '历时必须是非空正整数列表（min）');
    const dtMin = Number(d.dtMin);
    if (!Number.isInteger(dtMin) || dtMin < 1) err('dtMin', '雨量步长必须是不小于 1 的整数（min）');
    if (d.rainMode === 'formula') {
      [['fA', 'a'], ['fBT', 'b_T'], ['fBD', 'b_D']].forEach(([k, label]) => {
        if (!Number.isFinite(Number(d[k])) || d[k] === '') err(k, '公式参数 ' + label + ' 必填');
      });
      if (Number(d.fFactor) < 0) err('fFactor', '增量系数不能为负');
    } else if (!String(d.depthsText || '').trim()) {
      err('depthsText', '直接给定模式需要总雨量表（每行 T, D, mm）');
    }
    const cn = Number(d.cn);
    if (!Number.isFinite(cn) || cn < 30 || cn > 100) err('cn', 'CN 必须在 30–100 之间');
    if (!String(d.cnSource || '').trim()) err('cnSource', 'CN 来源说明必填：DEM 不能决定 CN');
    const imp = Number(d.impervious);
    if (!Number.isFinite(imp) || imp < 0 || imp > 100) err('impervious', '不透水比例必须在 0–100 % 之间');
    if (Number(d.prf) < 1) err('prf', 'PRF 必须不小于 1');
    if (d.lagMode === 'table' && !String(d.lagText || '').trim()) err('lagText', '逐桥 Lag 表不能为空');
    if (d.lagMode === 'tc_formula') {
      const lf = Number(d.lagFactor);
      if (!Number.isFinite(lf) || lf < 0.01 || lf > 2) err('lagFactor', 'Lag 系数必须在 0.01–2 之间');
    }
    const durationH = Number(d.durationH);
    if (!Number.isFinite(durationH) || durationH < 0.1) err('durationH', '计算窗口必须不小于 0.1 h');
    const dtCompute = Number(d.dtCompute);
    if (!Number.isInteger(dtCompute) || dtCompute < 1) err('dtCompute', '计算步长必须是不小于 1 的整数（min）');
    if (!Number.isFinite(Number(d.threshold)) || Number(d.threshold) < 1e-6) err('threshold', '河网阈值必须不小于 1e-6 km²');
    if (!Number.isFinite(Number(d.snapMax)) || Number(d.snapMax) < 0) err('snapMax', '出口吸附半径不能为负');
    if (!errors['hydro|input|dtMin'] && !errors['hydro|input|durationH'] && !errors['hydro|input|dtCompute']) {
      if ((durationH * 60) % dtMin !== 0) err('durationH', '计算窗口必须能被雨量步长整除（' + durationH * 60 + ' min ÷ ' + dtMin + ' min）');
      if (!errors['hydro|input|durations'] && durations.some((v) => v % dtMin !== 0)) err('durations', '每个历时都必须能被雨量步长整除', 'assume');
    }
    return { errors, issues };
  };

  /* --- 运行模拟 --------------------------------------------------------- */

  function now() {
    return new Date().toLocaleTimeString('zh-CN', { hour12: false });
  }

  FW.hydroStart = function (H) {
    const run = {
      run_id: 'h-' + Math.random().toString(36).slice(2, 8), project: H.projectId, status: 'running', created: now(), ended: null, message: '',
      stages: FW.HYDRO_STAGES.map(([id, title]) => {
        const meta = STAGE_META[id];
        return {
          stage: id, title, status: meta.reused ? 'reused' : 'pending', message: meta.reused ? '缓存键未变，复用上次成果' : '', blocking: false,
          acknowledged: false, reused: !!meta.reused, duration: meta.duration, outputs: meta.reused ? meta.outputs : [], checks: meta.reused ? meta.checks.map((c) => ({ id: c[0], status: c[1], detail: c[2] })) : [],
        };
      }),
    };
    H.run = run;
    H.results = null;
    H.runs.push({ id: run.run_id, status: 'running', created: run.created, ended: null, message: '' });
    return run;
  };

  function finishStage(H, st) {
    const meta = STAGE_META[st.stage];
    st.checks = meta.checks.map((c) => ({ id: c[0], status: c[1], detail: c[2] }));
    st.outputs = meta.outputs;
    st.updated = now();
    if (meta.review && !st.acknowledged) {
      st.status = 'needs_review';
      st.blocking = true;
      st.message = meta.review;
      H.run.status = 'needs_review';
      H.run.message = st.title + ' 待人工核定';
      return;
    }
    st.status = 'complete';
    st.message = st.acknowledged ? '已核定：' + (st.note || '') : '';
  }

  /** 推进一次；返回是否有变化。 */
  FW.hydroTick = function (H) {
    const run = H.run;
    if (!run || run.status !== 'running') return false;
    let cur = run.stages.find((s) => s.status === 'running');
    if (!cur) {
      cur = run.stages.find((s) => s.status === 'pending');
      if (!cur) {
        run.status = 'complete';
        run.ended = now();
        run.message = '全部阶段完成';
        H.results = buildResults(H);
        const row = H.runs.find((r) => r.id === run.run_id);
        if (row) { row.status = 'complete'; row.ended = run.ended; }
        return true;
      }
      cur.status = 'running';
      cur.message = '执行中…';
      cur.started = Date.now();
      return true;
    }
    if (Date.now() - cur.started < cur.duration) return false;
    finishStage(H, cur);
    if (run.status === 'needs_review') {
      const row = H.runs.find((r) => r.id === run.run_id);
      if (row) row.status = 'needs_review';
    }
    return true;
  };

  FW.hydroAck = function (H, stage, note) {
    const st = H.run.stages.find((s) => s.stage === stage);
    if (!st) return;
    st.acknowledged = true;
    st.note = note;
    st.blocking = false;
    st.status = 'complete';
    st.message = '已核定：' + note;
    H.run.status = 'running';
    H.run.message = '';
    const row = H.runs.find((r) => r.id === H.run.run_id);
    if (row) row.status = 'running';
  };

  FW.hydroCancel = function (H) {
    const run = H.run;
    if (!run) return;
    run.stages.forEach((s) => { if (s.status === 'running') { s.status = 'interrupted'; s.message = '人工停止'; } });
    run.status = 'interrupted';
    run.ended = now();
    run.message = '已中断，可「继续未完成阶段」';
    const row = H.runs.find((r) => r.id === run.run_id);
    if (row) { row.status = 'interrupted'; row.ended = run.ended; }
  };

  FW.hydroResume = function (H) {
    const run = H.run;
    if (!run) return;
    run.stages.forEach((s) => { if (s.status === 'interrupted') { s.status = 'pending'; s.message = ''; } });
    run.status = 'running';
    run.message = '';
  };

  FW.hydroRerun = function (H, stage) {
    const run = H.run;
    const i = run.stages.findIndex((s) => s.stage === stage);
    run.stages.slice(i).forEach((s) => { s.status = 'pending'; s.acknowledged = false; s.message = ''; s.checks = []; s.outputs = []; });
    run.status = 'running';
    run.message = '从 ' + stage + ' 重跑';
    H.results = null;
  };

  /* --- 成果（演示数据） ------------------------------------------------- */

  function buildResults(H) {
    const periods = String(H.draft.periods).split(/[\s,;]+/).filter(Boolean).map(Number);
    const durations = String(H.draft.durations).split(/[\s,;]+/).filter(Boolean).map(Number);
    const bridges = [{ id: 'M2', area: 3.42, cn: Number(H.draft.cn) || 72, lag: 109, path: 3120 }, { id: 'M4', area: 12.87, cn: Number(H.draft.cn) || 72, lag: 27, path: 5840 }];
    const tFactor = { 100: 1, 500: 1.33 };
    const dFactor = { 30: 0.82, 60: 0.95, 180: 1.12, 360: 1.0 };
    const statistics = [];
    const envelopes = [];
    const areaAudit = [];
    bridges.forEach((b) => {
      periods.forEach((T) => {
        let best = null;
        durations.forEach((Dm) => {
          const q = b.area ** 0.75 * 6.2 * (tFactor[T] || 1 + Math.log10(T / 100) * 0.5) * (dFactor[Dm] || 1);
          const v = q * Dm * 60 * 0.46;
          const dev = 1.2 + ((Dm * 7 + T) % 23) / 10;
          const row = { scenario_id: b.id + '-T' + T + '-D' + Dm, bridge_id: b.id, T, D: Dm, Q: q, tp: Math.round(b.lag * 1.45 + Dm * 0.22), V: v, dev, evidence: Dm === 360 && T === 500 ? 'peak_only' : 'complete' };
          statistics.push(row);
          areaAudit.push({ bridge_id: b.id, scenario_id: row.scenario_id, gis: b.area, hms: b.area * 0.998, diag: b.area * 1.012, dev1: -0.2, dev2: 1.4, note: 'HMS 采用面积取 GIS 几何面积' });
          if (!best || q > best.Q) best = row;
        });
        envelopes.push({ bridge_id: b.id, T, tested: durations.join('、'), Q: best.Q, D: best.D, evidence: 'complete', note: '已测试 ' + durations.length + ' 个历时，未触及边界' });
      });
    });
    const params = bridges.map((b) => ({
      bridge_id: b.id, hms_name: 'S_' + b.id, area: b.area, cn: b.cn, ia: +(25400 / b.cn - 254).toFixed(1), imp: Number(H.draft.impervious) || 0,
      lag: b.lag, prf: Number(H.draft.prf) || 484, baseflow: 'none', path: b.path, path_status: b.id === 'M2' ? 'suspicious' : 'ok',
      source: 'user_input', review: 'pending',
    }));
    return {
      counts: { bridges: bridges.length, scenarios: statistics.length, cases: statistics.length, cases_complete: statistics.filter((s) => s.evidence === 'complete').length, cases_peak_only: statistics.filter((s) => s.evidence === 'peak_only').length, cases_failed: 0, cases_not_run: 0, review_items: 3 },
      statistics, envelopes, areaAudit, params,
      figures: [
        { id: 'F1', title: '降雨过程线' }, { id: 'F2', title: '产流与净雨' }, { id: 'F3', title: '流量过程线' },
        { id: 'F4', title: '洪峰–历时关系' }, { id: 'F5', title: '历时包络' }, { id: 'F6', title: '流域图' },
      ],
      gates: [
        { item: '控制历时', detail: 'M2 与 M4 的控制历时候选均为 180 min，须确认是否需要补充更长历时' },
        { item: '采用面积', detail: '采用 GIS 几何面积，与 HMS 输入面积偏差 −0.2 %' },
        { item: '采用参数', detail: 'CN 72 与逐桥 Lag 已核定' },
        { item: '出口核定', detail: '2 个出口已人工核定' },
      ],
      notes: ['全部数值取自 S12 生成的 report_payload.json，与报告使用同一份数据。', '空值表示该案例没有这项结果，不按 0 处理。'],
      review: [
        { id: 'S11-QA-03', detail: '面积口径偏差须工程判断' },
        { id: 'S05-CHR-02', detail: 'M2 最长流路 3.1 km，坡度 0.21，流路状态存疑' },
        { id: 'S06-PAR-03', detail: '参数来源已核定，但复核状态仍为待复核' },
      ],
    };
  }

  /* --- 页面 ------------------------------------------------------------- */

  function hydroCtx(ctx) {
    const H = ctx.H;
    const v = FW.hydroValidate(H);
    H.errors = v.errors;
    return { errors: v.errors, issues: v.issues, set: (fn, value) => FW.act.hydroMutate(fn, value) };
  }

  function input(ctx) {
    const H = ctx.H;
    const hc = hydroCtx(ctx);
    const d = H.draft;
    const f = (key, label, o) => field(Object.assign({ ctx: hc, fk: 'hydro|input|' + key, label, get: () => d[key], set: (v) => { d[key] = v; } }, o || {}));
    const env = H.env;
    const okCount = env.tools.filter((t) => t.ok).length;
    return h('div.stack',
      card({ title: '本机工具链', icon: icon('plug'), hint: 'QGIS / GRASS / HEC-HMS / LaTeX', actions: h('div.row',
        btn(H.envOpen ? '收起明细' : '展开明细', { size: 'small', onClick: () => FW.act.ui(() => { H.envOpen = !H.envOpen; }) }),
        btn('重新检测', { size: 'small', icon: 'refresh', onClick: () => FW.act.toast('已重新检测工具链（原型演示）') })), children: [
        h('div.row', chip(okCount === env.tools.length ? 'ok' : 'fail', '工具 ' + okCount + ' / ' + env.tools.length + ' 可用'), chip('ok', '已实现阶段 ' + env.stages.available.length + ' / ' + env.stages.order.length), chip('idle', 'GRASS 算法 9 个')),
        H.envOpen ? table({ columns: [{ key: 'name', header: '工具' }, { key: 'version', header: '版本' }, { key: 'path', header: '路径', render: (t) => h('span.mono', t.path) }, { key: 'ok', header: '状态', render: (t) => chip(t.ok ? 'ok' : 'fail', t.ok ? '可用' : '缺失') }], rows: env.tools, rowKey: (t) => t.name }) : null,
      ] }),
      card({ title: '水文项目库', icon: icon('folder'), hint: H.projects.length + ' 个', children: [
        h('div.choice-grid.wide', H.projects.map((p) => h('button.choice', { type: 'button', 'aria-pressed': String(p.id === H.projectId), onclick: () => FW.act.ui(() => { H.projectId = p.id; }) }, h('b', p.name), h('small', p.id + ' · ' + p.updated)))),
        h('p.faint', '水文项目与结构建模项目相互独立；桥位坐标可以从建模项目的跨中位置取到。'),
      ] }),
      card({ title: '项目与输入', icon: icon('file'), hint: H.saved ? '已保存' : '有未保存的修改', children: [
        h('fieldset', h('legend', '项目与输入'), h('div.fields',
          f('projectId', '项目 ID', { required: true, type: 'text', help: '字母、数字、下划线、点、短横线' }),
          f('name', '项目名称', { type: 'text' }),
          f('crs', '目标坐标系', { type: 'text', help: '留空则沿用 DEM' }),
          f('threshold', '河网阈值', { unit: 'km²', required: true }),
          f('workingRes', '水文工作分辨率', { unit: 'm', help: '留空 = 原分辨率' }),
          f('snapMax', '出口吸附半径', { unit: 'm', required: true }),
          f('demText', 'DEM 路径', { rows: 3, required: true, wide: true, help: '每行一个本机 GeoTIFF；不上传文件' }),
          f('bridgesText', '桥位 CSV', { rows: 4, wide: true, help: '含表头；留空则使用下方文件路径' }),
          f('bridgesFile', '或桥位 CSV 文件路径', { type: 'text', wide: true }),
        )),
        h('fieldset', h('legend', '设计降雨'), h('div.fields',
          f('rainMode', '雨量来源', { options: [{ value: 'formula', label: '公式 P = a·T^b_T·D^b_D·系数' }, { value: 'explicit', label: '直接给每个 T×D 的总雨量' }] }),
          f('dtMin', '雨量步长', { unit: 'min', step: 1, required: true }),
          f('periods', '重现期', { unit: '年', required: true, type: 'text', help: '逗号分隔' }),
          f('durations', '历时', { unit: 'min', required: true, type: 'text', help: '逗号分隔；须能被雨量步长整除' }),
        ),
        d.rainMode === 'formula'
          ? h('div.fields', f('fA', 'a', { required: true }), f('fBT', 'b_T', { required: true }), f('fBD', 'b_D', { required: true }), f('fFactor', '增量系数', { help: '只乘一次' }))
          : f('depthsText', '总雨量表', { rows: 4, required: true, wide: true, help: '每行：T, D, mm' })),
        h('fieldset', h('legend', '产流与汇流（DEM 不能决定这些，必须给出来源）'), h('div.fields',
          f('cn', 'CN', { required: true, help: '30–100' }),
          f('cnSource', 'CN 来源说明', { required: true, type: 'text' }),
          f('impervious', '直接连通不透水', { unit: '%' }),
          f('prf', 'PRF', { required: true }),
          f('lagMode', 'Lag 来源', { options: [{ value: 'table', label: '逐桥 Lag 表' }, { value: 'tc_formula', label: 'Tc 公式 × 系数（标记为未率定）' }] }),
          d.lagMode === 'tc_formula' ? f('tcMethod', 'Tc 方法', { options: [{ value: 'kirpich', label: 'Kirpich' }, { value: 'bransby_williams', label: 'Bransby-Williams' }, { value: 'usbr', label: 'USBR' }] }) : null,
          d.lagMode === 'tc_formula' ? f('lagFactor', 'Lag 系数', { help: '0.01–2' }) : null,
          d.lagMode === 'table' ? f('lagText', 'Lag 表', { rows: 3, required: true, wide: true, help: '每行：桥位 ID, 分钟' }) : null,
        )),
        h('fieldset', h('legend', '时间控制'), h('div.fields',
          f('start', '起始时刻', { required: true, type: 'text', help: 'ISO 日期时间' }),
          f('durationH', '计算窗口', { unit: 'h', required: true }),
          f('dtCompute', '计算步长', { unit: 'min', step: 1, required: true }),
        )),
        hc.issues.length
          ? h('div.stack.tight', hc.issues.slice(0, 6).map((i) => notice(FW.SEV[i.sev].verdict, [i.title])))
          : notice('ok', ['输入校验通过，可以保存并开始分析。']),
        h('div.row.end',
          btn('从建模项目取桥位', { icon: 'pin', onClick: () => FW.act.takeBridgeCoords() }),
          btn('保存项目', { icon: 'save', variant: 'primary', disabled: hc.issues.some((i) => i.sev === 'block'), onClick: () => FW.act.saveHydro() })),
      ] }),
    );
  }

  function stageBoard(ctx) {
    const H = ctx.H;
    const run = H.run;
    if (!run) return h('p.muted', '还没有运行。点击「开始分析」后，这里会逐阶段列出检查结果与产物。');
    const counts = run.stages.reduce((acc, s) => { acc[s.status] = (acc[s.status] || 0) + 1; return acc; }, {});
    const order = ['running', 'needs_review', 'failed', 'interrupted', 'complete', 'reused', 'pending'];
    return h('div.stack.tight',
      h('div.row', chip('idle', '共 ' + run.stages.length + ' 个阶段'), order.filter((s) => counts[s]).map((s) => chip(HYDRO_VERDICT[s], FW.HYDRO_STATUS[s] + ' ' + counts[s]))),
      h('div.stack.tight', run.stages.map((st) => {
        const open = ['running', 'failed', 'needs_review', 'interrupted'].includes(st.status);
        const attention = st.checks.filter((c) => c.status !== 'pass');
        const passing = st.checks.filter((c) => c.status === 'pass');
        // 核定按钮随说明输入即时启用，不等下一次重绘。
        const ack = btn('确认核定', { size: 'small', variant: 'primary', icon: 'shield', disabled: true, onClick: () => FW.act.hydro('ack', st.stage) });
        const note = h('input', {
          type: 'text', placeholder: '核定说明（必填）', value: H.note, 'data-fk': 'hydro|run|note', 'aria-label': '核定说明',
          oninput: (e) => { H.note = e.target.value; ack.disabled = !H.note.trim(); },
        });
        return h('details.stg', { 'data-status': st.status, open: open || null },
          h('summary', chip(HYDRO_VERDICT[st.status], FW.HYDRO_STATUS[st.status]), h('b', st.title), h('span.mono', st.stage), st.message ? h('span.msg', st.message) : null),
          h('div.body',
            attention.length ? h('ul.checks', attention.map((c) => h('li', chip(c.status === 'needs_review' ? 'warn' : c.status === 'warn' ? 'warn' : 'fail', FW.HYDRO_CHECK[c.status]), h('b', c.id), h('span', c.detail)))) : null,
            passing.length ? h('details', h('summary', h('span.muted', '其余 ' + passing.length + ' 项检查通过')), h('ul.checks', { style: { marginTop: '6px' } }, passing.map((c) => h('li', chip('ok', FW.HYDRO_CHECK.pass), h('b', c.id), h('span', c.detail))))) : null,
            st.outputs.length ? h('div.row', st.outputs.map((name) => h('button.text-button', { type: 'button', onclick: () => FW.act.toast('已打开 ' + st.stage + '/' + name + '（原型演示）') }, icon('file', 13), name))) : null,
            h('div.row',
              btn('从此阶段重跑', { size: 'small', icon: 'undo', disabled: run.status === 'running', onClick: () => FW.act.hydro('rerun', st.stage) }),
              st.status === 'needs_review' && st.blocking ? h('div.row.grow', note, ack) : null)));
      })));
  }

  function runPage(ctx) {
    const H = ctx.H;
    const run = H.run;
    const running = run && run.status === 'running';
    const d = H.draft;
    return h('div.stack',
      card({ title: '运行控制', icon: icon('play'), hint: run ? run.run_id + ' · ' + FW.HYDRO_STATUS[run.status] : '尚未运行', children: [
        h('div.fields',
          h('div.field', h('label.field-label', h('span', '当前项目')), h('select', { 'data-fk': 'hydro|run|project', onchange: (e) => FW.act.ui(() => { H.projectId = e.target.value; }) }, H.projects.map((p) => h('option', { value: p.id, selected: p.id === H.projectId }, p.name)))),
          h('div.field', h('label.field-label', h('span', '执行范围')), h('select', { 'data-fk': 'hydro|run|stopAfter', onchange: (e) => { H.stopAfter = e.target.value; } },
            h('option', { value: '' }, '全部阶段（S00–S15）'),
            FW.HYDRO_STAGES.map(([id, title]) => h('option', { value: id, selected: H.stopAfter === id }, '执行到 ' + title))))),
        h('div.row',
          btn('开始分析', { icon: 'play', variant: 'primary', disabled: running, onClick: () => FW.act.hydro('start') }),
          btn('继续未完成阶段', { icon: 'refresh', disabled: running || !run || run.status === 'complete', onClick: () => FW.act.hydro('resume') }),
          running ? btn('停止本次运行', { icon: 'square', variant: 'danger', onClick: () => FW.act.hydro('cancel') }) : null),
        run ? notice(run.status === 'needs_review' ? 'warn' : run.status === 'complete' ? 'ok' : run.status === 'interrupted' ? 'warn' : 'info', [run.message || '正在执行…'], '运行 ' + run.run_id) : null,
        facts([
          ['DEM', String(d.demText || '').split('\n').filter(Boolean).length + ' 个文件'],
          ['桥位', String(d.bridgesText || '').split('\n').filter(Boolean).length - 1 + ' 个'],
          ['坐标系', d.crs || '沿用 DEM'],
          ['重现期 / 历时', d.periods + ' 年 / ' + d.durations + ' min'],
          ['CN', d.cn + '（' + d.cnSource + '）'],
          ['时间窗', d.start + ' 起 ' + d.durationH + ' h，步长 ' + d.dtCompute + ' min'],
        ]),
      ] }),
      card({ title: '阶段看板', icon: icon('list'), children: stageBoard(ctx) }),
    );
  }

  function result(ctx) {
    const H = ctx.H;
    const r = H.results;
    const run = H.run;
    if (!run) return card({ children: empty({ icon: 'file', title: '还没有运行', hint: '完成一次运行后可在此查看报告与发布清单。', action: btn('前往执行', { icon: 'play', variant: 'primary', onClick: () => ctx.go('run') }) }) });
    if (!r) return card({ children: empty({ icon: 'clock', title: '本次运行尚未产出成果', hint: '成果由 S11–S15 生成；当前状态：' + FW.HYDRO_STATUS[run.status], action: btn('查看阶段看板', { icon: 'list', variant: 'primary', onClick: () => ctx.go('run') }) }) });
    const c = r.counts;
    const ev = { complete: '完整', peak_only: '仅峰值', failed: '失败', not_run: '未运行' };
    return h('div.stack',
      card({ title: '报告与发布', icon: icon('file'), children: [
        h('div.row',
          btn('预览报告 PDF', { icon: 'eye', variant: 'primary', onClick: () => FW.act.toast('已打开 report.pdf（原型演示）') }),
          btn('下载 PDF', { icon: 'download', onClick: () => FW.act.toast('已下载 report.pdf（原型演示）') }),
          btn('发布清单', { icon: 'list', onClick: () => FW.act.toast('已打开 release_manifest.json（原型演示）') })),
        h('p.faint', '报告、图件与发布清单由 S11–S15 生成，只有已完成的阶段才提供链接。'),
      ] }),
      card({ title: '成果概览', icon: icon('grid'), children: [
        h('div.row',
          chip('idle', '桥位 ' + c.bridges), chip('idle', '工况 ' + c.scenarios),
          chip(c.cases_complete === c.cases ? 'ok' : 'warn', '完整 ' + c.cases_complete),
          c.cases_peak_only ? chip('warn', '仅峰值 ' + c.cases_peak_only) : null,
          chip(c.review_items ? 'warn' : 'ok', '待核定 ' + c.review_items)),
        h('ul.checks', r.review.map((x) => h('li', chip('warn', '待核定'), h('b', x.id), h('span', x.detail)))),
        h('div.row', r.figures.map((f) => h('button.text-button', { type: 'button', onclick: () => FW.act.toast('已打开图件「' + f.title + '」（原型演示）') }, icon('eye', 13), f.title))),
      ] }),
      card({ title: '模型参数与采用依据', icon: icon('sliders'), body: 'flush', children: table({
        columns: [
          { key: 'bridge_id', header: '桥位', sticky: true, render: (x) => h('b', x.bridge_id) },
          { key: 'hms_name', header: 'HMS 元素', render: (x) => h('span.mono', x.hms_name) },
          { key: 'area', header: '送入 HMS 面积', unit: 'km²', numeric: true, render: (x) => qty(x.area, 3) },
          { key: 'cn', header: 'CN', numeric: true },
          { key: 'ia', header: 'Ia', unit: 'mm', numeric: true },
          { key: 'imp', header: '不透水', unit: '%', numeric: true },
          { key: 'lag', header: 'Lag', unit: 'min', numeric: true },
          { key: 'prf', header: 'PRF', numeric: true },
          { key: 'baseflow', header: '基流', render: (x) => (x.baseflow === 'none' ? '无' : x.baseflow) },
          { key: 'path', header: '最长流路', unit: 'm', numeric: true },
          { key: 'path_status', header: '流路状态', render: (x) => chip(x.path_status === 'ok' ? 'ok' : 'warn', x.path_status === 'ok' ? '正常' : '存疑') },
          { key: 'source', header: '参数来源', render: (x) => chip('info', x.source === 'user_input' ? '用户输入' : 'GIS 推导') },
          { key: 'review', header: '复核', render: (x) => chip(x.review === 'checked' ? 'ok' : 'warn', x.review === 'checked' ? '已复核' : '待复核') },
        ],
        rows: r.params, rowKey: (x) => x.bridge_id,
      }) }),
      card({ title: '逐工况统计', icon: icon('table'), body: 'flush', children: table({
        columns: [
          { key: 'scenario_id', header: '工况', render: (x) => h('span.mono', x.scenario_id) },
          { key: 'bridge_id', header: '桥位' },
          { key: 'T', header: 'T', unit: '年', numeric: true },
          { key: 'D', header: '历时', unit: 'min', numeric: true },
          { key: 'Q', header: '洪峰', unit: 'm³/s', numeric: true, render: (x) => qty(x.Q, 2) },
          { key: 'tp', header: '峰时', unit: 'min', numeric: true },
          { key: 'V', header: '洪量', unit: 'm³', numeric: true, render: (x) => qty(x.V, 0) },
          { key: 'dev', header: 'V 偏差', unit: '%', numeric: true, render: (x) => qty(x.dev, 1) },
          { key: 'evidence', header: '证据', render: (x) => chip(x.evidence === 'complete' ? 'ok' : 'warn', ev[x.evidence]) },
        ],
        rows: r.statistics, rowKey: (x) => x.scenario_id,
      }) }),
      h('div.form-grid',
        card({ title: '已测试历时包络', icon: icon('activity'), body: 'flush', children: table({
          columns: [
            { key: 'bridge_id', header: '桥位', render: (x) => h('b', x.bridge_id) },
            { key: 'T', header: 'T', unit: '年', numeric: true },
            { key: 'tested', header: '已测试历时', unit: 'min' },
            { key: 'Q', header: '包络洪峰', unit: 'm³/s', numeric: true, render: (x) => qty(x.Q, 2) },
            { key: 'D', header: '控制历时候选', unit: 'min', numeric: true },
            { key: 'note', header: '说明', render: (x) => h('span.muted', x.note) },
          ],
          rows: r.envelopes, rowKey: (x) => x.bridge_id + x.T,
        }) }),
        card({ title: '面积三列审计', icon: icon('ruler'), body: 'flush', children: table({
          columns: [
            { key: 'bridge_id', header: '桥位', render: (x) => h('b', x.bridge_id) },
            { key: 'gis', header: 'GIS 几何面积', unit: 'km²', numeric: true, render: (x) => qty(x.gis, 3) },
            { key: 'hms', header: '送入 HMS 面积', unit: 'km²', numeric: true, render: (x) => qty(x.hms, 3) },
            { key: 'diag', header: '诊断面积', unit: 'km²', numeric: true, render: (x) => qty(x.diag, 3) },
            { key: 'dev1', header: 'HMS−GIS', unit: '%', numeric: true, render: (x) => qty(x.dev1, 1) },
            { key: 'dev2', header: '诊断−HMS', unit: '%', numeric: true, render: (x) => qty(x.dev2, 1) },
          ],
          rows: r.areaAudit, rowKey: (x) => x.scenario_id,
        }) })),
      card({ title: '人工闸门与说明', icon: icon('shield'), children: [
        h('ul.checks', r.gates.map((g) => h('li', chip('warn', '人工'), h('b', g.item), h('span', g.detail)))),
        h('ul', r.notes.map((n) => h('li.muted', n))),
      ] }),
    );
  }

  FW.hydroRender = { input, run: runPage, result };

  /* --- 模块清单：桥涵水文 ------------------------------------------------
   * 只声明自己的阶段、状态与内容；外壳、问题清单、运行中心都由 app.js 提供。 */

  const hydro = FW.MODULES.hydro;
  hydro.selectKey = () => null;
  hydro.render = (stageId, ctx) => FW.hydroRender[stageId](ctx);
  hydro.status = (stageId, ctx) => {
    const H = ctx.H;
    if (stageId === 'input') {
      const v = FW.hydroValidate(H);
      return { status: v.issues.some((i) => i.sev === 'block') ? 'block' : v.issues.length ? 'warn' : 'ok', issues: v.issues };
    }
    const run = H.run;
    if (stageId === 'run') {
      if (!run) return { status: 'idle', issues: [] };
      return { status: run.status === 'running' ? 'run' : run.status === 'complete' ? 'ok' : 'warn', issues: [] };
    }
    return { status: H.results ? 'ok' : 'idle', issues: [] };
  };
  hydro.issues = (ctx) => FW.hydroValidate(ctx.H).issues.map((i) => ({ stage: 'input', sev: i.sev, title: i.title, detail: '', fk: i.fk }));
  hydro.tree = () => [];
  hydro.treeActions = () => [];
  hydro.selectItem = () => {};
  hydro.locate = () => ({ stage: 'input', item: null });
  hydro.topFields = (ctx) => {
    const H = ctx.H;
    return [h('label.top-field', h('span.lbl', '水文项目'),
      h('select', { 'data-fk': 'top|hydro', 'aria-label': '当前水文项目', onchange: (e) => FW.act.ui(() => { H.projectId = e.target.value; }) },
        H.projects.map((p) => h('option', { value: p.id, selected: p.id === H.projectId }, p.name))))];
  };
  hydro.headActions = () => [chip('info', '扩展模块 · 原型演示')];
  hydro.runCards = (ctx) => {
    const hr = ctx.H.run;
    if (!hr) return [];
    const done = hr.stages.filter((s) => s.status === 'complete' || s.status === 'reused').length;
    const cur = hr.stages.find((s) => s.status === 'running') || hr.stages.find((s) => s.status === 'needs_review');
    return [h('div.run-card',
      h('div.t', icon('waves', 15), h('span.grow', '水文分析 · ' + hr.project), chip(hr.status === 'running' ? 'info' : hr.status === 'complete' ? 'ok' : 'warn', FW.HYDRO_STATUS[hr.status])),
      bar(done / hr.stages.length, hr.status === 'complete' ? 'ok' : ''),
      h('div.muted', cur ? cur.title + ' · ' + (FW.HYDRO_STATUS[cur.status] || '') : hr.message || ''),
      h('div.row',
        btn('打开', { size: 'small', icon: 'eye', onClick: () => { FW.act.ui(() => { FW.state.ui.runCenter = false; }); FW.act.switchModule('hydro'); FW.act.go('run'); } }),
        hr.status === 'running' ? btn('停止', { size: 'small', icon: 'square', variant: 'danger', onClick: () => FW.act.hydro('cancel') }) : null))];
  };
  hydro.activeRuns = (ctx) => (ctx.H.run && ctx.H.run.status === 'running' ? 1 : 0);
  hydro.tick = () => {
    const H = FW.state.hydro;
    const changed = FW.hydroTick(H);
    if (changed && H.run) {
      if (H.run.status === 'needs_review') FW.act.toast(H.run.message);
      if (H.run.status === 'complete') FW.act.toast('水文分析完成，成果与报告已生成');
    }
    return changed;
  };
})();

/* 外壳与交互逻辑：顶栏、阶段树、主区、问题清单、运行中心、对话框、路由与快捷键。
 *
 * 外壳只认模块清单（FW.MODULES）里的钩子：render / status / issues / tree /
 * topFields / headActions / runCards / tick。新增功能模块不需要改这个文件。
 *
 * 所有会改变项目数据的操作都走 act.mutate（可撤销、记脏），只改界面状态的走 act.ui。
 */
(function () {
  'use strict';
  const FW = window.FW;
  const D = FW.dom;
  const { h, icon, chip, btn, seg, empty, bar, facts } = D;

  FW.RUN_LABEL = { running: '运行中', complete: '已完成', failed: '失败', interrupted: '已中断', needs_review: '待核定' };
  FW.RUN_VERDICT = { running: 'info', complete: 'ok', failed: 'fail', interrupted: 'warn', needs_review: 'warn' };

  const S = (FW.state = {
    module: 'model',
    stage: 'project',
    projectId: 'demo',
    project: FW.designerProject(),
    baseline: null,
    saved: null,
    dirty: 0,
    history: [],
    future: [],
    lastKey: null,
    lastTime: 0,
    ui: {
      issuesOpen: window.innerWidth >= 1500,
      issuesFilter: 'all',
      railOpen: false,
      runCenter: false,
      dialog: null,
      flashFk: null,
      canvasW: null,
      sel: { section: 'S1', sub: 'P1', seat: null, load: 'SDL' },
      canvas: { dims: true, centroid: true, superView: 'elevation', subView: 'front', bearingView: 'elevation' },
      draft: {},
      comboFamily: '全部',
      comboQuery: '',
      connection: { connected: false, message: '尚未测试连接', url: '', key: '' },
      modelRuns: [],
    },
    hydro: FW.hydroInitial(),
  });
  S.baseline = JSON.stringify(S.project);
  S.saved = JSON.stringify(S.project);

  const now = () => new Date().toLocaleTimeString('zh-CN', { hour12: false });
  /** 撤销回保存点时，脏标记应归零。 */
  function syncDirty() {
    if (JSON.stringify(S.project) === S.saved) S.dirty = 0;
    else if (!S.dirty) S.dirty = 1;
  }
  const SLICE = { project: ['meta'], sections: ['sections'], super: ['super'], subs: ['subs'], bearings: ['bearings'], loads: ['loads'], combos: ['combos'] };

  /* --- 焦点保持 --------------------------------------------------------- */

  function captureFocus() {
    const a = document.activeElement;
    if (!a || !a.dataset || !a.dataset.fk) return null;
    let ss = null;
    let se = null;
    try { ss = a.selectionStart; se = a.selectionEnd; } catch (e) { /* number/select 不支持 */ }
    return { fk: a.dataset.fk, ss, se };
  }

  function restoreFocus(f) {
    if (!f) return;
    const el = document.querySelector('[data-fk="' + CSS.escape(f.fk) + '"]');
    if (!el) return;
    el.focus({ preventScroll: true });
    try { if (f.ss !== null && el.setSelectionRange) el.setSelectionRange(f.ss, f.se); } catch (e) { /* ignore */ }
  }

  function flashField(fk) {
    const el = document.querySelector('[data-fk="' + CSS.escape(fk) + '"]');
    if (!el) return;
    const box = el.closest('.field') || el;
    box.classList.add('flash');
    el.scrollIntoView({ block: 'center', behavior: 'smooth' });
    if (el.focus) el.focus({ preventScroll: true });
  }

  /* --- 动作 ------------------------------------------------------------- */

  const act = (FW.act = {
    render,

    /** 改项目数据：入撤销栈、记脏、派生后重绘。同一字段连续输入合并为一步。 */
    mutate(fn, key) {
      const t = Date.now();
      if (!(key && key === S.lastKey && t - S.lastTime < 1500)) {
        S.history.push(JSON.stringify(S.project));
        if (S.history.length > 100) S.history.shift();
        S.future.length = 0;
        S.dirty += 1;
      }
      S.lastKey = key || null;
      S.lastTime = t;
      fn();
      if (S.project.results) S.project.results.stale = true;
      render();
    },

    /** 只改界面状态。 */
    ui(fn) {
      fn();
      render();
    },

    hydroMutate(fn, value) {
      fn(value);
      S.hydro.saved = false;
      render();
    },

    go(stage, item) {
      const mod = FW.MODULES[S.module];
      S.stage = stage;
      S.ui.railOpen = false;
      const key = item && mod.selectKey ? mod.selectKey(stage) : null;
      if (key) S.ui.sel[key] = item;
      const want = '#/' + S.module + '/' + stage;
      if (location.hash === want) { render(); scrollTop(); } else location.hash = want;
    },

    select(key, id) {
      S.ui.sel[key] = id;
      render();
    },

    switchModule(v) {
      S.module = v;
      S.stage = FW.MODULES[v].stages[0].id;
      S.ui.railOpen = false;
      S.ui.issuesFilter = 'all';
      location.hash = '#/' + v + '/' + S.stage;
      render();
      scrollTop();
    },

    switchProject(id) {
      if (S.dirty) {
        S.ui.dialog = { kind: 'switch', id };
        render();
        return;
      }
      act.loadProject(id);
    },

    loadProject(id) {
      S.projectId = id;
      S.project = id === 'v4' ? FW.v4Project() : FW.designerProject();
      S.baseline = JSON.stringify(S.project);
      S.saved = JSON.stringify(S.project);
      S.dirty = 0;
      S.history.length = 0;
      S.future.length = 0;
      S.ui.sel = { section: (S.project.sections[0] || {}).id || null, sub: (S.project.subs[1] || S.project.subs[0] || {}).id || null, seat: null, load: 'SDL' };
      S.ui.dialog = null;
      act.go('project');
      act.toast('已打开项目：' + S.project.meta.name);
    },

    save() {
      S.saved = JSON.stringify(S.project);
      S.dirty = 0;
      render();
      act.toast('已保存（原型不落盘）');
    },

    confirmRevert() {
      S.ui.dialog = { kind: 'revert' };
      render();
    },

    undo() {
      if (!S.history.length) return act.toast('没有可撤销的操作');
      S.future.push(JSON.stringify(S.project));
      S.project = JSON.parse(S.history.pop());
      S.dirty = Math.max(1, S.dirty - 1);
      S.lastKey = null;
      syncDirty();
      render();
    },

    redo() {
      if (!S.future.length) return act.toast('没有可重做的操作');
      S.history.push(JSON.stringify(S.project));
      S.project = JSON.parse(S.future.pop());
      S.dirty += 1;
      S.lastKey = null;
      syncDirty();
      render();
    },

    differs(stage) {
      if (!S.baseline || !SLICE[stage]) return false;
      const b = JSON.parse(S.baseline);
      return JSON.stringify(SLICE[stage].map((k) => S.project[k])) !== JSON.stringify(SLICE[stage].map((k) => b[k]));
    },

    restoreStage(stage) {
      act.mutate(() => {
        const b = JSON.parse(S.baseline);
        SLICE[stage].forEach((k) => { S.project[k] = b[k]; });
      }, 'restore-' + stage);
      act.toast('已恢复为导入值');
    },

    openImport(id) {
      S.ui.dialog = { kind: 'import', chosen: id || 'designer' };
      render();
    },

    doImport(id) {
      const src = FW.IMPORT_SOURCES.find((s) => s.id === id);
      act.loadProject(id === 'v4' ? 'v4' : 'demo');
      act.toast('已导入并预填：' + (src ? src.name : id));
    },

    newBlank() {
      S.ui.dialog = { kind: 'blank' };
      render();
    },

    doBlank() {
      S.projectId = 'blank';
      S.project = FW.blankProject();
      S.baseline = null;
      S.saved = JSON.stringify(S.project);
      S.dirty = 0;
      S.history.length = 0;
      S.future.length = 0;
      S.ui.sel = { section: null, sub: null, seat: null, load: 'SW' };
      S.ui.dialog = null;
      act.go('project');
      act.toast('已新建空白项目');
    },

    /* 截面 */
    addSection(tplId) {
      act.mutate(() => {
        const n = S.project.sections.length + 1;
        let id = 'S' + n;
        while (S.project.sections.some((s) => s.id === id)) id += 'x';
        S.project.sections.push({ id, name: '新截面 ' + n, kind: 'template', tpl: tplId, params: FW.defaultParams(tplId), material: 'C50', source: 'template' });
        S.ui.sel.section = id;
      }, 'addSection');
      act.go('sections', S.ui.sel.section);
    },

    dupSection(id) {
      act.mutate(() => {
        const src = S.project.sections.find((s) => s.id === id);
        const copy = JSON.parse(JSON.stringify(src));
        let nid = id + 'c';
        while (S.project.sections.some((s) => s.id === nid)) nid += 'x';
        copy.id = nid;
        copy.name = (src.name || '截面') + ' 副本';
        copy.source = 'manual';
        S.project.sections.push(copy);
        S.ui.sel.section = nid;
      }, 'dupSection');
    },

    delSection(id) {
      act.mutate(() => {
        S.project.sections = S.project.sections.filter((s) => s.id !== id);
        S.ui.sel.section = (S.project.sections[0] || {}).id || null;
      }, 'delSection');
      act.toast('已删除截面');
    },

    /* 上部结构 */
    setSuperType(id) {
      const p = S.project;
      const sp = p.super;
      const t = FW.structType(id);
      sp.type = id;
      sp.source = 'manual';
      if (t.girders > 1) {
        sp.girders = t.girders;
        if (!(sp.spacing > 0)) sp.spacing = t.tpl === 'tbeam' ? 2.4 : 1.25;
      } else sp.girders = 1;
      const upper = p.sections.filter((s) => s.kind === 'polygon' || ['box1', 'box2', 'tbeam', 'hollow'].includes(s.tpl));
      const ok = (sid) => upper.some((s) => s.id === sid);
      if (!ok(sp.midSection)) sp.midSection = upper.length ? upper[0].id : '';
      if (!ok(sp.rootSection)) sp.rootSection = upper.length ? upper[0].id : '';
      const H = (sid) => {
        const s = p.sections.find((x) => x.id === sid);
        return s && s.kind === 'template' ? Number(s.params.H) : NaN;
      };
      if (H(sp.midSection) > 0) sp.midH = H(sp.midSection);
      if (t.system === 'continuous' && H(sp.rootSection) > 0) sp.rootH = H(sp.rootSection);
      if (t.system === 'simple') sp.rootH = sp.midH;
    },

    /* 支座 */
    perSeat() {
      act.mutate(() => { S.project.bearings.mode = 'per-seat'; S.project.bearings.source = 'manual'; }, 'perSeat');
      act.toast('已改为逐座选型（可撤销）');
    },

    preset(kind) {
      act.mutate(() => {
        const p = S.project;
        const br = FW.buildBridge(p);
        const b = p.bearings;
        b.mode = 'per-seat';
        b.source = 'manual';
        const fixedAt = (j) => (kind === 'continuous' ? j === Math.floor(br.n / 2) : j % 2 === 0);
        br.seats.forEach((seat) => {
          const fam = fixedAt(Number(seat.sub.slice(1))) ? 'FIXED' : 'GUIDED';
          const def = FW.bearingFamily(fam).def;
          const cur = b.bySeat[seat.key] || b.unified;
          b.bySeat[seat.key] = { family: fam, area: cur.area > 0 ? cur.area : def.area, t: cur.t > 0 ? cur.t : def.t, G: cur.G > 0 ? cur.G : def.G, E: cur.E > 0 ? cur.E : def.E };
        });
      }, 'preset');
      act.toast((kind === 'continuous' ? '已套用连续梁常用布置：中间墩固定，其余导向' : '已套用简支梁常用布置：隔墩固定') + '（可撤销）');
    },

    /* 写入与求解 */
    confirmWrite() {
      const d = FW.derive(S.project);
      if (!S.ui.connection.connected) return act.openConn();
      if (d.issues.some((i) => i.sev === 'block')) return act.openIssues();
      S.ui.dialog = { kind: 'write' };
      render();
    },

    startWrite() {
      const d = FW.derive(S.project);
      const run = {
        id: 'm-' + Math.random().toString(36).slice(2, 8), module: 'model', title: '写入 MIDAS · ' + S.project.meta.name,
        status: 'running', at: now(), ended: null,
        steps: d.plan.map((r) => ({ label: r.table + ' · ' + r.label, count: r.count, status: 'pending' })),
      };
      S.ui.modelRuns.push(run);
      S.ui.dialog = null;
      render();
      act.toast('已开始写入 Civil NX，共 ' + run.steps.length + ' 个请求');
    },

    cancelRun(run) {
      if (run.status !== 'running') return;
      run.steps.forEach((s) => { if (s.status === 'running') s.status = 'failed'; });
      run.status = 'interrupted';
      run.ended = now();
      render();
      act.toast('已停止本次运行；Civil NX 中的模型可能只写入了一部分');
    },

    currentRun() {
      const list = S.ui.modelRuns;
      return list.length ? list[list.length - 1] : null;
    },

    runView(run) {
      const done = run.steps.filter((s) => s.status === 'done').length;
      const ic = (st) => (st === 'running' ? h('span.spin') : st === 'done' ? icon('check', 13) : st === 'failed' ? icon('error', 13) : icon('dot', 12));
      return h('div.stack.tight',
        h('div.row.between', chip(FW.RUN_VERDICT[run.status], FW.RUN_LABEL[run.status]), h('span.faint', run.at + (run.ended ? ' → ' + run.ended : ''))),
        bar(done / run.steps.length, run.status === 'complete' ? 'ok' : run.status === 'interrupted' || run.status === 'failed' ? 'fail' : ''),
        h('div.steps', run.steps.map((s) => h('div.step.' + (s.status === 'running' ? 'running' : s.status), h('span.ic', ic(s.status)), h('span.grow', s.label), s.count ? h('span.faint', s.count + ' 条') : null))),
        run.status === 'running' ? h('div.row', btn('停止', { icon: 'square', variant: 'danger', size: 'small', onClick: () => act.cancelRun(run) })) : null,
        run.status === 'interrupted' ? notice('warn', ['运行被中断：Civil NX 中的模型可能只写入了一部分，重新写入前请打开空白文档。']) : null);
    },

    runCard(run) {
      return h('div.run-card',
        h('div.t', icon('send', 15), h('span.grow', run.title), chip(FW.RUN_VERDICT[run.status], FW.RUN_LABEL[run.status])),
        act.runView(run),
        h('div.row', btn('打开', { size: 'small', icon: 'eye', onClick: () => { act.ui(() => { S.ui.runCenter = false; }); act.switchModule('model'); act.go('write'); } })));
    },

    openConn() {
      S.ui.dialog = { kind: 'conn' };
      render();
    },

    openIssues() {
      S.ui.issuesOpen = true;
      S.ui.issuesFilter = 'block';
      render();
    },

    /** 从问题清单跳到出处的字段（只导航，不改数据）。 */
    locate(issue) {
      const mod = FW.MODULES[S.module];
      const target = mod.locate(issue);
      if (issue.fk) S.ui.flashFk = issue.fk;
      act.go(target.stage, target.item);
      if (issue.fk && S.ui.flashFk) {
        const fk = S.ui.flashFk;
        S.ui.flashFk = null;
        flashField(fk);
      }
    },

    /** 问题条目上的一键动作（只在用户点该按钮时执行）。 */
    fix(issue) {
      const a = issue.fix && issue.fix.action;
      if (a === 'perSeat') act.perSeat();
      else if (a === 'preset') act.preset('continuous');
      else if (a === 'goWrite') act.go('write');
    },

    /* 水文 */
    hydro(action, arg) {
      const H = S.hydro;
      if (action === 'start') {
        const v = FW.hydroValidate(H);
        if (v.issues.some((i) => i.sev === 'block')) return act.toast('输入还有阻塞项，请先修正');
        FW.hydroStart(H);
      } else if (action === 'resume') FW.hydroResume(H);
      else if (action === 'cancel') FW.hydroCancel(H);
      else if (action === 'rerun') FW.hydroRerun(H, arg);
      else if (action === 'ack') { FW.hydroAck(H, arg, H.note.trim()); H.note = ''; }
      render();
    },

    saveHydro() {
      const H = S.hydro;
      const v = FW.hydroValidate(H);
      if (v.issues.some((i) => i.sev === 'block')) return act.toast('输入还有阻塞项，请先修正');
      H.saved = true;
      const row = H.projects.find((p) => p.id === H.projectId);
      if (row) { row.name = H.draft.name || H.projectId; row.updated = now(); }
      render();
      act.toast('水文项目已保存');
      act.go('run');
    },

    takeBridgeCoords() {
      const br = FW.buildBridge(S.project);
      if (!br.n) return act.toast('建模项目还没有跨径布置');
      const rows = ['bridge_id,x,y,crs,active,outlet_role'];
      br.spans.forEach((s, i) => {
        rows.push('B' + (i + 1) + ',' + (500000 + br.xs[i] + s / 2).toFixed(1) + ',4800000,EPSG:32633,1,' + (i === 0 ? 'main' : 'tributary'));
      });
      act.hydroMutate(() => { S.hydro.draft.bridgesText = rows.join('\n'); S.hydro.draft.bridgesFile = ''; });
      act.toast('已取 ' + br.n + ' 个跨中坐标（原型演示：坐标为示意值）');
    },

    /* 对话框与提示 */
    closeDialog() {
      S.ui.dialog = null;
      render();
    },

    toast(message) {
      const box = document.getElementById('toasts');
      const el = h('div.toast', { role: 'status' }, icon('info', 15), h('span', message));
      box.append(el);
      setTimeout(() => el.remove(), 3200);
    },
  });

  function notice(tone, items, title) {
    return D.notice(tone, items, title);
  }

  /* --- 渲染 ------------------------------------------------------------- */

  function scrollTop() {
    const body = document.getElementById('stage-body');
    if (body) body.scrollTop = 0;
  }

  function makeCtx(d) {
    return {
      p: S.project, d, ui: S.ui, sel: S.ui.sel, errors: d.errors, H: S.hydro, baseline: S.baseline,
      canvasW: S.ui.canvasW || 720,
      set: (fn, value, fk) => act.mutate(() => fn(value), fk),
      go: act.go, select: act.select,
    };
  }

  function statusIcon(status, own) {
    const map = { ok: ['ok', 'check'], warn: ['warn', 'alert'], block: ['fail', 'error'], idle: ['idle', 'dot'], run: ['info', null] };
    const [cls, ic] = map[status] || map.idle;
    const n = own ? own.length : 0;
    return h('span.st', n ? h('span', n) : null, h('span.st-ic.' + cls, ic ? icon(ic, 13) : h('span.spin')));
  }

  function treeFor(ctx, mod, st) {
    const items = mod.tree(st.id, ctx) || [];
    const actions = mod.treeActions(st.id, ctx) || [];
    if (!items.length && !actions.length) return null;
    return h('div.tree',
      items.map((it) => h('button', { type: 'button', 'aria-selected': String(!!it.selected), onclick: () => { mod.selectItem(st.id, it, ctx); render(); } },
        h('span.dot.' + (it.dot || 'idle')), h('span.name', it.name))),
      actions.map((a) => h('button.add', { type: 'button', onclick: a.onClick }, icon(a.icon || 'plus', 12), h('span', a.label))));
  }

  function rail(ctx, mod) {
    const issues = mod.issues(ctx);
    const brand = h('div.brand',
      D.svg('<svg xmlns="http://www.w3.org/2000/svg" width="40" height="26" viewBox="0 0 88 48" aria-hidden="true"><g stroke="currentColor" fill="none" stroke-linecap="round" stroke-linejoin="round"><path stroke-width="3" d="M3 35H85M33 39V7L37 3v36M55 39V17l3-3v25"/><path stroke-width="1.5" d="M4 34L33 9 14 34l19-21-11 21 11-18-5 18M37 9l18 25M37 14l13 20M37 20l7 14M58 18l25 16-25-12 16 12-16-8 8 8"/></g></svg>'),
      h('div', h('strong', '方案迈大师'), h('small', 'F A M I D A S')));
    const scroll = h('div.rail-scroll',
      h('div.rail-module', h('span', mod.title), h('span', issues.length + ' 项问题')),
      mod.stages.map((st, i) => {
        const own = mod.status(st.id, ctx);
        return h('div',
          h('button.stage-btn', { type: 'button', 'aria-current': S.stage === st.id ? 'page' : null, onclick: () => act.go(st.id) },
            h('span.no', i + 1), h('span.grow', st.title), statusIcon(own.status, own.issues)),
          S.stage === st.id ? treeFor(ctx, mod, st) : null);
      }));
    return h('aside.rail' + (S.ui.railOpen ? '.open' : ''), brand, scroll,
      h('div.rail-foot', '布局原型 · 演示数据', h('br'), '不连接后端，不改动现有程序'));
  }

  function countBy(items) {
    const counts = { block: 0, assume: 0, todo: 0 };
    items.forEach((i) => { counts[i.sev] = (counts[i.sev] || 0) + 1; });
    return counts;
  }

  function topbar(ctx, mod) {
    const ui = S.ui;
    const counts = countBy(mod.issues(ctx));
    const active = Object.values(FW.MODULES).reduce((a, m) => a + m.activeRuns(ctx), 0);
    const conn = ui.connection;
    return h('header.topbar',
      h('button.menu-btn.top-btn', { type: 'button', 'aria-label': '展开导航', onclick: () => act.ui(() => { ui.railOpen = !ui.railOpen; }) }, icon('menu')),
      seg(S.module, Object.values(FW.MODULES).map((m) => ({ value: m.id, label: m.title, icon: m.icon })), act.switchModule),
      mod.topFields(ctx),
      h('span.top-spacer'),
      h('button.top-btn', { type: 'button', 'aria-expanded': String(ui.runCenter), onclick: () => act.ui(() => { ui.runCenter = !ui.runCenter; }) },
        icon('activity'), h('span.txt', '运行中心'), active ? h('span.badge', active) : null),
      h('button.top-btn', { type: 'button', 'aria-expanded': String(ui.issuesOpen), onclick: () => act.ui(() => { ui.issuesOpen = !ui.issuesOpen; }) },
        icon('panel'), h('span.txt', '问题'),
        counts.block ? h('span.n.fail', icon('error', 12), counts.block) : null,
        counts.assume ? h('span.n.warn', icon('alert', 12), counts.assume) : null,
        counts.todo ? h('span.n.idle', icon('info', 12), counts.todo) : null,
        !counts.block && !counts.assume && !counts.todo ? h('span.n.idle', '0') : null),
      h('button.top-btn.conn' + (conn.connected ? '.live' : ''), { type: 'button', onclick: act.openConn },
        h('i'), h('span.txt', conn.connected ? 'MIDAS 已连接' : 'MIDAS 未连接')));
  }

  function main(ctx, mod) {
    const st = mod.stages.find((s) => s.id === S.stage) || mod.stages[0];
    const idx = mod.stages.indexOf(st);
    const prev = mod.stages[idx - 1];
    const next = mod.stages[idx + 1];
    const dotClass = (s) => {
      if (s.id === st.id) return 'cur';
      const v = mod.status(s.id, ctx).status;
      return v === 'ok' ? 'done' : v === 'warn' ? 'warn' : v === 'block' ? 'block' : '';
    };
    return h('main.main',
      h('div.stage-head',
        h('div', h('h1', st.title), h('p', st.hint)),
        h('div.head-actions', mod.headActions(ctx))),
      h('div.stage-body', { id: 'stage-body' }, mod.render(st.id, ctx)),
      h('div.step-bar',
        btn('上一步', { icon: 'arrowL', disabled: !prev, onClick: () => prev && act.go(prev.id) }),
        h('div.mid', h('div.dots', mod.stages.map((s) => h('i', { class: dotClass(s) || null }))), h('span', '步骤 ' + (idx + 1) + ' / ' + mod.stages.length + ' · ' + st.title)),
        next ? btn('下一步：' + next.title, { icon: 'arrowR', variant: 'primary', onClick: () => act.go(next.id) }) : h('span', { style: { width: '1px' } })));
  }

  function issueRow(ctx, mod, i) {
    const st = mod.stages.find((s) => s.id === i.stage);
    const sev = FW.SEV[i.sev];
    return h('div.issue.' + i.sev,
      h('button.issue-main', { type: 'button', onclick: () => act.locate(i) },
        h('span.t', icon(sev.icon, 14), h('span', i.title)),
        i.detail ? h('span.d', i.detail) : null),
      h('div.issue-foot',
        h('span.m', sev.label + (st ? ' · ' + st.title : '')),
        i.fix ? h('button.text-button', { type: 'button', onclick: () => act.fix(i) }, i.fix.label) : null));
  }

  function issuesPanel(ctx, mod) {
    const ui = S.ui;
    const all = mod.issues(ctx);
    const counts = countBy(all);
    const order = { block: 0, assume: 1, todo: 2 };
    const list = all.filter((i) => ui.issuesFilter === 'all' || i.sev === ui.issuesFilter).slice().sort((a, b) => order[a.sev] - order[b.sev]);
    const filters = [['all', '全部', all.length], ['block', '阻塞', counts.block], ['assume', '假设', counts.assume], ['todo', '待补', counts.todo]];
    return h('aside.issues' + (ui.issuesOpen ? '' : '.closed'),
      h('div.issues-head',
        h('div.row', h('h2', icon('alert'), '问题清单'),
          h('button.btn.ghost.small', { type: 'button', 'aria-label': '收起问题清单', onclick: () => act.ui(() => { ui.issuesOpen = false; }) }, icon('x', 14))),
        h('div.row', filters.map(([k, label, n]) => btn(label + ' ' + n, { size: 'small', variant: ui.issuesFilter === k ? 'primary' : undefined, onClick: () => act.ui(() => { ui.issuesFilter = k; }) })))),
      h('div.issues-list', list.length ? list.map((i) => issueRow(ctx, mod, i)) : h('p.muted', '没有这类问题。')),
      h('div.issues-foot', '阻塞项只挡「写入 MIDAS / 求解」，不挡浏览与跳转。点击条目跳到出处的字段；一键动作只在点按钮时执行。'));
  }

  function dialogShell(title, body, footer, wide) {
    return h('div.scrim', { onclick: (e) => { if (e.target === e.currentTarget) act.closeDialog(); } },
      h('div.dialog' + (wide ? '.wide' : ''), { role: 'dialog', 'aria-modal': 'true', 'aria-label': title },
        h('header', h('h2', title), h('span.spacer'),
          h('button.btn.ghost.small', { type: 'button', 'aria-label': '关闭', onclick: act.closeDialog }, icon('x', 14))),
        h('div.body', body),
        h('footer', footer)));
  }

  function dialogView() {
    const dlg = S.ui.dialog;
    if (!dlg) return null;
    if (dlg.kind === 'import') {
      return dialogShell('导入预填', [
        h('p.muted', '导入只是预填：导入后每个环节都可以手工改，并可「恢复为导入值」。'),
        S.dirty ? notice('warn', ['当前有 ' + S.dirty + ' 处未保存的修改，导入会覆盖它们。']) : null,
        h('div.choice-grid', FW.IMPORT_SOURCES.map((s) =>
          h('button.choice', { type: 'button', 'aria-pressed': String(s.id === dlg.chosen), onclick: () => act.ui(() => { dlg.chosen = s.id; }) }, h('b', s.name), h('small', s.desc)))),
      ], [btn('取消', { onClick: act.closeDialog }), btn('导入并预填', { icon: 'upload', variant: 'primary', onClick: () => act.doImport(dlg.chosen) })]);
    }
    if (dlg.kind === 'blank') {
      return dialogShell('新建空白项目', [
        notice('warn', [S.dirty ? '当前有 ' + S.dirty + ' 处未保存的修改，新建会丢弃它们。' : '当前项目的数据会被替换。']),
        h('p.muted', '空白项目只有项目基本信息；截面、上部结构、下部结构、支座、荷载都要从头填。'),
      ], [btn('取消', { onClick: act.closeDialog }), btn('新建空白项目', { icon: 'plus', variant: 'primary', onClick: act.doBlank })]);
    }
    if (dlg.kind === 'switch') {
      return dialogShell('切换项目', [
        notice('warn', ['当前有 ' + S.dirty + ' 处未保存的修改，切换会丢弃它们。']),
      ], [btn('取消', { onClick: act.closeDialog }), btn('丢弃修改并切换', { variant: 'danger', onClick: () => act.loadProject(dlg.id) })]);
    }
    if (dlg.kind === 'revert') {
      return dialogShell('放弃修改', [
        notice('warn', ['将丢弃上次保存之后的 ' + S.dirty + ' 处修改，无法撤销。']),
      ], [btn('继续编辑', { onClick: act.closeDialog }), btn('放弃修改', { variant: 'danger', icon: 'undo', onClick: () => { S.project = JSON.parse(S.saved); S.dirty = 0; S.history.length = 0; S.future.length = 0; act.closeDialog(); act.toast('已恢复到上次保存的状态'); } })]);
    }
    if (dlg.kind === 'conn') {
      const c = S.ui.connection;
      return dialogShell('MIDAS 连接', [
        h('div.fields.one',
          h('div.field', h('label.field-label', h('span', 'Base URL')), h('input', { type: 'url', value: c.url, placeholder: '使用本机 Civil NX 设置，或输入地址', 'data-fk': 'conn|url', oninput: (e) => { c.url = e.target.value; } })),
          h('div.field', h('label.field-label', h('span', 'MAPI-Key')), h('input', { type: 'password', value: c.key, placeholder: '使用本机设置，或输入本次会话密钥', 'data-fk': 'conn|key', oninput: (e) => { c.key = e.target.value; } }))),
        h('p.faint', '手动输入的凭据仅保留在服务进程内存中。原型不会真正连接。'),
        notice(c.connected ? 'ok' : 'idle', [c.message]),
      ], [
        c.connected ? btn('断开', { onClick: () => { c.connected = false; c.message = '已断开'; act.closeDialog(); } }) : null,
        btn('测试连接', { icon: 'link', variant: 'primary', onClick: () => { c.connected = true; c.message = '已连接 Civil NX（原型模拟）'; act.closeDialog(); act.toast('MIDAS 已连接'); } }),
      ]);
    }
    if (dlg.kind === 'write') {
      const d = FW.derive(S.project);
      const total = d.plan.reduce((a, r) => a + r.count, 0);
      const assumes = d.issues.filter((i) => i.sev === 'assume');
      return dialogShell('确认写入 Civil NX', [
        facts([['目标', 'Civil NX · ' + S.ui.connection.message], ['请求', d.plan.length + ' 个请求 / ' + total + ' 条记录'], ['组合', d.included.length + ' 个'], ['假设', assumes.length + ' 条']]),
        assumes.length ? notice('warn', assumes.map((a) => a.title), '以下假设将随模型写入') : null,
        notice('info', ['写入会覆盖 Civil NX 当前文档的内容；请确认已保存原模型并打开空白文档。']),
      ], [btn('取消', { onClick: act.closeDialog }), btn('确认写入并求解', { icon: 'send', variant: 'primary', onClick: act.startWrite })]);
    }
    return null;
  }

  function runCenter(ctx) {
    const cards = Object.values(FW.MODULES).flatMap((m) => m.runCards(ctx));
    return h('div.drawer',
      h('div.drawer-head', h('h2', icon('activity'), '运行中心'), h('span.spacer'),
        h('button.btn.ghost.small', { type: 'button', 'aria-label': '关闭运行中心', onclick: () => act.ui(() => { S.ui.runCenter = false; }) }, icon('x', 14))),
      h('div.drawer-body', cards.length ? cards : empty({ icon: 'activity', title: '没有运行', hint: '写入求解与水文分析都在这里跟踪；切换页面不会中断。' })));
  }

  function render() {
    const root = document.getElementById('app');
    const focus = captureFocus();
    const d = FW.derive(S.project);
    const mod = FW.MODULES[S.module];
    if (!mod.stages.some((s) => s.id === S.stage)) S.stage = mod.stages[0].id;
    const ctx = makeCtx(d);
    root.replaceChildren(rail(ctx, mod), topbar(ctx, mod), main(ctx, mod), issuesPanel(ctx, mod));
    // 画布宽度实测一次：图形按实际宽度绘制，标注字号不随容器缩放。
    const bp = root.querySelector('.blueprint');
    if (bp && bp.clientWidth > 0 && Math.abs(bp.clientWidth - (S.ui.canvasW || 0)) > 2) {
      S.ui.canvasW = bp.clientWidth;
      render();
    }
    const overlay = [];
    const dlg = dialogView();
    if (dlg) overlay.push(dlg);
    if (S.ui.runCenter) overlay.push(runCenter(ctx));
    if (S.ui.railOpen && window.innerWidth <= 760) overlay.push(h('div.rail-scrim', { onclick: () => act.ui(() => { S.ui.railOpen = false; }) }));
    document.getElementById('overlay').replaceChildren.apply(document.getElementById('overlay'), overlay);
    restoreFocus(focus);
    if (S.ui.flashFk) {
      const fk = S.ui.flashFk;
      S.ui.flashFk = null;
      flashField(fk);
    }
  }

  /* --- 长任务：各模块自己推进，外壳只负责重绘 --------------------------- */

  function tick() {
    let changed = false;
    Object.values(FW.MODULES).forEach((m) => {
      if (m.tick && m.tick()) changed = true;
    });
    if (changed) render();
  }

  /* --- 路由与快捷键 ----------------------------------------------------- */

  function parseHash() {
    const m = /^#\/(\w+)\/(\w+)/.exec(location.hash || '');
    if (m && FW.MODULES[m[1]] && FW.MODULES[m[1]].stages.some((s) => s.id === m[2])) {
      S.module = m[1];
      S.stage = m[2];
    }
  }

  window.addEventListener('hashchange', () => {
    parseHash();
    render();
    scrollTop();
  });

  let resizeTimer = null;
  window.addEventListener('resize', () => {
    clearTimeout(resizeTimer);
    resizeTimer = setTimeout(() => { S.ui.canvasW = null; render(); }, 150);
  });

  window.addEventListener('keydown', (e) => {
    const tag = (e.target && e.target.tagName) || '';
    const typing = tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT';
    if (e.key === 'Escape') {
      if (S.ui.dialog) act.closeDialog();
      else if (S.ui.runCenter) act.ui(() => { S.ui.runCenter = false; });
      else if (S.ui.railOpen) act.ui(() => { S.ui.railOpen = false; });
      else if (S.ui.issuesOpen) act.ui(() => { S.ui.issuesOpen = false; });
      return;
    }
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 's') {
      e.preventDefault();
      if (S.module === 'model') act.save(); else act.saveHydro();
      return;
    }
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'z' && !typing) {
      e.preventDefault();
      if (e.shiftKey) act.redo(); else act.undo();
      return;
    }
    if (e.altKey && (e.key === 'ArrowDown' || e.key === 'ArrowUp')) {
      e.preventDefault();
      const stages = FW.MODULES[S.module].stages;
      const i = stages.findIndex((s) => s.id === S.stage);
      const j = e.key === 'ArrowDown' ? i + 1 : i - 1;
      if (stages[j]) act.go(stages[j].id);
    }
  });

  /* --- 启动 ------------------------------------------------------------- */

  parseHash();
  render();
  setInterval(tick, 280);
})();

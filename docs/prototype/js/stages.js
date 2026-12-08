/* 桥梁建模模块的九个阶段页面。每个页面只负责「怎么画、怎么改」，
 * 状态与问题由 model.js 派生，交互动作统一走 FW.act。 */
(function () {
  'use strict';
  const FW = window.FW;
  const D = FW.dom;
  const { h, icon, card, chip, notice, btn, tabs, seg, table, facts, metrics, empty, bar, blueprint, field, qty, display } = D;

  const SRC = { import: ['info', '导入'], manual: ['idle', '手工'], template: ['ok', '模板'], auto: ['idle', '自动'] };
  const srcChip = (s) => chip((SRC[s] || SRC.manual)[0], (SRC[s] || SRC.manual)[1]);

  /** 不触发重渲染的草稿输入（用于「添加一跨」这类临时输入框）。 */
  function draftInput(ctx, key, props) {
    return h('input', Object.assign({
      'data-fk': 'draft|' + key,
      value: ctx.ui.draft[key] || '',
      oninput: (e) => { ctx.ui.draft[key] = e.target.value; },
    }, props || {}));
  }

  function issueList(ctx, stage, prefix) {
    const list = ctx.d.issues.filter((i) => i.stage === stage && (!prefix || (i.fk && i.fk.startsWith(prefix))));
    if (!list.length) return notice('ok', ['本环节校验通过。']);
    return h('div.stack.tight', list.map((i) => notice(FW.SEV[i.sev].verdict, [i.detail], i.title)));
  }

  function restoreRow(ctx, stage) {
    if (!ctx.baseline || !FW.act.differs(stage)) return null;
    return h('div.row', btn('恢复为导入值', { icon: 'undo', size: 'small', onClick: () => FW.act.restoreStage(stage) }), h('span.faint', '本环节已偏离导入数据'));
  }

  /* --- ① 项目与数据 ----------------------------------------------------- */

  function project(ctx) {
    const { p, d } = ctx;
    const m = p.meta;
    const src = m.source;
    const total = Object.values(d.sources).reduce((a, b) => a + b, 0) || 1;
    const pct = (v) => ((v / total) * 100).toFixed(1) + '%';
    return h('div.form-grid',
      h('div.stack',
        card({ title: '项目基本信息', icon: icon('folder'), children: h('div.fields',
          field({ ctx, fk: 'project||meta.name', label: '项目名称', required: true, type: 'text', get: () => m.name, set: (v) => { m.name = v; } }),
          field({ ctx, fk: 'project||meta.standard', label: '设计规范', options: Object.keys(FW.STANDARDS).map((k) => ({ value: k, label: FW.STANDARDS[k].name })), get: () => m.standard, set: (v) => { m.standard = v; p.combos.factors = {}; p.combos.selected = {}; }, help: '切换规范会按新规范重新生成荷载组合' }),
          field({ ctx, fk: 'project||meta.unit', label: '单位制', options: [{ value: 'kN,m', label: 'kN · m' }, { value: 'N,mm', label: 'N · mm' }], get: () => m.unit, set: (v) => { m.unit = v; } }),
          field({ ctx, fk: 'project||meta.note', label: '备注', type: 'text', get: () => m.note, set: (v) => { m.note = v; } }),
        ) }),
        card({ title: '数据概览', icon: icon('grid'), children: [
          metrics([
            ['截面', p.sections.length], ['墩台', p.subs.length], ['支座', d.br.seats.length],
            ['启用工况', d.rows.filter((l) => l.enabled).length], ['写入组合', d.included.length],
          ]),
          h('h3.sub', '数据来源分布'),
          h('div.srcbar', h('i.import', { style: { width: pct(d.sources.import || 0) } }), h('i.manual', { style: { width: pct(d.sources.manual || 0) } }), h('i.template', { style: { width: pct(d.sources.template || 0) } })),
          h('div.legend',
            h('span', h('i', { style: { background: '#6f8fc4' } }), '导入 ' + (d.sources.import || 0)),
            h('span', h('i', { style: { background: '#164dd7' } }), '手工 ' + (d.sources.manual || 0)),
            h('span', h('i', { style: { background: '#58b08c' } }), '模板 ' + (d.sources.template || 0))),
        ] })),
      h('div.stack',
        card({ title: '数据来源', icon: icon('database'), hint: src ? src.format : '手工新建', children: [
          src
            ? facts([['来源', src.format], ['文件', h('span.mono', src.file)], ['指纹', h('span.mono', src.sha)], ['导入时间', src.at]])
            : h('p.muted', '当前项目没有导入来源，全部数据为手工输入。'),
          h('h3.sub', '导入预填（会覆盖当前数据）'),
          h('div.choice-grid.wide', FW.IMPORT_SOURCES.map((s) =>
            h('button.choice', { type: 'button', onclick: () => FW.act.openImport(s.id) }, h('b', s.name), h('small', s.desc)))),
          h('div.row', btn('新建空白项目', { icon: 'plus', onClick: () => FW.act.newBlank() })),
        ] }),
        card({ title: '版本与清理', icon: icon('clock'), children: [
          h('p.muted', '保存会生成版本快照；原型不落盘。删除项目在后端尚未生效，因此这里禁用。'),
          h('div.row',
            btn('另存为版本', { icon: 'copy', onClick: () => FW.act.toast('已另存为新版本（原型演示）') }),
            btn('删除项目', { icon: 'trash', variant: 'danger', disabled: true, title: '后端 DELETE 接口目前不生效' })),
        ] })),
    );
  }

  /* --- ② 截面 ----------------------------------------------------------- */

  const POLY_SAMPLE = '-3.0,0\n3.0,0\n3.0,1.2\n1.0,2.0\n-1.0,2.0\n-3.0,1.2';

  function sections(ctx) {
    const { p, d, sel, ui } = ctx;
    if (!p.sections.length) {
      return card({ title: '截面', children: empty({
        icon: 'section', title: '还没有截面',
        hint: '可以新建一个模板截面、粘贴坐标轮廓，或先导入工程目录预填。',
        action: h('div.row', btn('新建模板截面', { icon: 'plus', variant: 'primary', onClick: () => FW.act.addSection('box1') }), btn('导入预填…', { icon: 'upload', onClick: () => FW.act.openImport() })),
      }) });
    }
    const s = p.sections.find((x) => x.id === sel.section) || p.sections[0];
    const g = d.geo[s.id] || {};
    const tpl = FW.template(s.tpl);
    const base = 'sections|' + s.id + '|';
    const users = [];
    if (p.super.midSection === s.id) users.push('上部结构 · 跨中截面');
    if (p.super.rootSection === s.id) users.push('上部结构 · 支点截面');
    p.subs.forEach((x) => {
      if (x.colSection === s.id) users.push(x.name + ' · 墩柱');
      if (x.footSection === s.id) users.push(x.name + ' · 承台');
    });
    const svgMarkup = g.rings
      ? FW.geom.sectionSVG(g.rings, { dims: g.dims, props: g.props, name: s.name, showDims: ui.canvas.dims, showCentroid: ui.canvas.centroid, W: ctx.canvasW })
      : null;

    const definition = s.kind === 'polygon'
      ? [
        field({ ctx, fk: base + 'poly', label: '轮廓坐标', unit: 'm', rows: 9, wide: true, required: true,
          get: () => s.poly, set: (v) => { s.poly = v; s.source = 'manual'; },
          help: '每行一个点「y, z」；用一行 --- 分隔孔洞。首尾自动闭合。' }),
        h('div.row', btn('填入示例轮廓', { size: 'small', onClick: () => ctx.set(() => { s.poly = POLY_SAMPLE; s.source = 'manual'; }, null, base + 'poly') })),
      ]
      : [
        h('div.choice-grid', FW.TEMPLATES.map((t) =>
          h('button.choice', { type: 'button', 'aria-pressed': String(t.id === s.tpl), onclick: () => ctx.set(() => { s.tpl = t.id; s.params = FW.defaultParams(t.id); s.source = 'template'; }, null, base + 'tpl') },
            h('b', t.name), h('small', t.use + '结构')))),
        h('div.fields', (tpl ? tpl.params : []).map((def) =>
          field({ ctx, fk: base + 'params.' + def.k, label: def.label, unit: def.unit, step: def.step, required: true,
            get: () => s.params[def.k], set: (v) => { s.params[def.k] = v; s.source = 'manual'; } }))),
      ];

    return h('div.work',
      h('div.col',
        blueprint({
          title: (s.name || '未命名截面') + ' · 截面预览',
          svg: svgMarkup,
          empty: '几何不合法，无法预览：' + (g.error ? g.error.message : ''),
          tools: [
            { icon: 'ruler', label: '尺寸', pressed: ui.canvas.dims, onClick: () => FW.act.ui(() => { ui.canvas.dims = !ui.canvas.dims; }) },
            { icon: 'target', label: '形心', pressed: ui.canvas.centroid, onClick: () => FW.act.ui(() => { ui.canvas.centroid = !ui.canvas.centroid; }) },
            { icon: 'download', label: 'DXF', title: '导出截面 DXF（原型演示）', onClick: () => FW.act.toast('已导出截面 DXF（原型演示）') },
          ],
          caption: s.kind === 'polygon' ? '坐标轮廓' : '模板：' + (tpl ? tpl.name : '—'),
          legend: g.props ? h('span', 'A = ' + qty(g.props.A, 4) + ' m²') : null,
        }),
        card({ title: '被引用', icon: icon('link'), hint: users.length ? users.length + ' 处' : '未被引用', children:
          users.length ? h('div.row', users.map((u) => chip('info', u))) : h('p.muted', '该截面尚未被上部或下部结构引用。') }),
      ),
      h('div.side',
        card({ title: '截面', icon: icon('section'), actions: h('div.row',
          btn('复制', { icon: 'copy', size: 'small', onClick: () => FW.act.dupSection(s.id) }),
          btn('删除', { icon: 'trash', size: 'small', variant: 'danger', disabled: users.length > 0, title: users.length ? '被引用时不能删除：' + users.join('、') : '', onClick: () => FW.act.delSection(s.id) })),
          children: [
            h('div.fields',
              field({ ctx, fk: base + 'name', label: '名称', required: true, type: 'text', get: () => s.name, set: (v) => { s.name = v; } }),
              field({ ctx, fk: base + 'material', label: '材料', required: true, options: FW.MATERIALS.map((m) => ({ value: m, label: m })), get: () => s.material, set: (v) => { s.material = v; } })),
            h('div.row.between', h('span.field-label', '来源'), srcChip(s.source)),
            restoreRow(ctx, 'sections'),
          ] }),
        card({ title: '定义', icon: icon('sliders'), children: [
          seg(s.kind, [{ value: 'template', label: '参数化模板', icon: 'sliders' }, { value: 'polygon', label: '坐标轮廓', icon: 'ruler' }],
            (v) => ctx.set(() => {
              s.kind = v;
              if (v === 'polygon' && !s.poly) s.poly = POLY_SAMPLE;
              if (v === 'template' && !s.tpl) { s.tpl = 'box1'; s.params = FW.defaultParams('box1'); }
              s.source = 'manual';
            }, null, base + 'kind')),
          definition,
        ] }),
        card({ title: '几何量', icon: icon('ruler'), hint: g.props ? '实时计算' : '—', children: [
          g.props
            ? facts([
              ['面积 A', qty(g.props.A, 4) + ' m²'],
              ['形心 y', qty(g.props.cy, 4) + ' m'],
              ['形心 z', qty(g.props.cz, 4) + ' m'],
              ['绕竖轴 Iy', qty(g.props.Iy, 4) + ' m⁴'],
              ['绕水平轴 Iz', qty(g.props.Iz, 4) + ' m⁴'],
              ['抗扭 J', h('span.faint', '待接后端（闭合薄壁公式）')],
            ])
            : h('p.muted', '几何不合法，无法计算。'),
          h('p.faint', 'Iy / Iz 的命名与后端 _section_stiffness 一致（IYY = 宽 × 高³ / 12）；写入 MIDAS 前由后端复核。')] }),
        card({ title: '校验', icon: icon('shield'), children: issueList(ctx, 'sections', base) }),
      ));
  }

  /* --- ③ 上部结构 ------------------------------------------------------- */

  function superStage(ctx) {
    const { p, d, ui } = ctx;
    const sp = p.super;
    const type = d.type;
    const br = d.br;
    const view = ui.canvas.superView || 'elevation';
    const upper = p.sections.filter((s) => s.kind === 'polygon' || ['box1', 'box2', 'tbeam', 'hollow'].includes(s.tpl));
    const secOptions = [{ value: '', label: '（未指派）' }].concat(upper.map((s) => ({ value: s.id, label: s.name || '未命名' })));
    let svgMarkup = null;
    if (type && br.n) {
      if (view === 'plan') svgMarkup = FW.geom.planSVG(br, { W: ctx.canvasW });
      else if (view === 'section') {
        const g = d.geo[sp.midSection];
        svgMarkup = g && g.rings ? FW.geom.sectionSVG(g.rings, { dims: g.dims, props: g.props, name: '跨中截面', W: ctx.canvasW }) : null;
      } else svgMarkup = FW.geom.elevationSVG(br, { W: ctx.canvasW });
    }
    const multi = type && type.girders > 1;

    return h('div.work',
      h('div.col',
        blueprint({
          title: '上部结构预览',
          svg: svgMarkup,
          empty: type ? '布置跨径后生成主梁几何。' : '选择结构类型后生成主梁几何。',
          tools: [
            { icon: 'bridge', label: '立面', pressed: view === 'elevation', onClick: () => FW.act.ui(() => { ui.canvas.superView = 'elevation'; }) },
            { icon: 'layers', label: '平面', pressed: view === 'plan', onClick: () => FW.act.ui(() => { ui.canvas.superView = 'plan'; }) },
            { icon: 'section', label: '横断面', pressed: view === 'section', onClick: () => FW.act.ui(() => { ui.canvas.superView = 'section'; }) },
          ],
          caption: type ? type.name + ' · ' + br.n + ' 跨 · 主梁单元 ' + br.elems.length : '',
          legend: h('span', '节点 ' + br.nodes.length + ' · 支承 ' + br.subs.length),
        }),
        card({ title: '生成结果', icon: icon('grid'), children: metrics([
          ['跨径布置', br.spans.map((v) => qty(v, 1)).join(' + ') || '—', br.n ? 'm' : ''],
          ['主梁节点', br.nodes.length], ['主梁单元', br.elems.length],
          ['墩台', br.subs.length], ['支座', br.seats.length],
        ]) }),
      ),
      h('div.side',
        card({ title: '结构类型', icon: icon('bridge'), children: [
          h('div.choice-grid', FW.STRUCT_TYPES.map((t) =>
            h('button.choice', { type: 'button', 'aria-pressed': String(t.id === sp.type), onclick: () => ctx.set(() => FW.act.setSuperType(t.id), null, 'super||type') },
              h('b', t.name), h('small', t.todo ? t.note : '建议跨径 ' + t.span[0] + '–' + t.span[1] + ' m · ' + t.note)))),
          restoreRow(ctx, 'super'),
        ] }),
        card({ title: '跨径布置', icon: icon('ruler'), hint: br.n ? '全长 ' + qty(br.L, 2) + ' m' : '', children: [
          h('div.row', sp.spans.map((v, i) =>
            h('span.tag', qty(Number(v), 2) + ' m',
              h('button', { type: 'button', 'aria-label': '删除第 ' + (i + 1) + ' 跨', onclick: () => ctx.set(() => { sp.spans.splice(i, 1); FW.syncSubs(p); }, null, 'super||spans') }, icon('x', 12))))),
          h('div.row',
            draftInput(ctx, 'span', { type: 'number', step: 'any', min: '0', placeholder: '跨径 m', style: { width: '110px' }, 'aria-label': '新增跨径' }),
            btn('添加一跨', { icon: 'plus', size: 'small', onClick: () => {
              const v = Number(ui.draft.span);
              if (!Number.isFinite(v) || v <= 0) return FW.act.toast('请输入大于 0 的跨径');
              ctx.set(() => { sp.spans.push(v); FW.syncSubs(p); ui.draft.span = ''; }, null, 'super||spans');
            } })),
          ctx.errors['super||spans'] ? h('div.field-error', ctx.errors['super||spans']) : h('div.field-help', '增删跨径会同步增删墩位；墩位默认按桥台 / 墩自动补齐。'),
        ] }),
        card({ title: '主梁布置', icon: icon('layers'), children: h('div.fields',
          field({ ctx, fk: 'super||girders', label: '梁片数', unit: '片', step: 1, required: true, get: () => sp.girders, set: (v) => { sp.girders = v; }, help: multi ? '多片梁结构' : '箱梁取 1' }),
          multi ? field({ ctx, fk: 'super||spacing', label: '梁间距', unit: 'm', required: true, get: () => sp.spacing, set: (v) => { sp.spacing = v; } }) : null,
          field({ ctx, fk: 'super||deckW', label: '桥面宽', unit: 'm', required: true, get: () => sp.deckW, set: (v) => { sp.deckW = v; } }),
        ) }),
        card({ title: '纵断面', icon: icon('sliders'), children: h('div.fields',
          type && type.system === 'continuous'
            ? field({ ctx, fk: 'super||rootH', label: '支点梁高', unit: 'm', required: true, get: () => sp.rootH, set: (v) => { sp.rootH = v; } })
            : null,
          field({ ctx, fk: 'super||midH', label: type && type.system === 'continuous' ? '跨中梁高' : '梁高', unit: 'm', required: true, get: () => sp.midH, set: (v) => { sp.midH = v; if (type && type.system !== 'continuous') sp.rootH = v; } }),
          field({ ctx, fk: 'super||segment', label: '节段长', unit: 'm', required: true, get: () => sp.segment, set: (v) => { sp.segment = v; }, help: '决定主梁单元数' }),
        ) }),
        card({ title: '截面指派', icon: icon('section'), children: h('div.fields.one',
          field({ ctx, fk: 'super||midSection', label: type && type.system === 'continuous' ? '跨中截面' : '主梁截面', required: true, options: secOptions, get: () => sp.midSection, set: (v) => { sp.midSection = v; } }),
          type && type.system === 'continuous'
            ? field({ ctx, fk: 'super||rootSection', label: '支点截面', required: true, options: secOptions, get: () => sp.rootSection, set: (v) => { sp.rootSection = v; } })
            : null,
        ) }),
        card({ title: '校验', icon: icon('shield'), children: issueList(ctx, 'super') }),
      ));
  }

  /* --- ④ 下部结构 ------------------------------------------------------- */

  function subs(ctx) {
    const { p, d, sel, ui } = ctx;
    if (!p.subs.length) {
      return card({ title: '下部结构', children: empty({
        icon: 'box', title: '还没有墩台', hint: '墩位由跨径布置决定：先在上部结构布置跨径，程序会按「桥台 / 墩」补齐墩位。',
        action: btn('前往上部结构', { icon: 'bridge', variant: 'primary', onClick: () => ctx.go('super') }),
      }) });
    }
    const s = p.subs.find((x) => x.id === sel.sub) || p.subs[0];
    const t = FW.subType(s.type);
    const sb = d.br.subs.find((x) => x.id === s.id);
    const view = ui.canvas.subView || 'front';
    const isEnd = sb && (sb.j === 0 || sb.j === d.br.n);
    const kinds = FW.SUB_TYPES.filter((x) => x.kind === (isEnd ? 'abut' : 'pier'));
    const base = 'subs|' + s.id + '|';
    const secOptions = [{ value: '', label: '（未指派）' }].concat(p.sections.map((x) => ({ value: x.id, label: x.name || '未命名' })));
    const svgMarkup = view === 'front' && sb && t ? FW.geom.pierFrontSVG(sb) : FW.geom.elevationSVG(d.br, { sel: s.id, W: ctx.canvasW });

    return h('div.work',
      h('div.col',
        blueprint({
          title: s.name + ' · ' + (t ? t.name : '未选类型'),
          svg: svgMarkup,
          empty: '该墩位尚未选择类型。',
          tools: [
            { icon: 'box', label: '横断面', pressed: view === 'front', onClick: () => FW.act.ui(() => { ui.canvas.subView = 'front'; }) },
            { icon: 'bridge', label: '全桥立面', pressed: view === 'elevation', onClick: () => FW.act.ui(() => { ui.canvas.subView = 'elevation'; }) },
          ],
          caption: '墩位 x = ' + qty(sb ? sb.x : 0, 2) + ' m · 梁底高程 ' + qty(sb ? -sb.depth - sb.gap : 0, 2) + ' m',
        }),
        card({ title: '全桥墩台', icon: icon('list'), body: 'flush', children: table({
          columns: [
            { key: 'name', header: '墩台', render: (r) => h('b', r.name) },
            { key: 'type', header: '类型', render: (r) => (FW.subType(r.type) || { name: '—' }).name },
            { key: 'h', header: '墩高 / 台高', unit: 'm', numeric: true, render: (r) => qty(r.params.h, 2) },
            { key: 'found', header: '基础', render: (r) => (r.foundation === 'pile' ? '桩基础' : '扩大基础') },
            { key: 'source', header: '来源', render: (r) => srcChip(r.source) },
          ],
          rows: p.subs, rowKey: (r) => r.id, selected: s.id, onRow: (r) => ctx.select('sub', r.id),
        }) }),
      ),
      h('div.side',
        card({ title: '墩台类型', icon: icon('box'), hint: isEnd ? '桥台' : '桥墩', children: [
          h('div.choice-grid', kinds.map((x) =>
            h('button.choice', { type: 'button', 'aria-pressed': String(x.id === s.type), onclick: () => ctx.set(() => {
              const keep = s.params;
              s.type = x.id;
              s.params = Object.assign(FW.defaultSub(x.kind).params, Object.fromEntries(x.params.map((k) => [k, keep[k]]).filter(([, v]) => v !== undefined)));
              s.source = 'manual';
            }, null, base + 'type') }, h('b', x.name)))),
          restoreRow(ctx, 'subs'),
        ] }),
        card({ title: '尺寸', icon: icon('ruler'), children: h('div.fields',
          (t ? t.params : []).map((k) => field({ ctx, fk: base + 'params.' + k, label: FW.SUB_PARAMS[k].label, unit: FW.SUB_PARAMS[k].unit, step: FW.SUB_PARAMS[k].step, required: true, get: () => s.params[k], set: (v) => { s.params[k] = v; s.source = 'manual'; } })),
        ) }),
        card({ title: '基础', icon: icon('layers'), children: [
          seg(s.foundation, [{ value: 'pile', label: '桩基础' }, { value: 'spread', label: '扩大基础' }], (v) => ctx.set(() => { s.foundation = v; s.source = 'manual'; }, null, base + 'foundation')),
          h('div.fields',
            s.foundation === 'pile' ? field({ ctx, fk: base + 'pileD', label: '桩径', unit: 'm', required: true, get: () => s.pileD, set: (v) => { s.pileD = v; } }) : null,
            s.foundation === 'pile' ? field({ ctx, fk: base + 'pileL', label: '桩长', unit: 'm', required: true, get: () => s.pileL, set: (v) => { s.pileL = v; } }) : null,
            field({ ctx, fk: base + 'footW', label: '承台顺桥向宽', unit: 'm', required: true, get: () => s.footW, set: (v) => { s.footW = v; } }),
            field({ ctx, fk: base + 'footH', label: '承台厚', unit: 'm', required: true, get: () => s.footH, set: (v) => { s.footH = v; } }),
          ),
          h('p.faint', '承台与桩基础在原型中按固定约束处理；实际基础刚度须另行建模。'),
        ] }),
        card({ title: '截面指派', icon: icon('section'), children: h('div.fields.one',
          field({ ctx, fk: base + 'colSection', label: '墩柱 / 台身截面', required: true, options: secOptions, get: () => s.colSection, set: (v) => { s.colSection = v; } }),
          field({ ctx, fk: base + 'footSection', label: '承台截面', required: true, options: secOptions, get: () => s.footSection, set: (v) => { s.footSection = v; } }),
        ) }),
        card({ title: '校验', icon: icon('shield'), children: issueList(ctx, 'subs', base) }),
      ));
  }

  /* --- ⑤ 支座 ----------------------------------------------------------- */

  const STIFF = ['DX', 'DY', 'DZ', 'RX', 'RY', 'RZ'];

  function bearings(ctx) {
    const { p, d, sel, ui } = ctx;
    const br = d.br;
    if (!br.seats.length) {
      return card({ title: '支座', children: empty({
        icon: 'bearing', title: '还没有支座', hint: '支座由上部结构与墩位共同决定：先完成跨径布置与墩台，程序会按「墩位 × 梁片」生成支座。',
        action: btn('前往上部结构', { icon: 'bridge', variant: 'primary', onClick: () => ctx.go('super') }),
      }) });
    }
    const b = p.bearings;
    const unified = b.mode === 'unified';
    const selKey = br.seats.some((s) => s.key === sel.seat) ? sel.seat : br.seats[0].key;
    const seat = br.seats.find((s) => s.key === selKey);
    const target = unified ? b.unified : (b.bySeat[selKey] = b.bySeat[selKey] || Object.assign({}, b.unified));
    const base = 'bearings|' + (unified ? 'unified' : selKey) + '|';
    const stiffness = FW.bearingStiffness(target.family, { area: Number(target.area), t: Number(target.t), G: Number(target.G), E: Number(target.E) });
    const view = ui.canvas.bearingView || 'elevation';
    const svgMarkup = view === 'detail' ? FW.geom.bearingSVG({ area: Number(target.area), t: Number(target.t), stiffness }) : FW.geom.elevationSVG(br, { W: ctx.canvasW });

    return h('div.work',
      h('div.col',
        blueprint({
          title: '支座布置 · ' + br.seats.length + ' 个',
          svg: svgMarkup,
          tools: [
            { icon: 'bridge', label: '立面', pressed: view === 'elevation', onClick: () => FW.act.ui(() => { ui.canvas.bearingView = 'elevation'; }) },
            { icon: 'bearing', label: '支座详图', pressed: view === 'detail', onClick: () => FW.act.ui(() => { ui.canvas.bearingView = 'detail'; }) },
          ],
          caption: unified ? '统一选型：全桥同一组参数' : '逐座选型：' + seat.subName + (br.girders > 1 ? ' · ' + (seat.k + 1) + '#' : ''),
          legend: h('span', h('i', { style: { background: '#f0b35a' } }), '固定', h('i', { style: { background: '#6fd0a2', marginLeft: '8px' } }), '导向', h('i', { style: { background: '#cfe8f8', marginLeft: '8px' } }), '板式 / 球型'),
        }),
        card({ title: '支座一览', icon: icon('list'), body: 'flush', children: table({
          columns: [
            { key: 'key', header: '支座', sticky: true, render: (r) => h('b', r.subName + (br.girders > 1 ? ' · ' + (r.k + 1) + '#' : '')) },
            { key: 'family', header: '类型', render: (r) => (FW.bearingFamily(r.family) || { name: '—' }).name },
            { key: 'area', header: 'A', unit: 'm²', numeric: true, render: (r) => qty(r.params.area, 4) },
            { key: 't', header: 't', unit: 'mm', numeric: true, render: (r) => qty(r.params.t * 1000, 0) },
            { key: 'k', header: '刚度 DX / DY / DZ（kN/m）', render: (r) => h('span.mono', STIFF.slice(0, 3).map((n, i) => n + '=' + (Number.isFinite(r.stiffness[i]) ? qty(r.stiffness[i], 0) : '∞')).join('  ')) },
            { key: 'state', header: '状态', render: (r) => (r.family === 'FIXED' ? chip('ok', '固定') : chip('idle', '滑动')) },
          ],
          rows: br.seats, rowKey: (r) => r.key, selected: selKey, onRow: (r) => ctx.select('seat', r.key),
        }) }),
      ),
      h('div.side',
        card({ title: '选型方式', icon: icon('bearing'), children: [
          seg(b.mode, [{ value: 'unified', label: '统一选型' }, { value: 'per-seat', label: '逐座选型' }], (v) => ctx.set(() => { b.mode = v; b.source = 'manual'; }, null, 'bearings||mode')),
          h('p.faint', unified ? '全桥共用同一组参数；连续梁通常需要逐座选型。' : '每个支座可单独设置；在下方列表中点选支座。'),
          h('div.row',
            btn('连续梁常用布置', { size: 'small', onClick: () => FW.act.preset('continuous') }),
            btn('简支梁常用布置', { size: 'small', onClick: () => FW.act.preset('simple') })),
          restoreRow(ctx, 'bearings'),
        ] }),
        card({ title: unified ? '支座参数（全桥）' : '支座参数 · ' + seat.subName, icon: icon('sliders'), children: [
          h('div.choice-grid', FW.BEARINGS.map((f) =>
            h('button.choice', { type: 'button', 'aria-pressed': String(f.id === target.family), onclick: () => ctx.set(() => { target.family = f.id; b.source = 'manual'; }, null, base + 'family') },
              h('b', f.name), h('small', f.desc)))),
          h('div.fields',
            field({ ctx, fk: base + 'area', label: '有效承压面积', unit: 'm²', required: true, get: () => target.area, set: (v) => { target.area = v; b.source = 'manual'; } }),
            field({ ctx, fk: base + 't', label: '橡胶层总厚', unit: 'm', required: true, get: () => target.t, set: (v) => { target.t = v; b.source = 'manual'; } }),
            field({ ctx, fk: base + 'G', label: '剪切模量 G', unit: 'kN/m²', required: true, get: () => target.G, set: (v) => { target.G = v; b.source = 'manual'; } }),
            field({ ctx, fk: base + 'E', label: '压缩模量', unit: 'kN/m²', required: true, get: () => target.E, set: (v) => { target.E = v; b.source = 'manual'; } }),
          ),
        ] }),
        card({ title: '刚度', icon: icon('ruler'), hint: 'K = G·A / t', children: [
          facts(STIFF.map((n, i) => [n, Number.isFinite(stiffness[i]) ? qty(stiffness[i], 0) + (i < 3 ? ' kN/m' : ' kN·m/rad') : '固定（∞）'])),
          h('p.faint', '与 backend/famidas/codes/bearings.py 相同的公式；转动刚度按支座平面尺寸推导。'),
        ] }),
        card({ title: '校验', icon: icon('shield'), children: issueList(ctx, 'bearings') }),
      ));
  }

  /* --- ⑥ 荷载 ----------------------------------------------------------- */

  function loadParamSummary(l) {
    const defs = (FW.loadInfo(l.id) || {}).params || [];
    if (!defs.length) return l.auto ? '自动' : '—';
    return defs.map((def) => {
      const v = (l.params || {})[def.k];
      if (def.options) return (def.options.find((o) => o[0] === v) || ['', '—'])[1];
      return def.label + ' ' + (v === null || v === undefined || v === '' ? '—' : qty(Number(v), 3) + (def.unit ? ' ' + def.unit : ''));
    }).join(' · ');
  }

  function loads(ctx) {
    const { p, d, sel } = ctx;
    const rows = d.rows;
    const selId = rows.some((l) => l.id === sel.load) ? sel.load : rows[0] && rows[0].id;
    const l = rows.find((x) => x.id === selId);
    const tableRows = [];
    ['permanent', 'variable', 'accidental'].forEach((cat) => {
      const list = rows.filter((r) => r.cat === cat);
      if (!list.length) return;
      tableRows.push({ group: FW.CAT_LABEL[cat] });
      list.forEach((r) => tableRows.push(r));
    });
    const unsupported = rows.filter((r) => r.enabled && !r.supported).length;
    const base = 'loads|' + (l ? l.id : '') + '|';
    const defs = l ? (FW.loadInfo(l.id) || {}).params || [] : [];

    return h('div.work',
      h('div.col',
        card({ title: '荷载库', icon: icon('load'), hint: '启用 ' + rows.filter((r) => r.enabled).length + ' / ' + rows.length, actions:
          unsupported ? chip('warn', unsupported + ' 项待实现') : chip('ok', '全部可写入'), body: 'flush', children: table({
            columns: [
              { key: 'enabled', header: '启用', width: '56px', render: (r) => (r.group ? null : h('input', {
                type: 'checkbox', checked: r.enabled, disabled: !r.supported, 'data-fk': 'loads|' + r.id + '|enabled',
                'aria-label': '启用 ' + r.name,
                onclick: (e) => e.stopPropagation(),
                onchange: (e) => ctx.set(() => { r.enabled = e.target.checked; if (!r.auto) r.source = 'manual'; }, null, 'loads|' + r.id + '|enabled'),
              })) },
              { key: 'name', header: '工况', render: (r) => (r.group ? null : h('b', r.name)) },
              { key: 'type', header: '类型', render: (r) => (r.group ? null : h('span.mono', r.type)) },
              { key: 'params', header: '参数', render: (r) => (r.group ? null : h('span.muted', loadParamSummary(r))) },
              { key: 'source', header: '来源', render: (r) => (r.group ? null : srcChip(r.source)) },
              { key: 'state', header: '状态', render: (r) => {
                if (r.group) return null;
                if (!r.supported) return chip('warn', '待实现');
                const bad = d.issues.some((i) => i.fk && i.fk.startsWith('loads|' + r.id + '|'));
                return r.enabled ? (bad ? chip('fail', '缺参数') : chip('ok', '可写入')) : chip('idle', '未启用');
              } },
            ],
            rows: tableRows, rowKey: (r) => (r.group ? 'g:' + r.group : r.id), selected: selId,
            onRow: (r) => { if (!r.group) ctx.select('load', r.id); },
          }) }),
        notice('info', ['勾选后工况进入组合；未启用的工况不会出现在任何组合里。后端暂无生成器的工况标为「待实现」，不会写入 MIDAS，也不会被悄悄丢掉。']),
      ),
      h('div.side',
        l ? card({ title: l.name, icon: icon('sliders'), hint: FW.CAT_LABEL[l.cat], children: [
          l.desc ? h('p.muted', l.desc) : null,
          l.why ? notice('warn', [l.why], '后端暂无生成器') : null,
          defs.length ? h('div.fields.one', defs.map((def) => field({
            ctx, fk: base + 'params.' + def.k, label: def.label, unit: def.unit, step: def.step, required: true,
            disabled: !l.supported, options: def.options ? def.options.map((o) => ({ value: o[0], label: o[1] })) : null,
            get: () => (l.params || {})[def.k], set: (v) => { l.params[def.k] = v; l.source = 'manual'; },
          }))) : null,
          h('div.row.between', h('span.field-label', '来源'), srcChip(l.source)),
          blueprint({ title: '荷载简图', svg: FW.geom.loadSVG(l), caption: l.supported ? '' : '不会写入' }),
        ] }) : null,
        card({ title: '校验', icon: icon('shield'), children: issueList(ctx, 'loads') }),
      ));
  }

  /* --- ⑦ 组合 ----------------------------------------------------------- */

  function combos(ctx) {
    const { p, d, ui } = ctx;
    const std = FW.STANDARDS[p.meta.standard];
    const f = FW.factorsOf(p);
    const all = d.combos;
    const fam = ui.comboFamily && (std.families.includes(ui.comboFamily) || ui.comboFamily === '自定义') ? ui.comboFamily : '全部';
    const q = (ui.comboQuery || '').trim().toLowerCase();
    const filtered = all.filter((c) => (fam === '全部' || c.family === fam) && (!q || c.name.toLowerCase().includes(q) || c.terms.some((t) => String(t.case).toLowerCase().includes(q))));
    const famOptions = ['全部'].concat(std.families, ['自定义']).map((x) => ({ value: x, label: x, count: x === '全部' ? all.length : all.filter((c) => c.family === x).length }));
    const includedCount = d.included.length;
    const expr = (c) => c.terms.map((t) => t.factor + ' × ' + t.case).join(' + ');
    const activeCases = d.active;

    return h('div.stack',
      card({ title: '组合生成规则', icon: icon('book'), hint: std.name, children: [
        h('div.fields.cols-5', std.factors.map(([k, label]) => field({ ctx, fk: 'combos||factors.' + k, label, required: true, get: () => f[k], set: (v) => { p.combos.factors[k] = v; } }))),
        h('p.faint', '系数只影响本项目的组合。原型中的系数与组合规则是演示值，接入后取自 codes/* 的实际实现；「项目自带组合表」等来源在原型中未接入。'),
      ] }),
      card({ title: '荷载组合', icon: icon('combo'), hint: '写入 ' + includedCount + ' / ' + all.length, actions:
        btn('导出规则', { icon: 'download', size: 'small', onClick: () => FW.act.toast('已导出 design.json（原型演示）') }), children: [
        h('div.row',
          h('div', { style: { width: '220px' } }, h('input', { type: 'search', placeholder: '搜索组合或工况…', value: ui.comboQuery || '', 'data-fk': 'combos||query', oninput: (e) => { ui.comboQuery = e.target.value; FW.act.render(); } })),
          btn('全部写入', { size: 'small', onClick: () => ctx.set(() => { p.combos.selected = {}; }, null, 'combos||all') }),
          btn('全部不写', { size: 'small', onClick: () => ctx.set(() => { p.combos.selected = Object.fromEntries(all.map((c) => [c.name, false])); }, null, 'combos||none') })),
        tabs(fam, famOptions, (v) => FW.act.ui(() => { ui.comboFamily = v; })),
        table({
          columns: [
            { key: 'inc', header: '写入', width: '56px', render: (c) => h('input', {
              type: 'checkbox', checked: FW.comboIncluded(p, c), 'aria-label': '写入 ' + c.name, 'data-fk': 'combos|' + c.name + '|inc',
              onchange: (e) => ctx.set(() => { p.combos.selected[c.name] = e.target.checked; }, null, 'combos|' + c.name + '|inc'),
            }) },
            { key: 'name', header: '组合', sticky: true, render: (c) => h('span.mono', c.name) },
            { key: 'family', header: '类别', render: (c) => chip(c.custom ? 'info' : 'idle', c.family) },
            { key: 'leading', header: '主导作用', render: (c) => c.leading || '—' },
            { key: 'expr', header: '表达式', render: (c) => h('span.mono', expr(c)) },
          ],
          rows: filtered, rowKey: (c) => c.name, empty: '当前筛选下没有组合。',
        }),
        h('div.row.between', h('span.muted', '已选 ' + includedCount + ' 个组合' + (includedCount > 4096 ? '（超过 4096 上限）' : '')), chip(includedCount ? 'ok' : 'fail', includedCount ? '可写入' : '没有可写入的组合')),
      ] }),
      card({ title: '自定义组合', icon: icon('plus'), hint: (p.combos.custom || []).length + ' 个', actions:
        btn('添加自定义组合', { icon: 'plus', size: 'small', onClick: () => ctx.set(() => {
          p.combos.custom.push({ name: '自定义-' + (p.combos.custom.length + 1), terms: activeCases.length ? [{ id: activeCases[0].id, case: activeCases[0].name, factor: 1 }] : [] });
        }, null, 'combos||addCustom') }), children:
        (p.combos.custom || []).length
          ? h('div.stack', p.combos.custom.map((c, i) => {
            const cb = 'combos|custom' + i + '|';
            return h('fieldset', h('legend', '自定义组合 ' + (i + 1)),
              h('div.fields',
                field({ ctx, fk: cb + 'name', label: '组合名称', required: true, type: 'text', get: () => c.name, set: (v) => { c.name = v; } })),
              h('div.stack.tight', c.terms.map((t, k) => h('div.row',
                h('select', { 'data-fk': cb + 'terms', style: { width: '220px' }, 'aria-label': '工况', onchange: (e) => {
                  const info = FW.loadInfo(e.target.value);
                  ctx.set(() => { t.id = e.target.value; t.case = info ? info.name : ''; }, null, cb + 'terms');
                } }, activeCases.map((a) => h('option', { value: a.id, selected: a.id === t.id }, a.name))),
                h('input', { type: 'number', step: 'any', value: t.factor, style: { width: '96px' }, 'data-fk': cb + 'factor' + k, 'aria-label': '系数', oninput: (e) => ctx.set(() => { t.factor = e.target.value === '' ? null : Number(e.target.value); }, null, cb + 'factor' + k) }),
                h('span.muted', '×'),
                btn('移除', { size: 'small', onClick: () => ctx.set(() => { c.terms.splice(k, 1); }, null, cb + 'terms') })))),
              h('div.row',
                btn('添加工况', { size: 'small', icon: 'plus', disabled: !activeCases.length, onClick: () => ctx.set(() => { c.terms.push({ id: activeCases[0].id, case: activeCases[0].name, factor: 1 }); }, null, cb + 'terms') }),
                btn('删除该组合', { size: 'small', variant: 'danger', icon: 'trash', onClick: () => ctx.set(() => { p.combos.custom.splice(i, 1); }, null, cb + 'delete') })));
          }))
          : h('p.muted', '没有自定义组合。规范生成的组合已覆盖常见情况；需要特殊系数时再自定义。') }),
    );
  }

  /* --- ⑧ 写入与求解 ----------------------------------------------------- */

  function write(ctx) {
    const { p, d, ui } = ctx;
    const conn = ui.connection;
    const plan = d.plan;
    const total = plan.reduce((a, r) => a + r.count, 0);
    const blockers = d.issues.filter((i) => i.sev === 'block');
    const assumes = d.issues.filter((i) => i.sev === 'assume');
    const run = FW.act.currentRun('model');
    const running = run && run.status === 'running';
    const canWrite = conn.connected && !blockers.length && !running;
    const why = !conn.connected ? '请先连接 MIDAS' : blockers.length ? '有 ' + blockers.length + ' 项阻塞未处理' : running ? '正在运行' : '';

    const checks = [
      { ok: conn.connected, label: 'MIDAS 连接', detail: conn.connected ? conn.message : '尚未连接。点击右上角「MIDAS」配置并测试。', action: conn.connected ? null : btn('配置连接', { size: 'small', onClick: () => FW.act.openConn() }) },
      { ok: blockers.length === 0, label: '阻塞项', detail: blockers.length ? blockers.length + ' 项必须处理后才能写入' : '无阻塞项', action: blockers.length ? btn('查看问题清单', { size: 'small', onClick: () => FW.act.openIssues() }) : null },
      { ok: true, warn: true, label: '空白文档', detail: '写入前请在 Civil NX 中保存当前模型并打开空白文档；写入会覆盖当前文档内容。' },
    ];

    return h('div.work',
      h('div.col',
        card({ title: '前置检查', icon: icon('shield'), children: h('div.stack.tight', checks.map((c) =>
          h('div.row', { style: { alignItems: 'flex-start' } }, chip(c.ok ? (c.warn ? 'warn' : 'ok') : 'fail', c.ok ? (c.warn ? '须确认' : '通过') : '未通过'),
            h('div.grow', h('b', c.label), h('div.muted', c.detail)), c.action))) }),
        card({ title: '请求计划', icon: icon('send'), hint: plan.length + ' 个请求 · ' + total + ' 条记录', actions:
          btn('下载计划 JSON', { icon: 'download', size: 'small', onClick: () => FW.act.toast('已下载 plan.json（原型演示）') }), body: 'flush', children: [
          table({
            columns: [
              { key: 'table', header: '表', sticky: true, render: (r) => h('span.mono', r.table) },
              { key: 'method', header: '方法', render: (r) => h('span.mono', r.method) },
              { key: 'path', header: '路径', render: (r) => h('span.mono', r.path) },
              { key: 'count', header: '条数', numeric: true },
              { key: 'label', header: '说明' },
            ],
            rows: plan, rowKey: (r) => r.table,
          }),
          h('div', { style: { padding: '12px 14px', display: 'grid', gap: '10px' } },
            assumes.length ? notice('warn', assumes.slice(0, 4).map((a) => a.title), '将带入 ' + assumes.length + ' 条假设') : null,
            h('div.row.end',
              h('span.muted.grow', why),
              btn('写入 MIDAS 并求解', { icon: 'send', variant: 'primary', disabled: !canWrite, title: why, onClick: () => FW.act.confirmWrite() }))),
        ] }),
      ),
      h('div.side',
        card({ title: '本次运行', icon: icon('activity'), hint: run ? FW.RUN_LABEL[run.status] : '尚未运行', children:
          run ? FW.act.runView(run, 'write') : h('p.muted', '确认计划后点击「写入 MIDAS 并求解」。运行会在后台继续，可切换到其他页面。') }),
        card({ title: '运行记录', icon: icon('clock'), hint: ui.modelRuns.length + ' 次', children:
          ui.modelRuns.length
            ? h('div.stack.tight', ui.modelRuns.slice().reverse().slice(0, 6).map((r) => h('div.row.between',
              h('span.mono', r.id), chip(FW.RUN_VERDICT[r.status], FW.RUN_LABEL[r.status]), h('span.faint', r.at))))
            : h('p.muted', '还没有运行记录。') }),
      ));
  }

  /* --- ⑨ 验算与计算书 --------------------------------------------------- */

  function checks(ctx) {
    const { p, d } = ctx;
    const r = p.results;
    if (!r) {
      return card({ children: empty({
        icon: 'shield', title: '还没有求解结果', hint: '完成一次「写入与求解」后，这里才有验算结果与计算书。',
        action: btn('前往写入与求解', { icon: 'send', variant: 'primary', onClick: () => ctx.go('write') }),
      }) });
    }
    const verdict = (x) => (x >= 1 ? 'fail' : x >= 0.8 ? 'warn' : 'ok');
    return h('div.stack',
      r.stale ? notice('warn', ['项目数据在求解之后被修改过，下面的结果已过期。重新「写入与求解」后才会更新。'], '结果已过期') : null,
      card({ title: '结果摘要', icon: icon('grid'), hint: '运行于 ' + r.at + ' · 演示数据', children: metrics([
        ['控制组合', r.caseName], ['控制截面', r.stations.length], ['支座反力', r.reactions.length],
        ['最大利用率', Math.round(Math.max.apply(null, r.util.map((u) => u.ratio)) * 100), '%'],
      ]) }),
      h('div.form-grid',
        card({ title: '控制利用率', icon: icon('shield'), children: h('div.stack.tight', r.util.map((u) =>
          h('div.util', h('span', u.item), bar(u.ratio, verdict(u.ratio)), h('span.num', Math.round(u.ratio * 100) + '%')))) }),
        card({ title: '验算覆盖范围', icon: icon('list'), children: table({
          columns: [
            { key: 'item', header: '验算项', render: (x) => h('b', x.item) },
            { key: 'status', header: '状态', render: (x) => chip(D.VERDICT_ICON[x.status] ? x.status : 'idle', { ok: '已覆盖', warn: '部分', idle: '未覆盖' }[x.status]) },
            { key: 'detail', header: '说明', render: (x) => h('span.muted', x.detail) },
          ],
          rows: r.coverage, rowKey: (x) => x.item,
        }) })),
      card({ title: '公式推导 · 正截面抗弯', icon: icon('book'), children: h('div.trace',
        h('div.trace-step', h('span.expr', 'M_Ed = ' + qty(Math.abs(r.stations[2].m), 1) + ' kN·m'), h('span.res', 'M_Ed'), h('span.cite', 'EN 1992-2 §6.1 · 组合 ' + r.caseName)),
        h('div.trace-step', h('span.expr', 'M_Rd = f_cd · b · x · (d − x/2)'), h('span.res', 'M_Rd = ' + qty(Math.abs(r.stations[2].m) / r.util[0].ratio, 1) + ' kN·m'), h('span.cite', '截面「' + ((p.sections.find((s) => s.id === p.super.midSection) || {}).name || '跨中截面') + '」')),
        h('div.trace-step', h('span.expr', '利用率 = M_Ed / M_Rd'), h('span.res', Math.round(r.util[0].ratio * 100) + ' %'), h('span.cite', '≤ 100 % 满足'))) }),
      h('div.form-grid',
        card({ title: '控制截面内力 · ' + r.caseName, icon: icon('table'), body: 'flush', children: table({
          columns: [
            { key: 'span', header: '跨', numeric: true },
            { key: 'x', header: '位置', unit: 'm', numeric: true, render: (x) => qty(x.x, 2) },
            { key: 'm', header: '弯矩', unit: 'kN·m', numeric: true, render: (x) => qty(x.m, 0) },
            { key: 'v', header: '剪力', unit: 'kN', numeric: true, render: (x) => qty(x.v, 0) },
            { key: 'uz', header: '竖向位移', unit: 'mm', numeric: true, render: (x) => qty(x.uz, 1) },
          ],
          rows: r.stations, rowKey: (x, i) => String(i),
        }) }),
        card({ title: '支座反力', icon: icon('bearing'), body: 'flush', children: table({
          columns: [
            { key: 'name', header: '墩台', render: (x) => h('b', x.name) },
            { key: 'x', header: '位置', unit: 'm', numeric: true, render: (x) => qty(x.x, 2) },
            { key: 'fz', header: '竖向反力', unit: 'kN', numeric: true, render: (x) => qty(x.fz, 0) },
          ],
          rows: r.reactions, rowKey: (x) => x.name,
        }) })),
      card({ title: '计算书', icon: icon('file'), children: [
        h('p.muted', '计算书按本次项目参数编制，包含工况、组合、截面验算、结果来源及待补项目。'),
        h('div.row',
          btn('预览 / 打印', { icon: 'eye', variant: 'primary', onClick: () => FW.act.toast('已打开计算书预览（原型演示）') }),
          btn('导出 HTML', { icon: 'download', onClick: () => FW.act.toast('已导出 HTML（原型演示）') }),
          btn('LaTeX PDF', { icon: 'file', onClick: () => FW.act.toast('已导出 PDF（原型演示）') })),
      ] }),
    );
  }

  FW.stageRender = { project, sections, super: superStage, subs, bearings, loads, combos, write, checks };
  FW.stageSrc = { project, sections, super: superStage, subs, bearings, loads, combos, write, checks };
  FW.srcChip = srcChip;
  FW.draftInput = draftInput;
  FW.issueList = issueList;
})();

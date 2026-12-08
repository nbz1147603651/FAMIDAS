/* DOM 工具与共享组件（原型）。全部页面由这些积木拼装。 */
(function () {
  'use strict';
  const FW = (window.FW = window.FW || {});

  /** hyperscript：h('div.card.tight', {props}, ...children) */
  function h(spec, props, ...kids) {
    const parts = spec.split('.');
    const el = document.createElement(parts[0] || 'div');
    if (parts.length > 1) el.className = parts.slice(1).join(' ');
    if (props && (typeof props !== 'object' || props.nodeType || Array.isArray(props))) {
      kids.unshift(props);
      props = null;
    }
    if (props) {
      for (const key of Object.keys(props)) {
        const v = props[key];
        if (v === null || v === undefined || v === false) continue;
        if (key === 'class') el.className = (el.className ? el.className + ' ' : '') + v;
        else if (key === 'style' && typeof v === 'object') Object.assign(el.style, v);
        else if (key.startsWith('on') && typeof v === 'function') el.addEventListener(key.slice(2).toLowerCase(), v);
        else if (key === 'html') el.innerHTML = v;
        else if (key === 'value') el.value = v;
        else if (key === 'checked' || key === 'disabled' || key === 'selected' || key === 'open' || key === 'required' || key === 'readOnly') el[key] = !!v;
        else el.setAttribute(key, v === true ? '' : v);
      }
    }
    append(el, kids);
    return el;
  }

  function append(el, kids) {
    for (const kid of kids.flat(Infinity)) {
      if (kid === null || kid === undefined || kid === false) continue;
      el.append(kid.nodeType ? kid : document.createTextNode(String(kid)));
    }
  }

  /** 由字符串生成 SVG 节点（内容全部来自本程序生成的数值与已转义文本）。 */
  function svg(markup, cls) {
    const t = document.createElement('template');
    t.innerHTML = markup.trim();
    const node = t.content.firstElementChild;
    if (cls) node.setAttribute('class', cls);
    return node;
  }

  function esc(value) {
    return String(value === null || value === undefined ? '' : value).replace(/[&<>"']/g, (c) => ({
      '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
    }[c]));
  }

  const ICONS = {
    grid: '<rect x="3" y="3" width="7" height="7" rx="1"/><rect x="14" y="3" width="7" height="7" rx="1"/><rect x="14" y="14" width="7" height="7" rx="1"/><rect x="3" y="14" width="7" height="7" rx="1"/>',
    database: '<ellipse cx="12" cy="5" rx="9" ry="3"/><path d="M3 5v14c0 1.7 4 3 9 3s9-1.3 9-3V5"/><path d="M3 12c0 1.7 4 3 9 3s9-1.3 9-3"/>',
    box: '<path d="M21 8a2 2 0 0 0-1-1.73l-7-4a2 2 0 0 0-2 0l-7 4A2 2 0 0 0 3 8v8a2 2 0 0 0 1 1.73l7 4a2 2 0 0 0 2 0l7-4A2 2 0 0 0 21 16Z"/><path d="m3.3 7 8.7 5 8.7-5"/><path d="M12 22V12"/>',
    layers: '<path d="m12 2 9 5-9 5-9-5 9-5Z"/><path d="m3 12 9 5 9-5"/><path d="m3 17 9 5 9-5"/>',
    shield: '<path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10Z"/><path d="m9 12 2 2 4-4"/>',
    file: '<path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8Z"/><path d="M14 2v6h6"/><path d="M8 13h8"/><path d="M8 17h8"/>',
    link: '<path d="M9 17H7A5 5 0 0 1 7 7h2"/><path d="M15 7h2a5 5 0 0 1 0 10h-2"/><path d="M8 12h8"/>',
    waves: '<path d="M2 6c2-2 4-2 6 0s4 2 6 0 4-2 6 0"/><path d="M2 12c2-2 4-2 6 0s4 2 6 0 4-2 6 0"/><path d="M2 18c2-2 4-2 6 0s4 2 6 0 4-2 6 0"/>',
    play: '<path d="M6 4l14 8-14 8Z"/>',
    square: '<rect x="6" y="6" width="12" height="12" rx="1"/>',
    refresh: '<path d="M21 12a9 9 0 1 1-3-6.7"/><path d="M21 4v5h-5"/>',
    undo: '<path d="M9 14 4 9l5-5"/><path d="M4 9h10a6 6 0 0 1 0 12h-3"/>',
    redo: '<path d="m15 14 5-5-5-5"/><path d="M20 9H10a6 6 0 0 0 0 12h3"/>',
    trash: '<path d="M3 6h18"/><path d="M8 6V4h8v2"/><path d="M19 6l-1 14H6L5 6"/><path d="M10 11v6"/><path d="M14 11v6"/>',
    plus: '<path d="M12 5v14"/><path d="M5 12h14"/>',
    x: '<path d="M18 6 6 18"/><path d="m6 6 12 12"/>',
    check: '<path d="m5 12 5 5L20 7"/>',
    alert: '<path d="M10.3 3.9 1.8 18a2 2 0 0 0 1.7 3h17a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0Z"/><path d="M12 9v4"/><path d="M12 17h.01"/>',
    error: '<circle cx="12" cy="12" r="9"/><path d="M12 8v4"/><path d="M12 16h.01"/>',
    info: '<circle cx="12" cy="12" r="9"/><path d="M12 16v-4"/><path d="M12 8h.01"/>',
    chevR: '<path d="m9 6 6 6-6 6"/>',
    chevD: '<path d="m6 9 6 6 6-6"/>',
    menu: '<path d="M4 6h16"/><path d="M4 12h16"/><path d="M4 18h16"/>',
    upload: '<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><path d="m7 9 5-5 5 5"/><path d="M12 4v12"/>',
    download: '<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><path d="m7 11 5 5 5-5"/><path d="M12 16V4"/>',
    save: '<path d="M19 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h11l5 5v11a2 2 0 0 1-2 2Z"/><path d="M17 21v-8H7v8"/><path d="M7 3v5h8"/>',
    search: '<circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/>',
    eye: '<path d="M2 12s4-7 10-7 10 7 10 7-4 7-10 7S2 12 2 12Z"/><circle cx="12" cy="12" r="3"/>',
    copy: '<rect x="9" y="9" width="12" height="12" rx="2"/><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"/>',
    compass: '<circle cx="12" cy="12" r="9"/><path d="m15 9-2 6-6 2 2-6 6-2Z"/>',
    ruler: '<path d="M3 17 17 3l4 4L7 21Z"/><path d="m7 13 2 2"/><path d="m10 10 2 2"/><path d="m13 7 2 2"/>',
    list: '<path d="M8 6h13"/><path d="M8 12h13"/><path d="M8 18h13"/><path d="M3 6h.01"/><path d="M3 12h.01"/><path d="M3 18h.01"/>',
    panel: '<rect x="3" y="3" width="18" height="18" rx="2"/><path d="M15 3v18"/>',
    plug: '<path d="M12 22v-5"/><path d="M9 8V2"/><path d="M15 8V2"/><path d="M18 8v5a6 6 0 0 1-12 0V8Z"/>',
    activity: '<path d="M22 12h-4l-3 9L9 3l-3 9H2"/>',
    clock: '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
    arrowR: '<path d="M5 12h14"/><path d="m13 6 6 6-6 6"/>',
    arrowL: '<path d="M19 12H5"/><path d="m11 6-6 6 6 6"/>',
    folder: '<path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2Z"/>',
    book: '<path d="M4 19.5A2.5 2.5 0 0 1 6.5 17H20"/><path d="M6.5 2H20v20H6.5A2.5 2.5 0 0 1 4 19.5v-15A2.5 2.5 0 0 1 6.5 2Z"/>',
    sliders: '<path d="M4 21v-7"/><path d="M4 10V3"/><path d="M12 21v-9"/><path d="M12 8V3"/><path d="M20 21v-5"/><path d="M20 12V3"/><path d="M2 14h4"/><path d="M10 8h4"/><path d="M18 16h4"/>',
    bridge: '<path d="M2 15h20"/><path d="M6 15V8"/><path d="M18 15V8"/><path d="M2 11c3-5 17-5 20 0"/><path d="M10 15v-3"/><path d="M14 15v-3"/>',
    section: '<path d="M2 6h20v3H2Z"/><path d="M5 9l2 9h10l2-9"/><path d="M9 9l1 9"/><path d="M15 9l-1 9"/>',
    bearing: '<path d="M4 6h16"/><path d="M12 6v3"/><path d="M7 13h10l-5-4Z"/><path d="M4 18h16"/>',
    load: '<path d="M3 19h18"/><path d="M6 5v9"/><path d="m3 11 3 3 3-3"/><path d="M12 5v9"/><path d="m9 11 3 3 3-3"/><path d="M18 5v9"/><path d="m15 11 3 3 3-3"/>',
    combo: '<path d="M4 5h16"/><path d="M4 12h16"/><path d="M4 19h16"/><circle cx="8" cy="5" r="2"/><circle cx="16" cy="12" r="2"/><circle cx="10" cy="19" r="2"/>',
    send: '<path d="M22 2 11 13"/><path d="m22 2-7 20-4-9-9-4Z"/>',
    pin: '<path d="M12 21s-6-5.3-6-10a6 6 0 0 1 12 0c0 4.7-6 10-6 10Z"/><circle cx="12" cy="10" r="2"/>',
    minus: '<path d="M5 12h14"/>',
    zoomIn: '<circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/><path d="M11 8v6"/><path d="M8 11h6"/>',
    zoomOut: '<circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/><path d="M8 11h6"/>',
    target: '<circle cx="12" cy="12" r="8"/><circle cx="12" cy="12" r="2"/><path d="M12 2v4"/><path d="M12 18v4"/><path d="M2 12h4"/><path d="M18 12h4"/>',
    water: '<path d="M12 3s6 6.5 6 11a6 6 0 0 1-12 0c0-4.5 6-11 6-11Z"/>',
    table: '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M3 10h18"/><path d="M9 4v16"/>',
    dot: '<circle cx="12" cy="12" r="4"/>',
  };

  function icon(name, size) {
    const s = size || 16;
    return svg(
      '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" width="' + s + '" height="' + s +
      '" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' +
      (ICONS[name] || '') + '</svg>'
    );
  }

  /* --- 数值显示 --------------------------------------------------------- */

  function display(value) {
    if (value === null || value === undefined || value === '') return '—';
    if (typeof value === 'number') {
      if (!Number.isFinite(value)) return '—';
      if (Number.isInteger(value)) return String(value);
      const m = Math.abs(value);
      if (m >= 1e7 || (m > 0 && m < 1e-4)) return value.toExponential(3);
      return String(Number(value.toFixed(4)));
    }
    if (typeof value === 'object') return JSON.stringify(value);
    return String(value);
  }

  function qty(value, digits) {
    const n = typeof value === 'number' ? value : Number(value);
    if (!Number.isFinite(n)) return '—';
    const d = digits === undefined ? 3 : digits;
    return n.toFixed(d).replace(/(\.\d*?)0+$/, '$1').replace(/\.$/, '');
  }

  /* --- 组件 ------------------------------------------------------------- */

  function card(o) {
    const head = o.title
      ? h('header', h('h2', o.icon || null, h('span', o.title), o.hint ? h('span.hint', o.hint) : null), h('span.spacer'), o.actions || null)
      : null;
    const bodyClass = o.body && o.body !== 'default' ? '.' + o.body : '';
    return h('section.card' + (o.cls ? '.' + o.cls : ''), head, h('div.card-body' + bodyClass, o.children));
  }

  const VERDICT_ICON = { ok: 'check', warn: 'alert', fail: 'error', info: 'info', idle: null };

  function chip(verdict, text) {
    const v = verdict || 'idle';
    return h('span.chip.' + v, VERDICT_ICON[v] ? icon(VERDICT_ICON[v], 12) : null, text);
  }

  function notice(tone, items, title) {
    const list = (items || []).filter(Boolean);
    if (!list.length && !title) return null;
    const t = tone || 'warn';
    return h('div.notice.' + t, { role: t === 'fail' ? 'alert' : 'status' },
      icon(VERDICT_ICON[t] || 'info', 16),
      h('div', title ? h('p.notice-title', title) : null, list.map((text) => h('p', text))));
  }

  function btn(label, o) {
    const opt = o || {};
    const cls = 'button.btn' + (opt.variant ? '.' + opt.variant : '') + (opt.size ? '.' + opt.size : '') + (opt.block ? '.block' : '');
    return h(cls, {
      type: opt.type || 'button',
      onclick: opt.onClick || null,
      disabled: opt.disabled || null,
      title: opt.title || null,
      'aria-pressed': opt.pressed === undefined ? null : String(opt.pressed),
    }, opt.icon ? icon(opt.icon, 15) : null, label);
  }

  function tabs(value, options, onChange) {
    return h('div.tabs', { role: 'tablist' }, options.map((op) =>
      h('button', { type: 'button', role: 'tab', 'aria-selected': String(op.value === value), onclick: () => onChange(op.value) },
        op.label, op.count !== undefined && op.count !== null ? h('span.count', op.count) : null)));
  }

  function seg(value, options, onChange) {
    return h('div.seg', { role: 'tablist' }, options.map((op) =>
      h('button', { type: 'button', role: 'tab', 'aria-selected': String(op.value === value), onclick: () => onChange(op.value) },
        op.icon ? icon(op.icon, 15) : null, op.label)));
  }

  function table(o) {
    if (!o.rows || !o.rows.length) return h('p.muted', o.empty || '暂无记录');
    const head = h('thead', h('tr', o.columns.map((c) =>
      h('th' + (c.numeric ? '.num' : '') + (c.sticky ? '.sticky' : ''), c.width ? { style: { width: c.width } } : null,
        c.header, c.unit ? h('span.unit', '（' + c.unit + '）') : null))));
    const body = h('tbody', o.rows.map((row, i) => {
      if (row.group) return h('tr.group', h('td', { colspan: o.columns.length }, row.group));
      const key = o.rowKey ? o.rowKey(row, i) : String(i);
      const clickable = !!o.onRow;
      return h('tr', {
        class: [clickable ? 'clickable' : '', key === o.selected ? 'selected' : ''].filter(Boolean).join(' ') || null,
        onclick: clickable ? () => o.onRow(row, key) : null,
        tabindex: clickable ? 0 : null,
        onkeydown: clickable ? (e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); o.onRow(row, key); } } : null,
      }, o.columns.map((c) =>
        h('td' + (c.numeric ? '.num' : '') + (c.sticky ? '.sticky' : ''),
          c.render ? c.render(row, i) : display(row[c.key]))));
    }));
    return h('div.table-wrap', h('table', head, body));
  }

  function facts(rows) {
    return h('dl.facts', rows.filter(Boolean).map(([k, v]) => h('div', h('dt', k), h('dd', v))));
  }

  function metrics(items) {
    return h('div.metrics', items.map(([label, value, unit]) =>
      h('div.metric', h('span', label), h('strong', value, unit ? h('small', unit) : null))));
  }

  function empty(o) {
    return h('div.empty', o.icon ? icon(o.icon, 28) : null, h('b', o.title), o.hint ? h('small', o.hint) : null, o.action || null);
  }

  function bar(ratio, verdict) {
    const pct = Math.max(0, Math.min(1, Number(ratio) || 0)) * 100;
    return h('div.bar' + (verdict ? '.' + verdict : ''), h('i', { style: { width: pct.toFixed(1) + '%' } }));
  }

  /** 蓝图画布：工具条 + SVG + 说明。 */
  function blueprint(o) {
    return h('div.blueprint',
      h('div.canvas-bar', h('b', o.title), h('span.spacer'),
        (o.tools || []).map((t) =>
          h('button.canvas-tool', {
            type: 'button', onclick: t.onClick, disabled: t.disabled || null, title: t.title || t.label || null,
            'aria-pressed': t.pressed === undefined ? null : String(t.pressed),
          }, t.icon ? icon(t.icon, 14) : null, t.label ? h('span', t.label) : null))),
      o.svg ? svg(o.svg, 'draw') : h('div.canvas-empty', o.empty || '暂无可预览的内容'),
      h('div.canvas-foot', h('span', o.caption || ''), o.legend || null));
  }

  /**
   * 带标签、单位、帮助、错误的输入控件。
   * o: {fk, label, unit, help, required, type, step, min, max, rows, options, placeholder,
   *     get, set, ctx, disabled, wide}
   * fk 是字段键（阶段|条目|属性），用于错误定位、聚焦恢复与问题清单跳转。
   */
  function field(o) {
    const ctx = o.ctx;
    const error = ctx.errors[o.fk];
    const id = 'fk-' + o.fk.replace(/[^\w]/g, '_');
    const invalid = error ? 'true' : null;
    let control;
    if (o.options) {
      control = h('select', {
        id, 'data-fk': o.fk, disabled: o.disabled || null, 'aria-invalid': invalid,
        onchange: (e) => ctx.set(o.set, e.target.value, o.fk),
      }, o.options.map((op) => h('option', { value: op.value, selected: String(op.value) === String(o.get()) }, op.label)));
    } else if (o.rows) {
      control = h('textarea', {
        id, rows: o.rows, 'data-fk': o.fk, placeholder: o.placeholder || null, disabled: o.disabled || null,
        'aria-invalid': invalid, spellcheck: 'false',
        oninput: (e) => ctx.set(o.set, e.target.value, o.fk),
        value: o.get() === null || o.get() === undefined ? '' : o.get(),
      });
    } else {
      const isText = o.type === 'text';
      control = h('input', {
        id, type: o.type || 'number', step: o.step === undefined ? 'any' : o.step, min: o.min === undefined ? null : o.min,
        max: o.max === undefined ? null : o.max, 'data-fk': o.fk, placeholder: o.placeholder || null,
        disabled: o.disabled || null, 'aria-invalid': invalid,
        value: o.get() === null || o.get() === undefined ? '' : o.get(),
        oninput: (e) => ctx.set(o.set, isText ? e.target.value : (e.target.value === '' ? null : Number(e.target.value)), o.fk),
      });
    }
    return h('div.field' + (o.wide ? '.wide' : ''),
      h('label.field-label', { for: id }, h('span', o.label), o.required ? h('span.req', '*') : null, o.unit ? h('span.unit', o.unit) : null),
      control,
      o.help ? h('div.field-help', o.help) : null,
      error ? h('div.field-error', { role: 'alert' }, error) : null);
  }

  FW.dom = { h, svg, esc, icon, display, qty, card, chip, notice, btn, tabs, seg, table, facts, metrics, empty, bar, blueprint, field, VERDICT_ICON };
})();

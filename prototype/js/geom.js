/* 几何：截面模板与坐标轮廓、截面特性、预览图形（SVG）。 */
(function () {
  'use strict';
  const FW = window.FW;
  const esc = FW.dom.esc;
  const qty = FW.dom.qty;

  function fail(key, message) {
    const e = new Error(message);
    e.key = key;
    throw e;
  }

  function need(p, key, label) {
    const v = Number(p[key]);
    if (p[key] === null || p[key] === undefined || p[key] === '' || !Number.isFinite(v)) fail(key, label + '必填，且必须是数值');
    if (v <= 0) fail(key, label + '必须大于 0');
    return v;
  }

  /* --- 截面模板 --------------------------------------------------------- */

  /** 单箱单室 / 单箱双室。p: topW cant topT botW botT webT H haunch */
  function box(p, cells) {
    const topW = need(p, 'topW', '顶板宽');
    const cant = Number(p.cant);
    if (!Number.isFinite(cant) || cant < 0) fail('cant', '悬臂长不能为负');
    const topT = need(p, 'topT', '顶板厚');
    const botW = need(p, 'botW', '底板宽');
    const botT = need(p, 'botT', '底板厚');
    const webT = need(p, 'webT', '腹板厚');
    const H = need(p, 'H', '梁高');
    const hz = Math.max(0, Number(p.haunch) || 0);
    if (topW - 2 * cant < botW) fail('cant', '悬臂过长：顶板宽 − 2×悬臂长 必须不小于底板宽');
    if (H - topT - botT <= 2 * hz + 0.05) fail('H', '梁高必须大于 顶板厚 + 底板厚 + 2×梗肋');
    const xo = botW / 2 + (topW - 2 * cant - botW) / 2;
    const xi = xo - webT;
    const bi = botW / 2 - webT;
    if (bi <= hz + 0.02) fail('botW', '底板宽过小：扣除腹板与梗肋后没有净空');
    const outer = [
      [-topW / 2, H], [-topW / 2, H - topT], [-xo, H - topT], [-botW / 2, botT], [-botW / 2, 0],
      [botW / 2, 0], [botW / 2, botT], [xo, H - topT], [topW / 2, H - topT], [topW / 2, H],
    ];
    const hh = H - topT - botT;
    const wall = (xTop, xBot, z) => xBot + (xTop - xBot) * (z - botT) / hh;
    const hole = (xlTop, xlBot, xrTop, xrBot) => {
      if (hz <= 0) return [[xlBot, botT], [xrBot, botT], [xrTop, H - topT], [xlTop, H - topT]];
      const z1 = botT + hz;
      const z2 = H - topT - hz;
      return [
        [xlBot + hz, botT], [xrBot - hz, botT], [wall(xrTop, xrBot, z1), z1], [wall(xrTop, xrBot, z2), z2],
        [xrTop - hz, H - topT], [xlTop + hz, H - topT], [wall(xlTop, xlBot, z2), z2], [wall(xlTop, xlBot, z1), z1],
      ];
    };
    const rings = [{ hole: false, points: outer }];
    if (cells === 1) rings.push({ hole: true, points: hole(-xi, -bi, xi, bi) });
    else rings.push({ hole: true, points: hole(-xi, -bi, -webT / 2, -webT / 2) }, { hole: true, points: hole(webT / 2, webT / 2, xi, bi) });
    return {
      rings,
      dims: [
        { a: [-topW / 2, H], b: [topW / 2, H], text: qty(topW) + ' m', side: 'top' },
        { a: [-botW / 2, 0], b: [botW / 2, 0], text: qty(botW) + ' m', side: 'bottom' },
        { a: [topW / 2, 0], b: [topW / 2, H], text: qty(H) + ' m', side: 'right' },
      ],
    };
  }

  function tbeam(p) {
    const fW = need(p, 'flangeW', '翼缘宽');
    const fT = need(p, 'flangeT', '翼缘厚');
    const wT = need(p, 'webT', '腹板厚');
    const H = need(p, 'H', '梁高');
    if (H <= fT + 0.05) fail('H', '梁高必须大于翼缘厚');
    if (fW <= wT) fail('flangeW', '翼缘宽必须大于腹板厚');
    const outer = [[-fW / 2, H], [fW / 2, H], [fW / 2, H - fT], [wT / 2, H - fT], [wT / 2, 0], [-wT / 2, 0], [-wT / 2, H - fT], [-fW / 2, H - fT]];
    return {
      rings: [{ hole: false, points: outer }],
      dims: [
        { a: [-fW / 2, H], b: [fW / 2, H], text: qty(fW) + ' m', side: 'top' },
        { a: [-wT / 2, 0], b: [wT / 2, 0], text: qty(wT) + ' m', side: 'bottom' },
        { a: [fW / 2, 0], b: [fW / 2, H], text: qty(H) + ' m', side: 'right' },
      ],
    };
  }

  function circlePts(cx, cz, r, n) {
    const pts = [];
    for (let i = 0; i < n; i++) {
      const a = (i / n) * Math.PI * 2;
      pts.push([cx + r * Math.cos(a), cz + r * Math.sin(a)]);
    }
    return pts;
  }

  function hollow(p) {
    const W = need(p, 'W', '板宽');
    const H = need(p, 'H', '板高');
    const d = need(p, 'holeD', '孔径');
    const n = Math.round(need(p, 'holeN', '孔数'));
    if (n < 1 || n > 12) fail('holeN', '孔数须在 1–12 之间');
    if (d >= H - 0.1) fail('holeD', '孔径必须小于 板高 − 0.1 m');
    if (n * d + (n + 1) * 0.12 > W) fail('W', '板宽不足以容纳 ' + n + ' 个孔（孔间净距不小于 0.12 m）');
    const rings = [{ hole: false, points: [[-W / 2, 0], [W / 2, 0], [W / 2, H], [-W / 2, H]] }];
    for (let k = 0; k < n; k++) rings.push({ hole: true, points: circlePts(-W / 2 + (W * (k + 0.5)) / n, H / 2, d / 2, 36) });
    return {
      rings,
      dims: [
        { a: [-W / 2, H], b: [W / 2, H], text: qty(W) + ' m', side: 'top' },
        { a: [W / 2, 0], b: [W / 2, H], text: qty(H) + ' m', side: 'right' },
      ],
    };
  }

  function rect(p) {
    const w = need(p, 'w', '宽');
    const hgt = need(p, 'h', '高');
    return {
      rings: [{ hole: false, points: [[-w / 2, 0], [w / 2, 0], [w / 2, hgt], [-w / 2, hgt]] }],
      dims: [
        { a: [-w / 2, hgt], b: [w / 2, hgt], text: qty(w) + ' m', side: 'top' },
        { a: [w / 2, 0], b: [w / 2, hgt], text: qty(hgt) + ' m', side: 'right' },
      ],
    };
  }

  function circle(p) {
    const d = need(p, 'd', '直径');
    return {
      rings: [{ hole: false, points: circlePts(0, d / 2, d / 2, 48) }],
      dims: [
        { a: [-d / 2, d], b: [d / 2, d], text: '⌀ ' + qty(d) + ' m', side: 'top' },
      ],
    };
  }

  const TEMPLATE_FN = {
    box1: (p) => box(p, 1),
    box2: (p) => box(p, 2),
    tbeam,
    hollow,
    rect,
    circle,
  };

  /** 坐标轮廓：每行「y, z」；用一行 --- 分隔孔洞。 */
  function parsePolygon(text) {
    const groups = String(text || '').split(/^\s*---+\s*$/m);
    const rings = [];
    groups.forEach((group, gi) => {
      const pts = [];
      group.split(/\r?\n/).forEach((line, li) => {
        const t = line.trim();
        if (!t || t.startsWith('#')) return;
        const m = t.split(/[\s,;，；]+/).filter(Boolean).map(Number);
        if (m.length < 2 || !Number.isFinite(m[0]) || !Number.isFinite(m[1])) {
          fail('poly', '第 ' + (gi + 1) + ' 组第 ' + (li + 1) + ' 行不是「y, z」数值坐标');
        }
        pts.push([m[0], m[1]]);
      });
      if (pts.length < 3) fail('poly', '第 ' + (gi + 1) + ' 组轮廓至少需要 3 个点');
      rings.push({ hole: gi > 0, points: pts });
    });
    if (!rings.length) fail('poly', '请输入轮廓坐标');
    return { rings, dims: [] };
  }

  function segmentsCross(a, b, c, d) {
    const o = (p, q, r) => (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0]);
    const d1 = o(a, b, c);
    const d2 = o(a, b, d);
    const d3 = o(c, d, a);
    const d4 = o(c, d, b);
    return d1 * d2 < -1e-12 && d3 * d4 < -1e-12;
  }

  function selfIntersects(points) {
    const n = points.length;
    for (let i = 0; i < n; i++) {
      for (let j = i + 2; j < n; j++) {
        if (i === 0 && j === n - 1) continue;
        if (segmentsCross(points[i], points[(i + 1) % n], points[j], points[(j + 1) % n])) return true;
      }
    }
    return false;
  }

  /** 截面 → 环与尺寸标注；失败时抛出带 key 的错误。 */
  function ringsOf(section) {
    if (section.kind === 'polygon') {
      const out = parsePolygon(section.poly);
      out.rings.forEach((r, i) => {
        if (selfIntersects(r.points)) fail('poly', (i === 0 ? '外轮廓' : '第 ' + i + ' 个孔洞') + '自相交，请检查坐标顺序');
      });
      return out;
    }
    const fn = TEMPLATE_FN[section.tpl];
    if (!fn) fail('tpl', '未选择截面模板');
    return fn(section.params || {});
  }

  /* --- 截面特性 --------------------------------------------------------- */

  /** 面积、形心、对竖轴与水平轴的惯性矩（外环为正，孔洞为负）。 */
  function props(rings) {
    let A = 0;
    let Sy = 0;
    let Sz = 0;
    let Iy0 = 0;
    let Iz0 = 0;
    for (const ring of rings) {
      let pts = ring.points.slice();
      let a = 0;
      pts.forEach((p, i) => {
        const q = pts[(i + 1) % pts.length];
        a += (p[0] * q[1] - q[0] * p[1]) / 2;
      });
      if ((!ring.hole && a < 0) || (ring.hole && a > 0)) {
        pts.reverse();
      }
      for (let i = 0; i < pts.length; i++) {
        const [y1, z1] = pts[i];
        const [y2, z2] = pts[(i + 1) % pts.length];
        const c = y1 * z2 - y2 * z1;
        A += c / 2;
        Sy += ((y1 + y2) * c) / 6;
        Sz += ((z1 + z2) * c) / 6;
        Iy0 += (c * (y1 * y1 + y1 * y2 + y2 * y2)) / 12;
        Iz0 += (c * (z1 * z1 + z1 * z2 + z2 * z2)) / 12;
      }
    }
    if (!(A > 0)) return null;
    const cy = Sy / A;
    const cz = Sz / A;
    return { A, cy, cz, Iy: Iy0 - A * cy * cy, Iz: Iz0 - A * cz * cz };
  }

  /* --- 截面预览 --------------------------------------------------------- */

  function sectionSVG(rings, o) {
    const opt = o || {};
    const pts = rings.flatMap((r) => r.points);
    const ys = pts.map((p) => p[0]);
    const zs = pts.map((p) => p[1]);
    const y0 = Math.min.apply(null, ys);
    const y1 = Math.max.apply(null, ys);
    const z0 = Math.min.apply(null, zs);
    const z1 = Math.max.apply(null, zs);
    const w = y1 - y0 || 1;
    const hg = z1 - z0 || 1;
    const padX = w * 0.14 + 0.7;
    const padT = hg * 0.2 + 0.6;
    const padB = hg * 0.2 + 0.6;
    const W = Math.max(420, opt.W || 760);
    const s = W / (w + 2 * padX);
    const H = (hg + padT + padB) * s;
    const X = (y) => (y - y0 + padX) * s;
    const Z = (z) => (padT + (z1 - z)) * s;
    const f = (v) => v.toFixed(1);
    const path = rings
      .map((r) => r.points.map((p, i) => (i ? 'L' : 'M') + f(X(p[0])) + ' ' + f(Z(p[1]))).join(' ') + ' Z')
      .join(' ');
    let g = '<path d="' + path + '" fill="#1f4d73" stroke="#a8dcf2" stroke-width="1.4" fill-rule="evenodd"/>';
    if (opt.dims && opt.showDims !== false) {
      for (const d of opt.dims) {
        const xa = X(d.a[0]);
        const xb = X(d.b[0]);
        const za = Z(d.a[1]);
        const zb = Z(d.b[1]);
        if (d.side === 'top' || d.side === 'bottom') {
          const y = d.side === 'top' ? Z(z1) - 24 : Z(z0) + 24;
          g += '<path d="M' + f(xa) + ' ' + f(y) + 'H' + f(xb) + 'M' + f(xa) + ' ' + f(y - 5) + 'v10M' + f(xb) + ' ' + f(y - 5) + 'v10" stroke="#7fb6d6" fill="none"/>';
          g += '<text x="' + f((xa + xb) / 2) + '" y="' + f(y - 8) + '" text-anchor="middle" font-size="12" fill="#cfe8f8">' + esc(d.text) + '</text>';
        } else {
          const x = Math.max(xa, xb) + 26;
          g += '<path d="M' + f(x) + ' ' + f(za) + 'V' + f(zb) + 'M' + f(x - 5) + ' ' + f(za) + 'h10M' + f(x - 5) + ' ' + f(zb) + 'h10" stroke="#7fb6d6" fill="none"/>';
          g += '<text x="' + f(x + 10) + '" y="' + f((za + zb) / 2 + 4) + '" font-size="12" fill="#cfe8f8">' + esc(d.text) + '</text>';
        }
      }
    }
    if (opt.props && opt.showCentroid !== false) {
      const cx = X(opt.props.cy);
      const cz = Z(opt.props.cz);
      g += '<path d="M' + f(X(y0) - 10) + ' ' + f(cz) + 'H' + f(X(y1) + 10) + 'M' + f(cx) + ' ' + f(Z(z1) - 10) + 'V' + f(Z(z0) + 10) + '" stroke="#f0b35a" stroke-width="1" stroke-dasharray="6 4" fill="none"/>';
      g += '<circle cx="' + f(cx) + '" cy="' + f(cz) + '" r="4" fill="#f0b35a"/>';
      g += '<text x="' + f(cx + 8) + '" y="' + f(cz - 8) + '" font-size="11" fill="#f6cf8f">形心 (' + esc(qty(opt.props.cy, 3)) + ', ' + esc(qty(opt.props.cz, 3)) + ')</text>';
    }
    return '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ' + W + ' ' + f(H) + '" role="img" aria-label="' + esc(opt.name || '截面') + '轮廓">' + g + '</svg>';
  }

  /* --- 立面预览 --------------------------------------------------------- */

  const BEARING_COLOR = { FIXED: '#f0b35a', GUIDED: '#6fd0a2', POT: '#8fb8ff', ELASTOMERIC: '#cfe8f8' };

  function elevationSVG(br, o) {
    const opt = o || {};
    const W = Math.max(420, opt.W || 900);
    const pad = 46;
    const margin = Math.max(5, br.L * 0.05);
    const xmin = -margin;
    const xmax = br.L + margin;
    const s = (W - 2 * pad) / (xmax - xmin);
    let zmin = -br.maxDepth - 0.3;
    br.subs.forEach((sb) => {
      if (sb.zBottom !== undefined) zmin = Math.min(zmin, sb.zBottom);
    });
    const zTop = 6.8;
    const zBot = zmin - 2.4;
    const H = (zTop - zBot) * s + 2 * pad;
    const X = (x) => pad + (x - xmin) * s;
    const Z = (z) => pad + (zTop - z) * s;
    const f = (v) => v.toFixed(1);
    const rect = (x0, z0, x1, z1, fill, stroke, sw) =>
      '<rect x="' + f(X(x0)) + '" y="' + f(Z(z1)) + '" width="' + f((x1 - x0) * s) + '" height="' + f((z1 - z0) * s) +
      '" fill="' + fill + '" stroke="' + stroke + '" stroke-width="' + (sw || 1) + '"/>';
    let g = '';

    // 支承轴线
    br.xs.forEach((x) => {
      g += '<path d="M' + f(X(x)) + ' ' + f(Z(zTop - 1.2)) + 'V' + f(Z(zBot + 0.6)) + '" stroke="#35506f" stroke-width="1" stroke-dasharray="7 5"/>';
    });

    // 跨径标注
    br.xs.forEach((x, j) => {
      if (j === br.n) return;
      const x1 = br.xs[j + 1];
      const y = Z(5.4);
      g += '<path d="M' + f(X(x)) + ' ' + f(y) + 'H' + f(X(x1)) + 'M' + f(X(x)) + ' ' + f(y - 5) + 'v10M' + f(X(x1)) + ' ' + f(y - 5) + 'v10" stroke="#7fb6d6" fill="none"/>';
      g += '<text x="' + f((X(x) + X(x1)) / 2) + '" y="' + f(y - 7) + '" text-anchor="middle" font-size="12" fill="#cfe8f8">' + esc(qty(br.spans[j], 2)) + ' m</text>';
    });

    // 下部结构
    br.subs.forEach((sb) => {
      if (sb.missing) {
        g += '<text x="' + f(X(sb.x)) + '" y="' + f(Z(-sb.depth - 3)) + '" text-anchor="middle" font-size="12" fill="#ee7a6c">未定义</text>';
        return;
      }
      const sel = opt.sel === sb.id;
      const stroke = sel ? '#ffd27a' : '#8fb8d6';
      const fill = sel ? '#2a5a86' : '#1d4468';
      const sw = sel ? 1.8 : 1;
      const capTop = -sb.depth - sb.gap;
      const capBot = capTop - sb.capH;
      const colBot = capBot - sb.h;
      const pr = sb.params || {};
      if (sb.kind === 'abut') {
        const dir = sb.j === 0 ? -1 : 1;
        const wt = sb.wallT;
        const xa = sb.x - wt / 2;
        const xb = sb.x + wt / 2;
        const bx = dir < 0 ? xa - 0.25 * sb.h : xb;
        const tx = dir < 0 ? xa : xb - 0.25 * sb.h;
        g += '<path d="M' + f(X(tx)) + ' ' + f(Z(capTop)) + 'L' + f(X(bx)) + ' ' + f(Z(colBot)) + 'L' + f(X(dir < 0 ? xb : xa)) + ' ' + f(Z(colBot)) + 'L' + f(X(dir < 0 ? xb : xa)) + ' ' + f(Z(capTop)) + 'Z" fill="' + fill + '" stroke="' + stroke + '" stroke-width="' + sw + '"/>';
        const bw0 = dir < 0 ? xa - 0.5 : xb;
        g += rect(bw0, capTop, bw0 + 0.5, 0.35, fill, stroke, sw);
      } else {
        const wt = sb.colD;
        g += rect(sb.x - sb.capT / 2, capBot, sb.x + sb.capT / 2, capTop, fill, stroke, sw);
        g += rect(sb.x - wt / 2, colBot, sb.x + wt / 2, capBot, fill, stroke, sw);
      }
      const fw = sb.footW;
      const fh = sb.footH;
      g += rect(sb.x - fw / 2, colBot - fh, sb.x + fw / 2, colBot, '#17395a', stroke, sw);
      if (sb.foundation === 'pile') {
        const n = Math.max(1, Math.round(sb.pileN));
        for (let k = 0; k < n; k++) {
          const px = sb.x - fw / 2 + (fw * (k + 0.5)) / n;
          g += rect(px - sb.pileD / 2, colBot - fh - sb.pileL, px + sb.pileD / 2, colBot - fh, '#132f4c', '#6f93b4', 0.8);
        }
      }
      g += '<text x="' + f(X(sb.x)) + '" y="' + f(Z(sb.zBottom) + 13) + '" text-anchor="middle" font-size="11" fill="' + (sel ? '#ffd27a' : '#8fb0cc') + '">' + esc(sb.name) + '</text>';
    });

    // 主梁
    const gap = 0.06;
    br.spans.forEach((span, i) => {
      const xa = br.xs[i] + (br.simple && i > 0 ? gap : 0);
      const xb = br.xs[i + 1] - (br.simple && i < br.n - 1 ? gap : 0);
      const steps = Math.max(8, Math.round(span / 2));
      let d = 'M' + f(X(xa)) + ' ' + f(Z(0));
      for (let k = 1; k <= steps; k++) {
        const x = xa + ((xb - xa) * k) / steps;
        d += 'L' + f(X(x)) + ' ' + f(Z(0));
      }
      for (let k = steps; k >= 0; k--) {
        const x = xa + ((xb - xa) * k) / steps;
        d += 'L' + f(X(x)) + ' ' + f(Z(-br.depthAt(x)));
      }
      g += '<path d="' + d + 'Z" fill="#24567c" stroke="#a8dcf2" stroke-width="1.3"/>';
    });

    // 支座
    if (opt.showBearings !== false) {
      const seen = {};
      br.seats.forEach((seat) => {
        if (seen[seat.x]) return;
        seen[seat.x] = true;
        const col = BEARING_COLOR[seat.family] || '#cfe8f8';
        const zt = -seat.depth - 0.02;
        const zb = -seat.depth - seat.gap;
        g += '<path d="M' + f(X(seat.x - 0.55)) + ' ' + f(Z(zt)) + 'L' + f(X(seat.x + 0.55)) + ' ' + f(Z(zt)) + 'L' + f(X(seat.x)) + ' ' + f(Z(zb)) + 'Z" fill="' + col + '" stroke="#0b213f" stroke-width="0.6"/>';
      });
    }

    // 坐标轴
    const ax = 20;
    const ay = H - 20;
    g += '<path d="M' + ax + ' ' + ay + 'h22" stroke="#ef9a87" stroke-width="1.6"/><path d="M' + ax + ' ' + ay + 'v-22" stroke="#77bcfc" stroke-width="1.6"/>';
    g += '<text x="' + (ax + 26) + '" y="' + (ay + 4) + '" font-size="10" fill="#abc5d7">X</text><text x="' + (ax - 3) + '" y="' + (ay - 26) + '" font-size="10" fill="#abc5d7">Z</text>';
    return '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ' + W + ' ' + f(H) + '" role="img" aria-label="桥梁立面">' + g + '</svg>';
  }

  /** 平面：主梁布置（多片梁时显示梁线与湿接缝）。 */
  function planSVG(br, o) {
    const opt = o || {};
    const W = Math.max(420, opt.W || 900);
    const pad = 40;
    const margin = Math.max(4, br.L * 0.04);
    const deck = Math.max(4, br.deckW || 12);
    const s = (W - 2 * pad) / (br.L + 2 * margin);
    const sy = Math.min(s * 3.2, 220 / deck);
    const H = deck * sy + 2 * pad + 26;
    const X = (x) => pad + (x + margin) * s;
    const Y = (y) => pad + 14 + (deck / 2 - y) * sy;
    const f = (v) => v.toFixed(1);
    let g = '';
    g += '<rect x="' + f(X(0)) + '" y="' + f(Y(deck / 2)) + '" width="' + f(br.L * s) + '" height="' + f(deck * sy) + '" fill="#17395a" stroke="#6f93b4"/>';
    const n = Math.max(1, Math.round(br.girders || 1));
    for (let k = 0; k < n; k++) {
      const y = n > 1 ? (k - (n - 1) / 2) * br.spacing : 0;
      g += '<rect x="' + f(X(0)) + '" y="' + f(Y(y + br.girderW / 2)) + '" width="' + f(br.L * s) + '" height="' + f(br.girderW * sy) + '" fill="#24567c" stroke="#a8dcf2" stroke-width="0.9"/>';
    }
    br.xs.forEach((x, j) => {
      g += '<path d="M' + f(X(x)) + ' ' + f(Y(deck / 2) - 8) + 'V' + f(Y(-deck / 2) + 8) + '" stroke="#35506f" stroke-dasharray="6 4"/>';
      g += '<text x="' + f(X(x)) + '" y="' + f(Y(-deck / 2) + 24) + '" text-anchor="middle" font-size="11" fill="#8fb0cc">' + esc(j === 0 ? '0#' : j === br.xs.length - 1 ? br.n + '#' : j + '#') + '</text>';
    });
    g += '<text x="' + f(X(br.L / 2)) + '" y="' + f(Y(deck / 2) - 8) + '" text-anchor="middle" font-size="11" fill="#cfe8f8">桥面宽 ' + esc(qty(deck, 2)) + ' m · ' + n + ' 片梁</text>';
    if (opt.caption) g += '<text x="' + f(X(0)) + '" y="' + f(H - 12) + '" font-size="11" fill="#abc5d7">' + esc(opt.caption) + '</text>';
    return '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ' + W + ' ' + f(H) + '" role="img" aria-label="桥梁平面">' + g + '</svg>';
  }

  /** 下部结构横断面（顺桥向看）：盖梁、柱、承台、桩（桩身截断表示）。 */
  function pierFrontSVG(sb) {
    const pad = 30;
    const capW = sb.capW || 8;
    const footW = Math.max(capW * 0.75, sb.footW || 6);
    const pileShown = sb.foundation === 'pile' ? Math.min(sb.pileL || 0, 5) : 0;
    const zTop = 0.6;
    const zBot = -(sb.capH + sb.h + sb.footH + pileShown) - 0.8;
    const contentW = Math.max(capW, footW) + 1.2;
    const contentH = zTop - zBot;
    const s = Math.min(560 / contentW, 360 / contentH);
    const W = contentW * s + 2 * pad;
    const H = contentH * s + 2 * pad;
    const X = (y) => pad + (y + contentW / 2) * s;
    const Z = (z) => pad + (zTop - z) * s;
    const f = (v) => v.toFixed(1);
    const rect = (y0, z0, y1, z1, fill) =>
      '<rect x="' + f(X(y0)) + '" y="' + f(Z(z1)) + '" width="' + f((y1 - y0) * s) + '" height="' + f((z1 - z0) * s) + '" fill="' + fill + '" stroke="#a8dcf2" stroke-width="1"/>';
    let g = '';
    const capTop = 0;
    const capBot = -sb.capH;
    const colBot = capBot - sb.h;
    g += rect(-footW / 2, colBot - sb.footH, footW / 2, colBot, '#17395a');
    if (sb.foundation === 'pile') {
      const n = Math.max(1, Math.round(sb.pileN));
      for (let k = 0; k < n; k++) {
        const py = -footW / 2 + (footW * (k + 0.5)) / n;
        g += rect(py - sb.pileD / 2, colBot - sb.footH - pileShown, py + sb.pileD / 2, colBot - sb.footH, '#132f4c');
      }
      const zb = Z(colBot - sb.footH - pileShown);
      g += '<path d="M' + f(X(-footW / 2 - 0.4)) + ' ' + f(zb) + 'h' + f((footW + 0.8) * s) + '" stroke="#7fb6d6" stroke-dasharray="8 4"/>';
      g += '<text x="' + f(X(footW / 2 + 0.5)) + '" y="' + f(zb + 14) + '" font-size="13" fill="#abc5d7">桩长 ' + esc(qty(sb.pileL, 1)) + ' m</text>';
    }
    if (sb.kind === 'abut') {
      g += rect(-capW / 2, capBot, capW / 2, capTop, '#1d4468');
      g += rect(-capW / 2, capTop, -capW / 2 + sb.wallT, 0.55, '#1d4468');
      const n = Math.max(1, Math.round(sb.colN || 2));
      for (let k = 0; k < n; k++) {
        const py = -capW / 2 + (capW * (k + 0.5)) / n;
        g += rect(py - sb.colD / 2, colBot, py + sb.colD / 2, capBot, '#24567c');
      }
    } else if (sb.wall) {
      g += rect(-capW / 2, colBot, capW / 2, capBot, '#24567c');
      g += rect(-capW / 2, capBot, capW / 2, capTop, '#1d4468');
    } else {
      const n = Math.max(1, Math.round(sb.colN || 2));
      for (let k = 0; k < n; k++) {
        const py = -capW / 2 + (capW * (k + 0.5)) / n;
        g += '<circle cx="' + f(X(py)) + '" cy="' + f(Z((capBot + colBot) / 2)) + '" r="' + f((sb.colD / 2) * s) + '" fill="#24567c" stroke="#a8dcf2"/>';
        g += rect(py - sb.colD / 2, colBot, py + sb.colD / 2, capBot, '#24567c');
      }
      g += rect(-capW / 2, capBot, capW / 2, capTop, '#1d4468');
    }
    g += '<path d="M' + f(X(-capW / 2 - 0.5)) + ' ' + f(Z(0)) + 'H' + f(X(capW / 2 + 0.5)) + '" stroke="#7fb6d6" stroke-dasharray="6 4"/>';
    g += '<text x="' + f(X(0)) + '" y="' + f(Z(zTop) - 6) + '" text-anchor="middle" font-size="13" fill="#cfe8f8">盖梁宽 ' + esc(qty(capW, 2)) + ' m · 墩高 ' + esc(qty(sb.h, 2)) + ' m</text>';
    return '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ' + f(W) + ' ' + f(H) + '" preserveAspectRatio="xMidYMid meet" role="img" aria-label="下部结构横断面">' + g + '</svg>';
  }

  /** 支座详图：支座示意 + 六个自由度的约束状态。 */
  function bearingSVG(b) {
    const W = 420;
    const H = 220;
    const side = Math.sqrt(b.area || 0.1);
    const sc = 150 / Math.max(side, 0.3);
    const bw = Math.max(26, Math.min(150, side * sc));
    const bh = Math.max(12, Math.min(46, (b.t || 0.04) * sc * 4));
    const cx = 120;
    const top = 50;
    let g = '';
    g += '<rect x="' + (cx - 110) + '" y="' + (top - 22) + '" width="220" height="22" fill="#24567c" stroke="#a8dcf2"/>';
    g += '<text x="' + cx + '" y="' + (top - 8) + '" text-anchor="middle" font-size="11" fill="#cfe8f8">主梁底</text>';
    g += '<rect x="' + (cx - bw / 2) + '" y="' + top + '" width="' + bw + '" height="' + bh + '" fill="#3b6a94" stroke="#f0b35a" stroke-width="1.4"/>';
    g += '<rect x="' + (cx - 110) + '" y="' + (top + bh) + '" width="220" height="26" fill="#1d4468" stroke="#a8dcf2"/>';
    g += '<text x="' + cx + '" y="' + (top + bh + 17) + '" text-anchor="middle" font-size="11" fill="#cfe8f8">盖梁顶</text>';
    g += '<text x="' + cx + '" y="' + (top + bh + 48) + '" text-anchor="middle" font-size="11" fill="#abc5d7">A = ' + esc(qty(b.area, 4)) + ' m² · t = ' + esc(qty((b.t || 0) * 1000, 0)) + ' mm</text>';
    const names = ['DX', 'DY', 'DZ', 'RX', 'RY', 'RZ'];
    for (let i = 0; i < 6; i++) {
      const k = b.stiffness ? b.stiffness[i] : 0;
      const x = 262 + (i % 2) * 70;
      const y = 34 + Math.floor(i / 2) * 52;
      const fixed = !Number.isFinite(k);
      const on = fixed || k > 0;
      g += '<rect x="' + x + '" y="' + y + '" width="60" height="42" rx="4" fill="' + (fixed ? '#5a4a22' : on ? '#1f4d73' : '#102540') + '" stroke="' + (on ? '#f0b35a' : '#35506f') + '"/>';
      g += '<text x="' + (x + 30) + '" y="' + (y + 17) + '" text-anchor="middle" font-size="11" fill="#cfe8f8">' + names[i] + '</text>';
      g += '<text x="' + (x + 30) + '" y="' + (y + 33) + '" text-anchor="middle" font-size="10" fill="' + (on ? '#f6cf8f' : '#6f8aa8') + '">' + (fixed ? '固定' : on ? esc(qty(k, 0)) : '自由') + '</text>';
    }
    return '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ' + W + ' ' + H + '" role="img" aria-label="支座详图">' + g + '</svg>';
  }

  /** 荷载简图。 */
  function loadSVG(c) {
    const W = 420;
    const H = 150;
    const x0 = 50;
    const x1 = 370;
    const y = 96;
    let g = '<path d="M' + x0 + ' ' + y + 'H' + x1 + '" stroke="#a8dcf2" stroke-width="3"/>';
    g += '<path d="M' + (x0 - 10) + ' ' + (y + 16) + 'l10-16 10 16Z M' + (x1 - 10) + ' ' + (y + 16) + 'l10-16 10 16Z" fill="#24567c" stroke="#a8dcf2"/>';
    if (!c.supported) {
      g += '<text x="210" y="60" text-anchor="middle" font-size="13" fill="#f0b35a">后端暂无该工况的生成器，不会写入 MIDAS</text>';
      g += '<text x="210" y="80" text-anchor="middle" font-size="11" fill="#abc5d7">在「问题清单」中列为待补项</text>';
    } else if (c.type === 'self_weight') {
      for (let x = x0 + 8; x < x1; x += 22) g += '<path d="M' + x + ' ' + (y - 42) + 'v32m-4-6 4 6 4-6" stroke="#8fd0f0" fill="none"/>';
      g += '<text x="210" y="' + (y - 50) + '" text-anchor="middle" font-size="11" fill="#cfe8f8">γ = 1.0 · 程序自动施加</text>';
    } else if (c.type === 'uniform') {
      const v = Number(c.params.value) || 0;
      g += '<rect x="' + x0 + '" y="' + (y - 44) + '" width="' + (x1 - x0) + '" height="10" fill="#24567c" stroke="#8fd0f0"/>';
      for (let x = x0 + 8; x < x1; x += 22) g += '<path d="M' + x + ' ' + (y - 34) + 'v26m-4-6 4 6 4-6" stroke="#8fd0f0" fill="none"/>';
      g += '<text x="210" y="' + (y - 52) + '" text-anchor="middle" font-size="11" fill="#cfe8f8">q = ' + esc(qty(v, 2)) + ' kN/m</text>';
    } else if (c.type === 'point') {
      const v = Number(c.params.value) || 0;
      g += '<path d="M210 ' + (y - 56) + 'v46m-6-8 6 8 6-8" stroke="#f0b35a" stroke-width="2" fill="none"/>';
      g += '<text x="210" y="' + (y - 62) + '" text-anchor="middle" font-size="11" fill="#f6cf8f">P = ' + esc(qty(v, 1)) + ' kN</text>';
    } else if (c.type === 'temperature') {
      const v = Number(c.params.value) || 0;
      g += '<path d="M' + (x0 - 18) + ' ' + y + 'h-14m6-5-6 5 6 5M' + (x1 + 18) + ' ' + y + 'h14m-6-5 6 5-6 5" stroke="#f0b35a" fill="none"/>';
      g += '<text x="210" y="' + (y - 30) + '" text-anchor="middle" font-size="12" fill="#f6cf8f">ΔT = ' + esc(qty(v, 1)) + ' °C（整体升降温）</text>';
    } else if (c.type === 'settlement') {
      const v = Number(c.params.dz) || 0;
      g += '<path d="M' + x0 + ' ' + (y + 20) + 'v22m-5-6 5 6 5-6M' + x1 + ' ' + (y + 20) + 'v22m-5-6 5 6 5-6" stroke="#f0b35a" stroke-width="2" fill="none"/>';
      g += '<text x="210" y="' + (y - 30) + '" text-anchor="middle" font-size="12" fill="#f6cf8f">支座沉降 Δz = ' + esc(qty(v * 1000, 0)) + ' mm</text>';
    } else if (c.type === 'moving') {
      for (let k = 0; k < 3; k++) g += '<path d="M' + (x0 + 20) + ' ' + (y - 30 - k * 14) + 'H' + (x1 - 20) + 'm-8-5 8 5-8 5" stroke="#8fd0f0" fill="none"/>';
      g += '<text x="210" y="' + (y - 78) + '" text-anchor="middle" font-size="11" fill="#cfe8f8">车道 ' + esc(c.params.lanes || 3) + ' 条</text>';
    }
    return '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ' + W + ' ' + H + '" role="img" aria-label="荷载简图">' + g + '</svg>';
  }

  FW.geom = { ringsOf, props, sectionSVG, elevationSVG, planSVG, pierFrontSVG, bearingSVG, loadSVG, parsePolygon, selfIntersects, BEARING_COLOR };
})();

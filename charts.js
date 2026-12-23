// Copied from web/charts.js by radar/showcase.py. Change it there.
// Three chart forms (bar, line, dot-with-interval) drawn as SVG on squared paper, with tooltips and a table of the same numbers.
const NS = 'http://www.w3.org/2000/svg';
const COLORS = ['var(--s1)', 'var(--s2)', 'var(--s3)', 'var(--s4)'];
const ctx = document.createElement('canvas').getContext('2d');
const FONT = '13px "Segoe UI Variable Text","Segoe UI",system-ui,sans-serif';

function h(tag, attrs = {}, ...kids) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v == null || v === false) continue;
    if (k.startsWith('on')) el.addEventListener(k.slice(2), v); else el.setAttribute(k, v === true ? '' : v);
  }
  el.append(...kids.flat(3).filter(k => k != null && k !== false).map(k => k instanceof Node ? k : String(k)));
  return el;
}
function s(tag, attrs = {}, ...kids) {
  const el = document.createElementNS(NS, tag);
  for (const [k, v] of Object.entries(attrs)) if (v != null) el.setAttribute(k, v);
  el.append(...kids.flat().filter(k => k != null));
  return el;
}

function fmt(v, unit = '') {
  const a = Math.abs(v);
  let t;
  if (a !== 0 && a < 0.001) t = v.toExponential(1);
  else {
    const digits = a >= 100 ? 0 : a >= 10 ? 1 : a >= 1 ? 2 : 3;
    t = v.toLocaleString('en', { maximumFractionDigits: Number.isInteger(v) ? 0 : digits });
  }
  t = t.replace('-', '\u2212');
  if (!unit) return t;
  return unit === '%' || unit === 'x' ? t + unit : `${t} ${unit}`;
}
const short = spec => (/^(%|x|)$/.test(spec.unit) || !spec.y_label.toLowerCase().includes(spec.unit.toLowerCase()) ? spec.unit : '');
const width = t => { ctx.font = FONT; return ctx.measureText(t).width; };

function wrap(text, max, lines = 3) {
  const out = [''];
  for (const w of String(text).split(/\s+/)) {
    const next = out.at(-1) ? `${out.at(-1)} ${w}` : w;
    if (width(next) <= max || !out.at(-1)) out[out.length - 1] = next; else out.push(w);
  }
  if (out.length > lines) { out.length = lines; out[lines - 1] = out[lines - 1].replace(/.{0,2}$/, '\u2026'); }
  return out;
}

// An axis label on one line, or two if it has to be. Also says how much height the second line takes.
function label(text, x, y, max, anchor = 'start') {
  const rows = wrap(text, max, 2);
  return [s('text', { class: 'lab', 'text-anchor': anchor }, rows.map((r, j) => s('tspan', { x, y: y + j * 16 }, r))), (rows.length - 1) * 16];
}

function ticks(lo, hi, n) {
  const span = hi - lo || 1, mag = 10 ** Math.floor(Math.log10(span));
  const make = step => { const out = []; for (let v = Math.ceil(lo / step - 1e-9) * step; v <= hi + step * 1e-6; v += step) out.push(+v.toPrecision(10)); return out; };
  // Round steps, widest first: the first that gives a readable number of ticks (never fewer than two).
  const sets = [5, 2.5, 2, 1, 0.5, 0.25, 0.2, 0.1, 0.05].map(m => make(m * mag));
  return sets.findLast(t => t.length >= 2 && t.length <= Math.max(3, n)) || sets.find(t => t.length >= 2) || sets.at(-1);
}
function range(spec, zero) {
  const all = spec.series.flatMap(r => r.points.flatMap(p => [p.y, p.lo, p.hi])).filter(v => v != null);
  let lo = Math.min(...all), hi = Math.max(...all);
  if (zero || (lo > 0 && lo < hi * 0.4)) lo = Math.min(0, lo);
  if (zero) hi = Math.max(0, hi);
  if (lo === hi) { lo -= 1; hi += 1; }
  const pad = (hi - lo) * 0.06;
  return [lo === 0 ? 0 : lo - pad, hi === 0 ? 0 : hi + pad];
}

const tip = () => document.getElementById('tip');
function hover(el, text) {
  const put = (x, y) => {
    const t = tip(); t.textContent = text; t.style.whiteSpace = 'pre-line'; t.hidden = false;
    const r = t.getBoundingClientRect();
    t.style.left = `${Math.max(8, Math.min(innerWidth - r.width - 8, x + 14))}px`;
    t.style.top = `${y + r.height + 24 > innerHeight ? y - r.height - 12 : y + 16}px`;
  };
  if (el.tagName !== 'a') { el.setAttribute('tabindex', '0'); el.setAttribute('role', 'img'); }
  el.setAttribute('aria-label', text.replace(/\n/g, ', '));
  el.addEventListener('pointermove', e => put(e.clientX, e.clientY));
  el.addEventListener('pointerleave', () => { tip().hidden = true; });
  el.addEventListener('focus', () => { const r = el.getBoundingClientRect(); put(r.left + r.width / 2, r.top + r.height / 2); });
  el.addEventListener('blur', () => { tip().hidden = true; });
  return el;
}
const say = (spec, r, p) => {
  const x = typeof p.x === 'number' && spec.x_label ? `${spec.x_label}: ${fmt(p.x)}` : p.x;
  const band = p.lo != null && p.hi != null ? `\nInterval ${fmt(p.lo, spec.unit)} to ${fmt(p.hi, spec.unit)}` : '';
  return `${x}\n${spec.series.length > 1 ? r.name + ': ' : ''}${fmt(p.y, spec.unit)}${band}`;
};

// Categories down the side, values across: long names stay readable.
function rows(spec, W) {
  const cats = [...new Set(spec.series.flatMap(r => r.points.map(p => String(p.x))))];
  const k = spec.series.length, isBar = spec.kind === 'bar';
  const [lo, hi] = range(spec, isBar);
  const labelW = Math.min(W * 0.38, Math.max(...cats.map(width)) + 2);
  const names = cats.map(c => wrap(c, labelW));
  const thick = isBar ? (k === 1 ? 18 : k === 2 ? 13 : 10) : 14, gap = isBar ? 2 : 0;
  const bandH = names.map(n => Math.max(k * (thick + gap) + 14, n.length * 16 + 10));
  const valW = Math.max(...spec.series.flatMap(r => r.points.map(p => width(fmt(p.y, short(spec)))))) + 12;
  const x0 = labelW + 12, x1 = W - valW - 2, H = bandH.reduce((a, b) => a + b, 0);
  const X = v => x0 + (v - lo) / (hi - lo) * (x1 - x0);
  const [under, more] = label(spec.y_label, x0, H + 37, W - x0);
  const svg = s('svg', { class: 'draw', viewBox: `0 0 ${W} ${H + 44 + more}`, height: H + 44 + more });
  const tk = ticks(lo, hi, Math.max(2, Math.floor((x1 - x0) / 75)));
  for (const t of tk) svg.append(s('line', { x1: X(t), x2: X(t), y1: 0, y2: H, stroke: 'var(--axis)', 'stroke-width': t === 0 ? 1.5 : 0.6 }),
    s('text', { class: 'tick', x: X(t), y: H + 17, 'text-anchor': 'middle' }, fmt(t, spec.unit === '%' ? '%' : '')));
  svg.append(under);
  let y = 0;
  cats.forEach((c, i) => {
    const mid = y + bandH[i] / 2, n = names[i];
    svg.append(s('text', { x: labelW, 'text-anchor': 'end' }, n.map((t, j) => s('tspan', { x: labelW, y: mid + 4.5 + (j - (n.length - 1) / 2) * 16 }, t))));
    spec.series.forEach((r, j) => {
      const p = r.points.find(q => String(q.x) === c);
      if (!p) return;
      const top = mid - k * (thick + gap) / 2 + j * (thick + gap), cy = top + thick / 2, col = COLORS[j];
      const g = s('g', { class: 'pt' });
      const hasBand = p.lo != null && p.hi != null;
      if (isBar) {
        const a = X(0), b = X(p.y), w = Math.abs(b - a), rr = Math.min(4, w), d = b >= a ? 1 : -1;
        if (w > 0.5) g.append(s('path', { fill: col, d: `M${a} ${top}H${b - d * rr}Q${b} ${top} ${b} ${top + rr}V${top + thick - rr}Q${b} ${top + thick} ${b - d * rr} ${top + thick}H${a}Z` }));
        if (hasBand) g.append(s('path', { d: `M${X(p.lo)} ${cy}H${X(p.hi)}M${X(p.lo)} ${cy - 3.5}v7M${X(p.hi)} ${cy - 3.5}v7`, stroke: 'var(--ink)', 'stroke-width': 1.5, fill: 'none' }));
      } else {
        if (hasBand) g.append(s('line', { x1: X(p.lo), x2: X(p.hi), y1: cy, y2: cy, stroke: col, 'stroke-width': 2.5, 'stroke-linecap': 'round' }));
        g.append(s('circle', { cx: X(p.y), cy, r: 5, fill: col, stroke: 'var(--sheet)', 'stroke-width': 2 }));
      }
      const end = Math.max(X(p.y), hasBand ? X(p.hi) : 0, isBar ? X(0) : 0);
      g.append(s('text', { class: 'val', x: end + 7, y: cy + 4.5 }, fmt(p.y, short(spec))));
      g.append(s('rect', { class: 'hit', x: x0, y: top - 1, width: W - x0, height: thick + 2 }));
      svg.append(hover(g, say(spec, r, p)));
    });
    y += bandH[i];
  });
  return svg;
}

// Numeric x: lines, or dots with intervals.
function xy(spec, W) {
  const [over, top] = label(spec.y_label, 0, 12, W);
  const H = Math.round(Math.min(300, Math.max(190, W * 0.52))) + top;
  const xs = spec.series.flatMap(r => r.points.map(p => p.x));
  const [lo, hi] = range(spec, false), yt = ticks(lo, hi, 5);
  const x0 = Math.max(...yt.map(t => width(fmt(t, spec.unit === '%' ? '%' : '')))) + 10, x1 = W - 14, y0 = 26 + top, y1 = H - 6, mid = (x0 + x1) / 2;
  const xmin = Math.min(...xs), xmax = Math.max(...xs);
  const log = xmin > 0 && xmax / xmin >= 50, f = log ? Math.log10 : v => v;
  const X = v => x0 + 8 + (xmax === xmin ? 0.5 : (f(v) - f(xmin)) / (f(xmax) - f(xmin))) * (x1 - x0 - 16);
  const Y = v => y1 - (v - lo) / (hi - lo) * (y1 - y0);
  const [under, more] = label(spec.x_label + (log ? ' (log scale)' : ''), mid, y1 + 40, 2 * Math.min(mid, W - mid), 'middle');
  const svg = s('svg', { class: 'draw', viewBox: `0 0 ${W} ${H + 42 + more}`, height: H + 42 + more });
  svg.append(over, under);
  for (const t of yt) svg.append(s('line', { x1: x0, x2: x1, y1: Y(t), y2: Y(t), stroke: 'var(--axis)', 'stroke-width': t === 0 ? 1.5 : 0.6 }),
    s('text', { class: 'tick', x: x0 - 7, y: Y(t) + 4.5, 'text-anchor': 'end' }, fmt(t, spec.unit === '%' ? '%' : '')));
  const distinct = [...new Set(xs)].sort((a, b) => a - b);
  let last = -1e9;
  for (const t of (distinct.length <= 9 ? distinct : ticks(xmin, xmax, Math.floor(W / 90)))) {
    const w = width(fmt(t));
    if (X(t) - w / 2 < last + 10) continue;
    last = X(t) + w / 2;
    svg.append(s('text', { class: 'tick', x: X(t), y: y1 + 20, 'text-anchor': 'middle' }, fmt(t)));
  }
  const dodge = spec.kind === 'dot' ? 7 : 0;
  spec.series.forEach((r, j) => {
    const pts = [...r.points].sort((a, b) => a.x - b.x), col = COLORS[j], dx = (j - (spec.series.length - 1) / 2) * dodge;
    if (spec.kind === 'line') {
      const band = pts.filter(p => p.lo != null && p.hi != null);
      if (band.length > 1) svg.append(s('path', { fill: col, opacity: 0.13, d: `M${band.map(p => `${X(p.x)} ${Y(p.hi)}`).join('L')}L${band.toReversed().map(p => `${X(p.x)} ${Y(p.lo)}`).join('L')}Z` }));
      svg.append(s('path', { fill: 'none', stroke: col, 'stroke-width': 2.2, 'stroke-linejoin': 'round', 'stroke-linecap': 'round', d: `M${pts.map(p => `${X(p.x)} ${Y(p.y)}`).join('L')}` }));
    }
    for (const p of pts) {
      const g = s('g', { class: 'pt' });
      if (spec.kind === 'dot' && p.lo != null && p.hi != null) g.append(s('line', { x1: X(p.x) + dx, x2: X(p.x) + dx, y1: Y(p.lo), y2: Y(p.hi), stroke: col, 'stroke-width': 2.5, 'stroke-linecap': 'round' }));
      g.append(s('circle', { cx: X(p.x) + dx, cy: Y(p.y), r: pts.length > 25 ? 2.5 : 4.5, fill: col, stroke: 'var(--sheet)', 'stroke-width': pts.length > 25 ? 0 : 2 }), s('circle', { class: 'hit', cx: X(p.x) + dx, cy: Y(p.y), r: 13 }));
      svg.append(hover(g, say(spec, r, p)));
    }
  });
  return svg;
}

function table(spec) {
  const cats = [...new Set(spec.series.flatMap(r => r.points.map(p => p.x)))];
  const cell = p => p == null ? '' : fmt(p.y, spec.unit) + (p.lo != null && p.hi != null ? ` (${fmt(p.lo)} to ${fmt(p.hi)})` : '');
  return h('div', { class: 'scroll' }, h('table', {},
    h('thead', {}, h('tr', {}, h('th', {}, spec.x_label || ''), spec.series.map(r => h('th', { class: 'n' }, r.name)))),
    h('tbody', {}, cats.map(c => h('tr', {}, h('td', {}, typeof c === 'number' ? fmt(c) : c), spec.series.map(r => h('td', { class: 'n' }, cell(r.points.find(p => p.x === c)))))))));
}

function chart(spec, { small = false } = {}) {
  const plot = h('div', { class: 'plot squared' });
  const holder = h('div');
  if (spec.series.length > 1) plot.append(h('ul', { class: 'legend' }, spec.series.map((r, i) => h('li', {}, h('i', { style: `background:${COLORS[i]}` }), r.name))));
  plot.append(holder);
  const numeric = spec.series.every(r => r.points.every(p => typeof p.x === 'number')) && spec.kind !== 'bar';
  let seen = 0;
  new ResizeObserver(([e]) => {
    const W = Math.round(e.contentRect.width);
    if (W < 40 || W === seen) return;
    seen = W;
    holder.replaceChildren((numeric ? xy : rows)(spec, W));
  }).observe(holder);
  return h('figure', { class: 'chart' }, h('figcaption', {}, spec.title), plot,
    h('p', { class: 'from' }, small ? spec.source : `${spec.source}.${spec.note ? ' ' + spec.note : ''}`.replace('..', '.')),
    small ? null : h('details', {}, h('summary', {}, 'Show the numbers'), table(spec)));
}

// SVG charts as HTML strings. Each one labels its values so colour never carries meaning alone.
import { esc, num, usd } from "./lib.js";

const FILLS = ["var(--lavender)", "var(--ink)", "var(--accent)", "var(--peach)", "var(--rose)"];

// Stage funnel: a column per stage with its count, over a band that narrows stage to stage.
export function funnel(stages, height = 150) {
  const max = Math.max(1, ...stages.map((s) => s.n));
  const w = 100 / stages.length;
  const y = (n) => height - Math.max(10, (n / max) * (height - 12));
  const paths = stages.map((s, i) => {
    const x0 = i * w, x1 = x0 + w - 0.6, mid = (x0 + x1) / 2;
    const y0 = y(s.n), y1 = y(stages[i + 1]?.n ?? s.n * 0.85);
    return `<path class="f-band" data-i="${i}" d="M${x0},${y0} C${mid},${y0} ${mid},${y1} ${x1},${y1} L${x1},${height} L${x0},${height} Z" fill="${FILLS[i % FILLS.length]}"/>`;
  }).join("");
  return `<div class="funnel">
    <div class="funnel-cols" style="grid-template-columns:repeat(${stages.length},1fr)">
      ${stages.map((s, i) => `<${s.href ? `button data-go="${s.href}"` : "div"} class="f-col" data-i="${i}"><div class="f-label">${esc(s.stage)}</div><div class="f-val tabular">${num(s.n)}</div><div class="f-sub">${esc(s.sub || (s.n === 1 ? "business" : "businesses"))}</div></${s.href ? "button" : "div"}>`).join("")}
    </div>
    <svg class="chart" viewBox="0 0 100 ${height}" preserveAspectRatio="none" width="100%" height="${height}" role="img" aria-label="${esc(stages.map((s) => `${s.stage}: ${s.n}`).join(", "))}" style="margin-top:14px;display:block">${paths}</svg>
  </div>`;
}

function niceMax(v) {
  const p = 10 ** Math.floor(Math.log10(Math.max(1, v)));
  const f = v / p;
  return (f <= 1 ? 1 : f <= 2 ? 2 : f <= 2.5 ? 2.5 : f <= 5 ? 5 : 10) * p;
}

// Vertical bars. The highlighted bar (default: the latest) carries its value; others show it on hover.
export function bars(data, { x, y, format = num, highlight, height = 170 } = {}) {
  const max = niceMax(Math.max(1, ...data.map(y)));
  const active = highlight ?? data.length - 1;
  const ticks = [1, 0.5, 0].map((f) => `<span>${esc(format(Math.round(max * f)))}</span>`).join("");
  const cols = data.map((d, i) => {
    const h = Math.max(1.5, (y(d) / max) * 100);
    return `<div class="bar-col ${i === active ? "on" : ""}" title="${esc(`${x(d)}: ${format(y(d))}`)}"><i style="height:${h}%"><span class="bar-tip">${esc(format(y(d)))}</span></i></div>`;
  }).join("");
  return `<div class="bars" style="--h:${height}px">
    <div class="bars-y">${ticks}</div>
    <div><div class="bars-plot" role="img" aria-label="${esc(data.map((d) => `${x(d)}: ${format(y(d))}`).join(", "))}">${cols}</div>
    <div class="bars-x" style="grid-template-columns:repeat(${data.length},1fr)">${data.map((d, i) => `<span class="${i === active ? "on" : ""}">${esc(x(d))}</span>`).join("")}</div></div>
  </div>`;
}

// A few line series with the last value written at the end of each line.
export function lines(series, { height = 160, format = num } = {}) {
  const vals = series.flatMap((s) => s.points.map((p) => p.y)).filter((v) => v != null);
  const min = Math.min(...vals), max = Math.max(...vals);
  const n = Math.max(...series.map((s) => s.points.length));
  const W = 100, px = (i) => (i / Math.max(1, n - 1)) * W, py = (v) => height - 8 - ((v - min) / Math.max(1, max - min)) * (height - 20);
  const paths = series.map((s) => {
    const d = s.points.map((p, i) => (p.y == null ? null : `${i ? "L" : "M"}${px(i)},${py(p.y)}`)).filter(Boolean).join(" ");
    return `<path d="${d}" fill="none" stroke="${s.color}" stroke-width="${s.strong ? 2.6 : 1.6}" ${s.dash ? 'stroke-dasharray="4 3"' : ""} vector-effect="non-scaling-stroke"/>`;
  }).join("");
  const grid = [0.25, 0.5, 0.75].map((f) => `<line x1="0" x2="${W}" y1="${height * f}" y2="${height * f}" stroke="var(--quiet)" vector-effect="non-scaling-stroke"/>`).join("");
  const legend = series.map((s) => `<span><i style="background:${s.color}"></i>${esc(s.name)} <b class="tabular">${esc(format(s.points.at(-1)?.y))}</b></span>`).join("");
  return `<svg class="chart" viewBox="0 0 ${W} ${height}" preserveAspectRatio="none" width="100%" height="${height}" role="img" aria-label="${esc(series.map((s) => `${s.name}: ${format(s.points.at(-1)?.y)}`).join(", "))}">${grid}${paths}</svg>
    <div class="legend" style="margin-top:8px">${legend}</div>`;
}

// Paired horizontal bars: spend against money raised, per row.
export function pairBars(rows, { label, a, b, aName, bName, format = usd }) {
  const max = Math.max(1, ...rows.flatMap((r) => [a(r), b(r)]));
  const bar = (v, c) => `<div style="display:flex;align-items:center;gap:6px"><div style="height:8px;width:${(v / max) * 100}%;min-width:2px;background:${c};border-radius:999px"></div><span class="tabular" style="font-size:11px;font-weight:700;color:var(--ink-2)">${esc(format(v))}</span></div>`;
  return `<div style="display:flex;flex-direction:column;gap:10px">
    <div class="legend"><span><i style="background:var(--ink)"></i>${esc(aName)}</span><span><i style="background:var(--accent)"></i>${esc(bName)}</span></div>
    ${rows.map((r) => `<div style="display:grid;grid-template-columns:150px 1fr;gap:10px;align-items:center">
      <div style="font-size:12px;font-weight:700;overflow:hidden;text-overflow:ellipsis;white-space:nowrap" title="${esc(label(r))}">${esc(label(r))}</div>
      <div style="display:flex;flex-direction:column;gap:3px">${bar(a(r), "var(--ink)")}${bar(b(r), "var(--accent)")}</div></div>`).join("")}
  </div>`;
}

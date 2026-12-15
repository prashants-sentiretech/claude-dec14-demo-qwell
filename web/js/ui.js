// HTML builders for the shared pieces: cards, KPI tiles, chips, tables, metric values and checks.
import { esc, icon, num, usd, pct, tint, initials } from "./lib.js";

export const card = ({ title, meta, actions = "", body, cls = "", tight }) => `
  <section class="card ${tight ? "tight" : ""} ${cls}">
    ${title || actions ? `<div class="card-head"><div>${title ? `<h2>${esc(title)}</h2>` : ""}${meta ? `<div class="meta">${meta}</div>` : ""}</div>${actions ? `<div class="actions">${actions}</div>` : ""}</div>` : ""}
    ${body}
  </section>`;

export const chip = (text, cls = "", title = "") => `<span class="chip ${cls}" ${title ? `title="${esc(title)}"` : ""}>${esc(text)}</span>`;
export const demo = () => `<span class="demo-tag" title="Generated for the demo, not from QWELL's data">demo</span>`;

export const kpi = ({ ic, label, value, sub, chipHtml = "", href }) => `
  <${href ? `button data-go="${href}"` : "div"} class="card tight kpi">
    <div class="k-top">${ic ? icon(ic, 16) : ""}<span>${esc(label)}</span>${href ? icon("chevron", 16) : ""}</div>
    <div class="k-val tabular">${value}${chipHtml}</div>
    ${sub ? `<div class="k-sub">${sub}</div>` : ""}
  </${href ? "button" : "div"}>`;

// Marks work Claude did, so people can tell what was prepared for them.
const SPARK = '<svg width="12" height="12" viewBox="0 0 24 24" aria-hidden="true"><path fill="currentColor" d="M12 2c.6 4.6 2.4 7.4 10 10-7.6 2.6-9.4 5.4-10 10-.6-4.6-2.4-7.4-10-10 7.6-2.6 9.4-5.4 10-10z"/></svg>';
export const byClaude = (text = "Claude") => `<span class="by-claude">${SPARK}${esc(text)}</span>`;

// A quote with the ask highlighted.
export function marked(text = "", hl = "") {
  const t = esc(text), h = hl ? esc(hl) : "";
  return h && t.includes(h) ? t.replace(h, `<mark>${h}</mark>`) : t;
}

export const empty = (text) => `<div class="empty">${esc(text)}</div>`;
export const skeleton = (h = 160) => `<div class="skeleton" style="height:${h}px"></div>`;

export function table(columns, rows, { onRowAttr, emptyText = "Nothing here yet." } = {}) {
  if (!rows?.length) return empty(emptyText);
  return `<div class="table-wrap"><table>
    <thead><tr>${columns.map((c) => `<th class="${c.num ? "num" : ""}">${esc(c.label)}</th>`).join("")}</tr></thead>
    <tbody>${rows.map((r) => `<tr ${onRowAttr ? `class="click" ${onRowAttr(r)}` : ""}>${columns.map((c) => `<td class="${c.num ? "num" : ""}" data-label="${esc(c.label)}">${c.render ? c.render(r) : esc(r[c.key] ?? "—")}</td>`).join("")}</tr>`).join("")}</tbody>
  </table></div>`;
}

export const checkRow = (c) => {
  const ok = c.ok, warn = c.ok && c.warning;
  const color = ok ? (warn ? "var(--warn)" : "var(--ok)") : "var(--bad)";
  return `<div class="check"><span style="color:${color}">${icon(ok ? (warn ? "alert" : "check") : "x", 16)}</span>
    <div><div>${esc(c.label)}</div>${c.detail ? `<div class="d">${esc(c.detail)}</div>` : ""}</div></div>`;
};

export const progress = (v) => `<div class="progress" role="progressbar" aria-valuenow="${v || 0}" aria-valuemin="0" aria-valuemax="100"><i style="transform:scaleX(${Math.min(1, Math.max(0, (v || 0) / 100))})"></i></div>`;

export function fmtMetric(m) {
  if (m.withheld) return "Hidden";
  if (m.value == null) return "—";
  if (m.unit === "USD") return usd(m.value);
  if (m.unit === "percent") return pct(m.value);
  return num(m.value, 1);
}

// A number that opens its provenance (period, last update, definition, numerator, denominator).
const METRICS = new Map();
export function metricValue(m, shown) {
  const id = `m${METRICS.size + 1}`;
  METRICS.set(id, m);
  return `<button class="metric-btn" data-metric="${id}" title="Where this number comes from"><span class="tabular">${shown ?? fmtMetric(m)}</span></button>`;
}

export const metricOf = (btn) => METRICS.get(btn.dataset.metric);

export function metricPopover(btn) {
  document.querySelectorAll(".pop").forEach((p) => p.remove());
  const m = METRICS.get(btn.dataset.metric);
  if (!m) return;
  const row = (k, v) => (v ? `<dt>${k}</dt><dd>${esc(v)}</dd>` : "");
  const counts = m.counts || {};
  const pop = document.createElement("div");
  pop.className = "pop";
  pop.setAttribute("role", "dialog");
  pop.innerHTML = `<b>${esc(m.label)}</b>
    ${m.withheld ? `<div style="margin-top:6px">${esc(m.withheld_reason)}. It's shown as hidden, never as zero.</div>` : ""}
    <dl>${row("What it counts", m.definition)}${row("Covers", m.period)}${row("Updated", m.as_of)}
    ${counts.denominator != null ? row("Out of", `${num(counts.numerator)} of ${num(counts.denominator)}`) : m.denominator ? row("Out of", m.denominator) : ""}
    ${row("Keep in mind", m.caveats)}</dl>`;
  const r = btn.getBoundingClientRect();
  pop.style.top = `${r.bottom + window.scrollY + 8}px`;
  pop.style.left = `${Math.min(r.left + window.scrollX, window.innerWidth - 340)}px`;
  document.body.append(pop);
}

export const seg = (name, value, options) => `<div class="seg" role="group">${options.map((o) => `<button data-seg="${name}" data-value="${o.value}" aria-pressed="${o.value === value}">${esc(o.label)}</button>`).join("")}</div>`;

// ---------- Dropdown and lookup ----------
// Both render as strings, keep their value in data-value, and fire a bubbling "pick" event
// ({ detail: { value, label } }) so pages listen the same way for either.
export function dropdown(name, value, options, { label = "", disabled = false } = {}) {
  const cur = options.find((o) => o.value === value) || options[0];
  return `<div class="dd" data-dd="${esc(name)}" data-value="${esc(cur?.value ?? "")}">
    <button type="button" class="dd-btn" aria-haspopup="listbox" aria-expanded="false" ${disabled ? "disabled" : ""} ${label ? `aria-label="${esc(label)}"` : ""}>
      <span class="dd-label">${esc(cur?.label ?? "")}</span>${icon("chevron", 14, 'class="dd-caret"')}</button>
    <div class="dd-menu" role="listbox" hidden>${options.map((o) => `<button type="button" role="option" data-v="${esc(o.value)}" aria-selected="${o.value === cur?.value}">
      ${o.dot ? `<span class="avatar sm" style="background:${o.dot}">${esc(o.initials || "")}</span>` : ""}<span>${esc(o.label)}</span>${o.value === cur?.value ? icon("check", 14, 'class="dd-tick"') : ""}</button>`).join("")}</div>
  </div>`;
}

export function lookup(name, { value = "", label = "", kind = "", placeholder = "Search by name" } = {}) {
  return `<div class="lookup" data-lookup="${esc(name)}" data-kind="${esc(kind)}" data-value="${esc(value)}">
    ${icon("search", 14, 'class="lk-icon"')}<input value="${esc(label)}" placeholder="${esc(placeholder)}" aria-label="${esc(placeholder)}" autocomplete="off" role="combobox" aria-expanded="false">
    <div class="dd-menu" role="listbox" hidden></div></div>`;
}

const pick = (box, value, label) => {
  box.dataset.value = value;
  box.dispatchEvent(new CustomEvent("pick", { bubbles: true, detail: { value, label } }));
};
const closeAll = (except) => document.querySelectorAll(".dd-menu:not([hidden])").forEach((m) => {
  if (m === except) return;
  m.hidden = true;
  m.parentElement.querySelector("[aria-expanded]")?.setAttribute("aria-expanded", "false");
});

document.addEventListener("click", (e) => {
  const btn = e.target.closest(".dd-btn");
  if (btn) {
    const menu = btn.nextElementSibling;
    closeAll(menu);
    menu.hidden = !menu.hidden;
    btn.setAttribute("aria-expanded", String(!menu.hidden));
    if (!menu.hidden) { menu.classList.remove("up"); if (menu.getBoundingClientRect().bottom > innerHeight - 8) menu.classList.add("up"); }
    if (!menu.hidden) (menu.querySelector('[aria-selected="true"]') || menu.querySelector("button"))?.focus();
    return;
  }
  const opt = e.target.closest(".dd-menu [role=option]");
  if (opt) {
    const box = opt.closest(".dd, .lookup");
    const label = opt.dataset.label || opt.textContent.trim();
    if (box.classList.contains("dd")) {
      box.querySelector(".dd-label").textContent = label;
      box.querySelectorAll("[role=option]").forEach((o) => { o.setAttribute("aria-selected", String(o === opt)); o.querySelector(".dd-tick")?.remove(); });
      opt.insertAdjacentHTML("beforeend", icon("check", 14, 'class="dd-tick"'));
      box.querySelector(".dd-btn").focus();
    } else box.querySelector("input").value = label;
    closeAll();
    pick(box, opt.dataset.v, label);
    return;
  }
  if (!e.target.closest(".dd, .lookup")) closeAll();
});

document.addEventListener("keydown", (e) => {
  const menu = e.target.closest(".dd-menu") || e.target.closest(".lookup")?.querySelector(".dd-menu");
  if (!menu || menu.hidden) return;
  const items = [...menu.querySelectorAll("[role=option]")];
  const i = items.indexOf(document.activeElement);
  if (e.key === "ArrowDown") { e.preventDefault(); items[Math.min(i + 1, items.length - 1)]?.focus(); }
  if (e.key === "ArrowUp") { e.preventDefault(); i <= 0 ? menu.parentElement.querySelector("input, .dd-btn")?.focus() : items[i - 1].focus(); }
  if (e.key === "Escape") { e.stopPropagation(); closeAll(); menu.parentElement.querySelector("input, .dd-btn")?.focus(); }
}, true);

let lookTimer;
document.addEventListener("input", (e) => {
  const box = e.target.closest(".lookup");
  if (!box) return;
  clearTimeout(lookTimer);
  const q = e.target.value.trim(), menu = box.querySelector(".dd-menu");
  if (q.length < 2) { menu.hidden = true; return; }
  lookTimer = setTimeout(async () => {
    const r = await fetch(`/api/search?q=${encodeURIComponent(q)}${box.dataset.kind ? `&kind=${box.dataset.kind}` : ""}`).then((x) => x.json());
    menu.innerHTML = r.results.length ? r.results.map((x) => `<button type="button" role="option" data-v="${esc(x.id)}" data-label="${esc(x.name)}">
      <span class="avatar sm" style="background:${tint(x.id)}">${esc(initials(x.name))}</span><span><b>${esc(x.name)}</b><span class="note" style="display:block">${esc([x.kind, x.stage].filter(Boolean).join(" · "))}</span></span></button>`).join("")
      : `<div class="note" style="padding:10px">No match</div>`;
    menu.hidden = false;
    e.target.setAttribute("aria-expanded", "true");
  }, 140);
});
document.addEventListener("keydown", (e) => {
  if (e.key === "ArrowDown" && e.target.matches(".lookup input")) { e.preventDefault(); e.target.closest(".lookup").querySelector("[role=option]")?.focus(); }
});

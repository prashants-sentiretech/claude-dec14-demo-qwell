// App shell: navigation, routing, search, scenario clock, keyboard shortcuts.
import { api, esc, icon, toast, app, bump, go, openRecord, closeRecord, dateTime, initials, loadIcons } from "./lib.js";
import { metricPopover, metricOf, skeleton } from "./ui.js";
import { openVoice } from "./voice.js";
import { renderDrawer, openOnTab } from "./drawer.js";
import { toggleChat } from "./chat.js";
import * as P from "./pages.js";

const PAGES = [
  { path: "/", label: "Overview", title: "Today", ic: "grid", key: "o", render: P.overview },
  { path: "/relationships", label: "Relationships", ic: "users", key: "r", render: P.relationships },
  { path: "/prospects", label: "Prospects", ic: "building", key: "p", render: P.prospects },
  { path: "/approvals", label: "Approvals", ic: "inbox", key: "a", count: "approvals", render: P.approvals },
  { path: "/campaigns", label: "Campaigns and gifts", ic: "megaphone", key: "c", group: "Results", render: P.campaigns },
  { path: "/events", label: "Events", ic: "calendar", key: "e", group: "Results", render: P.events },
  { path: "/impact", label: "Impact", ic: "chart", key: "i", group: "Results", render: P.impact },
  { path: "/giving", label: "Where gifts go", ic: "heart", key: "g", group: "Results", render: P.giving },
  { path: "/activity", label: "Agent activity", ic: "history", key: "l", group: "System", render: P.activity },
  { path: "/usage", label: "Usage and cost", ic: "dollar", key: "u", group: "System", render: P.usage },
  { path: "/protection", label: "Data protection", ic: "shield", key: "d", group: "System", render: P.protection },
];

const page = () => PAGES.find((p) => p.path === location.pathname) || PAGES[0];

function renderNav() {
  const cur = page().path, counts = app.state?.counts || {};
  const groups = [["Work", PAGES.filter((p) => !p.group)], ["Results", PAGES.filter((p) => p.group === "Results")], ["System", PAGES.filter((p) => p.group === "System")]];
  document.getElementById("nav").innerHTML = groups.map(([label, list]) => `<div class="nav-label">${label}</div>` + list.map((p) =>
    `<a href="${p.path}" data-go="${p.path}" ${cur === p.path ? 'aria-current="page"' : ""} title="g then ${p.key}">${icon(p.ic)}${esc(p.label)}${p.count && counts[p.count] ? `<span class="count">${counts[p.count]}</span>` : ""}</a>`).join("")).join("");
}

function renderTop() {
  const s = app.state;
  const p = page();
  document.getElementById("page-title").innerHTML = `${esc(p.title || p.label)}<span class="sub">${s ? `As of ${esc(dateTime(s.clock))}` : "Loading"}</span>`;
  document.title = `${p.title || p.label} · QWELL Hub`;
  const n = s ? s.counts.approvals + s.counts.needs_person : 0;
  document.getElementById("bell").innerHTML = icon("bell") + (n ? `<span class="dot">${n}</span>` : "");

  renderClock();
}

async function refreshState() {
  try { app.state = await api("/state"); } catch (e) { toast(e.message, true); }
  renderNav();
  renderTop();
}

// Pages render straight into #page, so their own re-renders (filters, tabs) land in the same place.
async function renderPage() {
  const el = document.getElementById("page");
  if (!el.firstElementChild) el.innerHTML = skeleton(320);
  try { await page().render(el); } catch (e) { el.innerHTML = `<div class="card"><div class="empty">${esc(e.message)}</div></div>`; }
}

function route() {
  renderNav();
  renderTop();
  renderPage();
  renderDrawer(new URLSearchParams(location.search).get("r"));
}

// ---------- Scenario clock ----------
let clockOpen = false;
function renderClock() {
  const s = app.state, el = document.getElementById("clock");
  if (!s) return;
  const nowMs = Date.parse(s.clock);
  el.innerHTML = `<button data-act="clock" aria-expanded="${clockOpen}" title="Scenario date">${icon("clock", 16)}${esc(new Date(s.clock).toLocaleDateString("en-US", { month: "short", day: "numeric", hour: "numeric", minute: "2-digit", timeZone: "America/Chicago" }))}</button>
    ${clockOpen ? `<div class="clock-menu">
      <div class="hint">The scenario date. Moving it forward replays what arrives in between. It never moves back.</div>
      ${s.jumps.map((j) => `<button data-jump="${esc(j.name)}" ${Date.parse(j.to) <= nowMs ? "disabled" : ""}><b>${esc(dateTime(j.to))}</b><span>${esc(j.what_you_see)}</span></button>`).join("")}
      <div class="row"><button class="btn sm" data-step="1">+1 day</button><button class="btn sm" data-step="7">+1 week</button><span class="spacer"></span>
        <button class="btn sm ghost" data-act="reset">${icon("reset", 14)}Start over</button></div></div>` : ""}`;
}

async function moveClock(body, label) {
  try {
    await api("/clock/advance", { method: "POST", body });
    clockOpen = false;
    toast(`Moved to ${label}. Agents re-read everything that arrived.`);
    bump();
  } catch (e) { toast(e.message, true); }
}

document.getElementById("clock").addEventListener("click", async (e) => {
  const t = e.target.closest("button");
  if (!t) return;
  if (t.dataset.act === "clock") { clockOpen = !clockOpen; renderClock(); return; }
  t.disabled = true;
  if (t.dataset.jump) { const j = app.state.jumps.find((x) => x.name === t.dataset.jump); await moveClock({ to: j.name }, dateTime(j.to)); }
  if (t.dataset.step) await moveClock({ days: Number(t.dataset.step) }, t.dataset.step === "1" ? "the next day" : "a week later");
  if (t.dataset.act === "reset") {
    try { await api("/reset", { method: "POST" }); clockOpen = false; toast("Back to a clean start: Nov 2, 9:00 am."); bump(); } catch (err) { toast(err.message, true); }
  }
});

// ---------- Search ----------
const search = document.getElementById("search"), results = document.getElementById("search-results");
let found = [], sel = 0, searchTimer;
function renderResults() {
  results.hidden = !found.length;
  results.innerHTML = found.map((r, i) => `<button role="option" aria-selected="${i === sel}" data-pick="${esc(r.id)}">
    <span class="avatar sm" style="background:var(--quiet)">${esc(initials(r.name))}</span>
    <span style="flex:1"><b style="display:block">${esc(r.name)}</b><span class="note">${esc(r.kind)} · ${esc(r.stage || "no stage")}</span></span></button>`).join("");
}
search.addEventListener("input", () => {
  clearTimeout(searchTimer);
  document.getElementById("search-kbd").hidden = Boolean(search.value);
  if (search.value.trim().length < 2) { found = []; renderResults(); return; }
  searchTimer = setTimeout(async () => { found = (await api(`/search?q=${encodeURIComponent(search.value)}`)).results; sel = 0; renderResults(); }, 120);
});
search.addEventListener("keydown", (e) => {
  if (e.key === "ArrowDown") { e.preventDefault(); sel = Math.min(sel + 1, found.length - 1); renderResults(); }
  if (e.key === "ArrowUp") { e.preventDefault(); sel = Math.max(sel - 1, 0); renderResults(); }
  if (e.key === "Enter" && found[sel]) pick(found[sel].id);
  if (e.key === "Escape") { search.value = ""; found = []; renderResults(); search.blur(); }
});
results.addEventListener("mousedown", (e) => { const b = e.target.closest("[data-pick]"); if (b) { e.preventDefault(); pick(b.dataset.pick); } });
search.addEventListener("blur", () => setTimeout(() => { found = []; renderResults(); }, 100));
function pick(id) { openRecord(id); search.value = ""; found = []; renderResults(); search.blur(); document.getElementById("search-kbd").hidden = false; }

// ---------- Global delegation: links, records, metric popovers ----------
document.addEventListener("click", (e) => {
  const pop = e.target.closest(".pop"), metric = e.target.closest("[data-metric]");
  if (!pop) document.querySelectorAll(".pop").forEach((p) => p.remove());
  if (metric) { metricPopover(metric); return; }
  if (clockOpen && !e.target.closest("#clock")) { clockOpen = false; renderClock(); }
  const nav = e.target.closest("[data-go]");
  if (nav) { e.preventDefault(); go(nav.dataset.go); return; }
  const rec = e.target.closest("[data-rec]");
  if (rec && rec.dataset.rec && !e.target.closest("#chat-root, .talk")) { e.preventDefault(); if (rec.dataset.tab) openOnTab(rec.dataset.tab); openRecord(rec.dataset.rec); }
  if (document.body.classList.contains("nav-open") && (e.target.closest(".nav a") || !e.target.closest(".sidebar, #menu-btn"))) document.body.classList.remove("nav-open");
});
document.getElementById("menu-btn").addEventListener("click", () => document.body.classList.toggle("nav-open"));

// ---------- Right-click: ask about anything on screen ----------
const menu = document.createElement("div");
menu.className = "ctx-menu";
menu.setAttribute("role", "menu");
menu.hidden = true;
document.body.append(menu);
let ctxNow = null;

function describe(target) {
  const sel = String(getSelection() || "").trim();
  const recEl = target.closest("[data-rec], [data-pick], [data-campaign]");
  const rec = recEl?.dataset.rec || recEl?.dataset.pick || null;
  const metricEl = target.closest("[data-metric]");
  const m = metricEl ? metricOf(metricEl) : null;
  const unit = target.closest("tr, .list-item, .kpi, .t-item, .quote, .step, .callout, .hero, .bar-col, .funnel-cols > div, .card") || target;
  const card = target.closest(".card, .drawer, .chat");
  const title = card?.querySelector("h2")?.textContent.trim() || "";
  const text = (sel || unit.getAttribute("title") || unit.innerText || "").replace(/\s+/g, " ").trim().slice(0, 400);
  const page = document.getElementById("page-title").firstChild?.textContent || "";
  const parts = [`Page: ${page}`, title && `Section: ${title}`, m && `Metric: ${m.label} = ${m.value ?? "hidden"} (${m.period}; ${m.definition || ""})`, rec && `Record id: ${rec}`, text && `Text: ${text}`].filter(Boolean);
  const label = m?.label || (sel ? sel.slice(0, 40) : (unit.querySelector?.(".title, b, h3, h2")?.textContent || text).trim().slice(0, 48));
  return { context: parts.join("\n"), label, rec, text };
}

addEventListener("contextmenu", (e) => {
  if (e.target.closest("input, textarea, select, .talk, .ctx-menu") || e.shiftKey) return; // Shift+right-click keeps the browser menu
  e.preventDefault();
  ctxNow = describe(e.target);
  menu.innerHTML = `<div class="ctx-label">${esc(ctxNow.label || "This")}</div>
    <button role="menuitem" data-c="ask">${icon("message", 16)}Ask about this</button>
    <button role="menuitem" data-c="talk">${icon("mic", 16)}Talk about this</button>
    ${ctxNow.rec ? `<button role="menuitem" data-c="open">${icon("users", 16)}Open record</button>` : ""}
    <button role="menuitem" data-c="copy">${icon("copy", 16)}Copy text</button>`;
  menu.hidden = false;
  const w = menu.offsetWidth, h = menu.offsetHeight;
  const x = Math.min(e.clientX, innerWidth - w - 8), y = Math.min(e.clientY, innerHeight - h - 8);
  menu.style.left = `${x}px`;
  menu.style.top = `${y}px`;
  menu.style.transformOrigin = `${e.clientX - x}px ${e.clientY - y}px`;
  menu.querySelector("button").focus();
});
menu.addEventListener("click", (e) => {
  const b = e.target.closest("[data-c]");
  if (!b) return;
  menu.hidden = true;
  const c = ctxNow;
  if (b.dataset.c === "ask") toggleChat(true, { context: c.context, label: c.label });
  if (b.dataset.c === "talk") openVoice({ context: c.context, label: c.label });
  if (b.dataset.c === "open") openRecord(c.rec);
  if (b.dataset.c === "copy") navigator.clipboard?.writeText(c.text).then(() => toast("Copied."));
});
for (const ev of ["pointerdown", "scroll", "resize", "blur"]) addEventListener(ev, (e) => { if (!menu.hidden && !(e.target instanceof Node && menu.contains(e.target))) menu.hidden = true; }, true);
menu.addEventListener("keydown", (e) => {
  const items = [...menu.querySelectorAll("button")];
  const i = items.indexOf(document.activeElement);
  if (e.key === "ArrowDown") { e.preventDefault(); items[(i + 1) % items.length].focus(); }
  if (e.key === "ArrowUp") { e.preventDefault(); items[(i - 1 + items.length) % items.length].focus(); }
  if (e.key === "Escape") menu.hidden = true;
});
document.getElementById("bell").addEventListener("click", () => go("/approvals"));

// Keyboard: "/" search, "g" then a letter to jump, "k" for the assistant, Esc closes panels. None of these animate.
let gPressed = false, gTimer;
addEventListener("keydown", (e) => {
  const typing = /input|textarea|select/i.test(e.target.tagName);
  if (e.key === "Escape") {
    if (!menu.hidden) { menu.hidden = true; return; }
    if (document.querySelector(".pop")) { document.querySelectorAll(".pop").forEach((p) => p.remove()); return; }
    if (document.querySelector(".chat")) { toggleChat(false); return; }
    if (new URLSearchParams(location.search).get("r")) closeRecord();
    return;
  }
  if (typing || e.metaKey || e.ctrlKey || e.altKey) return;
  if (e.key === "/") { e.preventDefault(); search.focus(); return; }
  if (gPressed) { const p = PAGES.find((x) => x.key === e.key); gPressed = false; if (p) go(p.path); return; }
  if (e.key === "g") { gPressed = true; clearTimeout(gTimer); gTimer = setTimeout(() => (gPressed = false), 900); return; }
  if (e.key === "k") toggleChat();
  if (e.key === "v") openVoice();
});

addEventListener("popstate", () => { route.last = location.pathname; route(); });
addEventListener("route", () => {
  renderNav();
  renderTop();
  if (route.last !== location.pathname) { route.last = location.pathname; document.getElementById("page").innerHTML = ""; renderPage(); }
  renderDrawer(new URLSearchParams(location.search).get("r"));
});
app.listeners.add(async () => { await refreshState(); renderPage(); });

const iconsFromIcons8 = await loadIcons();
route.last = location.pathname;
toggleChat(false);
refreshState().then(route);

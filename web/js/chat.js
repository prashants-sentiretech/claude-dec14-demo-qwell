// Assistant panel. Answers arrive as blocks (text, table, cards, metrics, draft, links, crisis) and
// render by shape. Data blocks come from tool results, never from numbers the model typed.
import { api, app, esc, icon, usd, num, pct, day, go, openRecord, toast, bump, VERDICT, ROLE } from "./lib.js";
import { table, chip, metricValue } from "./ui.js";
import { mountDraft } from "./draft.js";
import { openVoice } from "./voice.js";

const SUGGEST = [
  "What needs a person today?",
  "Which events cost more than they raised?",
  "Gifts by month this year",
  "Note: I called Juniper Co-op; they want the overview by Thursday",
];

const history = [];
let open = false;
let pending = null; // { context, label } from a right-click

export function toggleChat(force, opts = {}) {
  open = force ?? !open;
  const root = document.getElementById("chat-root");
  if (!open) {
    root.innerHTML = `<div class="fab-row"><button class="chat-fab ghost" data-act="talk" title="Talk (V)">${icon("mic")}<span>Talk</span></button>
      <button class="chat-fab" data-act="ask" title="Ask about your data (K)">${icon("message")}<span>Ask Claude</span></button></div>`;
    root.querySelector('[data-act="ask"]').addEventListener("click", () => toggleChat(true));
    root.querySelector('[data-act="talk"]').addEventListener("click", () => openVoice());
    return;
  }
  if (opts.context) pending = { context: opts.context, label: opts.label };
  root.innerHTML = `<section class="chat" aria-label="Ask about your data">
    <div class="chat-head"><div><h2>Ask Claude</h2><span class="note">Answers come from the CRM. Notes save to records. Drafts go to Approvals.</span></div><span class="spacer"></span>
      <button class="icon-btn" data-act="voice" aria-label="Switch to voice" title="Switch to voice">${icon("mic")}</button>
      <button class="icon-btn" data-act="close" aria-label="Close">${icon("x")}</button></div>
    <div class="chat-body" id="chat-body"></div>
    <div class="chat-ctx" id="chat-ctx" hidden></div>
    <form class="chat-input" id="chat-form"><textarea id="chat-text" rows="1" placeholder="Ask, or tell me something to note" aria-label="Message"></textarea>
      <button class="btn primary" type="submit">${icon("send", 14)}Send</button></form>
  </section>`;
  root.querySelector('[data-act="close"]').addEventListener("click", () => toggleChat(false));
  root.querySelector('[data-act="voice"]').addEventListener("click", () => { const p = pending; toggleChat(false); openVoice(p || {}); });
  const body = root.querySelector("#chat-body");
  body.addEventListener("ask", (e) => send(e.detail));
  if (!history.length) {
    body.innerHTML = `<div class="msg-bot"><div class="md">Ask about donors, sponsors, prospects, campaigns, events or impact, or tell me something to save on a record.</div>
      <div class="suggest">${SUGGEST.map((s) => `<button type="button">${esc(s)}</button>`).join("")}</div></div>`;
    for (const b of body.querySelectorAll(".suggest button")) b.addEventListener("click", () => send(b.textContent));
  } else {
    for (const h of history) h.role === "user" ? addUser(h.text) : addBot(h.blocks, h.usage);
  }
  renderCtx();
  const ta = root.querySelector("#chat-text");
  root.querySelector("#chat-form").addEventListener("submit", (e) => { e.preventDefault(); send(ta.value); });
  ta.addEventListener("keydown", (e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); send(ta.value); } });
  ta.focus();
}

function renderCtx() {
  const el = document.getElementById("chat-ctx");
  if (!el) return;
  el.hidden = !pending;
  el.innerHTML = pending ? `<span>About: <b>${esc(pending.label || pending.context.slice(0, 60))}</b></span><button aria-label="Clear">${icon("x", 12)}</button>` : "";
  el.querySelector("button")?.addEventListener("click", () => { pending = null; renderCtx(); });
}

function addUser(text) {
  const b = document.getElementById("chat-body");
  b.insertAdjacentHTML("beforeend", `<div class="msg-user">${esc(text)}</div>`);
  b.scrollTop = b.scrollHeight;
}

async function send(text) {
  text = text.trim();
  if (!text) return;
  document.getElementById("chat-text").value = "";
  addUser(pending ? `${text}  ·  about ${pending.label || "the selection"}` : text);
  const body = document.getElementById("chat-body");
  body.insertAdjacentHTML("beforeend", `<div class="msg-bot" id="thinking"><div class="skeleton" style="height:56px"></div></div>`);
  body.scrollTop = body.scrollHeight;
  const prior = history.map((h) => ({ role: h.role, text: h.role === "user" ? h.text : h.blocks.filter((b) => b.type === "text").map((b) => b.markdown).join("\n") }));
  const context = pending?.context || null;
  history.push({ role: "user", text });
  pending = null;
  renderCtx();
  try {
    const r = await api("/chat", { method: "POST", body: { message: text, history: prior, context } });
    document.getElementById("thinking")?.remove();
    history.push({ role: "assistant", blocks: r.blocks, usage: r.usage });
    addBot(r.blocks, r.usage);
    if (r.blocks.some((b) => b.tool === "add_note")) bump();
  } catch (e) {
    document.getElementById("thinking")?.remove();
    toast(e.message, true);
  }
}

// Tiny markdown: paragraphs, **bold**, bullet lines and `code`. Input is escaped first.
function md(s = "") {
  return esc(s).split(/\n{2,}/).map((p) => {
    const lines = p.split("\n");
    const inline = (t) => t.replace(/\*\*(.+?)\*\*/g, "<b>$1</b>").replace(/`(.+?)`/g, "<code>$1</code>");
    if (lines.every((l) => /^\s*[-*] /.test(l))) return `<ul>${lines.map((l) => `<li>${inline(l.replace(/^\s*[-*] /, ""))}</li>`).join("")}</ul>`;
    return `<p>${inline(lines.join("<br>"))}</p>`;
  }).join("");
}

const LABEL = (k) => ({ total_usd: "Total", last_gift: "Last gift", owner_role: "Owner", raised_usd: "Raised", spend_usd: "Spend", net_usd: "Net", expenses_usd: "Expenses",
  show_rate: "Show rate", rsvps: "RSVPs", headcount: "Attended", open_rate: "Open rate", goal_usd: "Goal", due: "Due", action: "Action", verdict: "Verdict", name: "Name",
  stage: "Stage", date: "Date", type: "Type", label: "Hand-off", state: "State", kind: "Kind", monthly_usd: "Monthly", annual_usd: "Annual", inkind_usd: "In-kind",
  average_usd: "Average", gifts: "Gifts", month: "Month", campaign: "Campaign", method: "Method", donor_stage: "Donor stage" }[k] || k.replace(/_/g, " "));

function cell(k, v, row) {
  if (v == null || v === "") return "—";
  if (/_usd$/.test(k)) return usd(v);
  if (/rate$|progress$/.test(k)) return pct(v);
  if (k === "verdict") return chip(VERDICT[v]?.label || v, VERDICT[v]?.cls);
  if (k === "owner_role" || k === "to_role") return esc(ROLE[v] || v);
  if (k === "due" || k === "date" || k === "last_gift") return esc(day(v, { year: true }));
  if (k === "name" && (row.id || row.entity_id)) return `<a href="#" data-rec="${esc(row.id || row.entity_id)}"><b>${esc(v)}</b></a>`;
  if (typeof v === "number") return num(v, 2);
  if (Array.isArray(v)) return v.length ? v.map((x) => (typeof x === "object" ? cell(k, x, row) : esc(x))).join("<br>") : "—";
  // Never show raw data: a next action reads as a sentence, anything else as short label/value pairs.
  if (typeof v === "object" && v.action) return `${esc(v.action)}${v.owner_role ? ` · ${esc(ROLE[v.owner_role] || v.owner_role)}` : ""}${v.due ? ` · by ${esc(day(v.due, { weekday: true }))}` : ""}`;
  if (typeof v === "object") return Object.entries(v).filter(([kk, x]) => x != null && typeof x !== "object" && !/(^|_)id$/.test(kk)).slice(0, 3)
    .map(([kk, x]) => `${esc(LABEL(kk))}: ${esc(x)}`).join(" · ") || "—";
  return esc(v);
}

function noteCard(n) {
  return `<div class="block saved"><div class="row"><span style="color:var(--ok)">${icon("check", 16)}</span><b>Saved to ${esc(n.name)}</b>${chip(n.kind)}<span class="spacer"></span>
    <button class="btn sm ghost" data-undo="${esc(n.note_id)}" data-fup="${esc(n.follow_up_id || "")}">Undo</button></div>
    <div class="quote">${esc(n.saved)}</div>
    ${n.follow_up_date ? `<div class="note" style="margin-top:6px">Follow-up: ${esc(n.follow_up_action)} by ${esc(day(n.follow_up_date, { weekday: true }))}</div>` : ""}
    ${n.handoff ? `<div class="unverified" style="margin-top:6px">This note was flagged for a person on the team.</div>` : ""}
    <a href="#" data-rec="${esc(n.entity_id)}" class="note">Open the record</a></div>`;
}

function block(b) {
  switch (b.type) {
    case "text":
      return `<div class="md">${md(b.markdown)}</div>${b.unverified?.length ? `<div class="unverified">${icon("alert", 14)} Not found in the data: ${esc(b.unverified.join(", "))}. Check before using.</div>` : ""}`;
    case "table": {
      if (b.tool === "add_note") return b.rows.map(noteCard).join("");
      const keys = (b.columns?.length ? b.columns : Object.keys(b.rows[0] || {}).slice(0, 6)).filter((k) => b.rows.some((r) => k in r));
      return `<div class="block">${b.title ? `<h4>${esc(b.title)}</h4>` : ""}${table(keys.map((k) => ({ key: k, label: LABEL(k), num: /_usd$|rate$|^rsvps$|^headcount$|^gifts$/.test(k), render: (r) => cell(k, r[k], r) })), b.rows.slice(0, 25))}
        <div class="note" style="margin-top:6px">${b.rows.length} row${b.rows.length === 1 ? "" : "s"} from the data</div></div>`;
    }
    case "cards":
      if (b.tool === "add_note") return b.rows.map(noteCard).join("");
      return `<div class="block">${b.title ? `<h4>${esc(b.title)}</h4>` : ""}<div class="grid cols-2">${b.rows.slice(0, 6).map((r) => `
        <button class="card tight" style="text-align:left;border:1px solid var(--track);box-shadow:none;cursor:pointer" data-rec="${esc(r.id || r.entity_id || "")}">
          <b>${esc(r.name || r.label || r.id)}</b><div class="note">${esc([r.kind, r.stage, r.action, r.verdict && VERDICT[r.verdict]?.label].filter(Boolean).join(" · "))}</div>
          ${r.total_usd != null ? `<div class="tabular" style="font-weight:800;margin-top:4px">${usd(r.total_usd)}</div>` : ""}</button>`).join("")}</div></div>`;
    case "metrics":
      return `<div class="grid cols-2">${b.rows.map((m) => `<div class="card tight" style="border:1px solid var(--track);box-shadow:none"><div class="note">${esc(m.label)}</div>
        <div style="font-size:22px;font-weight:800">${metricValue(m)}</div><div class="note">${esc(m.period || "")}</div></div>`).join("")}</div>`;
    case "links":
      return `<div class="row">${(b.items || []).map((l) => `<a class="btn sm" href="${esc(l.href)}" data-href="${esc(l.href)}">${esc(l.label)}</a>`).join("")}</div>`;
    case "crisis":
      return `<div class="crisis"><b>${esc(b.markdown)}</b><ul>${b.resources.map((r) => `<li><b>${esc(r.name)}</b>: ${esc(r.how)}</li>`).join("")}</ul></div>`;
    case "draft":
      return `<div data-draft-slot="${esc(b.draft.id)}"></div>`;
    case "plan": return planBlock(b.plan);
    default:
      return "";
  }
}

// Shared by the chat panel and the voice space.
// A record's plan of action. Each open step's button asks Claude to do it, in the same conversation.
const STEP_ASK = { "Start outreach": "Start the outreach for", "Draft reply": "Draft the reply to", "Confirm opt-out": "Draft the opt-out confirmation for",
  "Draft follow-up": "Draft the personal follow-up for", "Draft update": "Draft a program update for", "Test the appeal": "Try the year-end appeal for",
  "Draft appeal": "Draft the year-end appeal for", "Draft summary": "Draft the giving summary for" };
function planBlock(p) {
  if (!p) return "";
  const plain = (v) => esc(v || "").replace(/\b(CEO|CRO|CMO|CFO|CTO)\b/g, (m) => ROLE[m] || m).replace(/\d{4}-\d{2}-\d{2}/g, (x) => day(x, { weekday: true }));
  const todo = p.steps.filter((s) => !s.ok).length;
  return `<div class="block plan" data-plan="${esc(p.id)}"><div class="row" style="justify-content:space-between"><h4>Plan for ${esc(p.name)}</h4>${todo ? chip(`${todo} to do`, "pink") : chip("All done", "ok")}</div>
    <div class="j-steps">${p.steps.map((s, i) => `<div class="j-step ${s.ok ? "ok" : ""}"><span class="j-n">${s.ok ? icon("check", 13) : i + 1}</span>
      <div class="j-body"><span class="j-label">${esc(s.label)}</span><span class="j-val">${plain(s.value)}</span></div>
      ${s.act && STEP_ASK[s.act.label] ? `<button class="btn sm primary" data-ask="${esc(`${STEP_ASK[s.act.label]} ${p.name}`)}">${esc(s.act.label)}</button>`
        : s.act?.open ? `<button class="btn sm primary" data-rec="${esc(p.id)}">${esc(s.act.label)}</button>`
        : s.act?.go ? `<button class="btn sm" data-go="${esc(s.act.go)}">${esc(s.act.label)}</button>`
        : s.export ? `<a class="btn sm ghost" href="${esc(s.export)}" download title="Download CSV">${icon("download", 13)}</a>` : ""}</div>
      ${s.log ? `<div class="j-log"><span class="note">Their response</span>${[["reply", "Reply"], ["opt_out", "Opt-out"], ["terms", "Terms"]].map(([k, l]) =>
        `<button class="btn sm" data-ask="${esc(`${p.name} ${k === "reply" ? "replied to our outreach" : k === "opt_out" ? "asked us to stop contacting them" : "asked about sponsorship terms"}. Record it.`)}">${l}</button>`).join("")}</div>` : ""}`).join("")}</div></div>`;
}

// Keep the newest plan for each record current after an approval anywhere in the app.
app.listeners.add(async () => {
  const latest = new Map();
  document.querySelectorAll(".block.plan[data-plan]").forEach((el) => latest.set(el.dataset.plan, el));
  for (const [id, el] of latest) {
    try { const p = await api(`/relationships/${encodeURIComponent(id)}/plan`); if (p.steps) el.outerHTML = planBlock(p); } catch { /* keep what's shown */ }
  }
});

export function renderBlocks(container, blocks, usage) {
  container.insertAdjacentHTML("beforeend", blocks.map(block).join(""));
  for (const b of blocks.filter((x) => x.type === "draft")) mountDraft(container.querySelector(`[data-draft-slot="${CSS.escape(b.draft.id)}"]`), b.draft, { compact: true });
  container.addEventListener("click", async (e) => {
    const ask = e.target.closest("[data-ask]");
    if (ask) { e.preventDefault(); ask.disabled = true; container.dispatchEvent(new CustomEvent("ask", { bubbles: true, detail: ask.dataset.ask })); return; }
    const undo = e.target.closest("[data-undo]");
    if (undo) {
      e.preventDefault();
      await api(`/notes/${undo.dataset.undo}/undo`, { method: "POST", body: { follow_up_id: undo.dataset.fup || null } });
      undo.closest(".saved").innerHTML = `<span class="note">Removed. Nothing was saved.</span>`;
      bump();
      return;
    }
    const rec = e.target.closest("[data-rec]");
    if (rec?.dataset.rec) { e.preventDefault(); document.querySelector(".talk [data-act='close']")?.click(); openRecord(rec.dataset.rec); return; }
    const link = e.target.closest("[data-href]");
    if (link) { e.preventDefault(); document.querySelector(".talk [data-act='close']")?.click(); go(link.dataset.href); }
  });
}

function addBot(blocks, usage) {
  const body = document.getElementById("chat-body");
  const wrap = document.createElement("div");
  wrap.className = "msg-bot";
  body.append(wrap);
  renderBlocks(wrap, blocks, usage);
  body.scrollTop = body.scrollHeight;
}

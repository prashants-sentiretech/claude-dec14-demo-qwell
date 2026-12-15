// One render function per page. Each fetches its data, writes HTML, then binds its handlers.
import { api, esc, icon, usd, num, pct, day, dateTime, VERDICT, GOAL, ROLE, go, openRecord, toast, bump, withBusy, initials, tint } from "./lib.js";
import { card, chip, demo, kpi, table, empty, checkRow, progress, metricValue, seg, dropdown, lookup, marked, byClaude } from "./ui.js";
import { funnel, bars, lines, pairBars } from "./charts.js";
import { mountDraft } from "./draft.js";
import { openOnTab, openAndDraft } from "./drawer.js";

const recAttr = (r) => `data-rec="${esc(r.id || r.entity_id)}"`;
const due = (d, today) => {
  if (!d) return "—";
  const late = today && d < today;
  return `<span style="${late ? "color:var(--bad);font-weight:700" : ""}">${esc(day(d, { weekday: true }))}${late ? " · overdue" : ""}</span>`;
};
const person = (name, id) => `<div class="row" style="flex-wrap:nowrap"><span class="avatar sm" style="background:${tint(id)}">${esc(initials(name))}</span><span class="title">${esc(name)}</span></div>`;

// ---------- Overview ----------
// Most relevant first: what needs a decision, then what's due, then how things are going.
let followAll = false;
let jDonor = null, jBiz = null;
export async function overview(el) {
  const d = await api(`/overview?${new URLSearchParams({ ...(jDonor ? { donor: jDonor } : {}), ...(jBiz ? { business: jBiz } : {}) })}`);
  const t = d.as_of.slice(0, 10);
  const k = d.kpis;
  const ye = d.year_end;
  const peak = d.weekly.reduce((m, w, i, a) => (w.usd > a[m].usd ? i : m), 0);
  const decisions = [
    ...d.needs.map((h) => ({ rec: h.entity_id, title: h.name, what: h.label, who: ROLE[h.to_role] || h.to_role, quote: h.original?.text, tone: h.reason === "crisis" ? "bad" : "warn" })),
  ];
  const follow = followAll ? d.followups : d.followups.slice(0, 5);
  const B = (d.brief || []).filter((b) => !b.done), DONE = (d.brief || []).filter((b) => b.done);
  const tally = (v) => B.filter((b) => b.verdict === v).length;
  const STATE = { ready: ["Ready", "pink"], needs_person: ["To you", "warn"], suppressed: ["Suppressed", "bad"] };
  const then = (b) => b.verdict === "ready" ? `Next: ${esc(b.next_action?.action || "Reply")} · ${esc(ROLE[b.next_action?.owner_role] || "")} · by ${esc(day(b.next_action?.due, { weekday: true }))}`
    : b.verdict === "needs_person" ? `Sent to ${esc(ROLE[b.next_action?.owner_role] || "the director")} with the original question attached. ${esc(b.note || "")} ${chip("No message drafted", "outline")}`
    : `Outreach suppressed and added to do-not-contact. Only a one-time confirmation of their opt-out can be drafted. ${chip("No outreach", "outline")}`;
  const lead = [
    ...B.filter((b) => b.verdict === "ready").map((b) => `<b>${esc(b.name)}</b> is ready for follow-up.`),
    ...B.filter((b) => b.verdict === "needs_person").map((b) => `<b>${esc(b.name)}</b>’s question goes to ${esc(ROLE[b.next_action?.owner_role] || "the director")}.`),
    ...B.filter((b) => b.verdict === "suppressed").map((b) => `<b>${esc(b.name)}</b> is suppressed.`),
  ].join(" ");
  const J = d.journeys;
  const plain = (v) => esc(v || "").replace(/\b(CEO|CRO|CMO|CFO|CTO)\b/g, (m) => ROLE[m] || m).replace(/\d{4}-\d{2}-\d{2}/g, (x) => day(x, { weekday: true }));
  const stepAct = (j, s) => s.act ? (s.act.draft ? `<button class="btn sm primary" data-jdraft="${esc(s.act.draft)}" data-id="${esc(j.id)}">${esc(s.act.label)}</button>`
      : s.act.go ? `<button class="btn sm" data-go="${esc(s.act.go)}">${esc(s.act.label)}</button>`
      : s.act.sequence ? `<button class="btn sm primary" data-jseq="${esc(j.id)}">${esc(s.act.label)}</button>`
      : `<button class="btn sm primary" data-rec="${esc(j.id)}" data-tab="summary">${esc(s.act.label)}</button>`)
    : s.log ? `<span class="row" style="gap:4px"><button class="btn sm" data-sim="reply" data-id="${esc(j.id)}">Reply</button><button class="btn sm" data-sim="opt_out" data-id="${esc(j.id)}">Opt-out</button><button class="btn sm" data-sim="terms" data-id="${esc(j.id)}">Terms</button></span>`
    : s.export ? `<a class="btn sm ghost" href="${esc(s.export)}" download title="Download CSV">${icon("download", 13)}</a>` : "";
  const journey = (j, title, which) => {
    const todo = j.steps.filter((s) => !s.ok).length;
    return `<section class="card journey">
      <div class="card-head"><div><h2>${esc(title)}</h2></div><div class="actions">${todo ? chip(`${todo} to do`, "pink") : chip("All done", "ok")}</div></div>
      ${lookup(which, { value: j.id, label: j.name, kind: which === "jdonor" ? "donor" : "business", placeholder: which === "jdonor" ? "Find a donor" : "Find a business" })}
      <div class="j-steps">${j.steps.map((s, i) => `<div class="j-step ${s.ok ? "ok" : ""}">
        <span class="j-n">${s.ok ? icon("check", 13) : i + 1}</span>
        <button class="j-body" data-rec="${esc(j.id)}" ${s.tab ? `data-tab="${esc(s.tab)}"` : ""}><span class="j-label">${esc(s.label)}</span><span class="j-val">${plain(s.value)}</span></button>
        ${s.log ? "" : stepAct(j, s)}</div>${s.log ? `<div class="j-log"><span class="note">Log their response</span>${stepAct(j, s)}</div>` : ""}`).join("")}</div></section>`;
  };
  const journeys = J ? `<div class="grid cols-2 journeys">${journey(J.donor, "Donor follow-through", "jdonor")}${journey(J.partner, "New partner", "jbiz")}</div>` : "";
  el.innerHTML = `
  <div class="stack">

    ${B.length || DONE.length ? `<section class="card brief">
      <div class="card-head"><div><h2>Today’s brief</h2></div><div class="actions">${byClaude("Prepared by Claude from this week’s notes")}</div></div>
      <p class="brief-lead">${B.length ? lead : "You’re all caught up. Every note from this week has been handled."}</p>
      ${B.map((b) => `<div class="brief-row">
        ${chip(STATE[b.verdict][0], STATE[b.verdict][1])}
        <div class="grow"><div class="title">${esc(b.name)} <span class="note">· ${esc(day(b.at))}</span></div>
          <div class="brief-quote">“${marked(b.quote, b.highlight)}”</div>
          <div class="note">${then(b)}</div></div>
        <button class="btn sm ${b.verdict === "suppressed" ? "" : "primary"}" data-rec="${esc(b.id)}">Open</button>
      </div>`).join("")}
      ${DONE.map((b) => `<div class="brief-row done">
        ${chip("Done", "ok")}
        <div class="grow"><div class="title">${esc(b.name)} <span class="note">· ${esc(day(b.at))}</span></div>
          <div class="brief-quote">“${marked(b.quote, b.highlight)}”</div>
          <div class="note">${esc(b.done)}</div></div>
        <button class="btn sm" data-rec="${esc(b.id)}">Open</button>
      </div>`).join("")}
    </section>` : `<section class="card brief">
      <div class="card-head"><div><h2>Today’s brief</h2></div><div class="actions">${byClaude("Prepared by Claude from this week’s notes")}</div></div>
      <p class="brief-lead">You’re all caught up. Every note from this week has been handled.</p></section>`}
    ${journeys}
    <div class="grid cols-4 kpis">
      ${kpi({ ic: "alert", label: "Needs your decision", value: num(k.needs_person), href: "/approvals" })}
      ${kpi({ ic: "inbox", label: "Drafts to approve", value: num(k.pending_drafts), href: "/approvals" })}
      ${kpi({ ic: "dollar", label: k.month.label, value: usd(k.month.usd), href: "/campaigns" })}
      ${kpi({ ic: "megaphone", label: "Live campaigns", value: num(k.live_campaigns), href: "/campaigns" })}
    </div>
    <div class="grid cols-main">
      <div class="stack">
        ${card({ title: "Needs your decision", actions: `<button class="btn sm" data-go="/approvals">Open all</button>`,
          body: decisions.length ? `<div class="list">${decisions.slice(0, 5).map((x) => `
            <button class="list-item" data-rec="${esc(x.rec || "")}">
              <span class="verdict-dot" style="background:${x.tone === "bad" ? "var(--bad)" : "#d79a1e"}"></span>
              <div class="grow"><div class="row" style="gap:8px"><span class="title">${esc(x.title)}</span>${chip(x.what, x.tone)}</div>
                ${x.quote ? `<div class="desc clamp">“${esc(x.quote)}”</div>` : ""}</div>
              <div class="right">${esc(x.who)}</div></button>`).join("")}</div>` : empty("Nothing waiting on you.") })}
        ${card({ title: "Due next",
          actions: d.followups.length > 5 ? `<button class="btn sm" data-act="more">${followAll ? "Show fewer" : `Show all ${d.followups.length}`}</button>` : "",
          body: table([
            { key: "name", label: "Who", render: (r) => person(r.name, r.entity_id) },
            { key: "action", label: "Next action", render: (r) => esc(r.action) },
            { key: "due", label: "Due", render: (r) => due(r.due, t) },
          ], follow, { onRowAttr: recAttr, emptyText: "Nothing due." }) })}
      </div>
      <div class="stack">
        ${card({ title: "Gifts by week", body: `${bars(d.weekly, { x: (w) => day(w.week_end), y: (w) => w.usd, format: (v) => usd(v), highlight: peak, interactive: true })}
          <div class="week-detail" data-slot="week"></div>` })}
      </div>
    </div>
    ${card({ title: "Partner pipeline", actions: `<button class="btn sm" data-go="/prospects">All prospects</button>`,
      body: funnel(d.funnel.map((f, i) => ({ ...f, href: ["/prospects", "/prospects?v=qualified", "/prospects?v=needs_person", "/prospects?v=ready"][i] }))) })}
  </div>`;
  const showWeek = (i) => {
    const w = d.weekly[i];
    el.querySelectorAll(".bar-col").forEach((c, j) => c.classList.toggle("on", i === j));
    el.querySelector('[data-slot="week"]').innerHTML = `<div class="row"><b>${esc(day(w.week_start))} – ${esc(day(w.week_end))}</b><span class="spacer"></span><b class="tabular">${usd(w.usd)}</b></div>
      <div class="note">${num(w.gifts)} gifts from ${num(w.donors)} donors</div>
      ${w.by_campaign.map((c) => `<div class="row" style="font-size:13px;margin-top:4px"><span class="muted">${esc(c.campaign)}</span><span class="spacer"></span><span class="tabular">${usd(c.usd)}</span></div>`).join("")}`;
  };
  el.querySelectorAll(".bar-col").forEach((c, i) => { c.tabIndex = 0; c.addEventListener("click", () => showWeek(i)); c.addEventListener("keydown", (e) => (e.key === "Enter" || e.key === " ") && (e.preventDefault(), showWeek(i))); });
  showWeek(peak);
  el.querySelector('[data-act="more"]')?.addEventListener("click", () => { followAll = !followAll; overview(el); });
  el.querySelector('[data-lookup="jdonor"]')?.addEventListener("pick", (e) => { jDonor = e.detail.value; overview(el); });
  el.querySelector('[data-lookup="jbiz"]')?.addEventListener("pick", (e) => { jBiz = e.detail.value; overview(el); });
  el.querySelectorAll("[data-jdraft]").forEach((b) => b.addEventListener("click", () => { openOnTab("summary"); openAndDraft(b.dataset.jdraft); openRecord(b.dataset.id); }));
  el.querySelectorAll("[data-jseq]").forEach((b) => b.addEventListener("click", (e) => withBusy(e.currentTarget, async () => {
    await api(`/relationships/${b.dataset.jseq}/sequence`, { method: "POST" });
    toast("Step 1 drafted for your approval. Steps 2 and 3 are scheduled and stop if they answer.");
    bump();
  })));
  el.querySelectorAll(".journey [data-sim]").forEach((b) => b.addEventListener("click", (e) => withBusy(e.currentTarget, async () => {
    const out = await api(`/relationships/${b.dataset.id}/simulate`, { method: "POST", body: { kind: b.dataset.sim } });
    toast({ ready: "Response logged. Claude marked them ready for a personal reply.", suppressed: "Opt-out logged. Outreach stopped and they’re on the do-not-contact list.",
      needs_person: "Response logged. Their question about terms went to Clayton Gibson." }[out.verdict] || "Response logged.");
    bump();
  })));
}

// ---------- Relationships ----------
let relKind = "donor";
let relQ = "";
export async function relationships(el) {
  const d = await api(`/relationships?kind=${relKind}&limit=400`);
  const rows = d.rows.filter((r) => !relQ || r.name.toLowerCase().includes(relQ.toLowerCase()));
  const cols = {
    donor: [
      { key: "name", label: "Donor", render: (r) => person(r.name, r.id) },
      { key: "stage", label: "Stage", render: (r) => `${esc(r.stage || "—")}${r.dnc ? ` ${chip("Do not contact", "bad")}` : ""}` },
      { key: "gifts", label: "Gifts", num: true },
      { key: "total_usd", label: "Total given", num: true, render: (r) => usd(r.total_usd) },
      { key: "monthly_usd", label: "Monthly", num: true, render: (r) => (r.monthly_usd ? usd(r.monthly_usd) : "—") },
      { key: "last_gift", label: "Last gift", render: (r) => esc(day(r.last_gift, { year: true })) },
    ],
    sponsor: [
      { key: "name", label: "Sponsor", render: (r) => person(r.name, r.id) },
      { key: "tier", label: "Tier", render: (r) => chip(r.tier || "—", "pink") },
      { key: "stage", label: "Status", render: (r) => chip((r.stage || "").replace(/_/g, " "), r.stage === "active" ? "ok" : r.stage === "lapsed" ? "outline" : "warn") },
      { key: "annual_usd", label: "Annual", num: true, render: (r) => usd(r.annual_usd) },
      { key: "renewal_date", label: "Renews", render: (r) => esc(day(r.renewal_date, { year: true })) },
      { key: "owner_role", label: "Owner", render: (r) => esc(ROLE[r.owner_role] || r.owner_role) },
    ],
    business: [
      { key: "name", label: "Business", render: (r) => person(r.name, r.id) },
      { key: "org_type", label: "Type" },
      { key: "city", label: "City" },
      { key: "stage", label: "Partner status", render: (r) => esc((r.stage || "").replace(/_/g, " ")) },
      { key: "verdict", label: "Prospect", render: (r) => (r.verdict ? chip(VERDICT[r.verdict].label, VERDICT[r.verdict].cls) : "—") },
    ],
  }[relKind];
  el.innerHTML = card({
    title: { donor: "Donors", sponsor: "Sponsors", business: "Businesses" }[relKind],
    actions: `<a class="btn sm" href="/api/export/relationships.csv" download="qwell-relationships.csv" title="Stage, source, contact permissions and next action for every record. Holds contact details: keep it private.">${icon("download", 14)}Export</a><input class="btn" style="width:220px;font-weight:500" placeholder="Filter by name" value="${esc(relQ)}" data-filter aria-label="Filter">${seg("kind", relKind, [{ value: "donor", label: "Donors" }, { value: "sponsor", label: "Sponsors" }, { value: "business", label: "Businesses" }])}`,
    body: table(cols, rows.slice(0, 200), { onRowAttr: recAttr }),
  });
  el.querySelectorAll('[data-seg="kind"]').forEach((b) => b.addEventListener("click", () => { relKind = b.dataset.value; relationships(el); }));
  const f = el.querySelector("[data-filter]");
  let timer;
  f.addEventListener("input", () => { clearTimeout(timer); timer = setTimeout(() => { relQ = f.value; relationships(el).then(() => { const n = el.querySelector("[data-filter]"); n.focus(); n.setSelectionRange(n.value.length, n.value.length); }); }, 200); });
}

// ---------- Prospects ----------
let verdictFilter = "all";
export async function prospects(el) {
  const qv = new URLSearchParams(location.search).get("v");
  if (qv) { verdictFilter = qv; history.replaceState(null, "", "/prospects"); }
  const d = await api("/prospects");
  const counts = {};
  for (const r of d.rows) counts[r.verdict] = (counts[r.verdict] || 0) + 1;
  const order = ["ready", "needs_person", "qualified", "waiting", "nurture", "suppressed", "closed", "merged", "no_evidence"];
  const rank = (r) => order.indexOf(r.verdict) * 10 - (r.fit || 0);
  const rows = (verdictFilter === "all" ? d.rows : d.rows.filter((r) => r.verdict === verdictFilter)).sort((a, b) => rank(a) - rank(b) || a.name.localeCompare(b.name));
  el.innerHTML = `
  <div class="stack">
    <div class="card quiet tight row"><span>${icon("building", 16)}</span><span>${d.research.live ? "Research reads businesses’ own public pages on the web." : "Research reads saved public pages about each business. Web search stays off for these practice businesses."}</span></div>
    ${card({ title: "Prospects",
      actions: `<button class="btn sm primary" data-act="run">${icon("play", 14)}Run qualification</button>`,
      body: `<div class="row" style="margin-bottom:12px"><button class="chip ${verdictFilter === "all" ? "ink" : "outline"}" data-v="all" style="cursor:pointer;border:0">All ${d.rows.length}</button>
        ${order.filter((v) => counts[v]).map((v) => `<button class="chip ${verdictFilter === v ? "ink" : VERDICT[v].cls}" data-v="${v}" style="cursor:pointer;border:0">${esc(VERDICT[v].label)} ${counts[v]}</button>`).join("")}</div>
      ${table([
        { key: "name", label: "Business", render: (r) => `<div class="title">${esc(r.name)}</div><div class="subtle">${esc([r.org_type, r.neighborhood || r.city].filter(Boolean).join(" · "))}</div>` },
        { key: "verdict", label: "Verdict", render: (r) => chip(VERDICT[r.verdict].label, VERDICT[r.verdict].cls) },
        { key: "why", label: "Why", render: (r) => { const x = r.reasons.find((y) => y.quote) || r.reasons[0]; return x ? `<div class="subtle clamp" style="max-width:380px">${esc(x.quote ? `“${x.quote}”` : x.text)}</div>` : "—"; } },
        { key: "evidence", label: "Public signs", render: (r) => (r.evidence.length ? `${r.evidence.filter((e) => e.use === "counts").length} of ${r.evidence.length} count` : "None") },
        { key: "next", label: "Next action", render: (r) => (r.next_action ? `<div>${esc(r.next_action.action)}</div><div class="subtle">${esc(ROLE[r.next_action.owner_role] || "")} · ${esc(day(r.next_action.due, { weekday: true }))}</div>` : "—") },
      ], rows, { onRowAttr: recAttr })}` })}
  </div>`;
  el.querySelectorAll("[data-v]").forEach((b) => b.addEventListener("click", (e) => { e.stopPropagation(); verdictFilter = b.dataset.v; prospects(el); }));
  el.querySelector('[data-act="run"]').addEventListener("click", (e) => withBusy(e.currentTarget, async () => {
    const env = await api("/prospects/run", { method: "POST" });
    toast(`Checked ${env.outputs.businesses} businesses again.`);
    bump();
  }));
}

// ---------- Approvals ----------
let draftFilter = "open";
export async function approvals(el) {
  const [h, dr, ob, pr] = await Promise.all([api("/handoffs"), api("/drafts"), api("/outbox"), api("/prospects")]);
  const open = dr.rows.filter((d) => ["pending", "blocked"].includes(d.status));
  const shown = draftFilter === "open" ? open : dr.rows;
  const ready = pr.rows.filter((r) => r.verdict === "ready" && !dr.rows.some((d) => d.entity_id === r.id && d.reason === "prospect_reply"));
  el.innerHTML = `
  <div class="grid cols-main">
    <div class="stack">
      ${card({ title: "Drafts", meta: "Nothing is sent until you approve",
        actions: `${ready.length ? `<button class="btn sm primary" data-act="ready">${icon("pen", 14)}Draft replies for ${ready.length} ready prospect${ready.length > 1 ? "s" : ""}</button>` : ""}
          ${seg("drafts", draftFilter, [{ value: "open", label: `Open ${open.length}` }, { value: "all", label: `All ${dr.rows.length}` }])}`,
        body: shown.length ? shown.map((d) => `<div style="margin-bottom:16px" data-draft="${esc(d.id)}"></div>`).join("") : empty(draftFilter === "open" ? "Nothing waiting. Open a record and draft a message, or ask the assistant." : "No drafts yet.") })}
      <details class="card more"><summary><h2>Recorded messages</h2></summary><div style="margin-top:12px">${table([
        { key: "at", label: "When", render: (o) => esc(dateTime(o.at)) }, { key: "subject", label: "Message", render: (o) => esc(o.detail?.subject || "Message") },
        { key: "purpose", label: "Kind", render: (o) => esc({ direct_reply: "Reply", program_updates: "Program update", fundraising_appeals: "Appeal", volunteer_asks: "Volunteer ask", event_invites: "Event invite" }[o.purpose] || o.purpose) },
        { key: "status", label: "Result", render: (o) => chip(o.status === "suppressed" ? "Stopped: they opted out" : "Recorded, not sent", o.status === "suppressed" ? "bad" : "ok") },
      ], ob.rows, { emptyText: "Nothing recorded yet." })}</div></details>
    </div>
    <div class="stack side-first">
      ${card({ title: "Needs a person", body: h.rows.length ? h.rows.map((x) => `
        <div class="list-item" style="display:block">
          <div class="row"><b>${esc(x.name)}</b><span class="spacer"></span>${chip(x.label, x.reason === "crisis" ? "bad" : "warn")}</div>
          <div class="note" style="margin-top:2px">For ${esc(ROLE[x.to_role] || x.to_role)}</div>
          ${x.original ? `<div class="quote">${esc(x.original.text)}</div>` : ""}
          ${x.reason === "crisis" ? `<div class="crisis" style="margin-top:8px"><b>A person on the team responds now.</b><ul>${h.crisis_resources.map((c) => `<li><b>${esc(c.name)}</b>: ${esc(c.how)}</li>`).join("")}</ul></div>` : ""}
          <div class="row" style="margin-top:8px">${x.entity_id ? `<button class="btn sm" data-rec="${esc(x.entity_id)}">Open record</button>` : ""}<button class="btn sm" data-resolve="${esc(x.id)}">${icon("check", 14)}Mark handled</button></div>
        </div>`).join("") : empty("Nothing waiting on a person.") })}
    </div>
  </div>`;
  for (const d of shown) mountDraft(el.querySelector(`[data-draft="${CSS.escape(d.id)}"]`), d);
  el.querySelectorAll('[data-seg="drafts"]').forEach((b) => b.addEventListener("click", () => { draftFilter = b.dataset.value; approvals(el); }));
  el.querySelectorAll("[data-resolve]").forEach((b) => b.addEventListener("click", () => withBusy(b, async () => { await api(`/handoffs/${b.dataset.resolve}/resolve`, { method: "POST", body: {} }); toast("Marked as handled by a person."); bump(); })));
  el.querySelector('[data-act="ready"]')?.addEventListener("click", (e) => withBusy(e.currentTarget, async () => {
    for (const r of ready) await api("/drafts", { method: "POST", body: { entity_id: r.id, kind: "prospect_reply" } });
    toast(`Drafted ${ready.length} repl${ready.length > 1 ? "ies" : "y"}. Review and approve below.`);
    bump();
  }));
}

// ---------- Campaigns and gift records ----------
let campaignOpen = null;
export async function campaigns(el) {
  const [c, ex] = await Promise.all([api("/campaigns"), api("/revenue/exports")]);
  const STATE = { live: "pink", scheduled: "", complete: "ok", idea: "outline" };
  const sum = Object.fromEntries(ex.summary.map((s) => [s.status, s.n]));
  el.innerHTML = `
  <div class="stack">
    <div class="grid cols-4">
      ${kpi({ ic: "megaphone", label: "Live now", value: num(c.rows.filter((x) => x.state === "live").length) })}
      ${kpi({ ic: "calendar", label: "Scheduled", value: num(c.rows.filter((x) => x.state === "scheduled").length) })}
      ${kpi({ ic: "dollar", label: "Raised by campaigns", value: usd(c.rows.reduce((s, x) => s + (x.raised_usd || 0), 0)) })}
      ${kpi({ ic: "chart", label: "Spend", value: usd(c.rows.reduce((s, x) => s + (x.state !== "scheduled" && x.state !== "idea" ? x.spend_usd : 0), 0)), chipHtml: demo() })}
    </div>
    ${card({ title: "Campaigns", body: table([
      { key: "name", label: "Campaign", render: (x) => `<div class="title">${esc(x.name)}</div><div class="subtle">${esc(x.channels.replace(/;/g, ", "))}</div>` },
      { key: "state", label: "State", render: (x) => chip(x.state, STATE[x.state]) },
      { key: "dates", label: "Dates", render: (x) => `${esc(day(x.start))} – ${esc(day(x.end))}` },
      { key: "owner_role", label: "Owner", render: (x) => esc(ROLE[x.owner_role] || x.owner_role) },
      { key: "goal", label: "Goal", render: (x) => `<div class="subtle" style="max-width:220px">${esc(x.goal)}</div>` },
      { key: "raised_usd", label: "Raised", num: true, render: (x) => (x.raised_usd ? usd(x.raised_usd) : "—") },
      { key: "spend_usd", label: "Spend", num: true, render: (x) => (x.sends ? usd(x.spend_usd) : "—") },
      { key: "open_rate", label: "Opens", num: true, render: (x) => (x.open_rate != null ? pct(x.open_rate) : "—") },
    ], c.rows, { onRowAttr: (x) => `data-campaign="${esc(x.id)}"` }) + `<p class="note" style="margin-top:8px">Spend, sends and opens are ${demo()} data. Money raised comes from the gift records.</p>` })}
    <div id="audience"></div>
    <details class="card more"><summary><h2>Gift records check</h2><span class="note">${num(sum.duplicate || 0)} repeated gifts counted once</span></summary>
      <p class="note" style="margin:12px 0">Gifts arrive from two donation platforms. When the same gift shows up twice, it’s counted once.</p>
      ${table([
        { key: "at", label: "Date", render: (r) => esc(day(r.at, { year: true })) }, { key: "amount", label: "Amount", num: true, render: (r) => usd(r.amount, 2) },
        { key: "platform", label: "Platform", render: (r) => esc(r.platform === "actblue" ? "ActBlue" : "BetterUnite") },
        { key: "status", label: "What happened", render: (r) => esc({ duplicate: "Same gift listed twice. Counted once.", created: "New gift added", unmatched: "Couldn’t match to a donor" }[r.status] || r.status) },
      ], ex.rows)}
      <div class="row" style="margin-top:10px"><button class="btn sm" data-act="dedupe">${icon("check", 14)}Check again</button><span id="score-out" class="note"></span></div>
    </details>
  </div>`;
  el.querySelectorAll("[data-campaign]").forEach((tr) => tr.addEventListener("click", () => { campaignOpen = tr.dataset.campaign; showAudience(el); }));
  if (campaignOpen) showAudience(el);
  el.querySelector('[data-act="dedupe"]').addEventListener("click", (e) => withBusy(e.currentTarget, async () => {
    const r = await api("/revenue/reconcile", { method: "POST" });
    el.querySelector("#score-out").textContent = r.score.pass ? "Every repeated gift is counted once, and nothing else was changed." : "Something didn’t match. Ask the CFO to look.";
  }));
}

async function showAudience(el) {
  const a = await api(`/campaigns/${campaignOpen}/audience`);
  el.querySelector("#audience").innerHTML = card({ title: `Who "${a.campaign}" can reach`,
    actions: `<button class="btn sm ghost" data-act="close-aud">${icon("x", 14)}</button>`,
    body: `<div class="grid cols-3">
      ${kpi({ label: "Can receive it", value: num(a.included) })}${kpi({ label: "Left out", value: num(a.excluded) })}
      ${kpi({ label: "Alex Reyes", value: a.alex.included ? "Included" : "Left out" })}</div>
      <div style="margin-top:14px">${table([{ key: "name", label: "Left out", render: (r) => person(r.name, r.id) }, { key: "reason", label: "Why" }], a.excluded_sample, { onRowAttr: recAttr })}</div>` });
  el.querySelector('[data-act="close-aud"]').addEventListener("click", () => { campaignOpen = null; el.querySelector("#audience").innerHTML = ""; });
}

// ---------- Events ----------
export async function events(el) {
  const d = await api("/events");
  const t = d.totals;
  const byType = Object.values(d.rows.reduce((acc, e) => {
    const a = (acc[e.type] ||= { type: e.type, events: 0, rsvps: 0, attended: 0, net: 0 });
    a.events++; a.rsvps += e.rsvps; a.attended += e.headcount; a.net += e.net_usd;
    return acc;
  }, {}));
  el.innerHTML = `
  <div class="stack">
    <div class="grid cols-4">
      ${kpi({ ic: "calendar", label: "Events held", value: num(t.events) })}
      ${kpi({ ic: "users", label: "Showed up", value: num(t.attended), sub: `of ${num(t.rsvps)} RSVPs · ${pct(t.show_rate)} show rate`, chipHtml: demo() })}
      ${kpi({ ic: "dollar", label: "Spent", value: usd(t.expenses_usd), chipHtml: demo() })}
      ${kpi({ ic: "chart", label: "Net", value: usd(t.net_usd), chipHtml: demo() })}
    </div>
    <div class="grid cols-2">
      ${card({ title: "Spend against money raised", body: pairBars(d.rows.slice(0, 12), { label: (e) => `${day(e.date)} · ${e.type}`, a: (e) => e.expenses_usd, b: (e) => e.raised_usd + e.inkind_usd, aName: "Spent", bName: "Raised + in-kind" }) })}
      ${card({ title: "By event type", body: table([
        { key: "type", label: "Type" }, { key: "events", label: "Events", num: true }, { key: "rsvps", label: "RSVPs", num: true },
        { key: "attended", label: "Showed up", num: true }, { key: "rate", label: "Show rate", num: true, render: (r) => pct((r.attended / r.rsvps) * 100, 0) },
        { key: "net", label: "Net", num: true, render: (r) => `<span style="color:${r.net < 0 ? "var(--bad)" : "var(--ok)"};font-weight:700">${usd(r.net)}</span>` },
      ], byType) })}
    </div>
    ${card({ title: "Events", body: table([
      { key: "date", label: "Date", render: (e) => esc(day(e.date, { year: true })) },
      { key: "type", label: "Event", render: (e) => `<div class="title">${esc(e.type)}</div><div class="subtle">${esc(e.neighborhood)}${e.sponsors.length ? ` · ${esc(e.sponsors.join(", "))}` : ""}</div>` },
      { key: "rsvps", label: "RSVPs", num: true }, { key: "headcount", label: "Showed up", num: true },
      { key: "show_rate", label: "Show rate", num: true, render: (e) => pct(e.show_rate, 0) },
      { key: "expenses_usd", label: "Spent", num: true, render: (e) => usd(e.expenses_usd) },
      { key: "raised_usd", label: "Raised", num: true, render: (e) => usd(e.raised_usd) },
      { key: "net_usd", label: "Net", num: true, render: (e) => `<span style="color:${e.net_usd < 0 ? "var(--bad)" : "var(--ok)"};font-weight:700">${usd(e.net_usd)}</span>` },
    ], d.rows) })}
  </div>`;
}

// ---------- Impact ----------
let audience = "leadership";
let surveyMeasure = null;
// Sources don't refresh together: say how fresh each one is, in plain words.
const SOURCE = { "org_metrics_daily.csv": "App activity", "gifts.csv": "Gifts", "volunteers.csv": "Volunteer sign-ups", "volunteer_shifts.csv": "Volunteer shifts",
  "events.csv": "Events", channels: "Social and email", service_requests: "Help requests" };
function freshness(f = {}) {
  return Object.entries(f).filter(([k]) => SOURCE[k]).map(([k, v]) => {
    const d = (v.match(/\d{4}-\d{2}-\d{2}/) || [])[0];
    const est = /simulated/i.test(v), stale = /hasn.t been updated/i.test(v);
    return chip(`${SOURCE[k]}: ${d ? day(d) : "—"}${est ? ", later days estimated" : stale ? ", not updated since" : ""}`, est ? "warn" : stale ? "outline" : "");
  }).join("");
}

export async function impact(el) {
  const [v, sp] = await Promise.all([api(`/impact?audience=${audience}`), api("/impact/sponsor")]);
  const lead = audience === "leadership";
  const sv = v.outcomes.survey;
  surveyMeasure = sv.measures.includes(surveyMeasure) ? surveyMeasure : sv.measures[0];
  const sRows = [...sv.rows, ...sv.withheld].filter((r) => r.measure === surveyMeasure && r.period === "FY2026-Q1");
  const areas = [...new Set(sRows.map((r) => r.area))];
  const cellFor = (area, segm) => sRows.find((r) => r.area === area && r.segment === segm);
  const showCell = (c) => (!c ? "—" : c.value == null ? `<span class="chip outline" title="${esc(c.reason)}">Hidden</span>` : `${num(c.value, 1)} <span class="subtle">of ${num(c.n)} people</span>`);
  const req = v.services.requests;
  const MEASURE = { survey_loneliness_mean: "Loneliness score (3 to 9)", survey_pct_lonely: "Feel lonely (%)", survey_pct_part_of_community: "Feel part of a community (%)", survey_pct_visited_affirming_business_30d: "Visited an affirming business (%)", survey_pct_feel_valued: "Feel valued (%)" };
  el.innerHTML = `
  <div class="stack">
    <div class="card tight row">
      ${seg("aud", audience, [{ value: "leadership", label: "Leadership" }, { value: "civic_partner", label: "City partners" }, { value: "business_partner", label: "Business partners" }, { value: "donor", label: "Donors" }, { value: "public", label: "Public" }])}
      <span class="spacer"></span>
      <span class="note">Numbers up to <b>${esc(day(v.latest_source_date, { year: true }))}</b></span>
      ${v.ingested.length ? chip("This week’s numbers are in", "ok") : `<button class="btn sm primary" data-act="drop">${icon("download", 14)}Bring in this week’s numbers</button>`}
      ${v.ingested.length ? `<button class="btn sm ghost" data-act="undrop">${icon("reset", 14)}Undo</button>` : ""}
    </div>
    ${v.ingested.length ? `<div class="row fresh"><span class="note">How fresh:</span>${freshness(v.freshness)}</div>` : ""}
    ${lead && v.exceptions.length ? card({ title: "Needs a decision", body: v.exceptions.map((g) => `
      <div class="list-item"><span class="verdict-dot" style="background:${g.status === "off_track" ? "var(--bad)" : "#d79a1e"}"></span>
        <div class="grow"><div class="row"><b>${esc(g.objective)}</b>${chip(GOAL[g.status][0], GOAL[g.status][1])}</div>
          <div class="desc">Now ${esc(g.current)} against a target of ${esc(g.target)}${g.before && g.before !== g.current ? `, ${Number(g.current) < Number(g.before) ? "down" : "up"} from ${esc(g.before)} last week` : ""}</div>
          <div class="quote">${esc(g.decision)}</div></div>
        <div class="right">${esc(ROLE[g.owner_role] || g.owner_role)}</div></div>`).join("") }) : ""}
    <div class="grid cols-3">${v.kpis.map((m) => `<div class="card tight kpi"><div class="k-top">${esc(m.label)}</div>
      <div class="k-val">${metricValue(m)}</div>${m.counts ? `<div class="k-sub">${num(m.counts.numerator)} of ${num(m.counts.denominator)}</div>` : ""}</div>`).join("")}</div>
    <p class="note">Tap a number to see what it counts and when it was last updated.${lead ? "" : " This view shows only what this audience may see. Small counts show as hidden, never as zero."}</p>
    <div class="grid cols-2">
      ${card({ title: "Help people asked for", meta: "Help given, not how people feel", body: req ? `<div class="big-num tabular">${esc(req.display)}</div>
        <div class="note" style="margin:4px 0 14px">${num(req.fulfilled)} of ${num(req.received)} requests in the last 4 weeks</div>
        ${bars(req.weekly.slice(-8), { x: (w) => day(w.week_start), y: (w) => w.received || 0, format: (n) => num(n) })}` : `<div class="empty">Not shared with this audience.</div>` })}
      ${card({ title: "How people feel", actions: sv.measures.length ? dropdown("measure", surveyMeasure, sv.measures.map((m) => ({ value: m, label: MEASURE[m] || m })), { label: "Measure" }) : "",
        body: sv.measures.length ? `${table([{ key: "area", label: "Area (Dec to Feb)" }, { key: "all", label: "Everyone", num: true, render: (a) => showCell(cellFor(a.area, "all_respondents")) }, { key: "hi", label: "Unstable housing", num: true, render: (a) => showCell(cellFor(a.area, "housing_insecure")) }], areas.map((a) => ({ id: a, area: a })))}
          <p class="note" style="margin-top:8px">Groups smaller than 10 people stay hidden, and so do the totals that could give them away.</p>
          <button class="btn sm" style="margin-top:8px" data-act="score">${icon("check", 14)}Check nothing hidden can be worked out</button><p id="disc-out" class="note" style="margin-top:8px" hidden></p>` : `<div class="empty">No survey results are shared with this audience.</div>` })}
    </div>
    ${card({ title: "Sponsor update: resource connections", body: `
      <div class="grid cols-3">${kpi({ label: "Requests", value: num(sp.received) })}${kpi({ label: "Fulfilled", value: num(sp.fulfilled) })}${kpi({ label: "Rate", value: esc(sp.display.split(", ")[1] || sp.display) })}</div>
      <div class="quote" style="margin-top:12px">${esc(sp.sentence)}</div>
      ${sp.can_add.length ? `<div class="row" style="margin-top:10px">${sp.can_add.map((d) => `<button class="btn sm primary" data-add="${d}">Add ${esc(day(d))}</button>`).join("")}</div>` : ""}` })}
    ${lead ? `<details class="card more"><summary><h2>More detail</h2><span class="note">All goals, channels and where people are</span></summary>
      <div class="stack" style="margin-top:14px">
        ${table([{ key: "objective", label: "Goal" }, { key: "current", label: "Now", num: true, render: (g) => esc(g.current) },
          { key: "target", label: "Target", num: true }, { key: "status", label: "Status", render: (g) => chip(GOAL[g.status][0], GOAL[g.status][1]) }, { key: "owner_role", label: "Owner", render: (g) => esc(ROLE[g.owner_role] || g.owner_role) }], v.goals)}
        <div class="grid cols-2">
          <div><div class="section-title">Followers by channel</div>${lines(v.channels.filter((c) => c.channel !== "website").map((c, i) => ({ name: c.channel.replace("_", " "), color: ["var(--accent)", "var(--ink)", "#6b5bb8", "#d79a1e"][i], strong: c.channel === "facebook", dash: c.channel === "facebook", points: c.series.map((s) => ({ y: s.audience_size })) })))}
            <p class="note" style="margin-top:8px">Facebook has lost ${num(Math.abs(v.channels.find((c) => c.channel === "facebook")?.change || 0))} followers in a year while the others grew.</p></div>
          <div><div class="section-title">Where people are</div>${table([{ key: "area", label: "Area" }, { key: "members", label: "Members", num: true, render: (p) => num(p.members) }, { key: "served_by_program", label: "Event visits", num: true, render: (p) => (p.served_by_program === 0 ? `<b style="color:var(--bad)">None</b>` : num(p.served_by_program)) }], v.population)}</div>
        </div>
      </div></details>` : ""}
  </div>`;
  el.querySelectorAll('[data-seg="aud"]').forEach((b) => b.addEventListener("click", () => { audience = b.dataset.value; impact(el); }));
  el.querySelector('[data-dd="measure"]')?.addEventListener("pick", (e) => { surveyMeasure = e.detail.value; impact(el); });
  el.querySelectorAll('[data-act="drop"]').forEach((b) => b.addEventListener("click", () => withBusy(b, async () => {
    const r = await api("/impact/live-drop", { method: "POST" });
    toast(`This week’s numbers are in. ${r.goal_changes.length} goal${r.goal_changes.length === 1 ? "" : "s"} changed.`);
    bump();
  })));
  el.querySelector('[data-act="undrop"]')?.addEventListener("click", (e) => withBusy(e.currentTarget, async () => { await api("/impact/reset", { method: "POST" }); toast("Took this week’s numbers back out."); bump(); }));
  el.querySelectorAll("[data-add]").forEach((b) => b.addEventListener("click", () => withBusy(b, async () => { await api("/impact/sponsor", { method: "POST", body: { date: b.dataset.add } }); bump(); })));
  el.querySelector('[data-act="score"]')?.addEventListener("click", (e) => withBusy(e.currentTarget, async () => {
    const r = await api("/scorers/survey", { method: "POST" });
    const out = el.querySelector("#disc-out");
    out.hidden = false;
    out.innerHTML = r.pass ? `${chip("Passed", "ok")} No hidden group can be read or worked out from this view.` : `${chip("Failed", "bad")} A hidden group could be worked out. Don’t share this view.`;
  }));
}

// ---------- Where gifts go ----------
let givingDonor = "D-ALEX";
let givingName = "Alex Reyes";
export async function giving(el) {
  const t = await api(`/giving/${givingDonor}`);
  const maxP = Math.max(1, ...t.by_program.map((p) => p.usd));
  el.innerHTML = `
  <div class="stack">
    <div class="card tight row"><span class="note">Preview what a donor sees. They see only their own gifts and program totals.</span><span class="spacer"></span>
      ${lookup("donor", { value: givingDonor, label: givingName, kind: "donor", placeholder: "Find a donor" })}</div>
    <div class="grid cols-main">
      <div class="stack">
        ${card({ title: `Thank you, ${t.donor.first_name}`, body: `
          <div class="big-num tabular">${usd(t.total_usd, 2)}</div><div class="note" style="margin:4px 0 16px">${num(t.gifts.length)} gift${t.gifts.length === 1 ? "" : "s"}</div>
          <div class="section-title">Where it went</div>
          ${t.by_program.map((p) => `<div style="margin:10px 0"><div class="row"><b>${esc(p.program)}</b><span class="spacer"></span><b class="tabular">${usd(p.usd, 2)}</b></div>
            <div class="progress" style="margin-top:6px"><i style="transform:scaleX(${p.usd / maxP})"></i></div></div>`).join("") || empty("No gifts yet.")}
          <p class="note" style="margin-top:10px">${esc(t.method)}</p>` })}
        ${card({ title: "Each gift", body: table([
          { key: "date", label: "Date", render: (g) => esc(day(g.date, { year: true })) }, { key: "amount", label: "Amount", num: true, render: (g) => usd(g.amount, 2) },
          { key: "split", label: "Shared across", render: (g) => g.split.map((s) => `<span class="chip" style="margin:2px">${esc(s.program)} ${usd(s.usd, 2)}</span>`).join("") },
        ], t.gifts) })}
      </div>
      <div class="stack">
        ${card({ title: "What QWELL has verified", body: t.updates.slice(0, 5).map((u) => `<div class="list-item" style="display:block"><div class="row"><b>${esc(u.title)}</b><span class="spacer"></span><span class="note">${esc(day(u.date, { year: true }))}</span></div>
          <div class="desc">${esc(u.body)}</div><div class="note" style="margin-top:4px">${esc(u.program || "")} · verified by ${esc(ROLE[u.verified_by] || u.verified_by)}</div></div>`).join("") || empty("No approved updates yet.") +
          `<p class="note" style="margin-top:8px">Held back until approved: ${esc(t.hidden_updates.join(", "))}.</p>` })}
        ${card({ title: "How each program spends", body: t.program_spending.map((p) => `<div style="margin-bottom:12px"><b>${esc(p.program)}</b>
          ${p.categories.map((c) => `<div class="row" style="font-size:12px"><span class="muted">${esc(c.category)}</span><span class="spacer"></span><span class="tabular">${usd(c.usd)}</span></div>`).join("")}</div>`).join("") })}
      </div>
    </div>
  </div>`;
  el.querySelector('[data-lookup="donor"]').addEventListener("pick", (e) => { givingDonor = e.detail.value; givingName = e.detail.label; giving(el); });
}

// ---------- Agent activity ----------
const AGENT = { qualification: "Checked prospects", revenue: "Read gifts and replies", content: "Wrote a draft", assistant: "Answered a question" };
export async function activity(el) {
  const d = await api("/runs");
  const c = d.cost;
  el.innerHTML = `
  <div class="stack">
    <div class="grid cols-3">
      ${kpi({ ic: "history", label: "Things the agents did", value: num(c.runs) })}
      ${kpi({ ic: "message", label: "Used the writing service", value: num(c.model_runs) })}
      ${kpi({ ic: "dollar", label: "Cost so far", value: `$${c.cost_usd.toFixed(2)}` })}
    </div>
    ${card({ title: "What the agents did", body: table([
      { key: "agent", label: "What", render: (r) => `<b>${esc(AGENT[r.agent] || r.agent)}</b>` },
      { key: "summary", label: "Result", render: (r) => `<span class="subtle">${esc(summary(r.envelope))}</span>` },
      { key: "as_of", label: "When", render: (r) => esc(dateTime(r.as_of)) },
      { key: "cost_usd", label: "Cost", num: true, render: (r) => (r.cost_usd ? `${(r.cost_usd * 100).toFixed(2)}¢` : "Free") },
    ], d.rows, { onRowAttr: (r) => `data-run="${esc(r.run_id)}"` }) })}
    <div id="env"></div>
  </div>`;
  el.querySelectorAll("[data-run]").forEach((tr) => tr.addEventListener("click", () => {
    const r = d.rows.find((x) => x.run_id === tr.dataset.run);
    el.querySelector("#env").innerHTML = `<details class="card more" open><summary><h2>${esc(AGENT[r.agent] || r.agent)}</h2><span class="note">The record agents pass to each other</span></summary>
      <pre style="font-size:12px;white-space:pre-wrap;margin:12px 0 0;max-height:420px;overflow:auto">${esc(JSON.stringify(r.envelope, null, 2))}</pre></details>`;
    el.querySelector("#env").scrollIntoView({ behavior: "smooth", block: "start" });
  }));
}

function summary(e) {
  const o = e.outputs || {};
  if (o.counts) return Object.entries(o.counts).map(([k, v]) => `${v} ${VERDICT[k]?.label.toLowerCase() || k}`).join(", ");
  if (o.draft_id) return o.status === "blocked" ? "Blocked: they can’t be contacted" : o.checks_ok ? "Ready for approval" : "Needs a check before approval";
  if (o.rows != null) return `${o.rows} donation records checked, ${o.duplicates} repeats counted once`;
  if (o.items) return `${o.items.length} replies read; ${e.handoffs.length} to a person`;
  if (o.blocks) return `Answered with ${o.blocks.join(", ")}`;
  if (o.verdict) return `${o.name}: ${VERDICT[o.verdict]?.label}`;
  return e.status;
}

// ---------- Data protection ----------
let protectId = "D-ALEX";
export async function protection(el) {
  const d = await api(`/protection/${protectId}`);
  el.innerHTML = `
  <div class="stack">
    <div class="card tight row"><span class="note">How a record is stored. Staff always read plain English; this page shows what sits on disk underneath, for anyone who asks.</span><span class="spacer"></span>
      ${lookup("who", { value: protectId, label: d.name, placeholder: "Find any record" })}</div>
    ${card({ title: `${d.name}: one record, three views`, body: table([
      { key: "field", label: "Field", render: (r) => `<b>${esc(r.field)}</b>` },
      { key: "on_disk", label: "Stored in the database", render: (r) => `<code style="font-size:12px;color:var(--ink-3);word-break:break-all">${esc(r.on_disk)}</code>` },
      { key: "staff_see", label: "What staff see", render: (r) => esc(r.staff_see) },
      { key: "assistant_sees", label: "What the assistant gets", render: (r) => (r.assistant_sees ? esc(r.assistant_sees) : `<span class="subtle">Not sent</span>`) },
    ], d.rows) })}
    <div class="grid cols-2">
      ${card({ title: "Same email, encrypted twice", body: `
        ${d.same_email_twice.map((c) => `<div class="quote"><code style="font-size:12px;word-break:break-all">${esc(c)}</code></div>`).join("")}
        <p class="note" style="margin-top:12px">Email fingerprint used to find this person: <code>${esc(d.email_index || "—")}</code> ${d.index_matches ? chip("matches", "ok") : ""}</p>` })}
      ${card({ title: "How it works", body: `<dl class="kv">${d.method.map(([k, v]) => `<dt>${esc(k)}</dt><dd style="font-weight:500">${esc(v)}</dd>`).join("")}</dl>` })}
    </div>
    <p class="note">About this app: practice data only; approved messages are recorded, never sent. Icons by <a href="https://icons8.com" target="_blank" rel="noopener">Icons8</a>.</p>
  </div>`;
  el.querySelector('[data-lookup="who"]').addEventListener("pick", (e) => { protectId = e.detail.value; protection(el); });
}

// ---------- Usage and cost ----------
const FEATURE_HELP = { Assistant: "Answering questions and saving notes", Drafts: "Writing emails for approval", "Prospect notes": "Short notes on why a business fits",
};
export async function usage(el) {
  const u = await api("/usage");
  const c = u.claude;
  const capPct = c.daily_cap_usd ? (c.today_usd / c.daily_cap_usd) * 100 : 0;
  const money = (n) => (n >= 1 ? usd(n, 2) : `${(n * 100).toFixed(n < 0.1 ? 2 : 1)}¢`);
  const rows = u.features.filter((f) => f.service === "claude");
  el.innerHTML = `
  <div class="stack">
    <div class="grid cols-4 kpis">
      ${kpi({ ic: "dollar", label: "Spent so far", value: money(c.cost_usd) })}
      ${kpi({ ic: "chart", label: "At this pace", value: `${usd(u.month_estimate_usd, 2)}/mo`, sub: "Estimate" })}
      ${kpi({ ic: "message", label: "Text read and written", value: num(c.input_tokens + c.output_tokens) })}
      ${kpi({ ic: "history", label: "Times used", value: num(c.calls) })}
    </div>
    <div class="grid cols-2">
      ${card({ title: "Today’s limit", body: `
        <div class="row"><b>Writing</b><span class="spacer"></span><span class="tabular">${money(c.today_usd)} of ${usd(c.daily_cap_usd, 2)}</span></div>
        ${progress(capPct)}<p class="note" style="margin-top:6px">After the limit, drafts use QWELL’s standard wording and the assistant rests until tomorrow.</p>` })}
      ${card({ title: "Spend by day", body: u.days.some((d) => d.claude > 0) ? bars(u.days.filter((d) => d.claude > 0), { x: (d) => day(d.day), y: (d) => d.claude * 100, format: (n) => `${n.toFixed(1)}¢` }) : empty("Nothing used yet.") })}
    </div>
    ${card({ title: "Where it goes", body: table([
      { key: "feature", label: "What", render: (f) => `<div class="title">${esc(f.feature)}</div><div class="subtle">${esc(FEATURE_HELP[f.feature] || "")}</div>` },
      { key: "calls", label: "Times", num: true, render: (f) => num(f.calls) },
      { key: "use", label: "Tokens", num: true, render: (f) => `${num(f.tokens_in)} read · ${num(f.tokens_out)} written` },
      { key: "avg", label: "Each time", num: true, render: (f) => (f.avg_usd ? money(f.avg_usd) : "—") },
      { key: "cost", label: "Total", num: true, render: (f) => (f.cost_usd ? money(f.cost_usd) : "—") },
    ], rows, { emptyText: "Nothing used yet. Ask a question or draft a message." }) })}
  </div>`;
}

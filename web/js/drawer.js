// Record side panel: opens over any page from ?r=<id>. What to do next sits on top; the rest is in tabs.
import { api, esc, icon, usd, day, dateTime, initials, tint, VERDICT, ROLE, closeRecord, toast, withBusy, bump } from "./lib.js";
import { chip, table, empty, skeleton, dropdown, marked, byClaude } from "./ui.js";
import { mountDraft } from "./draft.js";
import { openVoice } from "./voice.js";

const KIND = { donor: "Donor", sponsor: "Sponsor", business: "Business" };
const DRAFT_KINDS = { donor: [["gift_thanks", "Thank-you"], ["program_update", "Program update"], ["giving_summary", "Giving summary"]], business: [["prospect_reply", "Reply"]], sponsor: [["direct_reply", "Note"]] };
const PRIMARY = { donor: "gift_thanks", business: "prospect_reply", sponsor: "direct_reply" };
const NOTE_KIND = { note: "Note", meeting: "Meeting", call: "Call", follow_up: "Follow-up", staff_note: "Note" };
// What each kind of event is called when it has no subject line.
const EVENT = { introduction: "Introduction", reply: "Reply", request_for_terms: "Asked about sponsor terms", opt_out: "Asked us to stop contacting them",
  unsubscribe: "Asked to be removed", auto_reply: "Automatic reply", field_note: "Field note", meeting_note: "Meeting note", outreach: "Outreach email",
  thanks: "Thank-you", gift: "Gift received", document: "Internal document", question: "Question", complaint: "Concern raised" };
const cap = (s) => (s ? s.charAt(0).toUpperCase() + s.slice(1) : s);
const tidy = (s) => (s || "").replace(/[ \t]+/g, " ").replace(/\n{3,}/g, "\n\n").trim();
// Previews skip the greeting so the first line says what happened.
const preview = (s) => tidy(tidy(s).replace(/^(hi|hello|hey|dear)\b[^\n]{0,40}\n+/i, ""));

let current = null;
let tab = "summary", nextTab = null, nextDraft = null;
// Opens a record and starts the given draft there (the home page's follow-through steps).
export const openAndDraft = (kind) => { nextDraft = kind; };
// Lets a link open a record straight on one tab (the home page's journey steps).
export const openOnTab = (t) => { nextTab = t; };

export async function renderDrawer(id) {
  const root = document.getElementById("drawer-root");
  if (!id) {
    // Leave the way it came: slide back out to the right while the scrim fades.
    const d = root.querySelector(".drawer");
    if (d) { d.dataset.state = "closed"; const s = root.querySelector(".scrim"); if (s) s.dataset.state = "closed"; setTimeout(() => { if (!current) root.innerHTML = ""; }, 340); }
    current = null;
    return;
  }
  const fresh = current !== id;
  current = id;
  if (fresh || nextTab) { tab = nextTab || "summary"; nextTab = null; }
  if (fresh || !root.querySelector(".drawer")) {
    root.innerHTML = `<div class="scrim"></div><aside class="drawer" data-state="open" aria-label="Record"><div class="drawer-body">${skeleton(300)}</div></aside>`;
    root.querySelector(".scrim").addEventListener("click", closeRecord);
  }
  let r;
  try { r = await api(`/relationships/${encodeURIComponent(id)}`); } catch (e) { toast(e.message, true); return; }
  if (current !== id) return;
  const el = root.querySelector(".drawer");
  el.innerHTML = view(r);
  bind(el, r);
}

function tabs(r) {
  const list = [["summary", "Summary"], ["activity", `Activity ${r.messages.length ? r.messages.length : ""}`]];
  if (r.kind === "donor") list.push(["gifts", `Gifts ${r.gifts.length || ""}`]);
  if (r.prospect) list.push(["evidence", "Evidence"]);
  if (!list.some(([k]) => k === tab)) tab = "summary";
  return `<div class="tabs" role="tablist">${list.map(([k, l]) => `<button role="tab" data-tab="${k}" aria-selected="${tab === k}">${esc(l.trim())}</button>`).join("")}</div>`;
}

function view(r) {
  const v = r.prospect && VERDICT[r.prospect.verdict];
  const na = r.next_action;
  const why = r.prospect?.reasons.find((x) => x.quote) || r.prospect?.reasons[0];
  const open = r.handoffs.filter((h) => h.status === "open");
  const blocked = r.permissions.filter((p) => !p.allowed);
  const decide = open.find((h) => h.reason !== "crisis");
  const decided = !open.length && r.handoffs.find((h) => h.decision);
  return `
  <div class="drawer-head">
    <div class="avatar" style="background:${tint(r.id)}">${esc(initials(r.name))}</div>
    <div style="flex:1;min-width:0">
      <h2>${esc(r.name)}</h2>
      <div class="row" style="margin-top:4px">${chip(KIND[r.kind])}${v ? chip(v.label, v.cls) : r.stage ? chip(r.stage.replace(/_/g, " "), "outline") : ""}${r.dnc ? chip("Do not contact", "bad") : ""}</div>
    </div>
    <button class="icon-btn" data-act="talk" title="Talk about ${esc(r.name)}" aria-label="Talk about this record">${icon("mic")}</button>
    <button class="icon-btn" data-act="close" aria-label="Close">${icon("x")}</button>
  </div>
  <div class="drawer-body">
    ${open.map((h) => `<div class="callout warn"><b>Needs a person: ${esc(h.label)}</b><span>For ${esc(ROLE[h.to_role] || h.to_role)}. Only a person replies to this.</span></div>`).join("")}
    <div class="hero">
      <div class="section-title">Next action</div>
      ${na ? `<div class="hero-title">${esc(na.action)}</div>
        <div class="note">${esc(ROLE[na.owner_role] || na.owner_role)} · due ${esc(day(na.due, { weekday: true }))}</div>`
        : `<div class="hero-title muted">Nothing due</div>`}
      ${why ? `<div class="quote" style="margin-top:10px">${why.quote ? `“${marked(why.quote, why.highlight)}”` : esc(why.text)}</div>` : ""}
      ${r.kind === "business" && r.prospect?.verdict === "qualified" && !r.dnc && r.drafts.some((x) => x.reason === "intro") ? `<div class="sim">
        <span class="note">Outreach is running. Practice: play their answer as a public note</span>
        <div class="row" style="gap:6px"><button class="btn sm" data-sim="reply">They reply</button><button class="btn sm" data-sim="opt_out">They opt out</button><button class="btn sm" data-sim="terms">They ask for terms</button></div></div>` : ""}
      <div class="row" style="margin-top:14px">
        ${r.prospect?.verdict === "qualified" && !r.dnc && !r.drafts.some((x) => x.reason === "intro") ? `<button class="btn sm primary" data-act="sequence">${icon("send", 14)}Start a 3-step outreach</button>` : ""}
        ${r.dnc ? (r.dnc.source && r.dnc.source !== "do_not_contact.csv" && !r.drafts.some((x) => x.reason === "optout_confirm" && x.status !== "rejected")
          ? `<button class="btn sm primary" data-draft="optout_confirm">${icon("pen", 14)}Draft opt-out confirmation</button><span class="note">The only message allowed now.</span>`
          : `<span class="note">No messages can go to them.</span>`) : decide || r.prospect?.verdict === "qualified" ? "" : `<button class="btn sm primary" data-draft="${PRIMARY[r.kind]}">${icon("pen", 14)}Draft ${esc((DRAFT_KINDS[r.kind] || []).find(([k]) => k === PRIMARY[r.kind])?.[1].toLowerCase() || "message")}</button>`}
        ${(DRAFT_KINDS[r.kind] || []).filter(([k]) => k !== PRIMARY[r.kind] && !r.dnc && !decide).map(([k, l]) => `<button class="btn sm" data-draft="${k}">${esc(l)}</button>`).join("")}
        <button class="btn sm" data-act="note">${icon("plus", 14)}Add note</button>
      </div>
      ${decide ? `<div class="prep" data-prep="${esc(decide.id)}"><div class="skeleton" style="height:120px"></div></div>` : ""}
      ${decided ? `<p class="note" style="margin-top:10px">You decided: <b>${esc(decided.decision)}</b>.</p>` : ""}
      <div data-slot="draft" style="margin-top:12px"></div>
    </div>
    ${tabs(r)}
    <div data-slot="tab">${tabBody(r, blocked)}</div>
  </div>`;
}

function tabBody(r, blocked = r.permissions.filter((p) => !p.allowed)) {
  if (tab === "activity") return `
    <form class="composer" data-form="note">
      <textarea name="text" rows="2" placeholder="Add a note, meeting or call. Everything is encrypted." aria-label="Note"></textarea>
      <div class="row">${dropdown("kind", "note", [{ value: "note", label: "Note" }, { value: "meeting", label: "Meeting" }, { value: "call", label: "Call" }], { label: "Kind" })}
        <label class="note row" style="gap:6px">Follow up <input type="date" name="due" class="btn sm" style="font-weight:500"></label>
        <span class="spacer"></span><button class="btn sm primary" type="submit">Save</button></div>
    </form>
    ${r.messages.length ? `<div class="timeline">${r.messages.map((m) => `<div class="t-item">
      <span class="t-dot ${m.direction}"></span>
      <div class="grow"><div class="row" style="gap:6px"><b>${esc(cap(tidy(m.subject) || EVENT[m.kind] || NOTE_KIND[m.kind] || m.kind.replace(/_/g, " ")))}</b>
        ${m.kind === "claude" ? byClaude("Claude") : m.kind === "person" ? chip("You") : chip(m.direction === "in" ? "From them" : m.direction === "out" ? "From QWELL" : NOTE_KIND[m.kind] || NOTE_KIND[m.channel] || "Internal", m.direction === "in" ? "pink" : m.direction === "out" ? "ink" : "")}</div>
        ${preview(m.text) ? `<div class="desc t-body">${esc(cap(preview(m.text)).slice(0, 600))}</div>` : ""}
        <div class="note">${esc(dateTime(m.at))}</div></div></div>`).join("")}</div>` : empty("Nothing has happened with them yet.")}`;
  if (tab === "gifts") return `
    <div class="row" style="margin-bottom:10px">${Object.entries(r.year_totals).sort().reverse().map(([y, t]) => chip(`${y}: ${usd(t)}`, "ink")).join("")}</div>
    ${table([{ key: "date", label: "Date", render: (g) => esc(day(g.date, { year: true })) }, { key: "amount", label: "Amount", num: true, render: (g) => usd(g.amount, 2) },
      { key: "campaign", label: "Campaign" },
      { key: "receipt_status", label: "Receipt", render: (g) => (g.receipt_status ? chip(g.receipt_status === "sent" ? "Sent" : g.receipt_status === "bounced" ? "Bounced" : "Not emailed", g.receipt_status === "sent" ? "ok" : "warn") : "—") }], r.gifts, { emptyText: "No gifts yet." })}
    <a class="btn sm" style="margin-top:10px" href="/api/relationships/${esc(r.id)}/gifts.csv" download="${esc(r.id)}-gifts.csv">${icon("download", 13)}Export gift rows for year-end</a>
    ${r.export_rows.filter((x) => x.status === "duplicate").map((x) => `<div class="callout"><span>${esc(x.platform)} line ${x.file_line} was the same gift listed twice. Counted once.</span></div>`).join("")}`;
  if (tab === "evidence") return `
    <div style="margin-bottom:8px">${byClaude("Claude checked these sources")}</div>
    ${r.prospect.rationale ? `<p style="margin-bottom:10px">${esc(r.prospect.rationale)}</p>` : ""}
    ${r.prospect.reasons.map((x) => `<div class="quote">${esc(x.text)}</div>`).join("")}
    <div class="section-title" style="margin-top:16px">Public sources</div>
    ${r.prospect.evidence.length ? r.prospect.evidence.map((e) => `<div class="list-item"><div class="grow"><div class="title">${esc(e.title)}</div>
      <div class="desc">${esc(e.type)} · ${esc(day(e.published, { year: true }))} · ${esc(e.confidence)} confidence</div>
      <div class="note">Decision-maker: ${esc(e.decision_maker_role || "unknown")} · Reach them: ${esc(e.contact_route === "contact form" ? "contact form on their site" : "their public email")} · Source: ${esc((e.url || "").replace(/^https?:\/\//, ""))}</div></div>
      ${chip({ counts: "Counts", weak: "Weak", stale: "Old", ignored: "Ignored" }[e.use], { counts: "ok", weak: "", stale: "outline", ignored: "outline" }[e.use])}</div>`).join("") : empty("No public sources.")}`;
  return `
    <dl class="kv">
      ${r.kind === "donor" ? `<dt>Email</dt><dd>${esc(r.email)}</dd>` : ""}
      ${r.kind === "sponsor" ? `<dt>Contact</dt><dd>${esc(r.contact)}</dd><dt>Annual</dt><dd>${usd(r.annual_usd)} · ${esc(r.tier)} tier</dd><dt>Renews</dt><dd>${esc(day(r.renewal_date, { year: true }))}</dd>` : ""}
      ${r.kind === "business" ? `<dt>Type</dt><dd>${esc(r.org_type)} · ${esc([r.neighborhood, r.city].filter(Boolean).join(", "))}</dd>` : ""}
      ${r.monthly_usd ? `<dt>Monthly gift</dt><dd>${usd(r.monthly_usd)}</dd>` : ""}
      <dt>Owner</dt><dd>${esc(ROLE[r.owner_role] || r.owner_role || "—")}</dd>
      ${r.source ? `<dt>Came from</dt><dd>${esc(r.source)}</dd>` : ""}
    </dl>
    ${r.kind !== "sponsor" ? `<div class="section-title" style="margin-top:18px">Can we contact them?</div>
      <div class="row">${r.permissions.map((p) => chip(`${p.label}: ${p.allowed ? "yes" : "no"}`, p.allowed ? "ok" : "bad", p.reason || "")).join("")}</div>
      ${blocked.length ? `<p class="note" style="margin-top:6px">${blocked.map((p) => esc(p.reason)).join(" · ")}</p>` : ""}` : ""}
    ${r.capacity ? `<div class="section-title" style="margin-top:18px">Giving capacity</div><p>${esc(r.capacity.summary)}</p>
      <p class="note" style="margin-top:4px">Evidence only: ${esc(r.capacity.types.map((t) => t.replace(/_/g, " ")).join(", "))}. Never a wealth score.</p>` : ""}`;
}

function bind(el, r) {
  el.querySelector('[data-act="close"]').addEventListener("click", closeRecord);
  el.querySelector('[data-act="talk"]').addEventListener("click", () => openVoice({ context: `Record ${r.id}: ${r.name} (${r.kind})`, label: r.name }));
  const prepBox = el.querySelector("[data-prep]");
  if (prepBox) loadPrep(prepBox, r);
  el.querySelectorAll("[data-sim]").forEach((btn) => btn.addEventListener("click", (e) => withBusy(e.currentTarget, async () => {
    const out = await api(`/relationships/${r.id}/simulate`, { method: "POST", body: { kind: btn.dataset.sim } });
    toast({ ready: "They replied. Claude marked them ready for a personal reply.", suppressed: "They opted out. Outreach stopped and they’re on the do-not-contact list.",
      needs_person: "They asked about terms. Sent to Clayton Gibson with their question attached." }[out.verdict] || "Their note is in. Claude re-checked the record.");
    bump();
    await renderDrawer(r.id);
  })));
  el.querySelector('[data-act="sequence"]')?.addEventListener("click", (e) => withBusy(e.currentTarget, async () => {
    const d = await api(`/relationships/${r.id}/sequence`, { method: "POST" });
    toast("Step 1 drafted for your approval. Steps 2 and 3 are scheduled and stop if they reply, opt out or ask for terms.");
    mountDraft(el.querySelector('[data-slot="draft"]'), d, { compact: true });
    bump();
  }));
  el.querySelector('[data-act="note"]').addEventListener("click", () => { tab = "activity"; rerenderTab(el, r); el.querySelector('[data-form="note"] textarea')?.focus(); });
  const makeDraft = async (kind) => {
    const year = kind === "giving_summary" ? (r.as_of.startsWith("2027-01") ? "2026" : r.as_of.slice(0, 4)) : undefined;
    const slot = el.querySelector('[data-slot="draft"]');
    slot.innerHTML = `<div class="t-thinking" role="status"><span class="dots"><i></i><i></i><i></i></span>Claude is writing the draft…</div>`;
    const d = await api("/drafts", { method: "POST", body: { entity_id: r.id, kind, ctx: year ? { year } : {} } });
    mountDraft(slot, d, { compact: true });
    bump();
  };
  for (const b of el.querySelectorAll("[data-draft]")) b.addEventListener("click", () => withBusy(b, () => makeDraft(b.dataset.draft)));
  if (nextDraft) { const k = nextDraft; nextDraft = null; makeDraft(k).catch((e) => toast(e.message, true)); }
  bindTab(el, r);
}

function rerenderTab(el, r) {
  el.querySelectorAll("[data-tab]").forEach((t) => t.setAttribute("aria-selected", t.dataset.tab === tab));
  el.querySelector('[data-slot="tab"]').innerHTML = tabBody(r);
  bindTab(el, r);
}

function bindTab(el, r) {
  el.querySelectorAll("[data-tab]").forEach((t) => { t.onclick = async () => {
    tab = t.dataset.tab;
    // Activity changes as Claude and people act, so fetch it fresh.
    if (tab === "activity") { try { Object.assign(r, await api(`/relationships/${encodeURIComponent(r.id)}`)); } catch { /* show what we have */ } }
    rerenderTab(el, r);
  }; });
  const f = el.querySelector('[data-form="note"]');
  f?.addEventListener("submit", (e) => {
    e.preventDefault();
    const fd = new FormData(f);
    withBusy(f.querySelector('button[type="submit"]'), async () => {
      await api(`/relationships/${r.id}/note`, { method: "POST", body: { text: fd.get("text"), kind: f.querySelector('[data-dd="kind"]').dataset.value, follow_up_date: fd.get("due") || null } });
      toast("Saved to the record.");
      tab = "activity";
      renderDrawer(r.id);
    });
  });
}


// Decision prep: the agent lays out facts and options with a recommendation; the director picks.
async function loadPrep(box, r) {
  let p;
  try { p = await api(`/handoffs/${box.dataset.prep}/prep`); } catch (e) { box.innerHTML = `<p class="note">${esc(e.message)}</p>`; return; }
  let chosen = p.recommended;
  // Short, sectioned facts: label and value only.
  const facts = [];
  if (p.facts.sponsor_tiers) facts.push(["Lowest package", `${usd(p.facts.lowest_tier_usd)} (${p.facts.sponsor_tiers[0].tier})`]);
  if (p.facts.amount_mentioned_usd) facts.push(["They offered", usd(p.facts.amount_mentioned_usd)]);
  if (p.facts.naming_rights) facts.push(["Naming rights", "Not offered today"]);
  if (p.facts.privacy_rule) facts.push(["Privacy", "Partners see totals only"]);
  if (p.facts.tax_id_on_file) facts.push(["Tax ID", "With the finance lead"]);
  (p.facts.capacity || []).slice(0, 2).forEach((c) => facts.push([c.type.replace(/_/g, " "), c.detail]));
  const draw = () => {
    box.innerHTML = `
      <div class="prep-head">${byClaude("Claude prepared this for your decision")}
        ${p.route_only ? `<span class="note">Sent to <b>${esc(ROLE[p.to_role] || p.to_role)}</b> · question attached · no reply drafted</span>` : ""}</div>
      ${facts.length ? `<div class="prep-sec"><div class="section-title">What to know</div>
        <dl class="prep-facts">${facts.map(([k, v]) => `<dt>${esc(k)}</dt><dd>${esc(v)}</dd>`).join("")}</dl></div>` : ""}
      <div class="prep-sec"><div class="section-title">Your options</div>
      <div class="prep-options" role="radiogroup">${p.options.map((o) => `
        <button type="button" role="radio" aria-checked="${o.label === chosen}" data-opt="${esc(o.label)}" title="${esc(o.what_happens)}">
          <span class="row" style="gap:6px"><b>${esc(o.label)}</b>${o.label === p.recommended ? chip("Suggested", "pink") : ""}</span>
          <span class="note clamp1">${esc(o.what_happens)}</span></button>`).join("")}</div></div>
      ${p.route_only
        ? `<div class="row" style="margin-top:12px"><button class="btn sm primary" data-act="self">${icon("check", 14)}Record my decision</button></div>`
        : `<div class="row" style="margin-top:12px"><button class="btn sm primary" data-act="go">${icon("pen", 14)}Draft reply with this</button>
        <button class="btn sm ghost" data-act="self">I’ll reply myself</button></div>`}`;
    box.querySelectorAll("[data-opt]").forEach((b) => b.addEventListener("click", () => { chosen = b.dataset.opt; draw(); }));
    box.querySelector('[data-act="go"]')?.addEventListener("click", (e) => withBusy(e.currentTarget, async () => {
      const d = await api(`/handoffs/${box.dataset.prep}/decide`, { method: "POST", body: { label: chosen } });
      box.innerHTML = `<p class="note" style="margin-top:10px">You decided: <b>${esc(chosen)}</b>. Edit the reply below, then approve.</p>`;
      mountDraft(box.closest(".drawer").querySelector('[data-slot="draft"]'), d, { compact: true });
      bump();
    }));
    box.querySelector('[data-act="self"]').addEventListener("click", (e) => withBusy(e.currentTarget, async () => {
      const out = await api(`/handoffs/${box.dataset.prep}/decide`, { method: "POST", body: { label: chosen, reply_myself: true } });
      toast(`Decision recorded: ${chosen}. On ${ROLE[out.follow_up?.owner] ? `${ROLE[out.follow_up.owner]}’s` : "your"} list for ${day(out.follow_up?.due, { weekday: true })}.`);
      bump();
      renderDrawer(r.id);
    }));
  };
  draw();
}

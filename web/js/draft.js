// Editable email box with the guardrail checks beside it. A person approves or rejects.
import { api, esc, icon, toast, bump, openRecord, dateTime, withBusy, ROLE, day, go } from "./lib.js";
import { chip, dropdown, byClaude } from "./ui.js";

const PURPOSE = { direct_reply: "Direct reply", program_updates: "Program update", fundraising_appeals: "Fundraising appeal", volunteer_asks: "Volunteer ask", event_invites: "Event invite" };
const STATUS = { pending: ["Waiting for approval", "warn"], blocked: ["Blocked", "bad"], approved: ["Approved, recorded in outbox", "ok"], suppressed: ["Suppressed by the outbox", "bad"], rejected: ["Rejected", "outline"] };

const FACT = { business: "Business", their_request: "What they asked", next_action: "Next step", due_label: "Promised by", first_name: "Name", year: "Year",
  total_usd: "Total given", gift_count: "Gifts", latest_gift_usd: "Latest gift", update_title: "Update", their_message: "Their message", campaign: "Campaign", ends: "Ends" };
function facts(f = {}) {
  return Object.entries(FACT).filter(([k]) => f[k] != null && f[k] !== "").map(([k, l]) =>
    `<div class="row" style="font-size:12px;align-items:flex-start;flex-wrap:nowrap"><span class="muted" style="width:96px;flex:none">${l}</span><span>${esc(/_usd$/.test(k) ? `$${f[k]}` : f[k])}</span></div>`).join("") || `<span class="note">Only QWELL’s standard wording.</span>`;
}

export function mountDraft(el, draft, { compact = false, onChange } = {}) {
  let d = draft;
  const render = () => {
    const open = ["pending", "blocked"].includes(d.status);
    const checks = d.checks?.checks || [];
    const numbersFail = checks.some((c) => c.key === "numbers" && !c.ok);
    const [label, cls] = STATUS[d.status] || [d.status, ""];
    const out = d.outbox;
    // Checks still run on every save and approval; they only show when something needs fixing.
    const failed = checks.filter((c) => !c.ok);
    el.innerHTML = `
      <div class="draft">
        <div class="email">
          <div class="e-row"><label>To</label><button class="btn sm ghost" style="padding:0" data-act="who">${esc(d.name)}</button><span class="spacer"></span>${chip(label, cls)}</div>
          <div class="e-row"><label>Subject</label><input data-f="subject" value="${esc(d.subject)}" ${open ? "" : "disabled"} aria-label="Subject"></div>
          <textarea data-f="body" ${open ? "" : "disabled"} aria-label="Message body" style="${compact ? "min-height:200px" : ""}">${esc(d.body)}</textarea>
          ${d.facts?.next_action ? (open ? `<div class="e-step">
            <div class="e-step-head">${icon("calendar", 14)} Next step after this reply</div>
            <div class="e-step-grid">
              <label class="fld fld-what"><span>What</span><input data-f="step" value="${esc(d.facts.next_action)}" aria-label="Next step"></label>
              <label class="fld"><span>Who</span>${dropdown("owner", d.facts.next_action_owner || "CRO", Object.entries(ROLE).map(([k, v]) => ({ value: k, label: v })), { label: "Who" })}</label>
              <label class="fld"><span>By when</span><input type="date" data-f="due" value="${esc(d.facts.due || "")}" aria-label="By when"></label>
            </div>
          </div>` : `<div class="e-step done">${icon("calendar", 14)}<span>Next step: <b>${esc(d.facts.next_action)}</b> · ${esc(ROLE[d.facts.next_action_owner] || "")} · by ${esc(day(d.facts.due, { weekday: true }))}</span></div>`) : ""}
          ${open ? `<div class="e-foot">
            ${failed.length ? `<span class="unverified">${icon("alert", 14)} ${esc(failed.map((c) => c.detail || c.label).join(" · "))}</span>` : (d.generated_by === "template" ? `<span class="note">Starter draft</span>` : byClaude("Written by Claude"))}
            <span class="spacer"></span>
            ${numbersFail ? `<label class="note row" style="gap:4px"><input type="checkbox" data-f="confirm"> Numbers checked</label>` : ""}
            <button class="btn sm" data-act="save" hidden>Save</button>
            <button class="btn sm" data-act="reject">Reject</button>
            <button class="btn sm primary" data-act="approve" ${d.status === "blocked" || numbersFail ? "disabled" : ""}>${icon("send", 14)}Approve</button>
          </div>` : `<div class="e-foot"><span class="note">${out?.status === "suppressed" ? "Stopped: this person opted out." : d.status === "rejected" ? "Rejected." : "Approved and recorded. Nothing is sent."}</span></div>`}
        </div>
        <div class="next-acts" data-slot="next"><span class="note">Working out what to do next…</span></div>
        <div data-slot="doc"></div>
      </div>`;
    const $ = (s) => el.querySelector(s);
    const subject = $('[data-f="subject"]'), body = $('[data-f="body"]'), save = $('[data-act="save"]'), approve = $('[data-act="approve"]');
    const dirty = () => subject && (subject.value !== d.subject || body.value !== d.body);
    for (const f of [subject, body]) f?.addEventListener("input", () => { if (save) save.hidden = !dirty(); });
    $('[data-f="confirm"]')?.addEventListener("change", (e) => { approve.disabled = d.status === "blocked" || !e.target.checked; });
    $('[data-act="who"]').addEventListener("click", () => openRecord(d.entity_id));
    const update = (nd, msg) => { d = nd; render(); onChange?.(nd); bump(); if (msg) toast(msg); };
    save?.addEventListener("click", () => withBusy(save, async () => update(await api(`/drafts/${d.id}`, { method: "PATCH", body: { subject: subject.value, body: body.value } }), "Saved. Checks ran again.")));
    $('[data-act="reject"]')?.addEventListener("click", (e) => withBusy(e.currentTarget, async () => update(await api(`/drafts/${d.id}/reject`, { method: "POST", body: {} }), "Rejected.")));
    loadNext(el, d, (nd) => { d = nd; render(); onChange?.(nd); });
    approve?.addEventListener("click", () => withBusy(approve, async () => {
      if (dirty()) await api(`/drafts/${d.id}`, { method: "PATCH", body: { subject: subject.value, body: body.value } });
      const step = $('[data-f="step"]') ? { action: $('[data-f="step"]').value, owner_role: $('[data-dd="owner"]').dataset.value, due: $('[data-f="due"]').value } : null;
      const nd = await api(`/drafts/${d.id}/approve`, { method: "POST", body: { confirm_numbers: Boolean($('[data-f="confirm"]')?.checked), next_step: step } });
      update(nd, nd.status === "suppressed" ? "The outbox suppressed it. Nothing was sent." : step ? `Approved. Next step set for ${ROLE[step.owner_role] || step.owner_role}, by ${day(step.due, { weekday: true })}.` : "Approved. Recorded in the outbox; nothing is delivered.");
    }));
  };
  render();
}

// What to do next: actions the agent suggests for this record and draft. They differ record by record.
async function loadNext(el, d, rerender) {
  const slot = el.querySelector('[data-slot="next"]');
  if (!slot) return;
  let acts;
  try { acts = (await api(`/drafts/${d.id}/next`)).actions; } catch { slot.innerHTML = ""; return; }
  const ICON = { redraft: "pen", document: "copy", follow_up: "calendar", open: "chevron" };
  slot.innerHTML = acts.length ? `${byClaude("Claude suggests next")}${acts.map((a, i) => `<button class="chip-btn" data-i="${i}">${icon(ICON[a.type] || "chevron", 13)}${esc(a.label)}</button>`).join("")}` : "";
  slot.querySelectorAll("[data-i]").forEach((b) => b.addEventListener("click", () => withBusy(b, async () => {
    const a = acts[+b.dataset.i];
    if (a.type === "open") { a.path.startsWith("?r=") ? openRecord(a.path.slice(3)) : go(a.path); return; }
    const out = await api(`/drafts/${d.id}/act`, { method: "POST", body: { index: +b.dataset.i } });
    if (out.type === "redraft") { toast("Rewritten. The earlier version was set aside."); rerender(out.draft); bump(); return; }
    if (out.type === "follow_up") { toast(`Added: ${out.action}, for ${ROLE[out.owner] || out.owner}, by ${day(out.due, { weekday: true })}.`); b.disabled = true; bump(); return; }
    if (out.type === "document") {
      el.querySelector('[data-slot="doc"]').innerHTML = `<div class="doc"><div class="row"><b>${esc(out.title)}</b><span class="spacer"></span>
        <button class="btn sm" data-copy>${icon("copy", 13)}Copy</button></div><div class="doc-body">${esc(out.text)}</div>
        <p class="note">Saved to their record as an internal document. Nothing was sent.</p></div>`;
      el.querySelector("[data-copy]").addEventListener("click", () => navigator.clipboard?.writeText(out.text).then(() => toast("Copied.")));
      b.disabled = true;
    }
  })));
}

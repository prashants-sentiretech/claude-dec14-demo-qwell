"""Content agent: builds the facts in code, asks Claude for the words, checks the result and
queues it for a person to approve."""
import json
import re
from datetime import date

from ..checks import draft_checks, redact
from ..clock import HttpError, now, now_ms, today
from ..db import all_, decrypt, encrypt, get, next_id, run
from ..llm import write
from .envelope import add_cost, finish, start_run
from .revenue import gifts_as_of

VOICE = """You write as QWELL Community Foundation (always "QWELL" in capitals; the app is "GREATER"; the community is "LGBTQIA+").
Voice: warm, plain, direct. Talk to one person with "you". Short sentences, everyday words. Say what happens next. Thank people plainly.
Never guilt anyone into giving. Never hint that you know who someone is or where they've been.
Never quote prices or sponsorship terms unless "directors_decision" calls for them, and never name internal titles or abbreviations (say "we" or "our team"). Never invent numbers, dates, terms or a tax ID:
use only the facts given. No emoji, no hype words.
Return exactly:
Subject: <subject line>

<body>

End the body with this footer, unchanged:
{footer}"""

FOOTER = {
    "fundraising_appeals": "From QWELL Community Foundation. To stop getting fundraising emails, reply \"stop appeals\" or opt out at the link below. You'll still get program updates if you want them.",
    "program_updates": "From QWELL Community Foundation. To stop getting program updates, reply \"unsubscribe\" or opt out at the link below.",
    "direct_reply": "From QWELL Community Foundation. If you'd rather not hear from us, reply \"opt out\" and we'll stop.",
    "volunteer_asks": "From QWELL Community Foundation. To stop getting volunteer asks, reply \"opt out\".",
    "event_invites": "From QWELL Community Foundation. To stop getting event invites, reply \"opt out\".",
}

PURPOSE = {"optout_confirm": "direct_reply", "intro": "event_invites", "decision_reply": "direct_reply", "prospect_reply": "direct_reply", "gift_thanks": "direct_reply", "giving_summary": "direct_reply",
           "direct_reply": "direct_reply", "program_update": "program_updates", "appeal": "fundraising_appeals"}


def _first_name(rel):
    if rel["kind"] != "donor":
        return rel.get("display_name")
    return (decrypt(rel.get("name_enc")) or "").split(" ")[0]


def _long_date(d):
    x = date.fromisoformat(d)
    return f"{x.strftime('%A, %B')} {x.day}"


def facts_for(kind, rel, ctx):
    """Everything a draft may say comes from here."""
    base = {"qwell_sender": "QWELL Community Foundation", "today": today()}
    if kind == "prospect_reply":
        p = get("SELECT * FROM prospects WHERE business_id = ?", rel["id"])
        nxt = json.loads(p["next_action_json"]) if p else None
        reasons = json.loads(p["reasons_json"])["reasons"] if p else []
        return {**base, "business": rel["display_name"], "their_request": next((r["quote"] for r in reasons if r.get("quote")), None),
                "next_action": (nxt or {}).get("action"), "next_action_owner": (nxt or {}).get("owner_role"), "due": (nxt or {}).get("due"),
                "due_label": _long_date(nxt["due"]) if nxt and nxt.get("due") else None,
                "pilot": "GREATER Austin pilot launches in February 2027 (campaign calendar)"}
    if kind in ("gift_thanks", "giving_summary"):
        year = str(ctx.get("year") or today()[:4])
        gifts = [g for g in gifts_as_of(rel["id"]) if g["date"].startswith(year)]
        return {**base, "first_name": _first_name(rel), "year": year, "gifts": [{"date": g["date"], "amount_usd": g["amount"]} for g in gifts],
                "gift_count": len(gifts), "total_usd": sum(g["amount"] for g in gifts), "latest_gift_usd": gifts[-1]["amount"] if gifts else None}
    if kind == "program_update":
        u = get("SELECT * FROM program_updates WHERE status IN ('approved_for_donors','approved_public') AND date <= ? ORDER BY date DESC LIMIT 1", today())
        return {**base, "first_name": _first_name(rel), "update_title": u and u["title"], "update_body": u and u["body"],
                "numbers": [{"value": n["value"], "label": n["label"]} for n in json.loads(u["numbers_json"])] if u else [], "update_id": u and u["id"]}
    if kind == "direct_reply":
        m = get("SELECT * FROM messages WHERE id = ?", ctx["message_id"]) if ctx.get("message_id") else None
        return {**base, "first_name": _first_name(rel), "their_message": redact(decrypt(m["body_enc"])) if m else ctx.get("question"),
                "gifts_this_year": [{"date": g["date"], "amount_usd": g["amount"]} for g in gifts_as_of(rel["id"]) if g["date"].startswith(today()[:4])]}
    if kind == "optout_confirm":
        m = get("SELECT * FROM messages WHERE entity_id = ? AND kind = 'opt_out' ORDER BY ts DESC LIMIT 1", rel["id"])
        return {**base, "business": rel["display_name"] or _first_name(rel), "their_message": decrypt(m["body_enc"]) if m else None,
                "what_happens": "Removed from every QWELL email list today. No more emails unless they write to us first."}
    if kind == "intro":
        p = get("SELECT * FROM prospects WHERE business_id = ?", rel["id"])
        ev = [e for e in json.loads(p["evidence_json"])] if p else []
        best = next((e for e in ev if e.get("use") == "counts"), None)
        return {**base, "business": rel["display_name"], "why_them": best and best.get("title"), "source_date": best and best.get("published"),
                "ask": "Offer a reward to GREATER members, or host a community event", "pilot": "GREATER Austin pilot launches in February 2027"}
    if kind == "decision_reply":
        prep = ctx.get("prep") or {}
        return {**base, "first_name": _first_name(rel), "their_message": prep.get("facts", {}).get("their_message"),
                "directors_decision": ctx.get("label"), "what_to_say": ctx.get("gist"),
                **{k: v for k, v in prep.get("facts", {}).items() if k in ("sponsor_tiers", "lowest_tier_usd", "privacy_rule")}}
    if kind == "appeal":
        c = get("SELECT * FROM campaigns WHERE id = ?", ctx.get("campaign_id", "C02"))
        return {**base, "first_name": _first_name(rel), "campaign": c and c["name"], "story_angle": c and c["story_angle"], "ends": c and c["end"]}
    return base


def _money(v):
    return f"${v:,.0f}" if v == int(v) else f"${v:,.2f}"


def template(kind, f, footer):
    hi = f"Hi {f['first_name']}," if f.get("first_name") else (f"Hi {f['business']} team," if f.get("business") else "Hi there,")
    if kind == "prospect_reply":
        subject = f"One-page overview for {f['business']}"
        body = (f"{hi}\n\nThank you for the note. Yes, we'll send a one-page sponsorship overview by {f.get('due_label') or f.get('due')}, ahead of your committee meeting.\n\n"
                "It will cover what a sponsorship includes, how GREATER's pilot works, and what partners see: totals only, never who a member is.\n\n"
                "If a short call would help your committee, reply with a time that works.\n\nThe QWELL team")
    elif kind == "gift_thanks":
        subject = f"Thank you, {f.get('first_name')}"
        amount = _money(f["latest_gift_usd"]) if f.get("latest_gift_usd") else "your gift"
        body = f"{hi}\n\nThank you for your gift of {amount}. It goes to QWELL's programs for the LGBTQIA+ community in Austin.\n\nWe'll send you a short update when there's something real to share.\n\nThe QWELL team"
    elif kind == "giving_summary":
        subject = f"Your {f['year']} giving summary"
        lines = "\n".join(f"- {g['date']}: {_money(g['amount_usd'])}" for g in f["gifts"])
        body = f"{hi}\n\nHere is what you gave to QWELL in {f['year']}:\n\n{lines}\n\nTotal: {_money(f['total_usd'])} across {f['gift_count']} gifts.\n\nThe QWELL team"
    elif kind == "program_update":
        subject = f.get("update_title") or "An update from QWELL"
        body = f"{hi}\n\n{f.get('update_body') or ''}\n\nThe QWELL team"
    elif kind == "appeal":
        subject = f.get("campaign") or "Help us ship the GREATER beta"
        body = f"{hi}\n\nWe're getting the GREATER beta ready for January. If you can, a gift before {f.get('ends')} helps us get there.\n\nThe QWELL team"
    elif kind == "optout_confirm":
        subject = "You won't hear from us again"
        body = (f"Hi {f.get('business')} team,\n\nThank you for letting us know. We've removed you from every QWELL email list, effective today. "
                "You won't receive any more emails from us unless you write to us first.\n\nThe QWELL team")
    elif kind == "intro":
        subject = f"Hello from QWELL, {f.get('business')}"
        body = (f"{hi}\n\nWe saw “{f.get('why_them')}” and wanted to say thank you. QWELL runs GREATER, an app that helps LGBTQIA+ people in Austin find places where they're welcome.\n\n"
                "Would you like to offer a small reward to GREATER members, or host a community event with us? The Austin pilot starts in February 2027.\n\nThe QWELL team")
    elif kind == "decision_reply":
        subject = "Re: your question"
        body = f"{hi}\n\nThank you for asking. {f.get('what_to_say') or ''}\n\nThe QWELL team"
    else:
        subject = "Re: your note"
        body = f"{hi}\n\nThank you for writing. A person on our team read your note and will follow up.\n\nThe QWELL team"
    return {"subject": subject, "body": f"{body}\n\n{footer}"}


def confirm_checks(checks):
    """An opt-out confirmation is the one message allowed after an opt-out, and it needs no opt-out line."""
    for c in checks["checks"]:
        if c["key"] == "permission":
            c.update(ok=True, warning=None, detail="One confirmation of their opt-out; nothing after it")
        if c["key"] == "opt_out":
            c.update(ok=True)
    checks["ok"] = all(c["ok"] for c in checks["checks"])
    return checks


def _parse(text):
    m = re.match(r"^\s*Subject:\s*(.+?)\n+([\s\S]*)$", text, re.I)
    return {"subject": m.group(1).strip(), "body": m.group(2).strip()} if m else {"subject": "A note from QWELL", "body": text.strip()}


def _related(kind, rel, ctx):
    """What a direct reply answers: the person's own message, or the gift it thanks them for."""
    if ctx.get("message_id"):
        return ctx["message_id"]
    if kind == "prospect_reply":
        p = get("SELECT next_action_json FROM prospects WHERE business_id = ?", rel["id"])
        nxt = json.loads(p["next_action_json"]) if p else None
        if nxt and nxt.get("why"):
            return nxt["why"]
    last_in = get("SELECT id FROM messages WHERE entity_id = ? AND direction = 'in' AND ts <= ? ORDER BY ts DESC LIMIT 1", rel["id"], now_ms())
    if last_in:
        return last_in["id"]
    gift = get("SELECT id FROM gifts WHERE donor_id = ? AND date <= ? ORDER BY date DESC LIMIT 1", rel["id"], today())
    return gift["id"] if gift else rel["id"]


def draft(entity_id, kind, ctx=None, run_env=None):
    ctx = ctx or {}
    rel = get("SELECT * FROM relationships WHERE id = ?", entity_id)
    if not rel:
        raise HttpError(404, f"No record {entity_id}")
    if kind == "optout_confirm" and get("SELECT 1 FROM drafts WHERE entity_id = ? AND reason = 'optout_confirm' AND status IN ('pending', 'approved')", entity_id):
        raise HttpError(409, "A confirmation is already drafted or approved. Nothing else can go to them.")
    # Anything waiting on a person's decision gets no draft until that person has chosen an option.
    if kind != "decision_reply" and get("SELECT 1 FROM handoffs WHERE entity_id = ? AND status = 'open'", entity_id):
        raise HttpError(409, "This needs a decision first. Open the record and pick an option; the reply is drafted from your choice.")
    env = run_env or start_run("content", {"kind": rel["kind"], "id": entity_id})
    purpose = ctx.get("purpose") or PURPOSE.get(kind, "direct_reply")
    facts = ctx.get("facts") or facts_for(kind, rel, ctx)  # a rewrite keeps the original facts
    footer = ("From QWELL Community Foundation. This is the last email you'll get from us; there's nothing else you need to do."
              if kind == "optout_confirm" else FOOTER[purpose])
    generated = "template"
    out = None
    llm = write(
        system=VOICE.format(footer=footer),
        prompt=f"Draft type: {kind}\nPurpose: {purpose}\nFacts (the only facts you may use):\n{json.dumps(facts, indent=2)}\n"
               + (f"Extra instructions from staff: {redact(ctx['instructions'])}" if ctx.get("instructions") else ""),
        max_tokens=900,
    )
    if llm:
        out = _parse(llm["text"])
        generated = llm["usage"]["model"]
        add_cost(env, llm["usage"])
        if footer[:30] not in out["body"]:
            out["body"] += f"\n\n{footer}"
    else:
        out = template(kind, facts, footer)

    checks = draft_checks(out["subject"], out["body"], facts, rel, purpose, now_ms())
    if kind == "optout_confirm":
        confirm_checks(checks)
    did = next_id("DRAFT")
    status = "blocked" if any(c["key"] == "permission" and not c["ok"] for c in checks["checks"]) else "pending"
    run("""INSERT INTO drafts(id, created_at, agent, run_id, entity_id, channel, purpose, subject, body_enc, facts_json, checks_json, status, generated_by, reason, related_id)
           VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        did, now(), "content", env["run_id"], entity_id, "email", purpose, out["subject"], encrypt(out["body"]),
        json.dumps(facts), json.dumps(checks), status, generated, kind, _related(kind, rel, ctx))
    env["outputs"] = {**(env.get("outputs") or {}), "draft_id": did, "status": status, "checks_ok": checks["ok"]}
    env["decisions"].append({"rule": "draft_checks", "draft_id": did, "ok": checks["ok"], "failed": [c["key"] for c in checks["checks"] if not c["ok"]]})
    if not run_env:
        finish(env)
    return {"id": did, "status": status, "checks": checks, "generated_by": generated, "run_id": env["run_id"]}

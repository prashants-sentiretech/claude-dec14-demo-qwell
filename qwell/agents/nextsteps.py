"""What to do next, under a draft. The agent proposes actions for this record and this draft; the app can
run each one (rewrite the draft, write an internal document, set a follow-up). Different for every record."""
import json
import re
from datetime import date, timedelta

from ..checks import redact
from ..clock import HttpError, now, now_ms, today
from ..db import all_, decrypt, encrypt, get, name_of, next_id, run
from ..llm import write
from .envelope import add_cost, finish, start_run

TYPES = ("redraft", "document", "follow_up", "open")
ROLES = ("CEO", "CRO", "CMO", "CFO", "CTO")


def _fallback(d, facts, rel):
    acts = []
    if d["status"] in ("pending", "blocked"):
        acts += [{"label": "Make it shorter", "type": "redraft", "instruction": "Make it shorter: three sentences plus the footer."},
                 {"label": "Offer a short call", "type": "redraft", "instruction": "Add one line offering a 15-minute call this week."}]
    if "overview" in (facts.get("next_action") or "").lower():
        acts.append({"label": "Draft the one-page overview", "type": "document", "title": f"Sponsorship overview for {name_of(rel)}",
                     "brief": "A one-page sponsorship overview: what QWELL and GREATER are, the Austin pilot, what sponsors get, and that partners see totals only."})
    if facts.get("due"):
        d0 = date.fromisoformat(facts["due"])
        acts.append({"label": f"Check for a reply on {(d0 + timedelta(days=3)).strftime('%b')} {(d0 + timedelta(days=3)).day}", "type": "follow_up",
                     "action": f"Check whether {name_of(rel)} replied", "owner": facts.get("next_action_owner") or "CRO", "due": (d0 + timedelta(days=3)).isoformat()})
    acts.append({"label": "Open their record", "type": "open", "path": f"?r={rel['id']}"})
    return acts[:4]


def _valid(a):
    if a.get("type") not in TYPES or not (a.get("label") or "").strip():
        return False
    if re.search(r"\b(send|email|text|post|publish)\b", f"{a.get('label', '')} {a.get('action', '')}", re.I):
        return False  # nothing is sent from here; a person approves messages in Approvals
    if a["type"] == "follow_up":
        if a.get("owner") not in ROLES or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", a.get("due") or "") or a["due"] < today():
            return False
    if a["type"] == "redraft" and not a.get("instruction"):
        return False
    if a["type"] == "document" and not (a.get("title") and a.get("brief")):
        return False
    return True


def suggest(draft_id, refresh=False):
    d = get("SELECT * FROM drafts WHERE id = ?", draft_id)
    if not d:
        raise HttpError(404, "Not found")
    if d.get("next_json") and not refresh:
        return json.loads(d["next_json"])
    rel = get("SELECT * FROM relationships WHERE id = ?", d["entity_id"])
    facts = json.loads(d["facts_json"] or "{}")
    msgs = all_("SELECT kind, direction, at, body_enc FROM messages WHERE entity_id = ? AND ts <= ? ORDER BY ts DESC LIMIT 4", d["entity_id"], now_ms())
    context = {
        "record": {"name": name_of(rel), "type": rel["kind"], "stage": rel["stage"]},
        "draft": {"status": d["status"], "subject": d["subject"], "body": redact(decrypt(d["body_enc"]))[:900]},
        "next_step": {k: facts.get(k) for k in ("next_action", "next_action_owner", "due") if facts.get(k)},
        "recent": [{"from": m["direction"], "on": m["at"][:10], "text": redact(decrypt(m["body_enc"]) or "")[:240]} for m in msgs],
        "today": today(),
    }
    env = start_run("next_steps", {"kind": rel["kind"], "id": rel["id"]})
    actions = None
    out = write(
        system="You suggest what QWELL's staff should do next after this draft. Return only JSON: {\"actions\": [...]} with 2 to 4 actions "
               "specific to this record. Each action is one of: "
               "{\"label\": \"4-7 words\", \"type\": \"redraft\", \"instruction\": \"how to change the draft\"} (only if the draft is still pending); "
               "{\"label\": ..., \"type\": \"document\", \"title\": ..., \"brief\": \"what the internal document should cover\"}; "
               "{\"label\": ..., \"type\": \"follow_up\", \"action\": ..., \"owner\": \"CEO|CRO|CMO|CFO|CTO\", \"due\": \"YYYY-MM-DD on or after today\"}; "
               "{\"label\": ..., \"type\": \"open\", \"path\": \"/prospects or ?r=<record id> or /approvals\"}. "
               "Never suggest sending anything, promising terms or contacting anyone who opted out. Labels are plain verbs, no titles or codes.",
        prompt=json.dumps(context, default=str), max_tokens=600, feature="Next steps")
    if out:
        add_cost(env, out["usage"])
        try:
            j = json.loads(re.search(r"\{[\s\S]*\}", out["text"]).group(0))
            actions = [a for a in j.get("actions", []) if _valid(a)][:4] or None
        except (AttributeError, ValueError):
            actions = None
    actions = actions or _fallback(d, facts, rel)
    for a in actions:
        if a["type"] == "open" and a.get("path", "").startswith("?r="):
            a["path"] = f"?r={rel['id']}"  # only ever this record
    run("UPDATE drafts SET next_json = ? WHERE id = ?", json.dumps(actions), draft_id)
    env["outputs"] = {"actions": [a["label"] for a in actions]}
    finish(env)
    return actions


def act(draft_id, index):
    """Run one suggested action."""
    from .content import draft as make_draft
    d = get("SELECT * FROM drafts WHERE id = ?", draft_id)
    actions = suggest(draft_id)
    if not d or not (0 <= int(index) < len(actions)):
        raise HttpError(400, "That action isn't available.")
    a = actions[int(index)]
    rel = get("SELECT * FROM relationships WHERE id = ?", d["entity_id"])
    if a["type"] == "redraft":
        if d["status"] not in ("pending", "blocked"):
            raise HttpError(409, "This draft is already decided.")
        new = make_draft(d["entity_id"], d["reason"], {"instructions": a["instruction"], "facts": json.loads(d["facts_json"] or "{}"), "purpose": d["purpose"]})
        run("UPDATE drafts SET status = 'rejected', outbox_json = ? WHERE id = ?", json.dumps({"reason": f"Replaced: {a['label']}"}), draft_id)
        return {"type": "redraft", "draft_id": new["id"]}
    if a["type"] == "document":
        facts = json.loads(d["facts_json"] or "{}")
        tiers = [{"tier": t["tier"], "from_usd": t["annual_usd"]} for t in all_("SELECT tier, MIN(annual_usd) annual_usd FROM relationships WHERE kind = 'sponsor' GROUP BY tier ORDER BY annual_usd")]
        out = write(system="Write an internal working document for QWELL staff in plain, warm language. Use only the facts given; mark anything unknown as [to confirm]. "
                           "Partners and sponsors see totals only, never who a member is. No hype.",
                    prompt=json.dumps({"title": a["title"], "brief": a["brief"], "for": name_of(rel), "facts": {k: v for k, v in facts.items() if k != "qwell_sender"},
                                       "sponsor_tiers": tiers, "pilot": "GREATER Austin pilot launches in February 2027"}, default=str),
                    max_tokens=900, feature="Documents")
        text = out["text"] if out else f"{a['title']}\n\n{a['brief']}\n\n[to confirm: details]"
        nid = next_id("NOTE")
        run("INSERT INTO messages VALUES(?,?,?,?,?,?,?,?,?,?, 'staff_note', ?)", nid, d["entity_id"], now(), "document", "internal", "document",
            "assistant", a["title"], encrypt(text), None, now_ms())
        return {"type": "document", "title": a["title"], "text": text, "note_id": nid}
    if a["type"] == "follow_up":
        fid = next_id("FUP")
        run("INSERT INTO messages VALUES(?,?,?,?,?,?,?,?,?,?, 'follow_up', ?)", fid, d["entity_id"], now(), "follow_up", "internal", "task",
            a["owner"], a["action"][:200], encrypt(f"Suggested after draft: {d['subject']}"), a["due"], now_ms())
        return {"type": "follow_up", "action": a["action"], "owner": a["owner"], "due": a["due"]}
    return {"type": "open", "path": a.get("path")}

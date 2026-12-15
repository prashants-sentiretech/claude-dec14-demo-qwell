"""Decision prep: for a hand-off, the agent gathers the facts, lays out the options and recommends one.
The director picks; only then does the content agent draft a reply that says what the director chose."""
import json
import re

from ..checks import HANDOFF_LABEL, redact
from ..clock import HttpError
from ..db import all_, decrypt, get, name_of, run
from ..llm import write
from .envelope import add_cost, finish, start_run


def _tiers():
    rows = {}
    for s in all_("SELECT tier, annual_usd, notes_enc FROM relationships WHERE kind = 'sponsor' AND tier IS NOT NULL"):
        perks = (decrypt(s["notes_enc"]) or "").split("Perks: ")[-1].split(". Last contact")[0]
        cur = rows.get(s["tier"])
        if not cur or s["annual_usd"] < cur["from_usd"]:
            rows[s["tier"]] = {"tier": s["tier"], "from_usd": s["annual_usd"], "perks": perks.replace(";", ", ")}
    return sorted(rows.values(), key=lambda t: t["from_usd"])


def _facts(h, rel, text):
    reason = h["reason"]
    facts = {"from": name_of(rel) if rel else "", "their_message": redact(text), "type": HANDOFF_LABEL.get(reason, reason)}
    if reason == "terms":
        tiers = _tiers()
        facts["sponsor_tiers"] = tiers
        facts["lowest_tier_usd"] = tiers[0]["from_usd"] if tiers else None
        facts["naming_rights"] = "QWELL has no naming-rights package; naming would be a new decision for the director and board."
        m = re.search(r"\$\s?([\d,]+)", text)
        if m:
            facts["amount_mentioned_usd"] = float(m.group(1).replace(",", ""))
    if reason in ("member_identity", "patient_data"):
        facts["privacy_rule"] = "Partners and sponsors see totals only. Nobody, including QWELL, can see who redeemed a reward or visited a place. No patient or client information passes through GREATER."
    if reason in ("stated_range", "large_gift") and rel:
        facts["capacity"] = [{"type": c["evidence_type"], "detail": c["detail"]} for c in all_("SELECT * FROM capacity WHERE donor_id = ?", rel["id"])]
    if reason == "tax_id":
        facts["tax_id_on_file"] = "No. The CFO has QWELL's tax ID; it isn't in this system."
    return facts


# Options when no model is available. Each option's reply gist is what a draft would say if chosen.
_FALLBACK = {
    "terms": [
        {"label": "Call them this week", "what_happens": "Talk it through personally before anything is put in writing.", "reply_gist": ""},
        {"label": "Point them to the entry tier", "what_happens": "Reply personally: no naming rights, and the smallest package and what it includes.", "reply_gist": ""},
        {"label": "Take naming rights to the board", "what_happens": "Naming would be new for QWELL; raise it at the next board meeting first.", "reply_gist": ""},
    ],
    "member_identity": [
        {"label": "Explain totals only", "what_happens": "Say plainly that partners see totals, never who redeemed.", "reply_gist": "Thank them, explain partners see totals only and never who redeemed, and suggest ways to welcome people back, like a repeat-visit reward."},
        {"label": "Set up a call", "what_happens": "Talk it through first.", "reply_gist": "Thank them and offer a short call to explain how partner reports work."},
    ],
    "patient_data": [
        {"label": "Explain nothing is shared", "what_happens": "Say no patient information reaches QWELL or them through the app.", "reply_gist": "Thank them for asking, explain that no patient or client information passes through GREATER, and that they'd only see totals of rewards redeemed."},
        {"label": "Set up a call", "what_happens": "Talk it through first.", "reply_gist": "Thank them and offer a short call to walk through privacy."},
    ],
    "stated_range": [
        {"label": "Thank them and book a call", "what_happens": "The director talks with them personally.", "reply_gist": "Thank them warmly, apologise for the wait, and offer a short call with the director before December 31."},
    ],
    "large_gift": [{"label": "Thank them and book a call", "what_happens": "The director talks with them personally.", "reply_gist": "Thank them and offer a short call to talk about the gift."}],
    "tax_id": [{"label": "Ask the CFO to send it", "what_happens": "The CFO replies with the tax ID from QWELL's records.", "reply_gist": "Thank them and say the finance lead will send the tax ID for the employer match today."}],
    "pause_gift": [{"label": "Explain how to pause on the giving platform", "what_happens": "They pause it themselves, or the CFO helps.", "reply_gist": "Thank them, say they can pause the monthly gift any time on the giving platform, and offer help if they want it."}],
    "complaint": [{"label": "Apologise and ask what happened", "what_happens": "The director listens before deciding anything.", "reply_gist": "Thank them for telling us, apologise, and ask if they're open to a short call."}],
}


def prep(handoff_id, refresh=False):
    h = get("SELECT * FROM handoffs WHERE id = ?", handoff_id)
    if not h:
        raise HttpError(404, "Not found")
    if h["reason"] == "crisis":
        raise HttpError(409, "A person on the team responds now. The agent doesn't prepare anything for this.")
    if h.get("prep_json") and not refresh:
        return json.loads(h["prep_json"])
    rel = get("SELECT * FROM relationships WHERE id = ?", h["entity_id"]) if h["entity_id"] else None
    m = get("SELECT * FROM messages WHERE id = ?", h["source_ref"]) if h["source_ref"] else None
    text = decrypt(m["body_enc"]) if m else ""
    facts = _facts(h, rel, text)
    env = start_run("decision_prep", {"kind": rel["kind"] if rel else "", "id": h["entity_id"]})
    options = _FALLBACK.get(h["reason"], [{"label": "Reply personally", "what_happens": "The director writes back.", "reply_gist": "Thank them and answer their question."}])
    summary = f"{facts['from']} asks: “{redact(text)[:200]}”"
    recommended = options[0]["label"]
    out = write(
        system="You prepare a decision for QWELL's Executive Director. Use only the facts given. "
               + ("The director will answer personally: options are decisions and next steps for the director, never a drafted reply. " if h["reason"] == "terms" else "")
               + "Return only JSON: "
               '{"summary": "one plain sentence on what they want and why it needs the director", '
               '"options": [{"label": "3-6 words", "what_happens": "at most 12 words", "reply_gist": "what a reply would say if this is chosen"}], '
               '"recommended": "label of the best option", "why": "one sentence"}. Two or three options. Never promise terms QWELL does not offer.',
        prompt=json.dumps(facts, default=str), max_tokens=700, feature="Decision prep")
    why = None
    if out:
        add_cost(env, out["usage"])
        try:
            j = json.loads(re.search(r"\{[\s\S]*\}", out["text"]).group(0))
            if j.get("options"):
                options, summary, recommended, why = j["options"][:3], j.get("summary") or summary, j.get("recommended") or options[0]["label"], j.get("why")
        except (AttributeError, ValueError):
            pass
    route_only = h["reason"] == "terms"  # the brief: requests for terms go to the director, with no send-ready message
    result = {"route_only": route_only, "handoff_id": handoff_id, "entity_id": h["entity_id"], "reason": h["reason"], "label": HANDOFF_LABEL.get(h["reason"], h["reason"]),
              "to_role": h["to_role"], "summary": summary, "facts": facts, "options": options, "recommended": recommended, "why": why}
    run("UPDATE handoffs SET prep_json = ? WHERE id = ?", json.dumps(result, default=str), handoff_id)
    env["outputs"] = {"options": [o["label"] for o in options], "recommended": recommended}
    finish(env)
    return result

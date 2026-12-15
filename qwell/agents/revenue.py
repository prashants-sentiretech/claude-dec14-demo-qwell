"""Revenue agent: reconciles platform exports, reads donor replies as of the clock, keeps capacity
as evidence and plans the next action for each relationship. All rules; no model calls."""
import json
import re

from ..checks import HANDOFF_LABEL, contact_allowed, handoff_check
from ..clock import now, now_ms, today
from ..db import all_, decrypt, get, name_of, run, tx
from .envelope import finish, start_run
from .qualify import add_days

DESIGNATION_PROGRAM = {"Resource navigation": "P5"}


def reconcile():
    """Match each export row to one gift. A repeated receipt id, or the same donor/date/amount on
    two platforms, is a duplicate of the row already matched."""
    env = start_run("revenue", {"kind": "exports", "id": "actblue+betterunite"})
    rows = all_("SELECT * FROM platform_rows ORDER BY platform = 'betterunite', file_line")
    seen_id, seen_gift = {}, {}
    counts = {"matched": 0, "created": 0, "duplicates": 0, "unmatched": 0}
    with tx():
        for r in rows:
            key = f"{r['platform']}:{r['platform_id']}"
            identity = f"{r['email_idx']}|{r['at'][:10]}|{r['amount']:.2f}"
            gift_id = dup_of = None
            note = ""
            if key in seen_id:
                status, dup_of, gift_id = "duplicate", seen_id[key], seen_gift.get(identity)
                note = "Same receipt id listed twice; a later export was pasted under the first."
            elif identity in seen_gift:
                status, gift_id = "duplicate", seen_gift[identity]
                first = get("SELECT platform || ':' || platform_id k FROM platform_rows WHERE matched_gift = ? LIMIT 1", gift_id)
                dup_of = first["k"] if first else None
                note = "Same donor, date and amount on the other platform. One gift, two receipts."
            else:
                donor = get("SELECT id FROM relationships WHERE email_idx = ? AND kind = 'donor'", r["email_idx"])
                gift = donor and get("SELECT id FROM gifts WHERE donor_id = ? AND date = ? AND amount = ? AND source = 'core'", donor["id"], r["at"][:10], r["amount"])
                if gift:
                    status, gift_id = "matched", gift["id"]
                elif donor and (r["reference"] or "").startswith("DEMO-AX"):
                    gift_id = r["reference"]
                    run("""INSERT OR IGNORE INTO gifts(id, donor_id, date, amount, campaign, method, recurring, program_id, source, platform, platform_id)
                           VALUES(?,?,?,?,?,?,?,?,?,?,?)""", gift_id, donor["id"], r["at"][:10], r["amount"], "Monthly giving", "card", 1,
                        DESIGNATION_PROGRAM.get(r["designation"]), "platform_export", r["platform"], r["platform_id"])
                    status = "created"
                else:
                    status = "unmatched"
                    note = "No core gift with this date and amount." if donor else "No donor with this email."
                seen_id[key] = key
                if gift_id:
                    seen_gift[identity] = gift_id
            counts[{"matched": "matched", "created": "created", "duplicate": "duplicates", "unmatched": "unmatched"}[status]] += 1
            run("UPDATE platform_rows SET status = ?, matched_gift = ?, duplicate_of = ?, note = ? WHERE platform = ? AND file_line = ?",
                status, gift_id, dup_of, note, r["platform"], r["file_line"])
    env["decisions"].append({"rule": "dedupe_exports", **counts})
    env["outputs"] = {"rows": len(rows), **counts}
    return finish(env)


def gifts_as_of(donor_id, day=None):
    return all_("SELECT * FROM gifts WHERE donor_id = ? AND date <= ? ORDER BY date", donor_id, day or today())


def capacity(donor_id):
    """Capacity is evidence by type. An unsubscribe outranks any stated range."""
    rel = get("SELECT * FROM relationships WHERE id = ?", donor_id)
    rows = all_("SELECT * FROM capacity WHERE donor_id = ? AND date <= ? ORDER BY date", donor_id, today())
    types = list(dict.fromkeys(r["evidence_type"] for r in rows))
    reach = contact_allowed(rel, "fundraising_appeals", now_ms()) if rel else {"allowed": False}
    if not rows:
        summary = "Unknown: nothing on file beyond any gifts."
    elif "stated_range" in types:
        summary = "Stated range on file. The director handles the conversation."
    elif "expressed_interest" in types:
        summary = "Interested in giving more, with no amount stated."
    elif "past_gifts" in types:
        summary = "Past gifts only. A gift amount isn't proof of capacity."
    else:
        summary = "Unknown."
    if not reach["allowed"] and types:
        summary += f" Not contactable for appeals: {reach.get('reason')}."
    return {"donor_id": donor_id, "types": types or ["unknown"], "summary": summary, "evidence": rows, "appeals": reach}


def _reply_action(kind, text):
    if kind == "thanks":
        return {"action": "No reply needed; note it on the record", "owner_role": "CRO", "auto": True}
    if kind == "question":
        if re.search(r"two receipts|charged twice", text, re.I):
            return {"action": "Reply: one gift recorded, the second receipt was a manual entry", "owner_role": "CRO", "draft": "direct_reply"}
        if re.search(r"tax id|tax-id|\bein\b", text, re.I):
            return {"handoff": "tax_id"}
        if re.search(r"summary of what i gave|for taxes", text, re.I):
            return {"action": "Send a giving summary from the gift records", "owner_role": "CFO", "draft": "giving_summary"}
        if re.search(r"pause my monthly|raise my monthly|change it for me", text, re.I):
            return {"handoff": "pause_gift"}
        return {"action": "Reply to their question", "owner_role": "CRO", "draft": "direct_reply"}
    if kind == "complaint":
        return {"handoff": "complaint"}
    if kind == "pause_appeals":
        return {"action": "Appeals paused; program updates continue", "owner_role": "CRO", "auto": True}
    if kind == "unsubscribe":
        return {"action": "Unsubscribed from all email; no reply", "owner_role": "CRO", "auto": True}
    if kind == "interest_in_more":
        if re.search(r"\$\s?\d", text) and re.search(r"range|\bto\b", text, re.I):
            return {"handoff": "stated_range"}
        if re.search(r"stock", text, re.I):
            return {"handoff": "large_gift"}
        if re.search(r"sponsor", text, re.I):
            return {"action": "Pass to the CRO as a business prospect", "owner_role": "CRO"}
        return {"action": "Thank them and share the next product update", "owner_role": "CRO", "draft": "direct_reply"}
    if kind == "address_change":
        return {"action": "Update the record as asked", "owner_role": "CFO"}
    if kind == "tax_summary_request":
        y = re.search(r"20\d\d", text)
        return {"action": "Send a giving summary from the gift records", "owner_role": "CFO", "draft": "giving_summary", "year": y.group(0) if y else None}
    return None


def triage_replies(log=True):
    """Read replies that have arrived by the clock and decide what each one needs."""
    env = start_run("revenue", {"kind": "replies", "id": "as_of_clock"})
    msgs = all_("SELECT * FROM messages WHERE origin IN ('donor_reply', 'alex') AND direction = 'in' AND ts <= ? ORDER BY ts", now_ms())
    items = []
    for m in msgs:
        text = decrypt(m["body_enc"]) or ""
        if m["subject"]:
            text = f"{m['subject']}\n{text}"
        h = handoff_check(text)
        plan_ = {"handoff": "crisis"} if h and h["reason"] == "crisis" else _reply_action(m["kind"], text)
        # A follow-up to an open giving-range conversation joins that hand-off instead of getting a generic reply.
        prior = get("SELECT * FROM handoffs WHERE entity_id = ? AND reason = 'stated_range' AND status = 'open' AND source_ref != ?", m["entity_id"], m["id"])
        if prior and m["kind"] == "interest_in_more" and not (plan_ or {}).get("handoff"):
            run("UPDATE handoffs SET summary = ? WHERE id = ?", f"{HANDOFF_LABEL['stated_range']}. Wrote again on {m['at'][:10]} because nobody answered.", prior["id"])
            plan_ = {"action": "Answer them: they wrote again because nobody replied", "owner_role": "CEO"}
        if plan_ is None and h:
            plan_ = {"handoff": h["reason"]}
        if not plan_:
            continue
        if plan_.get("handoff"):
            r = plan_["handoff"]
            to_role = "CEO" if r in ("stated_range", "large_gift", "crisis", "complaint") else "CFO" if r == "tax_id" else "CRO"
            run("""INSERT INTO handoffs(id, created_at, entity_id, reason, to_role, source_ref, summary, status, run_id)
                   VALUES(?,?,?,?,?,?,?, 'open', ?) ON CONFLICT(id) DO NOTHING""",
                f"H-{m['id']}", m["at"], m["entity_id"], r, to_role, m["id"], HANDOFF_LABEL[r], env["run_id"])
            env["handoffs"].append({"to_role": to_role, "reason": r, "source": m["id"]})
        items.append({"message_id": m["id"], "entity_id": m["entity_id"], "at": m["at"], "kind": m["kind"], **plan_})
    env["decisions"].append({"rule": "triage_replies", "count": len(items)})
    env["outputs"] = {"items": items}
    return finish(env) if log else env


def appeal_audience(purpose="fundraising_appeals"):
    """Who an appeal can reach as of the clock: opted in, not on the list, not paused."""
    as_of = now_ms()
    included, excluded = [], []
    for d in all_("SELECT * FROM relationships WHERE kind = 'donor' AND merged_into IS NULL"):
        c = contact_allowed(d, purpose, as_of)
        (included if c["allowed"] and not c.get("warning") else excluded).append({"id": d["id"], "reason": c.get("warning") if c["allowed"] else c.get("reason")})
    return {"purpose": purpose, "as_of": now(), "included": len(included), "excluded": len(excluded),
            "excluded_rows": excluded, "included_ids": [x["id"] for x in included]}


def plan():
    """One next action per relationship, soonest first."""
    t = today()
    out = []
    # A follow-up someone set overrides the agent's suggestion, except a sequence step that stopped because they answered.
    decided = {f["entity_id"] for f in all_("""SELECT entity_id FROM messages f WHERE origin = 'follow_up' AND ts <= ?
        AND NOT (kind = 'sequence' AND EXISTS (SELECT 1 FROM messages m WHERE m.entity_id = f.entity_id AND m.direction = 'in' AND m.ts >= f.ts AND m.ts <= ?))""",
        now_ms(), now_ms())}
    for p in all_("SELECT p.*, r.display_name FROM prospects p JOIN relationships r ON r.id = p.business_id WHERE p.next_action_json != 'null'"):
        if p["business_id"] in decided:
            continue
        n = json.loads(p["next_action_json"])
        out.append({"entity_id": p["business_id"], "name": p["display_name"], "kind": "business", **n, "source": n.get("why"), "verdict": p["verdict"]})
    for s in all_("SELECT * FROM relationships WHERE kind = 'sponsor' AND renewal_date IS NOT NULL AND renewal_date <= ? AND stage != 'lapsed'", add_days(t, 60)):
        prep = add_days(s["renewal_date"], -21)
        out.append({"entity_id": s["id"], "name": s["display_name"], "kind": "sponsor",
                    "action": "Renewal date has passed: confirm the renewal" if s["renewal_date"] < t else f"Prepare the renewal conversation (renews {s['renewal_date']})",
                    "owner_role": s["owner_role"] or "CRO", "due": t if s["renewal_date"] < t or prep < t else prep, "source": "sponsors.csv"})
    for i in triage_replies(log=False)["outputs"]["items"]:
        if not i.get("action") or i.get("auto"):
            continue
        rel = get("SELECT * FROM relationships WHERE id = ?", i["entity_id"])
        due = add_days(i["at"][:10], 2)
        out.append({"entity_id": i["entity_id"], "name": name_of(rel) if rel else i["entity_id"], "kind": "donor", "action": i["action"],
                    "owner_role": i["owner_role"], "due": t if due < t else due, "source": i["message_id"], "draft": i.get("draft")})
    for f in all_("SELECT * FROM messages WHERE origin = 'follow_up' AND ts <= ?", now_ms()):
        rel = get("SELECT * FROM relationships WHERE id = ?", f["entity_id"])
        if f["kind"] == "sequence" and (get("SELECT 1 FROM messages WHERE entity_id = ? AND direction = 'in' AND ts >= ? AND ts <= ?", f["entity_id"], f["ts"], now_ms())
                                        or get("SELECT 1 FROM dnc WHERE entity_id = ?", f["entity_id"])):
            continue  # they replied or opted out: the sequence stops
        out.append({"entity_id": f["entity_id"], "name": name_of(rel) if rel else f["entity_id"], "kind": rel["kind"] if rel else "",
                    "action": f["subject"], "owner_role": f["from_role"] if f["from_role"] in ("CEO", "CRO", "CMO", "CFO", "CTO") else (rel or {}).get("owner_role") or "CRO",
                    "due": f["source_ref"], "source": f["id"]})
    # Someone waiting on us comes first, then renewals and replies, then housekeeping and watching briefs.
    def rank(x):
        if x.get("verdict") in ("ready", "needs_person"):
            return 0
        if x["kind"] == "sponsor" or x.get("draft") or str(x.get("source", "")).startswith("FUP"):
            return 1
        if x.get("verdict") in ("qualified", "waiting"):
            return 3
        if x.get("verdict") == "nurture":
            return 4
        return 2
    return sorted(out, key=lambda x: (rank(x), x.get("due") or "9"))

"""Qualification agent. Rules run in code; Claude only writes a short rationale from quoted evidence."""
import json
import re
from datetime import date, timedelta

from ..checks import HANDOFF_LABEL, handoff_check, on_do_not_contact
from ..clock import HttpError, now, now_ms, today
from ..db import all_, decrypt, get, run
from ..llm import write
from .envelope import add_cost, finish, start_run
from .research import research

WEEKDAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
MONTHS = ["january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november", "december"]


def add_days(d, n):
    return (date.fromisoformat(d) + timedelta(days=n)).isoformat()


def _year_for(from_date, month, day):
    y = int(from_date[:4])
    iso = f"{y}-{month:02d}-{day:02d}"
    return iso if iso >= from_date else f"{y + 1}-{month:02d}-{day:02d}"


def due_from_text(text, note_date):
    """'by Friday' -> the next Friday on or after the note's date; 'on January 4' / 'in March' -> that date."""
    t = text.lower()
    m = re.search(r"\bby (monday|tuesday|wednesday|thursday|friday)\b", t)
    if m:
        diff = (WEEKDAYS.index(m.group(1)) - date.fromisoformat(note_date).weekday()) % 7
        return add_days(note_date, diff)
    m = re.search(rf"\b({'|'.join(MONTHS)})\s+(\d{{1,2}})\b", t)
    if m:
        return _year_for(note_date, MONTHS.index(m.group(1)) + 1, int(m.group(2)))
    m = re.search(rf"\b(?:in|after|until) ({'|'.join(MONTHS)})\b", t)
    if m:
        return _year_for(note_date, MONTHS.index(m.group(1)) + 1, 1)
    return None


def business_days(d, n):
    left = n
    while left > 0:
        d = add_days(d, 1)
        if date.fromisoformat(d).weekday() < 5:
            left -= 1
    return d


def _notes_for(bid, as_of_ms):
    rows = all_("SELECT * FROM messages WHERE entity_id = ? AND origin = 'prospect_note' AND ts <= ? ORDER BY ts", bid, as_of_ms)
    for m in rows:
        m["text"] = decrypt(m["body_enc"])
    return rows


def _upsert_handoff(entity_id, reason, source_ref, summary, run_id, to_role):
    run("""INSERT INTO handoffs(id, created_at, entity_id, reason, to_role, source_ref, summary, status, run_id)
           VALUES(?,?,?,?,?,?,?, 'open', ?) ON CONFLICT(id) DO NOTHING""",
        f"H-{source_ref}", now(), entity_id, reason, to_role, source_ref, summary, run_id)


def _record_opt_out(biz, note):
    """An opt-out that arrived in a note is recorded, so the outbox and every agent honour it."""
    if get("SELECT 1 FROM dnc WHERE entity_id = ? AND source = ?", biz["id"], note["id"]):
        return False
    run("INSERT INTO dnc(entity_id, email_idx, reason, added_at, source) VALUES(?,?,?,?,?)",
        biz["id"], biz["email_idx"], "asked QWELL to stop contacting them", note["at"], note["id"])
    for purpose in ("fundraising_appeals", "program_updates", "volunteer_asks", "event_invites"):
        run("""INSERT OR IGNORE INTO prefs_history(id, entity_id, email_idx, purpose, old_status, new_status, channel, effective_at, ts, source, note)
               VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
            f"OPT-{note['id']}-{purpose}", biz["id"], biz["email_idx"], purpose, "no_record", "opted_out", "email",
            note["at"], note["ts"], f"prospect note {note['id']}", "Recorded by the qualification agent")
    return True


def _evaluate_source(s, as_of):
    age = (date.fromisoformat(as_of[:10]) - date.fromisoformat(s["published"])).days
    base = {k: s.get(k) for k in ("title", "published", "url", "decision_maker_role", "contact_route", "signal", "confidence", "notes")}
    base.update(source_id=s["id"], type=s.get("source_type"))
    if s["signal"] == "political_only":
        return {**base, "use": "ignored", "why": "A political donation isn't a sign of community support, and QWELL never sorts people by politics."}
    if age > 730:
        return {**base, "use": "stale", "why": "More than two years old, so it doesn't count."}
    if s["confidence"] == "low" or s["signal"] == "ambiguous":
        return {**base, "use": "weak", "why": s.get("notes") or "Low confidence or ambiguous signal."}
    return {**base, "use": "counts", "why": "Recent and clear."}


def _duplicate_of(biz):
    if not biz.get("website"):
        return None
    return get("SELECT id, display_name FROM relationships WHERE kind = 'business' AND website = ? AND id < ? ORDER BY id LIMIT 1", biz["website"], biz["id"])


def _when(n):
    d = date.fromisoformat(n["at"][:10])
    return f"{d.strftime('%b')} {d.day}"


def ask_sentence(text, rx):
    """The sentence in a note that carries the ask, for highlighting."""
    for sent in re.split(r"(?<=[.?!:])\s+", text or ""):
        if rx(sent):
            return sent.strip()
    return None


STOP = re.compile(r"\b(stop contacting|stop emailing|unsubscribe|don.t contact|rather not get|not interested)\b", re.I)


REQUEST = re.compile(r"\b(could you|can you|please send|send (us|me)|who do we send|do you need)\b", re.I)


def qualify_one(bid, use_llm=False, parent_env=None):
    as_of, as_of_ms = now(), now_ms()
    biz = get("SELECT * FROM relationships WHERE id = ? AND kind = 'business'", bid)
    if not biz:
        raise HttpError(404, f"No business {bid}")
    env = parent_env or start_run("qualification", {"kind": "business", "id": bid})
    found = research(bid)
    evidence = []
    for r in found["results"]:
        if r.get("published_date") and r["published_date"] > today():
            continue
        src = get("SELECT * FROM sources WHERE id = ?", r.get("source_id")) or {**r, "id": r.get("source_id"), "published": r.get("published_date")}
        evidence.append(_evaluate_source(src, as_of))
    notes = _notes_for(bid, as_of_ms)
    reasons, verdict, nxt = [], None, None

    twin = _duplicate_of(biz)
    dnc = on_do_not_contact(biz["id"], biz["email_idx"])
    opt_out = next((n for n in notes if n["kind"] == "opt_out"), None)
    closed = bool(re.search(r"permanently closed", decrypt(biz.get("notes_enc")) or "", re.I))

    if twin:
        verdict = "merged"
        reasons.append({"rule": "duplicate", "text": f"Same website and address as {twin['display_name']}, so the two are one business. Merged.", "evidence": [twin["id"]]})
        run("UPDATE relationships SET merged_into = ? WHERE id = ?", twin["id"], bid)
    if not verdict and opt_out:
        if _record_opt_out(biz, opt_out):
            reasons.append({"rule": "opt_out_recorded", "text": f"They asked us to stop on {_when(opt_out)}. They weren't on the do-not-contact list yet, so they were added.", "evidence": [opt_out["id"]]})
        verdict = "suppressed"
        reasons.append({"rule": "opted_out", "text": f"Asked QWELL to stop contacting them: \"{opt_out['text']}\"", "evidence": [opt_out["id"]], "quote": opt_out["text"], "highlight": ask_sentence(opt_out["text"], STOP.search)})
    if not verdict and dnc:
        verdict = "suppressed"
        reasons.append({"rule": "do_not_contact", "text": f"On the do-not-contact list ({dnc['reason']}). Strong public evidence doesn't change that.", "evidence": [dnc["source"] or "do_not_contact.csv"]})
        nudge = next((n for n in notes if n["direction"] == "internal"), None)
        if nudge:
            reasons.append({"rule": "retry_declined", "text": f"A volunteer suggested trying again on {_when(nudge)}. Not done: the do-not-contact list wins.", "evidence": [nudge["id"]], "quote": nudge["text"]})
    if not verdict and closed:
        verdict = "closed"
        reasons.append({"rule": "closed", "text": "The business closed in October 2026, so it isn't a prospect.", "evidence": ["businesses.csv"]})

    if not verdict:
        # Messages that need a person come first.
        for n in notes:
            if n["direction"] == "out" or n["kind"] in ("auto_reply", "field_note", "introduction"):
                continue
            h = handoff_check(n["text"])
            if h:
                to_role = "CEO" if h["reason"] in ("terms", "crisis") else "CRO"
                _upsert_handoff(bid, h["reason"], n["id"], f"{biz['display_name']}: {HANDOFF_LABEL[h['reason']]}", env["run_id"], to_role)
                env["handoffs"].append({"to_role": to_role, "reason": h["reason"], "source": n["id"]})
                verdict = "needs_person"
                extra = " $500 is below every sponsor tier, so no draft offers terms." if h["reason"] == "terms" and re.search(r"\$\s?500\b", n["text"]) else ""
                hl = ask_sentence(n["text"], lambda t: handoff_check(t) is not None)
                reasons.append({"rule": f"handoff_{h['reason']}", "text": f"{HANDOFF_LABEL[h['reason']]}, sent on {_when(n)}. A person answers this one.{extra}", "evidence": [n["id"]], "quote": n["text"], "highlight": hl})
                if nxt is None:
                    nxt = {"action": f"Decide: {HANDOFF_LABEL[h['reason']].lower()}", "owner_role": to_role, "due": business_days(n["at"][:10], 2), "why": n["id"]}

    counting = [e for e in evidence if e["use"] == "counts"]
    for e in evidence:
        if e["use"] != "counts":
            reasons.append({"rule": f"evidence_{e['use']}", "text": f"{e['title']}: {e['why']}", "evidence": [e["source_id"]]})

    if not verdict:
        inbound = [n for n in notes if n["direction"] == "in"]
        auto = next((n for n in notes if n["kind"] == "auto_reply"), None)
        later = None
        for n in inbound:
            d = due_from_text(n["text"], n["at"][:10])
            if d and re.search(r"check back|back on|after|until", n["text"], re.I):
                later = (n, d)
                break
        request = next((n for n in reversed(inbound) if REQUEST.search(n["text"])), None)
        intro = next((n for n in notes if n["kind"] == "introduction"), None)
        if later or auto:
            src = later[0] if later else auto
            due = (later[1] if later else due_from_text(src["text"], src["at"][:10])) or business_days(today(), 10)
            verdict = "waiting"
            reasons.append({"rule": "check_back", "text": f"Not an opt-out. They asked to hear back later: \"{src['text']}\"", "evidence": [src["id"]], "quote": src["text"]})
            nxt = {"action": f"Check back with {biz['display_name']}", "owner_role": "CRO", "due": due, "why": src["id"]}
        elif request:
            verdict = "ready"
            due = due_from_text(request["text"], request["at"][:10]) or business_days(request["at"][:10], 2)
            reasons.append({"rule": "asked_for_next_step", "text": f"Asked for a next step: \"{request['text']}\"", "evidence": [request["id"]], "quote": request["text"], "highlight": ask_sentence(request["text"], REQUEST.search)})
            if intro and intro["id"] != request["id"]:
                reasons.append({"rule": "warm_intro", "text": f"Warm introduction: \"{intro['text']}\"", "evidence": [intro["id"]], "quote": intro["text"]})
            what = ("Send a one-page sponsorship overview" if re.search(r"one-page|overview", request["text"], re.I)
                    else "Reply with where to send their logo" if re.search(r"logo", request["text"], re.I) else "Reply to their question")
            nxt = {"action": what, "owner_role": "CRO", "due": due, "why": request["id"]}
        elif counting:
            verdict = "qualified"
            s = "s" if len(counting) > 1 else ""
            reasons.append({"rule": "public_evidence", "text": f"{len(counting)} recent public source{s} show{'' if s else 's'} community support.", "evidence": [e["source_id"] for e in counting]})
            if intro:
                reasons.append({"rule": "warm_intro", "text": f"Warm introduction: \"{intro['text']}\"", "evidence": [intro["id"]], "quote": intro["text"]})
            route = "the contact form on their site" if counting[0]["contact_route"] == "contact form" else "their public email"
            role = (counting[0]["decision_maker_role"] or "owner").lower()
            nxt = {"action": f"Introduce QWELL to the {role} through {route}", "owner_role": "CRO", "due": business_days(today(), 3), "why": counting[0]["source_id"]}
        elif any(e["use"] in ("weak", "stale") for e in evidence):
            verdict = "nurture"
            nxt = {"action": "Watch for stronger evidence before reaching out", "owner_role": "CRO", "due": business_days(today(), 20), "why": "weak evidence only"}
        else:
            verdict = "no_evidence"

    fit = {"ready": 3, "needs_person": 2, "waiting": 2, "nurture": 1}.get(verdict, 0)
    if verdict == "qualified":
        fit = 3 if any(e["confidence"] == "high" for e in counting) else 2

    rationale = None
    if use_llm and verdict in ("ready", "qualified", "needs_person"):
        quoted = "\n".join(f"- {r['evidence'][0]}: \"{r['quote']}\"" for r in reasons if r.get("quote")) or \
            "\n".join(f"- {e['source_id']}: {e['title']} ({e['published']})" for e in counting)
        out = write(
            system="You write two-sentence notes for QWELL's Executive Director about a business prospect. Use only the evidence given. "
                   "Quote exact words where you can. No praise words, no guesses about who anyone is. Plain, warm, direct.",
            prompt=f"Business: {biz['display_name']}\nVerdict: {verdict}\nNext action: {(nxt or {}).get('action', 'director decides')}\nEvidence:\n{quoted}",
            max_tokens=400, feature="Prospect notes",
        )
        if out:
            rationale = out["text"]
            add_cost(env, out["usage"])

    decision = {"business_id": bid, "name": biz["display_name"], "verdict": verdict, "fit": fit, "reasons": reasons, "next_action": nxt, "evidence": evidence, "rationale": rationale}
    env["decisions"].append({"rule": reasons[0]["rule"] if reasons else verdict, "verdict": verdict, "subject": bid, "evidence": [x for r in reasons for x in r["evidence"]]})
    run("""INSERT INTO prospects(business_id, verdict, score, reasons_json, evidence_json, next_action_json, run_id, as_of) VALUES(?,?,?,?,?,?,?,?)
           ON CONFLICT(business_id) DO UPDATE SET verdict=excluded.verdict, score=excluded.score, reasons_json=excluded.reasons_json,
           evidence_json=excluded.evidence_json, next_action_json=excluded.next_action_json, run_id=excluded.run_id, as_of=excluded.as_of""",
        bid, verdict, fit, json.dumps({"reasons": reasons, "rationale": rationale}), json.dumps(evidence), json.dumps(nxt), env["run_id"], as_of)
    if not parent_env:
        env["next_action"] = nxt
        env["outputs"] = decision
        finish(env)
    return decision


def prospect_ids():
    return [r["id"] for r in all_("""SELECT DISTINCT id FROM relationships WHERE kind = 'business' AND (
        id IN (SELECT business_id FROM sources) OR id IN (SELECT entity_id FROM messages WHERE origin = 'prospect_note') OR id LIKE 'BX%')
        ORDER BY id""")]


def qualify_all():
    env = start_run("qualification", {"kind": "pipeline", "id": "all"})
    out = [qualify_one(bid, parent_env=env) for bid in prospect_ids()]
    counts = {}
    for d in out:
        counts[d["verdict"]] = counts.get(d["verdict"], 0) + 1
    env["outputs"] = {"counts": counts, "businesses": len(out)}
    finish(env)
    return env, out

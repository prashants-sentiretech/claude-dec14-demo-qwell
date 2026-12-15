"""Read models shared by the API and the assistant. Rows are for people; mask_for_model() strips
what a model doesn't need."""
import json
from datetime import date, timedelta

from .agents.revenue import appeal_audience, capacity, plan
from .checks import HANDOFF_LABEL, PURPOSE_LABEL, PURPOSES, contact_allowed, on_do_not_contact, preference_as_of
from .clock import ms, now, now_ms, today
from .config import round2
from .db import all_, decrypt, get, name_of


def relationships(kind=None, q=None, stage=None, limit=200):
    t = today()
    where, params = ["r.merged_into IS NULL"], [t, t, t]
    if kind:
        where.append("r.kind = ?"); params.append(kind)
    if stage:
        where.append("r.stage = ?"); params.append(stage)
    rows = all_(f"""SELECT r.*, (SELECT COUNT(*) FROM gifts g WHERE g.donor_id = r.id AND g.date <= ?) gifts,
                     (SELECT COALESCE(SUM(amount),0) FROM gifts g WHERE g.donor_id = r.id AND g.date <= ?) total,
                     (SELECT MAX(date) FROM gifts g WHERE g.donor_id = r.id AND g.date <= ?) last_gift,
                     p.verdict FROM relationships r LEFT JOIN prospects p ON p.business_id = r.id WHERE {' AND '.join(where)}""", *params)
    out = [{
        "id": r["id"], "kind": r["kind"], "name": name_of(r), "stage": r["stage"], "owner_role": r["owner_role"], "tier": r["tier"],
        "org_type": r["org_type"], "city": r["city"], "gifts": r["gifts"], "total_usd": round2(r["total"]), "last_gift": r["last_gift"],
        "monthly_usd": r["recurring_monthly_usd"], "renewal_date": r["renewal_date"], "annual_usd": r["annual_usd"], "verdict": r["verdict"],
        "dnc": bool(on_do_not_contact(r["id"], r["email_idx"])),
    } for r in rows]
    if q:
        s = q.lower()
        out = [r for r in out if s in r["name"].lower() or r["id"].lower() == s]
    out.sort(key=lambda r: (-(r["total_usd"] or 0), r["name"]))
    return out[:limit]


def record(rid):
    r = get("SELECT * FROM relationships WHERE id = ?", rid)
    if not r:
        return None
    as_of = now_ms()
    gifts = all_("""SELECT g.*, pr.receipt_status, pr.platform_id receipt_id, pr.platform pr_platform FROM gifts g
                    LEFT JOIN platform_rows pr ON pr.matched_gift = g.id AND pr.status IN ('matched', 'created')
                    WHERE g.donor_id = ? AND g.date <= ? ORDER BY g.date DESC""", rid, today())
    export_rows = all_("""SELECT platform, platform_id, file_line, at, amount, status, note, matched_gift FROM platform_rows
                          WHERE matched_gift IN (SELECT id FROM gifts WHERE donor_id = ?) ORDER BY at""", rid)
    messages = [{"id": m["id"], "at": m["at"], "kind": m["kind"], "direction": m["direction"], "channel": m["channel"],
                 "from_role": m["from_role"], "subject": m["subject"], "text": decrypt(m["body_enc"])}
                for m in all_("SELECT * FROM messages WHERE entity_id = ? AND ts <= ? AND kind != 'follow_up' ORDER BY ts DESC", rid, as_of)
                if not (m["subject"] or "").startswith(("Claude suggested", "Claude drafted", "Claude wrote", "Follow-up set", "Rejected:"))]
    permissions = []
    for p in PURPOSES:
        if p == "direct_reply":
            continue
        pref = preference_as_of(r["email_idx"], p, as_of)
        ok = contact_allowed(r, p, as_of)
        permissions.append({"purpose": p, "label": PURPOSE_LABEL[p], "status": pref["status"], "since": pref.get("since"),
                            "source": pref.get("source"), "allowed": ok["allowed"], "reason": ok.get("reason") or ok.get("warning")})
    pr = get("SELECT * FROM prospects WHERE business_id = ?", rid)
    year_totals = {}
    for g in gifts:
        year_totals[g["date"][:4]] = round2(year_totals.get(g["date"][:4], 0) + g["amount"])
    return {
        "id": rid, "kind": r["kind"], "name": name_of(r), "email": decrypt(r["email_enc"]), "phone": decrypt(r["phone_enc"]), "zip": decrypt(r["zip_enc"]),
        "contact": decrypt(r["name_enc"]) if r["kind"] == "sponsor" else None, "notes": decrypt(r["notes_enc"]),
        "stage": r["stage"], "source": r["source"], "owner_role": r["owner_role"], "tier": r["tier"], "annual_usd": r["annual_usd"],
        "renewal_date": r["renewal_date"], "org_type": r["org_type"], "city": r["city"], "neighborhood": r["neighborhood"], "website": r["website"],
        "merged_into": r["merged_into"], "merged_from": [x["display_name"] for x in all_("SELECT display_name FROM relationships WHERE merged_into = ?", rid)], "monthly_usd": r["recurring_monthly_usd"], "also_volunteers": bool(r["also_volunteers"]),
        "as_of": now(), "gifts": gifts, "year_totals": year_totals, "export_rows": export_rows, "messages": messages, "permissions": permissions,
        "dnc": on_do_not_contact(r["id"], r["email_idx"]), "capacity": capacity(rid) if r["kind"] == "donor" else None,
        "prospect": {"verdict": pr["verdict"], "fit": pr["score"], **json.loads(pr["reasons_json"]), "evidence": json.loads(pr["evidence_json"]),
                     "next_action": json.loads(pr["next_action_json"]), "run_id": pr["run_id"], "as_of": pr["as_of"]} if pr else None,
        "handoffs": [{**h, "label": HANDOFF_LABEL.get(h["reason"], h["reason"])} for h in all_("SELECT * FROM handoffs WHERE entity_id = ? ORDER BY created_at DESC", rid)],
        "drafts": all_("SELECT id, created_at, purpose, subject, status, reason FROM drafts WHERE entity_id = ? ORDER BY created_at DESC", rid),
        "next_action": next((p for p in plan() if p["entity_id"] == rid), None),
    }


def handoffs(status="open"):
    out = []
    for h in all_("SELECT * FROM handoffs WHERE status = ? ORDER BY created_at DESC", status):
        m = get("SELECT * FROM messages WHERE id = ?", h["source_ref"]) if h["source_ref"] else None
        if m and m["ts"] > now_ms():
            continue
        r = get("SELECT * FROM relationships WHERE id = ?", h["entity_id"]) if h["entity_id"] else None
        out.append({**h, "label": HANDOFF_LABEL.get(h["reason"], h["reason"]), "name": name_of(r) if r else (h["entity_id"] or "Assistant"),
                    "kind": r and r["kind"], "original": {"id": m["id"], "at": m["at"], "text": decrypt(m["body_enc"]), "subject": m["subject"]} if m else None})
    return out


def campaigns():
    t = today()
    out = []
    for c in all_("SELECT * FROM campaigns ORDER BY start"):
        live = c["start"] <= t <= c["end"]
        state = "complete" if c["status"] == "complete" or c["end"] < t else "live" if live else "idea" if c["status"] == "idea" else "scheduled"
        started = c["start"] <= t
        raised = c["raised_usd"] if started else 0
        out.append({**c, "state": state, "raised_usd": raised, "gifts": c["gifts"] if started else 0, "sends": c["sends"] if started else 0,
                    "opens": c["opens"] if started else 0, "open_rate": round2(c["opens"] / c["sends"] * 100) if started and c["sends"] else None,
                    "net_usd": round2(raised - c["spend_usd"]) if started else None,
                    "progress": round2(raised / c["goal_usd"] * 100) if c["goal_usd"] else None, "demo_fields": ["spend_usd", "sends", "opens"]})
    return out


def campaign_audience(cid):
    c = get("SELECT * FROM campaigns WHERE id = ?", cid)
    if not c:
        return None
    a = appeal_audience(c["purpose"])
    sample = [{**x, "name": name_of(get("SELECT * FROM relationships WHERE id = ?", x["id"]))} for x in a["excluded_rows"][:40]]
    alex = next((x for x in a["excluded_rows"] if x["id"] == "D-ALEX"), None)
    return {"campaign": c["name"], "purpose": c["purpose"], "purpose_label": PURPOSE_LABEL[c["purpose"]], "as_of": a["as_of"],
            "included": a["included"], "excluded": a["excluded"], "excluded_sample": sample,
            "alex": {"included": False, "reason": alex["reason"]} if alex else {"included": "D-ALEX" in a["included_ids"]}}


def events():
    out = []
    for e in all_("SELECT * FROM events WHERE date <= ? ORDER BY date DESC", today()):
        sponsors = [(get("SELECT display_name FROM relationships WHERE id = ?", s) or {}).get("display_name", s) for s in (e["sponsor_ids"] or "").split(";") if s]
        out.append({**e, "expenses": json.loads(e["expenses_json"]), "show_rate": round2(e["headcount"] / e["rsvps"] * 100) if e["rsvps"] else None,
                    "net_usd": round2(e["raised_usd"] + e["inkind_usd"] - e["expenses_usd"]),
                    "cost_per_attendee": round2(e["expenses_usd"] / e["headcount"]) if e["headcount"] else None, "sponsors": sponsors})
    return out


def event_totals(rows):
    s = lambda k: round2(sum(e[k] or 0 for e in rows))
    return {"events": len(rows), "rsvps": s("rsvps"), "attended": s("headcount"),
            "show_rate": round2(s("headcount") / s("rsvps") * 100) if s("rsvps") else None,
            "expenses_usd": s("expenses_usd"), "raised_usd": s("raised_usd"), "inkind_usd": s("inkind_usd"),
            "net_usd": round2(s("raised_usd") + s("inkind_usd") - s("expenses_usd"))}


def overview():
    t = today()
    month = t[:7]
    mg = get("SELECT COUNT(*) n, COALESCE(SUM(amount),0) usd FROM gifts WHERE date >= ? AND date <= ?", f"{month}-01", t)
    ytd = get("SELECT COALESCE(SUM(amount),0) usd FROM gifts WHERE date >= ? AND date <= ?", f"{t[:4]}-01-01", t)
    camps = campaigns()
    ye = next((c for c in camps if c["id"] == "C02"), None)
    weekly = []
    for i in range(7, -1, -1):
        end = date.fromisoformat(t) - timedelta(days=7 * i)
        start = end - timedelta(days=6)
        g = get("SELECT COUNT(*) n, COALESCE(SUM(amount),0) usd FROM gifts WHERE date >= ? AND date <= ?", start.isoformat(), end.isoformat())
        camps_ = all_("""SELECT campaign, COUNT(*) n, SUM(amount) usd FROM gifts WHERE date >= ? AND date <= ?
                         GROUP BY campaign ORDER BY usd DESC LIMIT 4""", start.isoformat(), end.isoformat())
        donors_ = get("SELECT COUNT(DISTINCT donor_id) n FROM gifts WHERE date >= ? AND date <= ?", start.isoformat(), end.isoformat())["n"]
        weekly.append({"week_start": start.isoformat(), "week_end": end.isoformat(), "gifts": g["n"], "usd": round2(g["usd"]), "donors": donors_,
                       "by_campaign": [{"campaign": c["campaign"], "gifts": c["n"], "usd": round2(c["usd"])} for c in camps_]})
    by = {r["verdict"]: r["n"] for r in all_("SELECT verdict, COUNT(*) n FROM prospects GROUP BY verdict")}
    sp = get("SELECT COUNT(*) n, COALESCE(SUM(annual_usd),0) usd FROM relationships WHERE kind = 'sponsor' AND stage IN ('active','pending_renewal')")
    in_conv = by.get("ready", 0) + by.get("needs_person", 0) + by.get("waiting", 0)
    return {
        "as_of": now(),
        "kpis": {
            "month": {"label": f"Raised in {date.fromisoformat(t).strftime('%B')}", "usd": round2(mg["usd"]), "gifts": mg["n"],
                      "period": f"{month}-01 to {t}", "source": "gifts.csv and platform exports, deduplicated"},
            "ytd": {"usd": round2(ytd["usd"]), "period": f"{t[:4]}-01-01 to {t}"},
            "live_campaigns": sum(1 for c in camps if c["state"] == "live"),
            "pending_drafts": get("SELECT COUNT(*) n FROM drafts WHERE status IN ('pending','blocked')")["n"],
            "needs_person": len(handoffs()),
            "sponsors": {"count": sp["n"], "annual_usd": sp["usd"]},
        },
        "year_end": {k: ye[k] for k in ("name", "goal_usd", "raised_usd", "state", "start", "end")} if ye else None,
        "funnel": [
            {"stage": "Researched", "n": sum(by.values())},
            {"stage": "Qualified", "n": by.get("qualified", 0) + in_conv},
            {"stage": "In conversation", "n": in_conv},
            {"stage": "Ready for follow-up", "n": by.get("ready", 0)},
        ],
        "partners": get("SELECT COUNT(*) n FROM relationships WHERE kind = 'business' AND stage = 'partner'")["n"],
        "suppressed": by.get("suppressed", 0) + by.get("closed", 0) + by.get("merged", 0),
        "weekly": weekly,
    }


def transparency(donor_id):
    """Where a donor's gifts went: a designated gift goes to its program; general support is shared
    out by each program's share of that month's spending (demo ledger)."""
    r = get("SELECT * FROM relationships WHERE id = ? AND kind = 'donor'", donor_id)
    if not r:
        return None
    gifts = all_("SELECT * FROM gifts WHERE donor_id = ? AND date <= ? ORDER BY date", donor_id, today())
    programs = {p["id"]: p for p in all_("SELECT * FROM programs")}
    alloc, lines = {}, []
    for g in gifts:
        if g["program_id"]:
            shares = {g["program_id"]: 1.0}
        else:
            rows = all_("SELECT program_id, SUM(amount) amt FROM ledger WHERE month = ? GROUP BY program_id", g["date"][:7]) or \
                all_("SELECT program_id, SUM(amount) amt FROM ledger WHERE month = (SELECT MAX(month) FROM ledger) GROUP BY program_id")
            tot = sum(x["amt"] for x in rows)
            shares = {x["program_id"]: x["amt"] / tot for x in rows}
        split = [{"program_id": pid, "program": programs[pid]["name"], "usd": round2(g["amount"] * s)} for pid, s in shares.items()]
        for s in split:
            alloc[s["program_id"]] = round2(alloc.get(s["program_id"], 0) + s["usd"])
        lines.append({"gift_id": g["id"], "date": g["date"], "amount": g["amount"], "designated": bool(g["program_id"]), "split": split})
    spend = all_("SELECT program_id, category, SUM(amount) usd FROM ledger GROUP BY program_id, category ORDER BY program_id, usd DESC")
    updates = [{**u, "program": programs.get(u["program_id"], {}).get("name"), "numbers": json.loads(u["numbers_json"])}
               for u in all_("SELECT id, date, program_id, title, body, numbers_json, verified_by FROM program_updates WHERE status IN ('approved_for_donors','approved_public') AND date <= ? ORDER BY date DESC", today())]
    return {
        "donor": {"id": r["id"], "first_name": (decrypt(r["name_enc"]) or "").split(" ")[0]}, "as_of": now(),
        "total_usd": round2(sum(g["amount"] for g in gifts)), "gifts": lines,
        "by_program": sorted([{"program_id": k, "program": programs[k]["name"], "usd": v} for k, v in alloc.items()], key=lambda x: -x["usd"]),
        "program_spending": [{"program_id": p["id"], "program": p["name"], "description": p["description"],
                              "categories": [{"category": s["category"], "usd": round2(s["usd"])} for s in spend if s["program_id"] == p["id"]]} for p in programs.values()],
        "updates": updates,
        "method": "Designated gifts go to their program. General support is shared out by each program's share of that month's spending. Spending figures are demo data.",
        "hidden_updates": [u["id"] for u in all_("SELECT id FROM program_updates WHERE status NOT IN ('approved_for_donors','approved_public')")],
    }


def runs(limit=60):
    out = []
    for r in all_("SELECT * FROM agent_runs ORDER BY rowid DESC LIMIT ?", limit):
        r["envelope"] = json.loads(r.pop("envelope_json"))
        out.append(r)
    return out


def cost_summary():
    r = get("SELECT COUNT(*) runs, COALESCE(SUM(input_tokens),0) i, COALESCE(SUM(output_tokens),0) o, COALESCE(SUM(cost_usd),0) c FROM agent_runs")
    m = get("SELECT COUNT(*) n, COALESCE(AVG(cost_usd),0) avg FROM agent_runs WHERE input_tokens > 0")
    return {"runs": r["runs"], "input_tokens": r["i"], "output_tokens": r["o"], "cost_usd": round(r["c"], 4), "model_runs": m["n"], "avg_cost_per_model_run": m["avg"]}


_DROP = {"email", "phone", "zip", "contact", "notes", "email_idx"}


def mask_for_model(rows):
    """What a model may see: no emails, phones, ZIPs or street addresses; donors by first name and id."""
    def mask(o):
        out = {k: v for k, v in o.items() if k not in _DROP}
        if o.get("kind") == "donor" and isinstance(out.get("name"), str):
            out["name"] = out["name"].split(" ")[0]
        return out
    return [mask(r) for r in rows] if isinstance(rows, list) else mask(rows)


def gift_stats(group_by, start=None, end=None):
    """Gift totals by month, campaign, method or donor stage, as of the clock."""
    key = {"month": "substr(g.date, 1, 7)", "campaign": "g.campaign", "method": "g.method", "donor_stage": "r.stage"}[group_by]
    rows = all_(f"""SELECT {key} grp, COUNT(*) gifts, ROUND(SUM(g.amount), 2) total_usd, ROUND(AVG(g.amount), 2) average_usd
                   FROM gifts g LEFT JOIN relationships r ON r.id = g.donor_id
                   WHERE g.date <= ? AND g.date >= ? AND g.date <= ? GROUP BY grp ORDER BY {"grp" if group_by == "month" else "total_usd DESC"}""",
                today(), start or "0000", end or "9999")
    return [{group_by: r["grp"], "gifts": r["gifts"], "total_usd": r["total_usd"], "average_usd": r["average_usd"]} for r in rows]


def add_note(entity_id, text, kind="note", follow_up_date=None, follow_up_action=None, by="assistant"):
    """Save a staff note (encrypted) on a record; optionally a follow-up the plan picks up."""
    from .checks import crisis_check, redact as _r
    from .db import encrypt, get as _get, next_id, run as _run
    r = _get("SELECT id, display_name, name_enc FROM relationships WHERE id = ?", entity_id)
    if not r:
        raise ValueError(f"No record {entity_id}. Search for it first.")
    nid = next_id("NOTE")
    _run("INSERT INTO messages VALUES(?,?,?,?,?,?,?,?,?,?, 'staff_note', ?)", nid, entity_id, now(), kind, "internal", kind,
         by, None, encrypt(text.strip()), None, now_ms())
    out = {"note_id": nid, "entity_id": entity_id, "name": name_of(r), "kind": kind, "saved": text.strip()}
    if follow_up_date:
        fid = next_id("FUP")
        _run("INSERT INTO messages VALUES(?,?,?,?,?,?,?,?,?,?, 'follow_up', ?)", fid, entity_id, now(), "follow_up", "internal", "task",
             by, (follow_up_action or "Follow up").strip(), encrypt(text.strip()), follow_up_date, now_ms())
        out.update(follow_up_id=fid, follow_up_date=follow_up_date, follow_up_action=follow_up_action or "Follow up")
    if crisis_check(text)["crisis"]:
        _run("INSERT INTO handoffs(id, created_at, entity_id, reason, to_role, source_ref, summary, status, run_id) VALUES(?,?,?,?,?,?,?, 'open', NULL)",
             f"H-{nid}", now(), entity_id, "crisis", "CEO", nid, "A note suggests someone may be in crisis. A person responds now.")
        out["handoff"] = "crisis"
    return out


def undo_note(*ids):
    """Remove notes or follow-ups the assistant or staff just saved."""
    from .db import run as _run
    for i in ids:
        if i:
            _run("DELETE FROM messages WHERE id = ? AND origin IN ('staff_note', 'follow_up')", i)
    return {"ok": True}


def usage_report():
    """Tokens, voice characters and spend: by feature, by day, against today's limits."""
    from datetime import date as _date
    from . import speech
    from .llm import DAILY_CAP_USD, describe, spent_today
    today_ = _date.today().isoformat()
    feats = all_("""SELECT service, feature, COUNT(*) calls, SUM(units_in) i, SUM(units_out) o, SUM(cost_usd) c, SUM(cached) cached
                    FROM usage_log GROUP BY service, feature ORDER BY c DESC""")
    days = all_("""SELECT day, SUM(CASE WHEN service = 'claude' THEN cost_usd ELSE 0 END) claude, SUM(CASE WHEN service != 'claude' THEN cost_usd ELSE 0 END) voice,
                   SUM(CASE WHEN service = 'claude' THEN units_in + units_out ELSE 0 END) tokens FROM usage_log GROUP BY day ORDER BY day DESC LIMIT 14""")
    tot = get("""SELECT COALESCE(SUM(CASE WHEN service = 'claude' THEN units_in END), 0) i, COALESCE(SUM(CASE WHEN service = 'claude' THEN units_out END), 0) o,
                 COALESCE(SUM(CASE WHEN service = 'claude' THEN cost_usd END), 0) c, COALESCE(SUM(CASE WHEN service = 'claude' THEN 1 END), 0) n,
                 COALESCE(SUM(CASE WHEN service = 'elevenlabs_tts' AND cached = 0 THEN units_in END), 0) chars,
                 COALESCE(SUM(CASE WHEN service = 'elevenlabs_tts' AND cached = 1 THEN units_in END), 0) chars_saved,
                 COALESCE(SUM(CASE WHEN service = 'elevenlabs_stt' THEN units_in END), 0) secs,
                 COALESCE(SUM(CASE WHEN service != 'claude' THEN cost_usd END), 0) vc FROM usage_log""")
    active_days = max(1, len(days))
    lim = speech.limits()
    return {
        "claude": {"input_tokens": tot["i"], "output_tokens": tot["o"], "calls": tot["n"], "cost_usd": round(tot["c"], 4),
                   "today_usd": round(spent_today("claude"), 4), "daily_cap_usd": DAILY_CAP_USD, "route": describe()["provider"]},
        "voice": {"service": "elevenlabs" if speech.enabled() else "browser", "chars": tot["chars"], "chars_saved": tot["chars_saved"], "seconds": tot["secs"],
                  "chars_today": speech.chars_today(), "chars_cap": lim["tts_chars_per_day"]},
        "features": [{"service": f["service"], "feature": f["feature"], "calls": f["calls"], "tokens_in": f["i"] if f["service"] == "claude" else None,
                      "tokens_out": f["o"] if f["service"] == "claude" else None, "units": f["i"], "cached": f["cached"], "cost_usd": round(f["c"] or 0, 4),
                      "avg_usd": round((f["c"] or 0) / f["calls"], 5) if f["calls"] else 0} for f in feats],
        "days": list(reversed(days)),
        "month_estimate_usd": round(tot["c"] / active_days * 30, 2),
        "today": today_,
    }


def export_relationships():
    """Portable export: one row per relationship with stage, source, contact permissions by purpose and next action.
    It holds contact details, so it is written to the person's own machine only."""
    from .config import to_csv
    from .db import decrypt as _d
    as_of = now_ms()
    nexts = {}
    for p in plan():
        nexts.setdefault(p["entity_id"], p)
    rows = []
    for r in all_("SELECT * FROM relationships WHERE merged_into IS NULL ORDER BY kind, id"):
        g = get("SELECT COUNT(*) n, COALESCE(SUM(amount), 0) t, MAX(date) last FROM gifts WHERE donor_id = ? AND date <= ?", r["id"], today())
        row = {"id": r["id"], "type": r["kind"], "name": name_of(r), "email": _d(r["email_enc"]), "stage": r["stage"], "source": r["source"],
               "owner": r["owner_role"], "sponsor_tier": r["tier"], "gifts": g["n"], "total_given_usd": round2(g["t"]), "last_gift": g["last"],
               "do_not_contact": "yes" if on_do_not_contact(r["id"], r["email_idx"]) else "no"}
        for p in ("fundraising_appeals", "program_updates", "volunteer_asks", "event_invites"):
            row[p] = preference_as_of(r["email_idx"], p, as_of)["status"]
        n = nexts.get(r["id"])
        row["next_action"], row["next_action_owner"], row["next_action_due"] = (n["action"], n["owner_role"], n["due"]) if n else ("", "", "")
        rows.append(row)
    cols = ["id", "type", "name", "email", "stage", "source", "owner", "sponsor_tier", "gifts", "total_given_usd", "last_gift", "do_not_contact",
            "fundraising_appeals", "program_updates", "volunteer_asks", "event_invites", "next_action", "next_action_owner", "next_action_due"]
    return to_csv(rows, cols)



def brief(days=7):
    """Today's brief: business notes from the last week that need something, with the ask highlighted."""
    from datetime import date as _date, timedelta as _td
    since = (_date.fromisoformat(today()) - _td(days=days)).isoformat()
    order = {"ready": 0, "needs_person": 1, "suppressed": 2}
    out = []
    for p in all_("SELECT p.*, r.display_name FROM prospects p JOIN relationships r ON r.id = p.business_id WHERE p.verdict IN ('ready', 'needs_person', 'suppressed')"):
        reasons = json.loads(p["reasons_json"])["reasons"]
        main = next((x for x in reasons if x.get("quote") and x["rule"] in ("asked_for_next_step", "opted_out") or x["rule"].startswith("handoff_")), None)
        if not main:
            continue
        note = get("SELECT * FROM messages WHERE id = ?", main["evidence"][0])
        if not note or note["at"][:10] < since or note["ts"] > now_ms():
            continue
        # Director's brief: requests for terms go to the director; other hand-offs stay in "Needs your decision".
        if p["verdict"] == "needs_person" and not main["rule"].endswith("terms"):
            continue
        # Handled items stay on the brief, marked done, so the morning's work is visible in one place.
        done = None
        if p["verdict"] == "needs_person":
            h = get("SELECT status, decision FROM handoffs WHERE source_ref = ? ORDER BY created_at DESC", main["evidence"][0])
            if h and h["status"] != "open":
                done = f"Decision recorded: {h['decision']}." if h.get("decision") else "Decision recorded."
        else:
            d = get("SELECT subject FROM drafts WHERE entity_id = ? AND status = 'approved' AND decided_at >= ? ORDER BY decided_at DESC", p["business_id"], note["at"])
            if d:
                done = (f"Reply approved: “{d['subject']}”." if p["verdict"] == "ready"
                        else "Opt-out confirmed. They won’t receive any more emails from QWELL.")
        nxt = json.loads(p["next_action_json"]) if p["next_action_json"] else None
        out.append({"id": p["business_id"], "name": p["display_name"], "verdict": p["verdict"], "at": note["at"], "quote": main["quote"],
                    "highlight": main.get("highlight"), "rule": main["rule"], "next_action": nxt, "done": done,
                    "note": "$500 is below every sponsor tier." if "below every sponsor tier" in main["text"] else None})
    return sorted(out, key=lambda x: (bool(x["done"]), order[x["verdict"]], x["at"]))



def export_gifts(donor_id):
    """Year-end review: one row per gift, traceable to the platform export line(s) it came from."""
    from .config import to_csv
    rows = []
    for g in all_("SELECT * FROM gifts WHERE donor_id = ? AND date <= ? ORDER BY date", donor_id, today()):
        src = all_("SELECT platform, platform_id, file_line, status, receipt_status, payout_date FROM platform_rows WHERE matched_gift = ? ORDER BY file_line", g["id"])
        kept = next((x for x in src if x["status"] in ("matched", "created")), None)
        rows.append({"gift_id": g["id"], "donor_id": donor_id, "date": g["date"], "amount_usd": g["amount"], "campaign": g["campaign"], "recurring": "yes" if g["recurring"] else "no",
                     "platform": (kept or {}).get("platform", "core records"), "receipt_id": (kept or {}).get("platform_id", ""), "receipt_status": (kept or {}).get("receipt_status", ""),
                     "payout_date": (kept or {}).get("payout_date", ""), "source_lines": "; ".join(f"{x['platform']} line {x['file_line']} ({x['status']})" for x in src),
                     "tax_year": g["date"][:4]})
    return to_csv(rows, ["gift_id", "donor_id", "date", "amount_usd", "campaign", "recurring", "platform", "receipt_id", "receipt_status", "payout_date", "source_lines", "tax_year"])



def log_activity(entity_id, title, text="", kind="activity"):
    """A line in the record's Activity tab for something Claude or a person did."""
    from .db import encrypt, next_id, run as _run
    if entity_id:
        _run("INSERT INTO messages VALUES(?,?,?,?,?,?,?,?,?,?, 'activity', ?)", next_id("ACT"), entity_id, now(), kind, "internal", "activity",
             "assistant", title[:200], encrypt(text or ""), None, now_ms())



def journeys(donor_id=None, business_id=None):
    """Two follow-through views, as of the scenario clock: one donor and one new business partner.
    Without a choice, it picks the donor with the most giving and preference signals so far, and the
    qualified business with the most behind it (a merged duplicate, then fit)."""
    donor_id = donor_id or (get("""SELECT entity_id FROM messages WHERE direction = 'in' AND ts <= ?
        AND kind IN ('interest_in_more', 'pause_appeals', 'availability_change', 'tax_summary_request')
        GROUP BY entity_id ORDER BY COUNT(DISTINCT kind) DESC, MAX(ts) DESC LIMIT 1""", now_ms()) or {}).get("entity_id")
    business_id = business_id or (get("""SELECT p.business_id FROM prospects p WHERE p.verdict IN ('qualified', 'ready', 'needs_person')
        ORDER BY (SELECT COUNT(*) FROM relationships x WHERE x.merged_into = p.business_id) DESC, p.score DESC, p.business_id LIMIT 1""") or {}).get("business_id")
    if not donor_id or not business_id:
        return None
    return {"donor": plan_for(donor_id), "partner": plan_for(business_id)}


def message_step(drafts, kind, label, todo, act_label, done, held=None):
    """A step a person does: draft, then approve. Done once approved (or held by the outbox, when that's the point)."""
    d = next((x for x in drafts if x["reason"] == kind and x["status"] != "rejected"), None)
    if not d:
        return {"label": label, "ok": False, "value": todo, "act": {"draft": kind, "label": act_label}}
    if d["status"] == "pending":
        return {"label": label, "ok": False, "value": "Drafted · waiting for your approval", "act": {"go": "/approvals", "label": "Review"}}
    if d["status"] == "blocked":
        return {"label": label, "ok": True, "value": held or "Held by the outbox: they've opted out of this"}
    return {"label": label, "ok": True, "value": done}



def plan_for(rid):
    """The plan of action for one donor or business: what's done, what a person does next."""
    r = get("SELECT kind FROM relationships WHERE id = ?", rid)
    if not r:
        return None
    return _partner_plan(rid) if r["kind"] == "business" else _donor_plan(rid)


def _donor_plan(donor_id):
    a = record(donor_id)
    dup = [x for x in a["export_rows"] if x["status"] == "duplicate"]
    tax_year = str(int(today()[:4]) - 1) if today()[5:7] == "01" else today()[:4]
    gifts_year = [g for g in a["gifts"] if g["date"][:4] == tax_year]
    perm = {p["purpose"]: p for p in a["permissions"]}
    cap = a["capacity"] or {}
    nxt = a["next_action"]
    paused = day_label(perm["fundraising_appeals"].get("since")) if not perm["fundraising_appeals"]["allowed"] else None

    steps = [
        {"label": "Gifts recorded once", "ok": bool(a["gifts"]), "tab": "gifts",
         "value": f"{len(a['gifts'])} × ${a['gifts'][0]['amount']:,.0f}" + (" monthly" if a.get("monthly_usd") else "") + (f" · {len(dup)} duplicate export line caught" if dup else "") if a["gifts"] else "No gifts yet"},
        {"label": "Receipts and year-end row", "ok": all(g.get("receipt_status") == "sent" for g in a["gifts"]), "tab": "gifts",
         "value": "Receipts sent · each gift traces to its export line", "export": f"/api/relationships/{donor_id}/gifts.csv"},
        {"label": "Giving capacity", "ok": True, "tab": "summary", "value": (cap.get("summary") or "Past gifts only").split(". Not contactable")[0]},
    ]
    fu_kind = (nxt or {}).get("draft") or next((d["reason"] for d in a["drafts"] if d["reason"] in ("direct_reply", "gift_thanks") and d["status"] != "rejected"), "gift_thanks")
    steps.append({**message_step(a["drafts"], fu_kind, "Personal follow-up",
                                 f"{nxt['action']} · {nxt['owner_role']} · {nxt['due']}" if nxt else "Thank them personally", "Draft follow-up",
                                 "Approved · recorded in the outbox" + (f" · next: {nxt['action']} · {nxt['owner_role']} · {nxt['due']}" if nxt else "")), "tab": "summary"})
    if perm["program_updates"]["allowed"]:
        steps.append(message_step(a["drafts"], "program_update", "Program update", "Updates are welcome: share the next one", "Draft update", "Approved · recorded in the outbox"))
    steps.append(message_step(a["drafts"], "appeal", "Year-end appeal",
                              f"Appeals paused {paused} · check the appeal is held" if paused else "Appeals allowed", "Test the appeal" if paused else "Draft appeal",
                              "Approved · recorded in the outbox", held=f"Held: appeals paused {paused}. Nothing goes out." if paused else None))
    asked = get("SELECT 1 FROM messages WHERE entity_id = ? AND kind = 'tax_summary_request' AND ts <= ?", donor_id, now_ms())
    summary = f"{len(gifts_year)} gifts · ${sum(g['amount'] for g in gifts_year):,.0f}" + (f" · later gifts count toward {int(tax_year) + 1}" if any(g["date"][:4] > tax_year for g in a["gifts"]) else "")
    steps.append({**message_step(a["drafts"], "giving_summary", f"{tax_year} giving summary", f"They asked · {summary}", "Draft summary", f"Sent for approval · {summary}"), "tab": "gifts"}
                 if asked else {"label": f"{tax_year} giving summary", "ok": True, "value": summary, "tab": "gifts"})
    return {"id": donor_id, "name": a["name"], "kind": "donor", "steps": steps}



def _partner_plan(business_id):
    f = record(business_id)
    pr = f["prospect"] or {}
    counts = [e for e in pr.get("evidence", []) if e["use"] == "counts"]
    twin = get("SELECT display_name FROM relationships WHERE merged_into = ?", business_id)
    intro = next((d for d in f["drafts"] if d["reason"] == "intro"), None)
    answered = get("""SELECT kind FROM messages WHERE entity_id = ? AND direction = 'in' AND origin = 'prospect_note' AND id LIKE 'SIM-%' AND ts <= ?
                      ORDER BY ts DESC""", business_id, now_ms())
    kind = (answered or {}).get("kind")
    fsteps = [
        {"label": "Public evidence", "ok": bool(counts), "tab": "evidence",
         "value": f"{len(counts)} of {len(pr.get('evidence', []))} sources count · " + (f"{counts[0]['decision_maker_role']} · " + ("contact form on their site" if counts[0]["contact_route"] == "contact form" else "their public email") if counts else "none")},
        {"label": "One business", "ok": True, "tab": "summary", "value": f"Merged “{twin['display_name']}” into this record" if twin else "No duplicate listing"},
        {"label": "Qualified", "ok": pr.get("verdict") in ("qualified", "ready", "needs_person"), "tab": "evidence",
         "value": f"Yes · fit {pr.get('fit', 0)} of 3" if pr.get("verdict") in ("qualified", "ready", "needs_person") else (pr.get("verdict") or "").replace("_", " ").capitalize()},
    ]
    if not intro:
        fsteps.append({"label": "Outreach sequence", "ok": False, "value": "Three steps, each approved by a person", "act": {"sequence": True, "label": "Start outreach"}})
    elif intro["status"] == "pending":
        fsteps.append({"label": "Outreach sequence", "ok": False, "value": "Step 1 drafted · waiting for your approval", "act": {"go": "/approvals", "label": "Review"}})
    else:
        fsteps.append({"label": "Outreach sequence", "ok": True, "value": "Step 1 approved · steps 2–3 stop if they answer"})
    if not kind:
        fsteps.append({"label": "Their response", "ok": False, "value": "Waiting" if intro else "After outreach starts", "log": bool(intro) and not f["dnc"]})
    elif kind == "reply":
        fsteps.append({**message_step(f["drafts"], "prospect_reply", "Their response", "They replied · write a personal reply", "Draft reply", "They replied · reply approved"), "tab": "activity"})
    elif kind == "opt_out":
        fsteps.append({**message_step(f["drafts"], "optout_confirm", "Their response", "They opted out · outreach stopped", "Confirm opt-out", "They opted out · confirmation approved, nothing else goes out"), "tab": "activity"})
    else:
        h = get("SELECT status, decision FROM handoffs WHERE entity_id = ? AND reason = 'terms' ORDER BY created_at DESC", business_id)
        fsteps.append({"label": "Their response", "tab": "summary", "ok": bool(h and h["status"] != "open"),
                       "value": f"They asked for terms · decided: {h['decision']}" if h and h["status"] != "open" else "They asked for terms · sent to CEO",
                       **({} if h and h["status"] != "open" else {"act": {"open": True, "label": "Decide"}})})
    fsteps.append({"label": "Export the record", "ok": True, "value": "Stage, source, permissions and next action", "export": "/api/export/relationships.csv"})
    return {"id": business_id, "name": f["name"], "kind": "business", "steps": fsteps}

def day_label(d):
    from datetime import date as _d
    if not d:
        return ""
    x = _d.fromisoformat(str(d)[:10])
    return f"{x.strftime('%b')} {x.day}"

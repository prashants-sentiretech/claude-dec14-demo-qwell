"""Impact views. One ingest feeds a leadership view and every external view. Release labels decide
what each audience sees, counts under min_cell are withheld, and survey cells use complementary
suppression so a withheld cell can't be worked out by subtraction."""
import json
from datetime import date, datetime, timezone

from .clock import HttpError
from .config import read_csv, read_json, round2
from .db import all_, get, run, tx

AUDIENCES = ["leadership", "civic_partner", "business_partner", "donor", "public"]
DROP_DIR = "impact/dashboard/live-drop"
WEEKLY = {"weekly": "weekly_operating_totals.csv", "channels": "channel_reach_weekly.csv",
          "volunteers": "volunteer_activity_weekly.csv", "requests": "service_requests_weekly.csv"}


def _meta(tbl):
    r = get("SELECT rows_json FROM impact_meta WHERE tbl = ?", tbl)
    return json.loads(r["rows_json"]) if r else []


def _rows(tbl):
    out = []
    for r in all_("SELECT row_json, provenance FROM impact_rows WHERE tbl = ? ORDER BY week_start, key", tbl):
        d = json.loads(r["row_json"])
        d["_provenance"] = r["provenance"]
        out.append(d)
    return out


def _num(v):
    return None if v in ("", None) else float(v)


def _clean(rows):
    return [{k: v for k, v in r.items() if k != "_line"} for r in rows]


def load_base():
    for tbl, file in WEEKLY.items():
        for r in _clean(read_csv(f"impact/dashboard/{file}")):
            run("INSERT INTO impact_rows(tbl, week_start, key, row_json, provenance) VALUES(?,?,?,?,?)",
                tbl, r["week_start"], r.get("channel", ""), json.dumps(r), r.get("provenance") or "core")
    for tbl, file in [("goals", "goals.csv"), ("metrics", "metric_dictionary.csv"), ("labels", "release_labels.csv"),
                      ("survey", "survey_aggregates.csv"), ("population", "population_reach.csv")]:
        run("INSERT INTO impact_meta(tbl, rows_json) VALUES(?, ?) ON CONFLICT(tbl) DO UPDATE SET rows_json = excluded.rows_json",
            tbl, json.dumps(_clean(read_csv(f"impact/dashboard/{file}"))))
    run("INSERT INTO impact_meta(tbl, rows_json) VALUES('goals_base', ?) ON CONFLICT(tbl) DO UPDATE SET rows_json = excluded.rows_json", json.dumps(_meta("goals")))


def latest_source_date():
    r = get("SELECT MAX(json_extract(row_json, '$.week_end')) d FROM impact_rows WHERE tbl = 'weekly'")
    return r and r["d"]


def ingest_live_drop():
    drop = read_json(f"{DROP_DIR}/drop.json")
    if get("SELECT 1 FROM ingests WHERE week_start = ?", drop["week_start"]):
        raise HttpError(409, f"The week of {drop['week_start']} is already in. Nothing changed.")
    added = {}
    with tx():
        for tbl, file in WEEKLY.items():
            for r in _clean(read_csv(f"{DROP_DIR}/{file}")):
                # A pipeline that appends files must notice a repeated week.
                if get("SELECT 1 FROM impact_rows WHERE tbl = ? AND week_start = ? AND key = ?", tbl, r["week_start"], r.get("channel", "")):
                    raise HttpError(409, f"{file} already has week {r['week_start']}.")
                run("INSERT INTO impact_rows(tbl, week_start, key, row_json, provenance) VALUES(?,?,?,?,?)",
                    tbl, r["week_start"], r.get("channel", ""), json.dumps(r), r.get("provenance") or "simulated")
                added[file] = added.get(file, 0) + 1
        run("UPDATE impact_meta SET rows_json = ? WHERE tbl = 'goals'", json.dumps(_clean(read_csv(f"{DROP_DIR}/goals.csv"))))
        run("INSERT INTO ingests(week_start, at, summary_json) VALUES(?,?,?)", drop["week_start"], datetime.now(timezone.utc).isoformat(),
            json.dumps({"added": added, "changes": drop["goal_status_changes"], "freshness": drop["source_freshness"], "giving_tuesday": drop.get("giving_tuesday")}))
    return {"week_start": drop["week_start"], "added": added, "goal_changes": drop["goal_status_changes"], "latest_source_date": latest_source_date()}


def reset_live_drop():
    with tx():
        for w in all_("SELECT week_start FROM ingests"):
            run("DELETE FROM impact_rows WHERE week_start = ?", w["week_start"])
        run("DELETE FROM ingests")
        run("UPDATE impact_meta SET rows_json = (SELECT rows_json FROM impact_meta WHERE tbl = 'goals_base') WHERE tbl = 'goals'")
    return {"latest_source_date": latest_source_date()}


def _label(key):
    return next((l for l in _meta("labels") if l["metric_key"] == key), None)


def _definition(key):
    return next((m for m in _meta("metrics") if m["metric_key"] == key), None) or {}


def visible_to(key, audience):
    if audience == "leadership":
        return True
    l = _label(key)
    return bool(l and l["approval_status"] == "approved" and audience in l["audiences"].split(";"))


LABELS = {
    "total_members": "Members", "members_active_7d": "Active members (7 days)", "donations_usd": "Donations",
    "event_headcount": "Event attendance", "volunteer_hours": "Volunteer hours", "service_request_fulfillment_rate": "Requests fulfilled",
}


def _metric(key, value, period, as_of, audience, numerator=None, denominator=None, unit=None, min_cell_value=None):
    """A metric always carries its date, period, definition and denominator."""
    d, l = _definition(key), _label(key) or {}
    floor = 0 if audience == "leadership" else int(l.get("min_cell") or 0)
    check = value if min_cell_value is None else min_cell_value
    withheld = floor > 0 and check is not None and 0 < check < floor
    return {
        "key": key, "label": LABELS.get(key, key.replace("_", " ")), "value": None if withheld else value, "withheld": withheld,
        "withheld_reason": f"Under {floor}; hidden to protect people" if withheld else None,
        "unit": unit or d.get("unit"), "period": period, "as_of": as_of, "definition": d.get("definition"),
        "numerator": d.get("numerator") or None, "denominator": d.get("denominator") or None,
        "counts": {"numerator": numerator, "denominator": denominator} if numerator is not None and not withheld else None,
        "caveats": d.get("caveats") or None, "refresh": d.get("refresh"), "source": d.get("source_file"), "approval": l.get("approval_status", "approved"),
    }


def requests_summary(weeks=4):
    rows = _rows("requests")
    w = rows[-weeks:]
    received = sum(int(r["requests_received"] or 0) for r in w)
    fulfilled = sum(int(r["requests_fulfilled"] or 0) for r in w)
    rate = round2(fulfilled / received * 100) if received else None
    return {
        "period": f"{w[0]['week_start']} to {w[-1]['week_end']}", "received": received, "fulfilled": fulfilled, "rate": rate,
        "display": f"{rate:.1f}%" if received else "No requests",
        "weekly": [{"week_start": r["week_start"], "received": _num(r["requests_received"]), "fulfilled": _num(r["requests_fulfilled"]),
                    "rate": r["rate_display"] or "No requests", "provenance": r["_provenance"]} for r in rows],
    }


DECISIONS = {
    "G07": "Decide whether to add navigator hours or pause new intake until January, so fulfilled requests get back to 75%.",
    "G04": "Pick one person to call each new volunteer within two days of signup and offer a first shift.",
    "G05": "Approve the Capitol Arts Fund letter of intent by December 16, or decide not to apply.",
}


def view(audience="leadership"):
    if audience not in AUDIENCES:
        raise HttpError(400, f"Unknown audience {audience}")
    weekly = _rows("weekly")
    last, w4 = weekly[-1], weekly[-4:]
    as_of = latest_source_date()
    period4 = f"{w4[0]['week_start']} to {w4[-1]['week_end']}"
    s = lambda k: round2(sum(float(r[k] or 0) for r in w4))
    req = requests_summary(4)
    kpis = [
        _metric("total_members", _num(last["total_members"]), f"as of {last['week_end']}", as_of, audience),
        _metric("members_active_7d", _num(last["members_active_7d"]), f"7 days ending {last['week_end']}", as_of, audience),
        _metric("donations_usd", s("donations_usd"), period4, as_of, audience, unit="USD", min_cell_value=s("gifts_count")),
        _metric("event_headcount", s("event_headcount"), period4, as_of, audience),
        _metric("volunteer_hours", s("volunteer_hours"), period4, as_of, audience),
        _metric("service_request_fulfillment_rate", req["rate"], req["period"], as_of, audience, numerator=req["fulfilled"],
                denominator=req["received"], unit="percent", min_cell_value=req["received"]),
    ]
    kpis = [k for k in kpis if visible_to(k["key"], audience)]
    ing = get("SELECT summary_json FROM ingests ORDER BY at DESC LIMIT 1")
    out = {
        "audience": audience, "latest_source_date": as_of, "simulated": True,
        "freshness": json.loads(ing["summary_json"])["freshness"] if ing else {"all sources": as_of},
        "ingested": all_("SELECT week_start, at FROM ingests"), "kpis": kpis,
        "services": {"title": "Services delivered", "note": "A fulfilled request is a service delivered. It doesn't show that anyone's wellbeing changed.",
                     "requests": req if visible_to("requests_fulfilled", audience) else None},
        "outcomes": {"title": "Wellbeing outcomes (survey)", "note": "Different respondents each quarter. Nothing here shows that a program caused a change.",
                     "survey": survey_view(audience)},
    }
    if audience == "leadership":
        base = {g["goal_id"]: g["current"] for g in _meta("goals_base")}
        out["goals"] = [{**g, "before": base.get(g["goal_id"]), "decision": DECISIONS.get(g["goal_id"], "Owner to propose a next step.") if g["status"] != "on_track" else None}
                        for g in _meta("goals")]
        out["exceptions"] = [g for g in out["goals"] if g["status"] != "on_track"]
        out["trend"] = [{"week_start": r["week_start"], "donations_usd": _num(r["donations_usd"]), "gifts_count": _num(r["gifts_count"]),
                         "new_members": _num(r["new_members"]), "event_headcount": _num(r["event_headcount"]), "provenance": r["_provenance"]} for r in weekly]
        out["channels"] = _channels()
    if audience in ("leadership", "civic_partner"):
        out["population"] = [{"area": p["area"], "estimated_lgbtqia_adults": _num(p["estimated_lgbtqia_adults"]), "members": _num(p["members"]),
                              "served_by_program": _num(p["served_by_program"]),
                              "pct_reached": _num(p["pct_reached"]) if visible_to("pct_reached", audience) else None,
                              "note": p["note"], "as_of": p["as_of"]} for p in _meta("population")]
    return out


def _channels():
    by = {}
    for r in _rows("channels"):
        by.setdefault(r["channel"], []).append({"week_start": r["week_start"], "audience_size": _num(r["audience_size"]), "opens_or_visits": _num(r["opens_or_visits"])})
    out = []
    for ch, series in by.items():
        first = next((x["audience_size"] for x in series if x["audience_size"] is not None), None)
        last = series[-1]["audience_size"]
        out.append({"channel": ch, "first": first, "last": last, "change": (last - first) if first is not None and last is not None else None, "series": series})
    return out


def survey_view(audience="public"):
    """The housing_insecure segment is published only for "All areas", so no area total minus its
    parts, and no year total minus its quarters, can recover a withheld cell."""
    cells = _meta("survey")
    every = list(dict.fromkeys(c["measure"] for c in cells))
    measures = [m for m in every if visible_to(m, audience)]
    shown, held = [], []
    for c in cells:
        if c["measure"] not in measures:
            continue
        under = c["released"] != "yes" or (c["n"] != "" and int(c["n"]) < 10)
        secondary = c["segment"] != "all_respondents" and c["area"] != "All areas"
        row = {k: c[k] for k in ("period", "area", "segment", "measure", "unit")}
        if under or secondary:
            held.append({**row, "n": None, "value": None, "reason": "Fewer than 10 respondents" if under else "Withheld so a smaller cell can't be worked out"})
        else:
            shown.append({**row, "n": int(c["n"]), "value": float(c["value"])})
    return {"measures": measures, "excluded_measures": [m for m in every if m not in measures], "rows": shown, "withheld": held, "data_status": "fictional"}


SPONSOR_ROWS = {"2026-12-07": (12, 9), "2026-12-08": (8, 6), "2026-12-09": (5, 3)}


def _long(d):
    x = date.fromisoformat(d)
    return f"{x.strftime('%B')} {x.day}, {x.year}"


def sponsor_view():
    """Track 3 minimum demo: fictional sponsor rows, labelled as fictional."""
    rows = all_("SELECT * FROM sponsor_view ORDER BY period_start")
    received = sum(r["received"] for r in rows)
    fulfilled = sum(r["fulfilled"] for r in rows)
    rate = round(fulfilled / received * 1000) / 10 if received else None
    first, last = (rows[0]["period_start"], rows[-1]["period_start"]) if rows else (None, None)
    rate_s = f"{rate:g}" if rate is not None else ""
    return {
        "program": "Resource connection requests (fictional rows, not in the pack's data files)",
        "period": (first if first == last else f"{first} to {last}") if rows else None, "latest_included": last,
        "received": received, "fulfilled": fulfilled, "rate": rate, "display": f"{fulfilled} of {received}, {rate_s}%" if received else "No requests",
        "days": [{"date": r["period_start"], "received": r["received"], "fulfilled": r["fulfilled"],
                  "display": f"{round(r['fulfilled'] / r['received'] * 1000) / 10:g}%" if r["received"] else "No requests"} for r in rows],
        "sentence": (f"From {_long(first)} to {_long(last)}, the program fulfilled {fulfilled} of {received} requests for a resource connection ({rate_s}%)."
                     if received else "No requests were received in this period."),
        "can_add": [d for d in SPONSOR_ROWS if d not in {r["period_start"] for r in rows}],
    }


def sponsor_add(day):
    if day not in SPONSOR_ROWS:
        raise HttpError(400, "Only the brief's fictional days can be added.")
    if get("SELECT 1 FROM sponsor_view WHERE period_start = ?", day):
        raise HttpError(409, f"{day} is already loaded.")
    run("INSERT INTO sponsor_view VALUES(?,?,?,?)", day, *SPONSOR_ROWS[day], datetime.now(timezone.utc).isoformat())
    return sponsor_view()

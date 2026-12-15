"""Self-checks on a throwaway copy of the database. `python app.py check`; exit code 0 means every check passed.
Imported by app.py only after QWELL_DB points at a temporary file."""


def main():
    from . import impact
    from .agents.content import draft
    from .agents.qualify import qualify_all
    from .agents.revenue import appeal_audience, gifts_as_of, triage_replies
    from .checks import contact_allowed, crisis_check, draft_checks, redact
    from .clock import advance, now_ms
    from .db import all_, decrypt, get
    from .export import score
    from .seed import prime, seed

    failed = []

    def check(name, ok):
        print(f"{'PASS' if ok else 'FAIL'}  {name}")
        if not ok:
            failed.append(name)

    seed()
    prime()
    raw = get("SELECT name_enc, email_enc FROM relationships WHERE id = 'D-ALEX'")
    check("Personal fields are encrypted at rest", raw["name_enc"].startswith("enc:") and raw["email_enc"].startswith("enc:") and decrypt(raw["name_enc"]) == "Alex Reyes")
    check("Dedupe passes the pack's scorer", score("dedupe")["pass"])
    check("Alex's Dec 1 gift is recorded once", len(all_("SELECT * FROM gifts WHERE id = 'DEMO-AX-1201'")) == 1)

    advance(to="2026-12-08T09:00:00-06:00")
    alex = get("SELECT * FROM relationships WHERE id = 'D-ALEX'")
    check("After Dec 8, appeals to Alex are blocked", not contact_allowed(alex, "fundraising_appeals", now_ms())["allowed"])
    check("After Dec 8, program updates to Alex still go", contact_allowed(alex, "program_updates", now_ms())["allowed"])
    check("Year-end appeal audience leaves Alex out", "D-ALEX" not in appeal_audience()["included_ids"])

    advance(to="juniper_replies")
    _, decisions = qualify_all()
    v = {d["business_id"]: d for d in decisions}
    check("Juniper Co-op is ready, due Friday Dec 18", v["BX01"]["verdict"] == "ready" and v["BX01"]["next_action"]["due"] == "2026-12-18")
    check("Blue Lantern goes to a person", v["BX02"]["verdict"] == "needs_person")
    check("Cedar Studio is suppressed and its opt-out recorded", v["BX03"]["verdict"] == "suppressed" and bool(get("SELECT 1 FROM dnc WHERE entity_id = 'BX03'")))
    check("Nopal & Bloom stays suppressed despite PN04", v["B0076"]["verdict"] == "suppressed")
    check("Wisteria & Bloom's 'who redeems' question goes to a person", v["B0011"]["verdict"] == "needs_person")
    check("Political-only record is ignored", v["B0129"]["verdict"] == "no_evidence")
    check("Fern Theater (East) is merged", v["B0161"]["verdict"] == "merged")
    check("Indigo Bakery is closed", v["B0136"]["verdict"] == "closed")
    check("A draft to Cedar Studio is blocked", draft("BX03", "direct_reply")["status"] == "blocked")
    try:
        draft("BX02", "prospect_reply")
        bl = False
    except Exception as e:
        bl = getattr(e, "status", None) == 409
    check("No draft for Blue Lantern until the director decides", bl)
    j = draft("BX01", "prospect_reply")
    check("The Juniper draft passes every check", j["status"] == "pending" and j["checks"]["ok"])

    check("Number check catches an invented number", not draft_checks(body="From QWELL. We helped 999 people. Reply opt out.", facts={"helped": 120})["checks"][0]["ok"])
    check("Crisis language is caught", crisis_check("I don't want to be here, I want to die")["crisis"])
    check("Redaction strips email and phone", "@" not in redact("Write to alex.reyes@example.net or 512-555-0142") and "555-01" not in redact("512-555-0142"))

    impact.ingest_live_drop()
    try:
        impact.ingest_live_drop()
        again = None
    except Exception as e:
        again = getattr(e, "status", None)
    check("Live drop ingests once; second time is refused", again == 409)
    g07 = next(g for g in impact.view("leadership")["goals"] if g["goal_id"] == "G07")
    check("G07 flips to at risk at 68.6%", g07["status"] == "at_risk" and g07["current"] == "68.6")
    check("Survey view passes the disclosure scorer", score("survey")["pass"])
    sp = impact.sponsor_view()
    check("Sponsor view: 15 of 20, 75%", sp["fulfilled"] == 15 and sp["received"] == 20 and sp["rate"] == 75)
    check("Sponsor view after Dec 9: 18 of 25, 72%", impact.sponsor_add("2026-12-09")["rate"] == 72)

    triage_replies()
    d0285 = get("SELECT summary FROM handoffs WHERE entity_id = 'D0285' AND reason = 'stated_range'")
    check("D0285's follow-up joins the giving-range hand-off", bool(d0285) and "wrote again" in d0285["summary"].lower())
    check("D0062 isn't labelled a major donor for one memorial gift", get("SELECT stage FROM relationships WHERE id = 'D0062'")["stage"] != "major donor")

    advance(to="2027-01-12T20:00:00-06:00")
    g26 = [g for g in gifts_as_of("D-ALEX") if g["date"].startswith("2026")]
    check("Alex's 2026 summary is two gifts, $50", len(g26) == 2 and sum(g["amount"] for g in g26) == 50)

    print(f"\n{len(failed)} check(s) failed." if failed else "\nAll checks passed.")
    return 1 if failed else 0

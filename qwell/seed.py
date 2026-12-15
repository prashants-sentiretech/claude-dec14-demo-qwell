"""Builds data/qwell.db from the starter pack plus seeded demo data. The same output every run,
apart from encryption IVs, which are random by design."""
import json
import re

from .clock import START, ms
from .config import read_csv, read_json, read_jsonl, read_text, rng, round2
from .db import all_, blind_index, encrypt, reset_schema, run, setting, tx
from .impact import load_base


def seed():
    reset_schema()
    R = rng(20261214)
    between = lambda lo, hi: lo + R.random() * (hi - lo)

    with tx():
        setting("clock", START)
        setting("id_seq", 0)

        for p in read_json("org-ops/team.json")["programs"]:
            run("INSERT INTO programs VALUES(?,?,?,?)", p["program_id"], p["name"], p["description"], p["owner_role"])

        # Donors: names and contact details encrypted.
        for d in read_csv("fundraising/donors.csv"):
            monthly = float(d["recurring_monthly_usd"]) if d["recurring_monthly_usd"] else None
            stage = "monthly donor" if monthly else "donor"  # a single large gift isn't a capacity signal
            run("""INSERT INTO relationships(id, kind, name_enc, email_enc, email_idx, zip_enc, stage, source, owner_role, donor_type,
                   recurring_monthly_usd, also_volunteers, first_gift_date, notes_enc) VALUES(?, 'donor', ?,?,?,?,?,?,?,?,?,?,?,?)""",
                d["donor_id"], encrypt(f"{d['first_name']} {d['last_name']}"), encrypt(d["email"]), blind_index(d["email"]), encrypt(d["zip"]),
                stage, d["source"], "CRO", d["donor_type"], monthly, 1 if d["also_volunteers"] == "True" else 0, d["first_gift_date"], encrypt(d["notes"]))

        # Alex is in the story files, not the core donor list.
        alex = read_json("story/alex_profile.json")["person"]
        run("""INSERT INTO relationships(id, kind, name_enc, email_enc, email_idx, phone_enc, zip_enc, stage, source, owner_role,
               recurring_monthly_usd, also_volunteers, notes_enc) VALUES('D-ALEX', 'donor', ?,?,?,?,?, 'monthly donor', 'website volunteer form', 'CRO', 25, 1, ?)""",
            encrypt(alex["name"]), encrypt(alex["email"]), blind_index(alex["email"]), encrypt(alex["phone"]), encrypt(alex["zip"]),
            encrypt("Pronouns: they/them. Volunteers on editing."))

        # Businesses. Self-identified owner tags are not imported: qualification never uses identity.
        extra = [{**b, "public_signals": b["notes"]} for b in read_csv("fundraising/track2/prospects_extra.csv")]
        for b in read_csv("shared/businesses.csv") + extra:
            run("""INSERT INTO relationships(id, kind, display_name, email_enc, email_idx, phone_enc, org_type, city, neighborhood, stage, source,
                   owner_role, website, notes_enc) VALUES(?, 'business', ?,?,?,?,?,?,?,?,?, 'CRO', ?, ?)""",
                b["business_id"], b["name"], encrypt(b["public_email"]), blind_index(b["public_email"]), encrypt(b["public_phone"]),
                b.get("subtype") or b["kind"], b.get("city") or "Austin", b.get("neighborhood") or None, b["partner_status"], b["source"],
                b["website"], encrypt(b["public_signals"]))

        # Sponsors. Contact names and emails stay encrypted and never reach an impact view.
        for s in read_csv("shared/sponsors.csv"):
            run("""INSERT INTO relationships(id, kind, display_name, name_enc, email_enc, email_idx, org_type, stage, owner_role, tier, annual_usd,
                   renewal_date, notes_enc) VALUES(?, 'sponsor', ?,?,?,?,?,?,?,?,?,?,?)""",
                s["sponsor_id"], s["name"], encrypt(f"{s['contact_name']}, {s['contact_title']}"), encrypt(s["contact_email"]), blind_index(s["contact_email"]),
                s["sponsor_type"], s["status"], s["relationship_owner_role"], s["tier"], float(s["annual_amount_usd"]), s["renewal_date"],
                encrypt(f"Perks: {s['perks']}. Last contact {s['last_contact_date']}."))

        for g in read_csv("fundraising/gifts.csv"):
            run("INSERT INTO gifts(id, donor_id, date, amount, campaign, method, recurring, program_id, source) VALUES(?,?,?,?,?,?,?,?, 'core')",
                g["gift_id"], g["donor_id"], g["date"], float(g["amount_usd"]), g["campaign"], g["method"], 1 if g["recurring"] == "True" else 0, None)

        # Platform exports, row by row with their file line for the dedupe scorer.
        for r in read_csv("fundraising/track2/platform-exports/actblue_charities_export.csv"):
            run("""INSERT INTO platform_rows(platform, platform_id, file_line, at, amount, email_idx, designation, reference, recurring, payout_date, receipt_status)
                   VALUES('actblue',?,?,?,?,?,?,?,?,?,?)""", r["receipt_id"], r["_line"], r["date"], float(r["amount"]), blind_index(r["donor_email"]),
                r["designation"], r["reference_code"], r["recurring"], r["payout_date"], r["receipt_status"])
        for r in read_csv("fundraising/track2/platform-exports/betterunite_export.csv"):
            run("""INSERT INTO platform_rows(platform, platform_id, file_line, at, amount, email_idx, designation, reference, recurring, payout_date, receipt_status)
                   VALUES('betterunite',?,?,?,?,?,?,?,?,?,?)""", r["transaction_id"], r["_line"], r["created_at"], float(r["amount_usd"]), blind_index(r["email"]),
                r["fund"], r["campaign_page"], r["recurring"], None, "sent" if r["receipt_emailed"] == "Yes" else "not_emailed")

        for p in read_csv("shared/contact_preferences_history.csv"):
            run("INSERT INTO prefs_history VALUES(?,?,?,?,?,?,?,?,?,?,?)", p["change_id"], "D-ALEX" if p["entity_id"] == "P-ALEX" else p["entity_id"],
                blind_index(p["email"]), p["purpose"], p["old_status"], p["new_status"], p["channel"], p["effective_at"], ms(p["effective_at"]), p["source"], p["note"])
        for d in read_csv("fundraising/do_not_contact.csv"):
            run("INSERT INTO dnc VALUES(?,?,?,?,?)", d["entity_id"], blind_index(d["email"]), d["reason"], None, "do_not_contact.csv")

        # Messages: prospect notes, donor replies and Alex's emails, bodies encrypted.
        for n in read_jsonl("fundraising/track2/prospect_notes.jsonl"):
            run("INSERT INTO messages VALUES(?,?,?,?,?,?,?,?,?,?, 'prospect_note', ?)", n["note_id"], n["business_id"], n["at"], n["kind"],
                n["direction"], n["channel"], n["from_role"], None, encrypt(n["text"]), n["source_id"], ms(n["at"]))
        for r in read_jsonl("fundraising/track2/donor_replies.jsonl"):
            run("INSERT INTO messages VALUES(?,?,?,?,?,?,?,?,?,?, 'donor_reply', ?)", r["reply_id"], r["donor_id"], r["at"], r["kind"], "in",
                r["channel"], "donor", r["subject"], encrypt(r["body"]), r["linked_gift_id"], ms(r["at"]))
        alex_kind = {"giving_interest": "interest_in_more", "preference_change": "pause_appeals", "tax_summary_request": "tax_summary_request"}
        for e in read_jsonl("story/alex_timeline.jsonl"):
            direction = "in" if e["from"] == "alex" else "out" if e["from"] == "qwell" else "platform"
            run("INSERT INTO messages VALUES(?,?,?,?,?,?,?,?,?,?, 'alex', ?)", e["event_id"], "D-ALEX", e["at"], alex_kind.get(e["kind"], e["kind"]),
                direction, e.get("channel") or "email", e["from"], e.get("subject"), encrypt(e.get("body") or ""), None, ms(e["at"]))

        # Public sources stand in for web research during the event.
        for s in read_csv("fundraising/track2/public-sources/index.csv"):
            run("INSERT INTO sources VALUES(?,?,?,?,?,?,?,?,?,?,?,?)", s["source_id"], s["business_id"], s["source_type"], s["title"], s["published"],
                s["url"], s["decision_maker_role"], s["contact_route"], s["signal"], s["confidence"], s["notes"],
                read_text(f"fundraising/track2/public-sources/{s['source_id']}.md"))
        for c in read_csv("fundraising/track2/capacity_evidence.csv"):
            run("INSERT INTO capacity VALUES(?,?,?,?,?)", c["donor_id"], c["evidence_type"], c["detail"], c["date"], c["source"])
        for u in read_jsonl("fundraising/track2/program_updates.jsonl"):
            run("INSERT INTO program_updates VALUES(?,?,?,?,?,?,?,?)", u["update_id"], u["date"], u["program_id"], u["title"], u["body"],
                json.dumps(u["numbers_cited"]), u["status"], u["verified_by_role"])

        # Campaigns: the pack's calendar plus demo spend, sends and opens. Money raised comes from gift rows.
        by_campaign = {r["campaign"]: r for r in all_("SELECT campaign, COUNT(*) n, SUM(amount) usd FROM gifts GROUP BY campaign")}
        for c in read_csv("fundraising/track2/campaign_calendar.csv"):
            m = re.search(r"\$([\d,]+)", c["goal"])
            goal_usd = float(m.group(1).replace(",", "")) if m else None
            name = c["name"].lower()
            purpose = ("fundraising_appeals" if re.search(r"appeal|giving", name) and "thank" not in name else
                       "volunteer_asks" if re.search(r"volunteer|tester|recruit", name) else
                       "event_invites" if re.search(r"launch|event", name) else "program_updates")
            sends = round(between(180, 900)) if c["start"] <= "2026-12-14" else 0
            g = by_campaign.get(c["name"]) or {}
            run("INSERT INTO campaigns VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", c["campaign_id"], c["name"], c["start"], c["end"], c["goal"], goal_usd,
                c["audience"], c["channels"], c["story_angle"], c["owner_role"], c["status"], purpose, round2(between(25, 220)), sends,
                round(sends * between(0.32, 0.58)), g.get("n", 0), g.get("usd", 0))
        # Giving Tuesday 2026 ran before the calendar starts; add it so its real gifts have a home.
        gt = by_campaign.get("Giving Tuesday 2026") or {}
        run("INSERT INTO campaigns VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", "C00", "Giving Tuesday 2026", "2026-11-24", "2026-12-01",
            "$20,000 (sample goal)", 20000, "Donors who opted in to appeals", "email;social;text", "One day, one ask, one verified number.",
            "CMO", "complete", "fundraising_appeals", 140, 1240, 612, gt.get("n", 0), gt.get("usd", 0))

        # Events: pack headcount plus demo RSVPs, expenses and money raised.
        for e in read_csv("impact/events.csv"):
            head = int(e["headcount"])
            rsvps = round(head * between(1.12, 1.55))
            exp = {
                "venue": 0 if e["partner_place_id"] else round(between(60, 320)),
                "food": round(head * between(3, 7.5)),
                "printing": round(between(18, 75)),
                "supplies": round(between(40, 140)) if e["type"] == "volunteer day" else round(between(10, 45)),
            }
            per_head = {"community meetup": (2, 9), "partner pop-up": (4, 14), "research night": (0, 0)}.get(e["type"], (0, 4))
            raised = round(head * between(*per_head))
            inkind = len(e["sponsor_ids"].split(";")) * round(between(50, 180)) if e["sponsor_ids"] else 0
            run("INSERT INTO events VALUES(?,?,?,?,?,?,?,?,?,?,?,?)", e["event_id"], e["date"], e["type"], e["neighborhood"], head, int(e["volunteers"]),
                e["sponsor_ids"], rsvps, json.dumps(exp), sum(exp.values()), raised, inkind)

        # Program budget ledger (demo): monthly spend by category for each program.
        cats = {
            "P1": [("Venue and space", 120, 380), ("Food and supplies", 90, 300), ("Printing", 20, 80)],
            "P2": [("Survey incentives", 150, 520), ("Research software", 60, 120), ("Data protection review", 0, 250)],
            "P3": [("Partner onboarding", 80, 260), ("App hosting share", 90, 160), ("Printing", 10, 60)],
            "P4": [("Supplies and tools", 60, 260), ("Food for volunteers", 40, 180), ("Insurance share", 45, 45)],
            "P5": [("Navigator stipends", 400, 900), ("Resource directory upkeep", 40, 120), ("Phone and texting", 25, 60)],
        }
        for i in range(12):
            y, m = 2025 + (11 + i) // 12, (11 + i) % 12 + 1
            for pid, rows in cats.items():
                for cat, lo, hi in rows:
                    run("INSERT INTO ledger VALUES(?,?,?,?)", pid, f"{y}-{m:02d}", cat, round(between(lo, hi)))

        load_base()
        for d, (rec, ful) in (("2026-12-07", (12, 9)), ("2026-12-08", (8, 6))):
            run("INSERT INTO sponsor_view VALUES(?,?,?,?)", d, rec, ful, START)


def prime():
    """Run the deterministic agent steps so the app opens with real state."""
    from .agents.qualify import qualify_all
    from .agents.revenue import reconcile
    reconcile()
    qualify_all()


def main():
    seed()
    prime()
    c = lambda t: all_(f"SELECT COUNT(*) n FROM {t}")[0]["n"]
    print(f"Seeded: {c('relationships')} relationships, {c('gifts')} gifts, {c('messages')} messages, "
          f"{c('events')} events, {c('campaigns')} campaigns, {c('prospects')} prospects.")
    print("Personal fields are encrypted at rest (AES-256-GCM).")

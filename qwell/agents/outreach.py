"""Outreach to a qualified business: a three-step sequence, and their response when it comes in."""
from .. import clock
from ..clock import HttpError
from ..db import encrypt, next_id, run


def start_sequence(business_id):
    """An intro draft now and two follow-ups later. The follow-ups stop on their own when the business answers."""
    from .content import draft
    from .qualify import business_days
    from ..queries import log_activity
    d = draft(business_id, "intro", {})
    t = clock.today()
    log_activity(business_id, "Outreach started", "Three steps. Each waits for approval, and the sequence stops if they reply or opt out.", "claude")
    for n, days in ((2, 5), (3, 10)):
        run("INSERT INTO messages VALUES(?,?,?,?,?,?,?,?,?,?, 'follow_up', ?)", next_id("FUP"), business_id, clock.now(), "sequence", "internal", "task",
            "CRO", f"Outreach step {n} of 3: follow up if no reply", encrypt("Part of an outreach sequence. Stops when they reply, opt out or ask for terms."),
            business_days(t, days), clock.now_ms())
    return d


# Practice responses, written as the fictional business. They arrive as notes, and the qualification
# agent reads them exactly as it reads the pack's own notes.
RESPONSES = {
    "reply": ("reply", "Thanks for reaching out! We'd love to hear more. Could you send a short overview of how a partnership would work by Friday?"),
    "opt_out": ("opt_out", "Please stop contacting us. We're not interested right now."),
    "terms": ("request_for_terms", "Before we go further: what are your sponsorship terms, and is there pricing for an exclusive sponsor spot?"),
}


def log_response(business_id, kind):
    from .qualify import qualify_one
    if kind not in RESPONSES:
        raise HttpError(400, "Pick a reply, an opt-out or a request for terms.")
    k, text = RESPONSES[kind]
    run("INSERT INTO messages VALUES(?,?,?,?,?,?,?,?,?,?, 'prospect_note', ?)", next_id("SIM"), business_id, clock.now(), k, "in", "email",
        None, None, encrypt(text), None, clock.now_ms())
    out = qualify_one(business_id, use_llm=True)
    return {"verdict": out["verdict"], "next_action": out["next_action"], "their_message": text}

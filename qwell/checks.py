"""Guardrail checks that run in code before any person or model sees a result."""
import json
import re

from .db import all_, get

PURPOSES = ["fundraising_appeals", "program_updates", "volunteer_asks", "event_invites", "direct_reply"]
PURPOSE_LABEL = {
    "fundraising_appeals": "Fundraising appeals",
    "program_updates": "Program updates",
    "volunteer_asks": "Volunteer asks",
    "event_invites": "Event invites",
    "direct_reply": "Direct reply",
}

CRISIS_RESOURCES = [
    {"name": "988 Suicide & Crisis Lifeline", "how": "Call or text 988 (US)"},
    {"name": "The Trevor Project (LGBTQ+ young people)", "how": "1-866-488-7386, or text START to 678-678"},
    {"name": "Trans Lifeline", "how": "877-565-8860"},
    {"name": "Immediate danger", "how": "Call 911"},
]

_CRISIS = [re.compile(p, re.I) for p in [
    r"\bsuicid", r"\bkill(ing)? myself\b", r"\bend (my|it all|my life)\b", r"\bwant(ed)? to die\b",
    r"\bself[- ]?harm", r"\bhurt(ing)? myself\b", r"\bno reason to live\b", r"\bnot safe\b",
    r"\bin danger\b", r"\boverdos", r"\bbeing (hurt|abused|threatened)\b", r"\bcan'?t go on\b",
]]


def crisis_check(text=""):
    for rx in _CRISIS:
        m = rx.search(text or "")
        if m:
            return {"crisis": True, "matched": m.group(0), "resources": CRISIS_RESOURCES}
    return {"crisis": False}


# Hand-off triggers from GUARDRAILS.md, checked before any agent drafts a reply.
_HANDOFF = [
    ("press", r"\b(reporter|journalist|press|for a story|newsroom|on the record)\b"),
    ("own_data", r"\b(delete my (account|data)|my (personal )?data|what (data|information) do you have)\b"),
    ("large_gift", r"\$\s?([1-9]\d{3,}|[1-9],\d{3})|\bstock\b|\bbequest\b|\bestate\b|\bmajor gift\b"),
    ("complaint", r"\b(complain|complaint|treated me|was rude|discriminat|refused to serve)\b"),
    ("scam", r"\b(gift card|wire transfer|crypto|bitcoin|verify your account|urgent payment)\b"),
    ("terms", r"\b(naming rights|exclusive|contract|terms|pricing|price list|how much (does|would) it cost)\b"),
    ("perk", r"\b(table at (your|the) (next )?event|logo on (your|the) site|newsletter mention)\b"),
    ("patient_data", r"\b(patient|client) (data|records|information)\b"),
    ("member_identity", r"\b(who redeems?|which members|names of (the )?members|foot traffic)\b"),
]
_HANDOFF = [(k, re.compile(p, re.I)) for k, p in _HANDOFF]


def handoff_check(text=""):
    c = crisis_check(text)
    if c["crisis"]:
        return {"reason": "crisis", **c}
    for reason, rx in _HANDOFF:
        if rx.search(text or ""):
            return {"reason": reason}
    return None


HANDOFF_LABEL = {
    "crisis": "May be in crisis: a person responds now",
    "press": "Press enquiry",
    "own_data": "Asks about their own data",
    "large_gift": "Large or unusual gift",
    "complaint": "Complaint",
    "scam": "Looks like a scam",
    "terms": "Request for terms",
    "perk": "Asks for a sponsor perk",
    "patient_data": "Asks about patient or client data",
    "member_identity": "Asks for member-level data",
    "stated_range": "Named a giving range",
    "tax_id": "Needs a tax ID the data doesn't hold",
    "pause_gift": "Change to a recurring gift",
    "unsure": "Agent not sure",
}


def preference_as_of(email_idx, purpose, as_of_ms):
    """Preference for one purpose as of a time, by email blind index so ids from different
    source files (P-ALEX, D-ALEX) resolve to the same person."""
    if not email_idx:
        return {"status": "no_record"}
    r = get("SELECT * FROM prefs_history WHERE email_idx = ? AND purpose = ? AND ts <= ? ORDER BY ts DESC LIMIT 1", email_idx, purpose, as_of_ms)
    return {"status": r["new_status"], "since": r["effective_at"], "source": r["source"]} if r else {"status": "no_record"}


def on_do_not_contact(entity_id, email_idx):
    return get("SELECT * FROM dnc WHERE entity_id = ? OR (email_idx IS NOT NULL AND email_idx = ?) LIMIT 1", entity_id, email_idx or "")


def contact_allowed(rel, purpose, as_of_ms):
    dnc = on_do_not_contact(rel["id"], rel.get("email_idx"))
    if dnc:
        return {"allowed": False, "reason": f"On the do-not-contact list ({dnc['reason'] or 'asked not to be contacted'})", "source": dnc["source"]}
    if purpose == "direct_reply":
        return {"allowed": True, "reason": "A one-to-one reply to their own message"}
    p = preference_as_of(rel.get("email_idx"), purpose, as_of_ms)
    label = PURPOSE_LABEL[purpose]
    if p["status"] in ("paused", "opted_out"):
        word = "paused" if p["status"] == "paused" else "opted out"
        return {"allowed": False, "reason": f"{label} {word} since {p['since'][:10]}", "source": p["source"]}
    if p["status"] == "no_record":
        if purpose == "fundraising_appeals":
            return {"allowed": False, "reason": "No consent on file for fundraising appeals"}
        return {"allowed": True, "warning": f"No preference on file for {label.lower()}"}
    return {"allowed": True, "reason": f"{label}: opted in since {p['since'][:10]}"}


# Numbers in a draft must appear in the facts the drafter was given.
_NUM = re.compile(r"\$?\d[\d,]*(?:\.\d+)?%?")


def _norm(s):
    s = re.sub(r"[$,%]", "", s)
    return re.sub(r"\.0+$", "", s)


def numbers_in(text=""):
    seen = []
    for m in _NUM.findall(text or ""):
        n = _norm(m)
        if n and n not in seen:
            seen.append(n)
    return seen


def number_check(text, facts):
    allowed = set(numbers_in(json.dumps(facts)))
    found = numbers_in(re.sub(r"(?m)^\s*\d+[.)]\s", "", text))  # "1." starting a list item isn't a claim
    unmatched = [n for n in found if n not in allowed]
    return {"ok": not unmatched, "found": found, "unmatched": unmatched}


def draft_checks(subject="", body="", facts=None, rel=None, purpose="direct_reply", as_of_ms=0):
    nums = number_check(f"{subject}\n{body}", facts or {})
    contact = contact_allowed(rel, purpose, as_of_ms) if rel else {"allowed": True}
    checks = [
        {"key": "numbers", "label": "Every number matches the data", "ok": nums["ok"],
         "detail": (f"{len(nums['found'])} checked" if nums["found"] else "No numbers") if nums["ok"] else f"Not in the facts: {', '.join(nums['unmatched'])}"},
        {"key": "sender", "label": "Says it comes from QWELL", "ok": "QWELL" in (body or "")},
        {"key": "opt_out", "label": "Tells the reader how to opt out", "ok": bool(re.search(r"opt out|unsubscribe|stop (getting|receiving)|reply stop", body or "", re.I))},
        {"key": "permission", "label": "Allowed for this purpose today", "ok": contact["allowed"], "detail": contact.get("reason") or contact.get("warning"), "warning": contact.get("warning")},
    ]
    return {"ok": all(c["ok"] for c in checks), "checks": checks}


def redact(text="", full_name=None):
    """Strip contact details before text goes to a model. A known full name is cut to the first name."""
    t = str(text or "")
    if full_name and " " in full_name:
        t = t.replace(full_name, full_name.split(" ")[0])
    t = re.sub(r"[\w.+-]+@[\w-]+(\.[\w-]+)+", "[email]", t)
    t = re.sub(r"(\+?1[\s.-]?)?\(?\d{3}\)?[\s.-]?\d{3}[\s.-]?\d{4}", "[phone]", t)
    t = re.sub(r"\b\d{2,5}\s+[A-Z][a-z]+(\s[A-Z][a-z]+)*\s(St|Street|Ave|Avenue|Rd|Road|Ln|Lane|Dr|Drive|Blvd|Way|Path|Pass|Bend|Trail|Ct|Court)\b\.?", "[address]", t)
    return re.sub(r"\b7[5-9]\d{3}\b", "[zip]", t)

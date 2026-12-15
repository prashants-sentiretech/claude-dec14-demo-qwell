"""JSON API under /api plus the web page in web/. Standard library http.server, like the pack's mock API."""
import json
import mimetypes
import re
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from . import clock, impact
from . import queries as Q
from .agents.content import draft
from .agents.qualify import qualify_all, qualify_one
from .agents.research import provider
from .agents.revenue import plan, reconcile, triage_replies
from .chat import chat, draft_out
from .checks import CRISIS_RESOURCES, HANDOFF_LABEL, draft_checks
from .clock import HttpError
from .config import ROOT
from .db import all_, decrypt, encrypt, get, run
from .export import score
from .llm import Refusal, describe
from .outbox import deliver, mock_status, sync_mock_clock
from .seed import prime, seed
from . import speech

WEB = ROOT / "web"
ROUTES = []


def route(method, pattern):
    rx = re.compile("^" + re.sub(r":(\w+)", r"(?P<\1>[^/]+)", pattern) + "$")

    def deco(fn):
        ROUTES.append((method, rx, fn))
        return fn
    return deco


def _draft(did):
    d = get("SELECT * FROM drafts WHERE id = ?", did)
    return draft_out(d) if d else None


def _after_clock_move():
    qualify_all()
    triage_replies()


@route("GET", "/api/state")
def state(b, q, p):
    return {"clock": clock.now(), "start": clock.START, "end": clock.END, "jumps": clock.JUMPS,
            "llm": describe(), "voice": {"service": "elevenlabs" if speech.enabled() else "browser"}, "research": provider(), "mock": mock_status(), "cost": Q.cost_summary(),
            "counts": {"approvals": get("SELECT COUNT(*) n FROM drafts WHERE status IN ('pending','blocked')")["n"], "needs_person": len(Q.handoffs())}}


@route("POST", "/api/clock/advance")
def clock_advance(b, q, p):
    t = clock.advance(days=b.get("days"), hours=b.get("hours"), to=b.get("to"))
    sync_mock_clock(t)
    _after_clock_move()
    return {"clock": t}


@route("POST", "/api/reset")
def reset(b, q, p):
    seed()
    prime()
    sync_mock_clock(reset=True)
    return {"clock": clock.now()}


@route("GET", "/api/overview")
def overview(b, q, p):
    return {**Q.overview(), "brief": Q.brief(), "needs": Q.handoffs()[:8], "followups": plan(), "crisis_resources": CRISIS_RESOURCES,
            "journeys": Q.journeys(q.get("donor"), q.get("business"))}


@route("GET", "/api/search")
def search(b, q, p):
    return {"results": Q.relationships(q=q.get("q", ""), kind=q.get("kind") or None, limit=8)}


@route("GET", "/api/relationships")
def rels(b, q, p):
    return {"rows": Q.relationships(kind=q.get("kind"), q=q.get("q"), stage=q.get("stage"), limit=int(q.get("limit", 300)))}


@route("GET", "/api/relationships/:id")
def rel(b, q, p):
    r = Q.record(p["id"])
    if not r:
        raise HttpError(404, "Not found")
    return r


@route("GET", "/api/prospects")
def prospects(b, q, p):
    rows = []
    for x in all_("""SELECT p.*, r.display_name, r.city, r.neighborhood, r.org_type, r.stage FROM prospects p
                     JOIN relationships r ON r.id = p.business_id ORDER BY p.score DESC, r.display_name"""):
        rows.append({"id": x["business_id"], "name": x["display_name"], "city": x["city"], "neighborhood": x["neighborhood"], "org_type": x["org_type"],
                     "stage": x["stage"], "verdict": x["verdict"], "fit": x["score"], **json.loads(x["reasons_json"]),
                     "evidence": json.loads(x["evidence_json"]), "next_action": json.loads(x["next_action_json"]), "run_id": x["run_id"], "as_of": x["as_of"]})
    return {"research": provider(), "rows": rows}


@route("POST", "/api/prospects/run")
def prospects_run(b, q, p):
    env, _ = qualify_all()
    return env


@route("POST", "/api/prospects/:id/qualify")
def prospect_one(b, q, p):
    return qualify_one(p["id"], use_llm=True)


@route("GET", "/api/drafts")
def drafts(b, q, p):
    st = q.get("status")
    rows = all_(f"SELECT * FROM drafts {'WHERE status = ?' if st else ''} ORDER BY created_at DESC, id DESC", *([st] if st else []))
    return {"rows": [draft_out(d) for d in rows]}


@route("POST", "/api/drafts")
def drafts_new(b, q, p):
    d = draft(b.get("entity_id"), b.get("kind"), b.get("ctx") or {})
    return _draft(d["id"])


@route("PATCH", "/api/drafts/:id")
def drafts_edit(b, q, p):
    d = get("SELECT * FROM drafts WHERE id = ?", p["id"])
    if not d or d["status"] not in ("pending", "blocked"):
        raise HttpError(409, "Only open drafts can be edited.")
    rel_ = get("SELECT * FROM relationships WHERE id = ?", d["entity_id"])
    checks = draft_checks(b.get("subject", ""), b.get("body", ""), json.loads(d["facts_json"]), rel_, d["purpose"], clock.now_ms())
    if d["reason"] == "optout_confirm":
        from .agents.content import confirm_checks
        confirm_checks(checks)
    run("UPDATE drafts SET subject = ?, body_enc = ?, checks_json = ? WHERE id = ?", b.get("subject", ""), encrypt(b.get("body", "")), json.dumps(checks), p["id"])
    return _draft(p["id"])


@route("POST", "/api/drafts/:id/approve")
def drafts_approve(b, q, p):
    d = get("SELECT * FROM drafts WHERE id = ?", p["id"])
    if not d or d["status"] not in ("pending", "blocked"):
        raise HttpError(409, "This draft isn't waiting for approval.")
    rel_ = get("SELECT * FROM relationships WHERE id = ?", d["entity_id"])
    body = decrypt(d["body_enc"])
    # Re-check at approval time: the clock or a preference may have changed since drafting.
    checks = draft_checks(d["subject"], body, json.loads(d["facts_json"]), rel_, d["purpose"], clock.now_ms())
    if d["reason"] == "optout_confirm":
        from .agents.content import confirm_checks
        confirm_checks(checks)
    failed = {c["key"]: c for c in checks["checks"] if not c["ok"]}
    if "permission" in failed:
        raise HttpError(409, failed["permission"]["detail"])
    if "sender" in failed or "opt_out" in failed:
        raise HttpError(422, "Add the QWELL sender line and an opt-out line before approving.")
    if "numbers" in failed and not b.get("confirm_numbers"):
        raise HttpError(422, f"Check these numbers against the data first: {failed['numbers']['detail']}", "numbers")
    out = deliver(d["id"], decrypt(rel_["email_enc"]), d["channel"], d["purpose"], d["subject"], body, d.get("related_id"))
    if out["status"] == "error":
        detail = out["detail"]
        raise HttpError(502, f"The test outbox refused it ({detail.get('error')}{': ' + ', '.join(detail['fields']) if detail.get('fields') else ''}). It stays in Approvals.")
    status = "suppressed" if out["status"] == "suppressed" else "approved"
    step = b.get("next_step") or {}
    if status == "approved" and (step.get("action") or "").strip() and step.get("due"):
        from .db import encrypt as _enc, next_id
        run("INSERT INTO messages VALUES(?,?,?,?,?,?,?,?,?,?, 'follow_up', ?)", next_id("FUP"), d["entity_id"], clock.now(), "follow_up", "internal", "task",
            step.get("owner_role") or "CRO", step["action"].strip()[:200], _enc(f"Set when approving: {d['subject']}"), step["due"], clock.now_ms())
    run("UPDATE drafts SET status = ?, decided_at = ?, decided_by = ?, outbox_json = ?, checks_json = ? WHERE id = ?",
        status, clock.now(), b.get("role") or "CEO", json.dumps(out), json.dumps(checks), d["id"])
    Q.log_activity(d["entity_id"], f"Message approved: {d['subject']}" if status == "approved" else f"Message held: {d['subject']}",
                   "Recorded in the outbox." if status == "approved" else "They've opted out of this kind of message, so it was held.", "person")
    return _draft(d["id"])


@route("POST", "/api/drafts/:id/reject")
def drafts_reject(b, q, p):
    run("UPDATE drafts SET status = 'rejected', decided_at = ?, decided_by = ?, outbox_json = ? WHERE id = ? AND status IN ('pending','blocked')",
        clock.now(), b.get("role") or "CEO", json.dumps({"reason": b.get("reason")}), p["id"])
    return _draft(p["id"])


@route("GET", "/api/handoffs")
def handoffs(b, q, p):
    return {"rows": Q.handoffs(), "labels": HANDOFF_LABEL, "crisis_resources": CRISIS_RESOURCES}


@route("GET", "/api/handoffs/:id/prep")
def handoff_prep(b, q, p):
    from .agents.decide import prep
    return prep(p["id"], refresh=q.get("refresh") == "1")


@route("POST", "/api/handoffs/:id/decide")
def handoff_decide(b, q, p):
    """The director picks an option; the content agent drafts the reply for approval and the hand-off closes."""
    from .agents.decide import prep
    pr = prep(p["id"])
    opt = next((o for o in pr["options"] if o["label"] == b.get("label")), None)
    if not opt:
        raise HttpError(400, "Pick one of the options.")
    run("UPDATE handoffs SET status = 'resolved', decision = ? WHERE id = ?", opt["label"], p["id"])
    Q.log_activity(pr["entity_id"], f"Decision: {opt['label']}", opt.get("what_happens", ""), "person")
    if pr.get("route_only") or b.get("reply_myself"):
        # The director answers personally: record the decision as their own follow-up, no draft.
        from .agents.qualify import business_days
        from .db import encrypt as _enc, next_id
        h = get("SELECT * FROM handoffs WHERE id = ?", p["id"])
        due = business_days(clock.today(), 2)
        run("INSERT INTO messages VALUES(?,?,?,?,?,?,?,?,?,?, 'follow_up', ?)", next_id("FUP"), pr["entity_id"], clock.now(), "follow_up", "internal", "task",
            h["to_role"], opt["label"][:200], _enc(f"Decided: {opt['label']}. {opt.get('what_happens', '')}"), due, clock.now_ms())
        return {"ok": True, "follow_up": {"action": opt["label"], "owner": h["to_role"], "due": due}}
    d = draft(pr["entity_id"], "decision_reply", {"label": opt["label"], "gist": opt["reply_gist"], "prep": pr, "message_id": get("SELECT source_ref FROM handoffs WHERE id = ?", p["id"])["source_ref"]})
    return _draft(d["id"])


@route("GET", "/api/drafts/:id/next")
def draft_next(b, q, p):
    from .agents.nextsteps import suggest
    return {"actions": suggest(p["id"], refresh=q.get("refresh") == "1")}


@route("POST", "/api/drafts/:id/act")
def draft_act(b, q, p):
    from .agents.nextsteps import act
    out = act(p["id"], b.get("index", -1))
    if out["type"] == "redraft":
        out["draft"] = _draft(out["draft_id"])
    return out


@route("POST", "/api/handoffs/:id/resolve")
def handoff_resolve(b, q, p):
    run("UPDATE handoffs SET status = 'resolved', summary = summary || ? WHERE id = ?", f" Resolved: {b['note']}" if b.get("note") else " Resolved.", p["id"])
    return {"ok": True}


@route("GET", "/api/campaigns")
def campaigns(b, q, p):
    return {"rows": Q.campaigns()}


@route("GET", "/api/campaigns/:id/audience")
def campaign_audience(b, q, p):
    return Q.campaign_audience(p["id"])


@route("GET", "/api/events")
def events(b, q, p):
    rows = Q.events()
    return {"rows": rows, "totals": Q.event_totals(rows)}


@route("GET", "/api/impact")
def impact_view(b, q, p):
    return impact.view(q.get("audience", "leadership"))


@route("POST", "/api/impact/live-drop")
def live_drop(b, q, p):
    return impact.ingest_live_drop()


@route("POST", "/api/impact/reset")
def impact_reset(b, q, p):
    return impact.reset_live_drop()


@route("GET", "/api/impact/sponsor")
def sponsor(b, q, p):
    return impact.sponsor_view()


@route("POST", "/api/impact/sponsor")
def sponsor_add(b, q, p):
    return impact.sponsor_add(b.get("date"))


@route("POST", "/api/scorers/:kind")
def scorer(b, q, p):
    if p["kind"] not in ("dedupe", "survey"):
        raise HttpError(404, "Unknown scorer")
    return score(p["kind"])


@route("POST", "/api/revenue/reconcile")
def revenue_reconcile(b, q, p):
    return {"run": reconcile(), "score": score("dedupe")}


@route("GET", "/api/revenue/exports")
def revenue_exports(b, q, p):
    return {"rows": all_("""SELECT platform, platform_id, file_line, at, amount, designation, status, note, matched_gift, duplicate_of, receipt_status
                            FROM platform_rows WHERE status != 'matched' ORDER BY platform, file_line"""),
            "summary": all_("SELECT status, COUNT(*) n FROM platform_rows GROUP BY status")}


@route("GET", "/api/giving/:id")
def giving(b, q, p):
    t = Q.transparency(p["id"])
    if not t:
        raise HttpError(404, "Not a donor")
    return t


@route("GET", "/api/runs")
def runs(b, q, p):
    return {"rows": Q.runs(), "cost": Q.cost_summary()}


@route("GET", "/api/outbox")
def outbox(b, q, p):
    return {"rows": [{**o, "detail": json.loads(o["detail_json"])} for o in all_("SELECT * FROM outbox ORDER BY at DESC")]}


@route("GET", "/api/protection/:id")
def protection(b, q, p):
    """What encryption at rest looks like for one record: on disk, for staff, and for the model."""
    from .config import DB_PATH
    from .db import blind_index
    from .queries import mask_for_model
    from .checks import redact
    r = get("SELECT * FROM relationships WHERE id = ?", p["id"])
    if not r:
        raise HttpError(404, "Not found")
    cut = lambda v: (v[:44] + "…") if isinstance(v, str) and len(v) > 44 else v
    fields = [("name_enc", "Name"), ("email_enc", "Email"), ("phone_enc", "Phone"), ("zip_enc", "ZIP code"), ("notes_enc", "Notes")]
    m = get("SELECT id, body_enc FROM messages WHERE entity_id = ? AND body_enc IS NOT NULL AND body_enc != '' ORDER BY ts LIMIT 1", p["id"])
    rows = [{"field": label, "on_disk": cut(r[k]), "staff_see": decrypt(r[k]), "assistant_sees": None if k != "name_enc" else (decrypt(r[k]) or "").split(" ")[0] if r["kind"] == "donor" else decrypt(r[k])}
            for k, label in fields if r.get(k)]
    if m:
        text = decrypt(m["body_enc"])
        who = decrypt(r["name_enc"]) if r["kind"] == "donor" else None
        rows.append({"field": f"Message {m['id']}", "on_disk": cut(m["body_enc"]), "staff_see": text[:320], "assistant_sees": redact(text, who)[:320]})
    email = decrypt(r["email_enc"])
    from .db import encrypt
    return {
        "id": r["id"], "name": decrypt(r["name_enc"]) or r["display_name"], "rows": rows,
        "email_index": r["email_idx"], "same_email_twice": [cut(encrypt(email)), cut(encrypt(email))] if email else [],
        "index_matches": bool(email) and blind_index(email) == r["email_idx"],
        "method": [
            ("Cipher", "AES-256-GCM, with a fresh random 96-bit nonce for every value, so the same email encrypts differently each time."),
            ("Tamper check", "GCM's authentication tag: an altered value fails to open instead of showing wrong text."),
            ("Key", "QWELL_DATA_KEY in .env on this machine, never in the repo or the database. Two separate subkeys are derived from it (HKDF-SHA256): one encrypts, one builds the email index."),
            ("Finding people", "Emails are matched by an HMAC-SHA256 fingerprint, so the database can find a donor without storing the address in readable form."),
            ("Database file", str(DB_PATH.name) + " (SQLite). Gift amounts, dates and stages stay readable for reporting; anything that identifies a person is encrypted."),
        ],
    }


@route("POST", "/api/chat")
def chat_route(b, q, p):
    return chat(str(b.get("message") or ""), b.get("history") if isinstance(b.get("history"), list) else [], b.get("context") or None)


@route("GET", "/api/export/relationships.csv")
def export_csv(b, q, p):
    return ("raw", Q.export_relationships().encode("utf-8"), "text/csv; charset=utf-8")


@route("GET", "/api/relationships/:id/gifts.csv")
def gifts_csv(b, q, p):
    return ("raw", Q.export_gifts(p["id"]).encode("utf-8"), "text/csv; charset=utf-8")


@route("POST", "/api/relationships/:id/sequence")
def sequence(b, q, p):
    """A three-step outreach sequence for a qualified business: an intro draft now, two follow-ups later.
    The follow-ups stop on their own when the business replies, opts out or asks for terms."""
    from .agents.qualify import business_days
    from .db import encrypt as _enc, next_id
    d = draft(p["id"], "intro", {})
    t = clock.today()
    Q.log_activity(p["id"], "Outreach started", "Three steps. Each waits for approval, and the sequence stops if they reply or opt out.", "claude")
    for n, days in ((2, 5), (3, 10)):
        run("INSERT INTO messages VALUES(?,?,?,?,?,?,?,?,?,?, 'follow_up', ?)", next_id("FUP"), p["id"], clock.now(), "sequence", "internal", "task",
            "CRO", f"Outreach step {n} of 3: follow up if no reply", _enc("Part of an outreach sequence. Stops when they reply, opt out or ask for terms."),
            business_days(t, days), clock.now_ms())
    return _draft(d["id"])


# Practice responses to an outreach sequence, written as the fictional business. They arrive as notes,
# and the qualification agent reads them exactly as it reads the pack's own notes.
SIMULATED = {
    "reply": ("reply", "Thanks for reaching out! We'd love to hear more. Could you send a short overview of how a partnership would work by Friday?"),
    "opt_out": ("opt_out", "Please stop contacting us. We're not interested right now."),
    "terms": ("request_for_terms", "Before we go further: what are your sponsorship terms, and is there pricing for an exclusive sponsor spot?"),
}


@route("POST", "/api/relationships/:id/simulate")
def simulate(b, q, p):
    from .agents.qualify import qualify_one
    from .db import encrypt as _enc, next_id
    if b.get("kind") not in SIMULATED:
        raise HttpError(400, "Pick a reply, an opt-out or a request for terms.")
    kind, text = SIMULATED[b["kind"]]
    run("INSERT INTO messages VALUES(?,?,?,?,?,?,?,?,?,?, 'prospect_note', ?)", next_id("SIM"), p["id"], clock.now(), kind, "in", "email",
        None, None, _enc(text), None, clock.now_ms())
    out = qualify_one(p["id"], use_llm=True)
    return {"verdict": out["verdict"], "next_action": out["next_action"]}


@route("GET", "/api/usage")
def usage(b, q, p):
    return Q.usage_report()


@route("POST", "/api/tts")
def tts(b, q, p):
    return ("raw", speech.tts(b.get("text")), "audio/mpeg")


@route("POST", "/api/stt")
def stt(b, q, p):
    return speech.stt(b.get("audio"), b.get("mime") or "audio/webm", b.get("seconds"))


@route("POST", "/api/notes/:id/undo")
def note_undo(b, q, p):
    return Q.undo_note(p["id"], b.get("follow_up_id"))


@route("POST", "/api/relationships/:id/note")
def note_add(b, q, p):
    if not (b.get("text") or "").strip():
        raise HttpError(400, "Write the note first.")
    return Q.add_note(p["id"], b["text"], b.get("kind") or "note", b.get("follow_up_date"), b.get("follow_up_action"), by="staff")


class Handler(BaseHTTPRequestHandler):
    server_version = "QWELLHub/1.0"

    def log_message(self, fmt, *args):  # quiet: one line per API call, no request bodies
        if self.path.startswith("/api/"):
            super().log_message(fmt, *args)

    def _send(self, status, body, ctype="application/json"):
        data = body if isinstance(body, bytes) else json.dumps(body, default=str).encode()
        self.send_response(status)
        self.send_header("content-type", ctype)
        self.send_header("content-length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _static(self, path):
        f = (WEB / path.lstrip("/")).resolve()
        if not str(f).startswith(str(WEB.resolve())):
            return self._send(403, b"", "text/plain")
        if not f.is_file():
            f = WEB / "index.html"  # client-side routes
        ctype = mimetypes.guess_type(str(f))[0] or "application/octet-stream"
        self._send(200, f.read_bytes(), ctype + ("; charset=utf-8" if ctype.startswith("text/") or ctype.endswith("javascript") else ""))

    def _handle(self, method):
        url = urlparse(self.path)
        if not url.path.startswith("/api/"):
            return self._static(url.path) if method == "GET" else self._send(405, {"error": "Method not allowed"})
        for m, rx, fn in ROUTES:
            match = rx.match(url.path)
            if m == method and match:
                break
        else:
            return self._send(404, {"error": "Not found"})
        try:
            body = {}
            if method in ("POST", "PATCH"):
                n = int(self.headers.get("content-length") or 0)
                if url.path == "/api/stt":  # raw audio, not JSON
                    if n > 10_000_000:
                        raise HttpError(413, "Recording too long")
                    body = {"audio": self.rfile.read(n), "mime": self.headers.get("content-type", "audio/webm"), "seconds": self.headers.get("x-audio-seconds")}
                    n = 0
                if n > 1_000_000:
                    raise HttpError(413, "Body too large")
                if n:
                    try:
                        body = json.loads(self.rfile.read(n))
                    except ValueError:
                        raise HttpError(400, "Invalid JSON")
            query = {k: v[0] for k, v in parse_qs(url.query).items()}
            out = fn(body, query, match.groupdict())
            if isinstance(out, tuple) and out and out[0] == "raw":
                self._send(200, out[1], out[2])
            else:
                self._send(200, out)
        except HttpError as e:
            self._send(e.status, {"error": str(e), "code": e.code})
        except Refusal as e:
            self._send(422, {"error": str(e)})
        except Exception as e:
            traceback.print_exc()
            self._send(500, {"error": str(e)})

    def do_GET(self):
        self._handle("GET")

    def do_POST(self):
        self._handle("POST")

    def do_PATCH(self):
        self._handle("PATCH")


def serve(port=5174):
    # Local tool: listen on loopback only.
    httpd = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    print(f"QWELL Hub on http://127.0.0.1:{port}")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass

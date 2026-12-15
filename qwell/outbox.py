"""Approved drafts go to the pack's mock outbox, which records and never sends. If the mock
isn't running, the draft is recorded locally with the same status."""
import json
import os
import re
import urllib.error
import urllib.request

from .clock import now
from .db import next_id, run

MOCK = os.environ.get("MOCK_API_URL") or "http://127.0.0.1:8787"


def _mock(method, path, body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(MOCK + path, data=data, method=method, headers={"content-type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=2.5) as r:
            return r.status, _json(r.read())
    except urllib.error.HTTPError as e:
        return e.code, _json(e.read())


def _json(raw):
    try:
        return json.loads(raw.decode() or "{}")
    except ValueError:
        return {"raw": raw.decode(errors="replace")[:500]}


def mock_status():
    try:
        status, j = _mock("GET", "/clock")
        return {"up": status == 200, "clock": j.get("now"), "url": MOCK}
    except OSError:
        return {"up": False, "url": MOCK}


def sync_mock_clock(to=None, reset=False):
    """Keep the mock's clock in step so its preference checks agree with ours. Best effort."""
    try:
        if reset:
            _mock("POST", "/clock/reset")
            _mock("POST", "/outbox/reset")
        else:
            _mock("POST", "/clock/advance", {"to": to})
    except OSError:
        pass


def deliver(draft_id, to, channel, purpose, subject, body, related_id=None):
    oid = next_id("OUT")
    payload = {"to": to, "channel": channel, "purpose": purpose, "body": body}
    if channel == "email":
        payload["subject"] = subject
    if related_id:
        payload["related_id"] = related_id
    try:
        status_code, j = _mock("POST", "/outbox", payload)
        if status_code == 409:
            status, detail = "suppressed", {"via": "mock_api", **j}
        elif 200 <= status_code < 300:
            status, detail = "recorded_not_sent", {"via": "mock_api", **j}
        else:
            status, detail = "error", {"via": "mock_api", "http": status_code, **j}
    except OSError:
        status, detail = "recorded_not_sent", {"via": "local", "note": "Mock API not running; recorded locally. Nothing was sent."}
    # Keep addresses out of the unencrypted log; the draft links back to the record.
    detail = json.loads(re.sub(r"[\w.+-]+@[\w-]+(\.[\w-]+)+", "[address]", json.dumps(detail)))
    run("INSERT INTO outbox(id, at, draft_id, to_ref, channel, purpose, status, detail_json) VALUES(?,?,?,?,?,?,?,?)",
        oid, now(), draft_id, "[address on file]", channel, purpose, status, json.dumps(detail))
    return {"id": oid, "status": status, "detail": detail}

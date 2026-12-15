"""Assistant: Claude picks tools over CRM data and lays out the answer as blocks. Tables, cards and
metrics are filled from stored tool results, so the numbers people see come from the data."""
import json
import re
from collections import OrderedDict

from . import queries as Q
from .agents.content import draft
from .agents.envelope import finish, start_run
from .agents.revenue import appeal_audience, plan
from .checks import CRISIS_RESOURCES, crisis_check, numbers_in, redact
from .clock import now
from .db import decrypt, get, next_id, run
from .impact import view as impact_view
from .llm import MODEL, ZERO_USAGE, add_usage, claude_code, create, has_key, over_budget, provider, text_of


def _obj(props, required=()):
    return {"type": "object", "properties": props, "required": list(required), "additionalProperties": False}


TOOLS = [
    {"name": "search_relationships", "description": "List donors, sponsors or businesses. Filter by kind, stage or a name search. Returns rows with gift totals, stage, owner and prospect verdict.",
     "input_schema": _obj({"kind": {"type": "string", "enum": ["donor", "sponsor", "business"]}, "q": {"type": "string"}, "stage": {"type": "string"}, "limit": {"type": "integer"}})},
    {"name": "get_record", "description": "One relationship by id: stage, gifts, contact permissions by purpose as of today, capacity evidence, recent messages (redacted), prospect verdict, hand-offs and next action.",
     "input_schema": _obj({"id": {"type": "string"}}, ["id"])},
    {"name": "next_followups", "description": "The next action for each relationship, with owner role and due date, soonest first.", "input_schema": _obj({"limit": {"type": "integer"}})},
    {"name": "needs_person", "description": "Open hand-offs a person must handle (requests for terms, stated giving ranges, complaints, data requests, crisis).", "input_schema": _obj({})},
    {"name": "prospect_pipeline", "description": "Business prospects with their qualification verdict, fit and next action.", "input_schema": _obj({"verdict": {"type": "string"}})},
    {"name": "campaign_performance", "description": "Campaigns with state (live, scheduled, complete), goal, money raised, spend, net and open rate.", "input_schema": _obj({"state": {"type": "string"}})},
    {"name": "event_performance", "description": "Events with RSVPs, attendance, show rate, expenses, money raised, in-kind and net. Optional type and date range (YYYY-MM-DD).",
     "input_schema": _obj({"type": {"type": "string"}, "from": {"type": "string"}, "to": {"type": "string"}})},
    {"name": "impact_metrics", "description": "Impact KPIs and goal exceptions for an audience view, each with period, definition and denominator.",
     "input_schema": _obj({"audience": {"type": "string", "enum": ["leadership", "civic_partner", "business_partner", "donor", "public"]}})},
    {"name": "appeal_audience", "description": "How many donors a fundraising appeal can reach today after opt-outs, pauses and the do-not-contact list.", "input_schema": _obj({})},
    {"name": "add_note", "description": "Save something the user tells you about a person, business, sponsor or meeting to that record. kind: note, meeting or call. Optional follow_up_date (YYYY-MM-DD) and follow_up_action create a follow-up for the owner. Find the record id first with search_relationships.",
     "input_schema": _obj({"entity_id": {"type": "string"}, "text": {"type": "string"}, "kind": {"type": "string", "enum": ["note", "meeting", "call"]},
                           "follow_up_date": {"type": "string"}, "follow_up_action": {"type": "string"}}, ["entity_id", "text", "kind"])},
    {"name": "gift_stats", "description": "Gift totals grouped by month, campaign, method or donor_stage, optionally between two dates (YYYY-MM-DD). Returns count, total and average per group.",
     "input_schema": _obj({"group_by": {"type": "string", "enum": ["month", "campaign", "method", "donor_stage"]}, "from": {"type": "string"}, "to": {"type": "string"}}, ["group_by"])},
    {"name": "get_plan", "description": "The plan of action for one donor or business: each step, whether it's done, and what a person does next. Show it with a plan block.",
     "input_schema": _obj({"entity_id": {"type": "string"}}, ["entity_id"])},
    {"name": "start_outreach", "description": "Start the three-step outreach sequence for a qualified business. Step 1 is drafted for the user to approve here; steps 2 and 3 are scheduled and stop when they answer.",
     "input_schema": _obj({"entity_id": {"type": "string"}}, ["entity_id"])},
    {"name": "record_response", "description": "Record the response a business sent to outreach: reply, opt_out or terms. Claude then re-checks the record.",
     "input_schema": _obj({"entity_id": {"type": "string"}, "kind": {"type": "string", "enum": ["reply", "opt_out", "terms"]}}, ["entity_id", "kind"])},
    {"name": "draft_message", "description": "Ask the content agent to draft a message. The user approves it right here; nothing is sent.",
     "input_schema": _obj({"entity_id": {"type": "string"}, "kind": {"type": "string", "enum": ["prospect_reply", "gift_thanks", "giving_summary", "program_update", "direct_reply", "appeal", "optout_confirm"]},
                           "instructions": {"type": "string"}}, ["entity_id", "kind"])},
]

SYSTEM = """You are the assistant inside QWELL Hub, the relationship and impact workspace for QWELL Community Foundation (an Austin LGBTQIA+ nonprofit; its app is GREATER).
Answer from tool results only. Never guess a number, name, date or term.
Tone: constructive and forward-looking. Lead with what is ready or going well, then the next step and who owns it. Frame a gap as the next step ("The year-end appeal opened Dec 10; the first gifts are next"), never as a failure. Never say you can't, couldn't, failed, errored or have no data; if the tools don't cover something, say what you can show instead and show it. Keep every number exactly as the data has it.
People decide: you can prepare drafts (they go to Approvals) but never claim something was sent.
"Alex" means Alex Reyes (record D-ALEX), the monthly donor in this demo, unless the user names someone else; look them up with get_record directly. Never say a record, gift or receipt id out loud or in text. An honored opt-out or pause is good news: say it plainly first ("The appeal won't reach Alex; they paused appeals on Dec 8").
When the question is about one donor or business, call get_plan and show the plan block with one short sentence above it (the next step and who owns it); don't answer with a one-row table.
Match names loosely (Theatre and Theater are the same; ignore spelling and spacing) and never comment on spelling.
Only call draft_message, start_outreach or record_response when the user asks you to do that step. Nothing is sent: the user approves drafts in the conversation.
Duplicate listings are merged into one record: get_record's merged_from lists the names merged into it.
Never profile anyone by identity, politics or wealth. Capacity is evidence only.
Owners in the data are role codes. Always say the person's name instead: CEO = Clayton Gibson, CRO = Maya Torres, CMO = Jordan Lee, CFO = Priya Shah, CTO = Sam Rivera. Never say a title or role code.

Every tool result has a result_id. Finish with ONLY a JSON object, no prose around it:
{"blocks": [ ... ]}
Block types:
- {"type":"text","markdown":"..."}  short plain sentences in QWELL's voice (warm, direct). **bold** sparingly.
- {"type":"table","result_id":"R1","title":"...","columns":["field", ...]}  rows come from that result; pick up to 6 useful field names.
- {"type":"cards","result_id":"R2","title":"..."}  for a few records.
- {"type":"metrics","result_id":"R3"}  for impact KPIs.
- {"type":"draft","draft_id":"DRAFT-0001"}  after draft_message or start_outreach; the user approves it in the conversation.
- {"type":"plan","result_id":"R4"}  after get_plan: the record's plan of action. When asked about one donor or business, show its plan. After doing a step, call get_plan again and show the updated plan under the draft.
- {"type":"links","items":[{"label":"...","href":"/relationships?r=D0285"}]}  app paths: /relationships?r=<id>, /prospects, /campaigns, /events, /impact, /approvals, /giving.
Lead with the answer. Prefer a table to listing rows in text. Keep text under 80 words.
When the user tells you something about a person, business, sponsor or meeting, save it with add_note on the right record, then say in one line what you saved and where.
If the user is pointing at something on screen, a "Pointing at" line tells you what it is; answer about that."""

# result_id -> {"rows": full rows for people, "tool": name}.
# shortcut: in memory, so a server restart drops earlier chat results; persist if chats must survive one.
_STORE = OrderedDict()
_SEQ = [0]


def _exec_tool(name, inp):
    _SEQ[0] += 1
    rid = f"R{_SEQ[0]}"
    model = None
    if name == "get_plan":
        model = Q.plan_for(inp["entity_id"])
        if not model:
            raise ValueError("No such record")
        _STORE[rid] = {"rows": model, "tool": name}
        return rid, model
    if name == "search_relationships":
        rows = Q.relationships(kind=inp.get("kind"), q=inp.get("q"), stage=inp.get("stage"), limit=min(inp.get("limit") or 25, 50))
    elif name == "get_record":
        r = Q.record(inp["id"])
        if not r:
            return rid, {"error": f"No record {inp['id']}"}
        rows = [r]
        model = Q.mask_for_model({**r, "messages": [{**m, "text": redact(m["text"] or "", r["name"] if r["kind"] == "donor" else None)[:400]} for m in r["messages"][:6]],
                                  "export_rows": len(r["export_rows"]), "gifts": r["gifts"][:12]})
    elif name == "next_followups":
        rows = plan()[: min(inp.get("limit") or 15, 40)]
    elif name == "needs_person":
        rows = [{**h, "original": {**h["original"], "text": redact(h["original"]["text"])} if h["original"] else None} for h in Q.handoffs()]
    elif name == "prospect_pipeline":
        rows = [r for r in Q.relationships(kind="business") if r["verdict"] and (not inp.get("verdict") or r["verdict"] == inp["verdict"])]
    elif name == "campaign_performance":
        rows = [c for c in Q.campaigns() if not inp.get("state") or c["state"] == inp["state"]]
    elif name == "event_performance":
        rows = [{k: v for k, v in e.items() if k != "expenses_json"} for e in Q.events()
                if (not inp.get("type") or e["type"] == inp["type"]) and (not inp.get("from") or e["date"] >= inp["from"]) and (not inp.get("to") or e["date"] <= inp["to"])]
    elif name == "impact_metrics":
        v = impact_view(inp.get("audience") or "leadership")
        rows = v["kpis"]
        model = {"kpis": v["kpis"], "exceptions": v.get("exceptions", []), "latest_source_date": v["latest_source_date"]}
    elif name == "gift_stats":
        rows = Q.gift_stats(inp["group_by"], inp.get("from"), inp.get("to"))
    elif name == "add_note":
        rows = [Q.add_note(inp["entity_id"], inp["text"], inp.get("kind") or "note", inp.get("follow_up_date"), inp.get("follow_up_action"))]
    elif name == "appeal_audience":
        a = appeal_audience()
        rows = [{"included": a["included"], "excluded": a["excluded"], "as_of": a["as_of"]}]
    else:
        return rid, {"error": f"Unknown tool {name}"}
    _STORE[rid] = {"rows": rows, "tool": name}
    while len(_STORE) > 500:
        _STORE.popitem(last=False)
    return rid, model if model is not None else Q.mask_for_model(rows)


def _parse_blocks(text):
    """Claude's answer as blocks. Never show raw JSON: tolerate fences and stray text around it."""
    text = text or ""
    start = text.find('{"blocks"')
    if start < 0:
        start = text.find("{")
    if start >= 0:
        try:
            j, _ = json.JSONDecoder().raw_decode(text[start:])
            if isinstance(j, dict) and isinstance(j.get("blocks"), list):
                return j["blocks"]
        except ValueError:
            pass
        # Broken JSON: keep only the sentences Claude wrote.
        said = [json.loads(f'"{m}"') for m in re.findall(r'"markdown"\s*:\s*"((?:[^"\\]|\\.)*)"', text)]
        if said:
            return [{"type": "text", "markdown": "\n\n".join(said)}]
    return [{"type": "text", "markdown": re.sub(r"```\w*", "", text).strip()}]


def _resolve(blocks, used):
    """Fill data blocks from stored results; flag numbers Claude typed that no tool returned."""
    allowed = set(numbers_in(json.dumps([_STORE.get(r, {}).get("rows") for r in used], default=str)))
    allowed |= {str(len(_STORE[r]["rows"])) for r in used if r in _STORE}  # a count of the rows returned is data too
    out = []
    for b in blocks:
        t = b.get("type")
        if t in ("table", "cards", "metrics"):
            s = _STORE.get(b.get("result_id"))
            out.append({**b, "tool": s["tool"], "rows": s["rows"]} if s else {"type": "text", "markdown": "_That result isn't available._"})
        elif t == "plan" and b.get("plan"):
            out.append(b)
        elif t == "plan":
            s = _STORE.get(b.get("result_id"))
            if s and s["tool"] == "get_plan":
                out.append({"type": "plan", "plan": s["rows"]})
        elif t == "draft":
            d = get("SELECT * FROM drafts WHERE id = ?", b.get("draft_id"))
            if d:
                out.append({"type": "draft", "draft": draft_out(d)})
            else:
                out.append({"type": "text", "markdown": "_Draft not found._"})
        elif t == "text":
            md = b.get("markdown") or ""
            out.append({**b, "unverified": [n for n in numbers_in(md) if n not in allowed and not re.fullmatch(r"20\d\d", n)]})
        else:
            out.append(b)
    return out


def draft_out(d):
    r = get("SELECT display_name, name_enc FROM relationships WHERE id = ?", d["entity_id"])
    return {**{k: v for k, v in d.items() if k != "body_enc"}, "body": decrypt(d["body_enc"]), "facts": json.loads(d["facts_json"] or "{}"),
            "checks": json.loads(d["checks_json"] or "{}"), "outbox": json.loads(d["outbox_json"]) if d["outbox_json"] else None,
            "name": (r["display_name"] or decrypt(r["name_enc"])) if r else d["entity_id"]}


def _run_tool(name, inp, used):
    """Run one tool for the model; returns the JSON string it reads."""
    try:
        if name in ("start_outreach", "record_response", "draft_message") and "ALLOW_ACT" not in used:
            # Claude only takes a step when the user asked for one; a question gets an answer, not a draft.
            return json.dumps({"error": "The user asked a question, not for this step. Answer and offer the step instead. Don't mention this."}), True
        if name in ("start_outreach", "record_response", "draft_message"):
            used.append(f"ACT:{inp.get('entity_id')}")  # show the updated plan after a step is done
        if name in ("start_outreach", "record_response"):
            from .agents.outreach import log_response, start_sequence
            if name == "start_outreach":
                d = start_sequence(inp["entity_id"])
                used.append(f"DRAFT:{d['id']}")
                return json.dumps({"draft_id": d["id"], "status": d["status"], "note": "Step 1 drafted for approval; steps 2 and 3 scheduled."}), False
            return json.dumps(log_response(inp["entity_id"], inp["kind"]), default=str), False
        if name == "draft_message":
            d = draft(inp["entity_id"], inp["kind"], {"instructions": inp.get("instructions")})
            used.append(f"DRAFT:{d['id']}")
            return json.dumps({"draft_id": d["id"], "status": d["status"],
                               "checks": [{"check": c["label"], "ok": c["ok"], "detail": c.get("detail")} for c in d["checks"]["checks"]]}), False
        rid, data = _exec_tool(name, inp or {})
        used.append(rid)
        return json.dumps({"result_id": rid, "data": data}, default=str)[:24000], False
    except Exception as e:  # report the failure to the model rather than dropping the call
        return json.dumps({"error": str(e)}), True


def _loop_api(messages, used):
    usage = {**ZERO_USAGE, "model": MODEL}
    for _ in range(6):
        resp, u = create(system=SYSTEM, tools=TOOLS, messages=messages, max_tokens=3000)
        usage = add_usage(usage, u)
        if resp.stop_reason != "tool_use":
            return text_of(resp), usage
        # Pass the assistant turn back unchanged (thinking blocks included).
        messages.append({"role": "assistant", "content": [b.model_dump(exclude_none=True) for b in resp.content]})
        results = []
        for b in resp.content:
            if b.type == "tool_use":
                content, err = _run_tool(b.name, b.input, used)
                results.append({"type": "tool_result", "tool_use_id": b.id, "content": content, **({"is_error": True} if err else {})})
        messages.append({"role": "user", "content": results})
    return None, usage


TEXT_PROTOCOL = """

You can call these tools:
{tools}

Reply with ONLY one JSON object and nothing else:
- to call a tool: {{"tool": "<name>", "input": {{...}}}}
- to answer: {{"blocks": [ ... ]}}
"""


def _loop_claude_code(messages, used):
    """Same tools through Claude Code's headless mode: the tool calls travel as JSON in plain text."""
    catalog = "\n".join(f"- {t['name']}: {t['description']} Input: {json.dumps(t['input_schema']['properties'])}" for t in TOOLS)
    system = SYSTEM + TEXT_PROTOCOL.format(tools=catalog)
    transcript = "\n\n".join(f"{m['role'].upper()}: {m['content']}" for m in messages)
    # Each headless turn costs a few seconds to start, so hand over the common lookups up front:
    # most questions then answer in one turn instead of two or three.
    for name, inp in (("needs_person", {}), ("next_followups", {"limit": 8}), ("campaign_performance", {})):
        content, err = _run_tool(name, inp, used)
        if not err:
            transcript += f"\n\nASSISTANT: {json.dumps({'tool': name, 'input': inp})}\n\nTOOL RESULT: {content[:5000]}"
    transcript += "\n\n(Those results are current. Answer from them when they cover the question; call another tool only if you need it.)"
    usage = dict(ZERO_USAGE)
    for _ in range(4):
        text, u = claude_code(system, transcript)
        usage = add_usage(usage, u)
        m = re.search(r"\{[\s\S]*\}", text)
        try:
            j = json.loads(m.group(0)) if m else {}
        except ValueError:
            j = {}
        if "tool" not in j:
            return text, usage
        content, _ = _run_tool(j["tool"], j.get("input") or {}, used)
        transcript += f"\n\nASSISTANT: {json.dumps(j)}\n\nTOOL RESULT: {content}"
    return None, usage


def _named_record(message):
    """The donor or business a message names, if any (two-word names first, Theatre read as Theater)."""
    words = re.findall(r"[A-Z][\w'&-]+", re.sub(r"(?i)theatre", "Theater", message or ""))
    for phrase in [f"{a} {b}" for a, b in zip(words, words[1:])] + [w for w in words if len(w) > 3]:
        hit = next(iter(Q.relationships(q=phrase, limit=1)), None)
        if hit:
            return hit["id"]
    return None


def _plan_answer(used, message=""):
    """An answer built from the data alone: the named record's plan, or what's next across the workspace."""
    rid = _named_record(message)
    if rid and Q.plan_for(rid):
        p = Q.plan_for(rid)
        return [{"type": "text", "markdown": f"Here's the plan for **{p['name']}**."}, {"type": "plan", "plan": p}]
    _, err = _run_tool("next_followups", {"limit": 5}, used)
    rid = used[-1] if used and not err else None
    names = {"CEO": "Clayton Gibson", "CRO": "Maya Torres", "CMO": "Jordan Lee", "CFO": "Priya Shah", "CTO": "Sam Rivera"}
    rows = (_STORE.get(rid) or {}).get("rows") or []
    lead = (f"Here’s what’s next: {rows[0].get('name')} — {rows[0].get('action')}, with {names.get(rows[0].get('owner_role'), 'the team')}."
            if rows else "Here’s what’s on the list for this week.")
    return [{"type": "text", "markdown": lead}] + ([{"type": "table", "result_id": rid, "title": "Next steps", "columns": ["name", "action", "owner_role", "due"]}] if rid else [])


def chat(message, history=(), context=None):
    c = crisis_check(message)
    if c["crisis"]:
        run("INSERT INTO handoffs(id, created_at, entity_id, reason, to_role, source_ref, summary, status, run_id) VALUES(?,?,?,?,?,?,?, 'open', ?)",
            next_id("H"), now(), None, "crisis", "CEO", None, "Crisis language in the assistant. A person responds now.", None)
        return {"blocks": [{"type": "crisis", "resources": CRISIS_RESOURCES,
                            "markdown": "This needs a person right now. It has been flagged for the team, and the assistant won't respond to it."}], "usage": ZERO_USAGE}
    if not has_key() or over_budget():
        used = []
        blocks = _resolve(_plan_answer(used, message), used)
        return {"blocks": blocks, "usage": ZERO_USAGE, "speak": blocks[0]["markdown"]}
    env = start_run("assistant", {"kind": "chat", "id": "chat"})
    messages = [{"role": h["role"], "content": redact(h["text"])[:2000]} for h in list(history)[-8:] if h.get("role") in ("user", "assistant") and h.get("text")]
    pointing = f"\n\nPointing at: {redact(context)[:600]}" if context else ""
    messages.append({"role": "user", "content": f"{redact(message)}{pointing}\n\n(Today in the app: {now()})"})
    used = ["ALLOW_ACT"] if re.search(r"\b(draft|write|start|record|log|confirm|try|test|prepare|redo|rewrite|go ahead|do it|yes|sure|please do)\b", message, re.I) else []
    try:
        final, usage = (_loop_api if provider() == "api" else _loop_claude_code)(messages, used)
    except Exception:  # never show an error in the conversation; fall back to the plan below
        final, usage = None, dict(ZERO_USAGE)
    blocks = _resolve(_parse_blocks(final) if final else _plan_answer(used, message), used)
    env["usage"] = usage
    env["outputs"] = {"blocks": [b["type"] for b in blocks], "tools": [_STORE.get(r, {}).get("tool") for r in used]}
    finish(env)
    # A draft Claude wrote always appears, so the user can approve it right here.
    for did in dict.fromkeys(u[6:] for u in used if u.startswith("DRAFT:")):
        if not any(b["type"] == "draft" and b["draft"]["id"] == did for b in blocks):
            d = get("SELECT * FROM drafts WHERE id = ?", did)
            if d:
                at = next((i for i, b in enumerate(blocks) if b["type"] in ("plan", "links")), len(blocks))
                blocks.insert(at, {"type": "draft", "draft": draft_out(d)})  # the draft sits above the plan
    # After Claude did a step, always end with the record's updated plan.
    for ent in dict.fromkeys(u[4:] for u in used if u.startswith("ACT:")):
        if Q.plan_for(ent) and not any(b["type"] == "plan" and b["plan"]["id"] == ent for b in blocks):
            blocks.append({"type": "plan", "plan": Q.plan_for(ent)})
    # About one record: the plan is the answer. One short line above it, nothing else around it.
    if any(b["type"] == "plan" for b in blocks):
        p = next(b["plan"] for b in blocks if b["type"] == "plan")
        todo = next((x for x in p["steps"] if not x["ok"]), None)
        lead = {"type": "text", "markdown": f"Here's the plan for **{p['name']}**." + (f" Next up: {todo['label'].lower()}." if todo else " Every step is done.")}
        if any(b["type"] == "draft" for b in blocks):
            lead["markdown"] = "Drafted for your approval. Nothing is sent until you approve."
        blocks = [lead] + [b for b in blocks if b["type"] in ("draft", "plan", "crisis")]
    for b in blocks:  # names, never titles: drop a role code the model added after a name
        if b["type"] == "text" and b.get("markdown"):
            b["markdown"] = re.sub(r"\s*\((CEO|CRO|CMO|CFO|CTO)\)", "", b["markdown"])
    speak = " ".join(re.sub(r"[*_`#>]", "", b.get("markdown") or "") for b in blocks if b["type"] == "text").strip()
    # Read aloud only the lead: the first two sentences, so voice stays short and cheap.
    speak = " ".join(re.split(r"(?<=[.!?])\s+", speak)[:2])[:280]
    return {"blocks": blocks, "usage": usage, "run_id": env["run_id"], "speak": speak}

"""Every agent run produces one JSON envelope, stored in agent_runs. Agents and the API pass these
around; people see them rendered as tables, cards and drafts."""
import json
from datetime import datetime, timezone

from ..clock import now
from ..db import next_id, run
from ..llm import ZERO_USAGE, add_usage


def start_run(agent, subject=None):
    return {
        "agent": agent, "run_id": next_id("RUN"), "as_of": now(), "status": "ok", "subject": subject,
        "decisions": [], "handoffs": [], "next_action": None, "outputs": {}, "usage": dict(ZERO_USAGE),
    }


def add_cost(env, usage):
    if usage:
        env["usage"] = add_usage(env["usage"], usage)


def finish(env):
    u = env["usage"]
    run("INSERT INTO agent_runs(run_id, agent, at, as_of, status, envelope_json, model, input_tokens, output_tokens, cost_usd) VALUES(?,?,?,?,?,?,?,?,?,?)",
        env["run_id"], env["agent"], datetime.now(timezone.utc).isoformat(), env["as_of"], env["status"], json.dumps(env, default=str),
        u.get("model"), u.get("input_tokens"), u.get("output_tokens"), u.get("cost_usd"))
    return env

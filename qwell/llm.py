"""The only place that calls Claude. Records tokens and cost for every call.

Two ways to reach Claude, picked by QWELL_LLM:
- "api": the Anthropic API with ANTHROPIC_API_KEY. What QWELL should run day to day.
- "claude-code": Claude Code's headless mode (`claude -p`) on this machine, signed in as whoever
  runs the demo. Handy for a local demo with no API key; not a hosted service.
- unset: "api" when a key is set, else "claude-code" when the `claude` command exists, else off.
Off means templates for drafts and no assistant; everything else works.
"""
import json
import os
import shutil
import subprocess
import tempfile

MODEL = os.environ.get("QWELL_MODEL") or "claude-haiku-5-5"
CC_MODEL = os.environ.get("QWELL_CC_MODEL") or "haiku"
# USD per million tokens (input, output). Haiku 5.5 rates apply to prompts up to 100K tokens.
PRICES = {"claude-haiku-5-5": (0.10, 0.50), "claude-sonnet-5-5": (2.0, 10.0), "claude-opus-5-5": (4.0, 20.0)}
ZERO_USAGE = {"model": None, "input_tokens": 0, "output_tokens": 0, "cost_usd": 0}

_client = None

# Spending guard: once today's Claude spend reaches the cap, drafts fall back to templates and the
# assistant pauses until tomorrow. Change it in .env.
DAILY_CAP_USD = float(os.environ.get("QWELL_DAILY_BUDGET_USD") or 2.0)


def log_usage(service, feature, units_in, units_out, cost_usd, cached=False):
    from datetime import datetime
    from .db import run
    now_ = datetime.now().astimezone()
    run("INSERT INTO usage_log(at, day, service, feature, units_in, units_out, cost_usd, cached) VALUES(?,?,?,?,?,?,?,?)",
        now_.isoformat(timespec="seconds"), now_.date().isoformat(), service, feature, int(units_in or 0), int(units_out or 0), float(cost_usd or 0), 1 if cached else 0)


def spent_today(service="claude"):
    from datetime import date
    from .db import get
    r = get("SELECT COALESCE(SUM(cost_usd), 0) c FROM usage_log WHERE service = ? AND day = ?", service, date.today().isoformat())
    return r["c"] if r else 0


def over_budget():
    return spent_today("claude") >= DAILY_CAP_USD


def provider():
    choice = (os.environ.get("QWELL_LLM") or "").strip().lower()
    if choice in ("api", "claude-code", "off"):
        return choice
    if os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN"):
        return "api"
    return "claude-code" if shutil.which("claude") else "off"


def has_key():
    """True when some route to Claude is available."""
    return provider() != "off"


def describe():
    p = provider()
    return {"ready": p != "off", "provider": p, "model": MODEL if p == "api" else f"{CC_MODEL} via Claude Code" if p == "claude-code" else None}


def _anthropic():
    global _client
    if _client is None:
        import anthropic
        _client = anthropic.Anthropic()
    return _client


def usage_of(resp, model=MODEL):
    u = resp.usage
    inp = (u.input_tokens or 0) + (getattr(u, "cache_read_input_tokens", 0) or 0) + (getattr(u, "cache_creation_input_tokens", 0) or 0)
    out = u.output_tokens or 0
    pi, po = PRICES.get(model, PRICES["claude-haiku-5-5"])
    return {"model": model, "input_tokens": inp, "output_tokens": out, "cost_usd": round((inp * pi + out * po) / 1e6, 6)}


def add_usage(a, b):
    return {
        "model": b.get("model") or a.get("model"),
        "input_tokens": (a.get("input_tokens") or 0) + (b.get("input_tokens") or 0),
        "output_tokens": (a.get("output_tokens") or 0) + (b.get("output_tokens") or 0),
        "cost_usd": round((a.get("cost_usd") or 0) + (b.get("cost_usd") or 0), 6),
    }


class Refusal(Exception):
    status = 422


def create(feature="Assistant", **params):
    """Messages API call (provider "api" only): used by the assistant's tool loop."""
    params.setdefault("model", MODEL)
    params.setdefault("max_tokens", 4000)
    params.setdefault("output_config", {"effort": "low"})
    resp = _anthropic().messages.create(**params)
    if resp.stop_reason == "refusal":
        raise Refusal("The model declined this request. A person should handle it.")
    u = usage_of(resp)
    log_usage("claude", feature, u["input_tokens"], u["output_tokens"], u["cost_usd"])
    return resp, u


def text_of(resp):
    return "".join(b.text for b in resp.content if b.type == "text").strip()


def claude_code(system, prompt, timeout=180, feature="Assistant"):
    """One headless Claude Code turn with no tools, no MCP servers and no project settings."""
    cmd = ["claude", "-p", "--output-format", "json", "--model", CC_MODEL, "--system-prompt", system,
           "--tools", "", "--no-session-persistence", "--strict-mcp-config", "--setting-sources", ""]
    r = subprocess.run(cmd, input=prompt, capture_output=True, text=True, timeout=timeout, cwd=tempfile.gettempdir())
    try:
        j = json.loads(r.stdout)
    except ValueError:
        raise RuntimeError(f"Claude Code didn't answer: {(r.stderr or r.stdout).strip()[:300]}")
    if j.get("is_error") or r.returncode != 0:
        raise RuntimeError(f"Claude Code error: {str(j.get('result') or r.stderr)[:300]}")
    u = j.get("usage") or {}
    model = next(iter(j.get("modelUsage") or {}), CC_MODEL)
    usage = {"model": model,
             "input_tokens": (u.get("input_tokens") or 0) + (u.get("cache_read_input_tokens") or 0) + (u.get("cache_creation_input_tokens") or 0),
             "output_tokens": u.get("output_tokens") or 0, "cost_usd": round(j.get("total_cost_usd") or 0, 6)}
    log_usage("claude", feature, usage["input_tokens"], usage["output_tokens"], usage["cost_usd"])
    return (j.get("result") or "").strip(), usage


def write(system, prompt, max_tokens=1500, feature="Drafts"):
    """One-shot prose. Returns None when no route to Claude is available, or today's budget is spent,
    so callers use their template."""
    p = provider()
    if p != "off" and over_budget():
        return None
    if p == "api":
        resp, usage = create(feature=feature, system=system, max_tokens=max_tokens, messages=[{"role": "user", "content": prompt}])
        return {"text": text_of(resp), "usage": usage}
    if p == "claude-code":
        text, usage = claude_code(system, prompt, feature=feature)
        return {"text": text, "usage": usage}
    return None

# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

QWELL Hub is a relationship CRM, agent workflow and impact dashboard for QWELL Community Foundation, built for Tracks 2 and 3 of the QWELL × Claude Code Impact Lab. `HANDOFF.md` is the full brief: journeys, agents, rules and build order. Read it before planning any change.

The app reads the starter pack in `$QWELL_PACK_DIR` (default `../claudeimpactlabATX`). The pack's `GUARDRAILS.md` applies here, and its rules win over any request.

## Commands

```
pip install -r requirements.txt   # anthropic, cryptography (Python 3.9+)
python app.py setup               # writes .env with a fresh QWELL_DATA_KEY if missing
python app.py seed                # rebuilds data/qwell.db from the pack plus seeded demo data
python app.py                     # serves http://127.0.0.1:5174 (seeds first if the database is empty)
python app.py check               # 25 self-checks on a throwaway database; exit 0 = all pass
python app.py score               # runs the pack's dedupe and disclosure scorers on our exports
python ../claudeimpactlabATX/mock-api/server.py   # optional: the outbox on :8787
```

There is no build step. Edit `web/` and reload the browser; restart `python app.py` after editing `qwell/`.

## Architecture

- `qwell/server.py` is a standard-library `ThreadingHTTPServer` (the same style as the pack's mock API). Routes are registered with `@route(method, "/api/path/:param")` and receive `(body, query, params)`. Everything else is served from `web/`.
- `qwell/db.py` holds one shared `sqlite3` connection guarded by `LOCK`. Personal fields are stored with `encrypt()` (AES-256-GCM, `enc:` prefix) and read with `decrypt()`; emails are matched with `blind_index()`. Never write a personal field raw. A database made with a different key fails with `InvalidTag`: reseed.
- `qwell/clock.py` holds scenario time. Anything time-dependent filters on `now()`, `now_ms()` or `today()`. Moving the clock re-runs qualification and reply triage.
- `qwell/agents/*.py` each return an envelope `{agent, run_id, as_of, status, subject, decisions, handoffs, next_action, outputs, usage}` and log it to `agent_runs`. Rules run in code first; Claude writes prose only.
- `qwell/llm.py` is the only module that calls Claude, through `QWELL_LLM`: `api` (Anthropic API key), `claude-code` (headless `claude -p`, for local demos) or `off` (templates). Unset, it picks `api` when a key is set, else `claude-code` when the CLI exists. The assistant's tool loop uses native tool use on the API and a JSON-in-text protocol on Claude Code. Every call records tokens and cost. `python app.py check` forces `off`.
- `qwell/checks.py` has the guardrails: numbers in drafts against the facts given, QWELL sender and opt-out lines, preferences and do-not-contact as of the clock, hand-off triggers, crisis detection, redaction.
- `qwell/chat.py` runs the assistant's tool loop. Answers are blocks (`text`, `table`, `cards`, `metrics`, `draft`, `links`, `crisis`). Data blocks point at stored tool results by `result_id`, so numbers people see come from the data.
- `/api/protection/:id` and the Data protection page show one record on disk, for staff and for the model; staff screens elsewhere always show plain text.
- `web/js/main.js` is the shell and router (`?r=<id>` opens the record panel). `pages.js` has one render function per page. All HTML is built from strings, so pass every value through `esc()`.

## Rules for changes

- Never read or import an `answer-keys/` folder from the pack (`config.py` refuses).
- Never send anything. Approvals go to the mock outbox or the local outbox table.
- Never call Tavily for a business from the pack.
- Every user-facing string follows `brand/BRAND.md` voice and the `no-ai-slop` skill. No "AI-powered" labels or sparkle icons.
- UI motion follows `.claude/skills/emil-design-eng`.
- Demo-only figures are generated in `qwell/seed.py` from a fixed seed and labelled `demo` in the UI.
- After any change, `python app.py check` must still pass.

# QWELL Hub

A workspace for QWELL's relationships and impact, built at the QWELL × Claude Code Impact Lab (Austin, Dec 14, 2026) for the Revenue and Community Manager Agents and Impact Dashboards tracks.

Claude reads donor and partner messages, works out who's ready for a follow-up, and drafts a personal reply. A person approves every message, and nothing is ever sent. All the data is fictional.

## What it does

- **Today's brief:** the notes that need attention, with the deciding words highlighted. One is ready for a reply, one goes to the director, and one is suppressed.
- **Drafts with a next step:** Claude writes the reply plus a next action, an owner and a date. A person edits and approves it.
- **Decisions stay with people:** questions about terms, money or privacy go to the right person with Claude's notes attached and no drafted email.
- **Opt-outs are honored:** someone who asks to stop gets one confirmation, then nothing else.
- **Impact views:** the same numbers for leadership and the public, with small groups hidden.
- **Ask or talk:** ask questions about the data out loud or by typing.

## Run it

You need Python 3.9+ and the Impact Lab starter pack in a folder named `claudeimpactlabATX` next to this one.

```
pip install -r requirements.txt
python app.py setup     # creates .env; add your ANTHROPIC_API_KEY there
python app.py           # open http://127.0.0.1:5174
```

## Try it

1. Click the date in the top bar and jump to **Mon Dec 14, 10:00 AM**.
2. Read **Today's brief** and press **Open** on each row.
3. Draft and approve the Juniper reply.
4. Search for **Alex Reyes** to see one gift counted once and appeals paused.
5. Press **Talk** and ask a question.

MIT licensed.

# Submission

Draft filled in from the build. Items in [brackets] are for the team to complete.

## 1. Team and track

- Team name: [team name]
- Team members: [names or GitHub handles]
- Track: Revenue and Community Manager Agents (main). It also covers the Impact Dashboards minimum demo and most of that brief.
- How far we got: both minimum demos, and most of both full briefs (Alex’s weeks, business partner qualification, live drop, leadership and external views, disclosure check)
- The QWELL user named in the brief: the Executive Director (revenue), and the App Partnerships Lead with the Executive Director (impact)

**Summary.** QWELL Hub keeps relationships moving and impact numbers honest. Each morning the Executive Director sees who should hear from QWELL next, what needs a person, and drafts waiting for approval. Agents research and qualify business prospects from public pages, read donor replies, plan one next action per relationship and draft messages in QWELL’s voice. Every number in a draft is checked against the data, and a person approves every message, which goes to a test outbox that never delivers. Impact views give leadership and each outside audience the same numbers from one ingest, each with its date, definition and denominator.

## 2. The demo judges see by 8:00

- Starting point: scenario clock jump “Mon Dec 14, 10:00 am”; the pack’s `data/` files; mock API `/outbox` and `/clock`.
- Steps:
  1. Overview: Juniper Co-op ready for follow-up (due Friday Dec 18, quoting PN14), Blue Lantern’s $500 naming-rights question with the director, Cedar Studio suppressed.
  2. Approvals: draft the Juniper reply, edit it, approve. The mock outbox records it, never sends.
  3. Search “Alex”: appeals paused since Dec 8, program updates still allowed, the Dec 1 gift recorded once.
  4. Campaigns and gifts: the year-end appeal leaves Alex out; “Reconcile and score” runs the pack’s dedupe scorer.
  5. Impact: bring in the week of Nov 30 (a second try is refused). G07 drops from 81.1% to 68.6%, at risk, with a decision and owner. Switch to the public view and run the disclosure check.
  6. Sponsor view: 15 of 20 (75%), add Dec 9, 18 of 25 (72%), with the sponsor sentence.
  7. Where gifts go: Alex’s $50 split across programs, approved updates only.
  8. Talk: say “I met Alex for coffee; send the draft by Jan 5”. It saves an encrypted note and a follow-up on Alex’s record. Right-click any number to ask about it.
- Planted cases handled: Alex’s duplicate Dec 1 row, D0060 on two platforms, Cedar Studio’s opt-out (recorded by the agent), Nopal & Bloom on the list despite PN04, the political-only record, the closed bakery, the 2019 post, the duplicate theater, Blue Lantern’s terms, the therapy practice’s data question, “who redeems” and foot-traffic asks, the stated range (DR021/DR027), the stock gift, the tax ID request, the monthly-gift pause (DR028), G07, G04, G05, the withheld survey cell, the zero-request week, crisis language.
- Scorer output: `score_dedupe.py` PASS (2 duplicates, each flagged once, nothing else flagged). `score_disclosure.py` PASS (the withheld cell can’t be read or worked out).
- Simulated: sending (test outbox only), time (scenario clock), app counts after Nov 30 (the pack’s live drop), and demo-only event RSVPs, expenses and money raised, campaign spend and the program budget, all labelled “demo” in the app.

## 3. How another volunteer runs it

- Needs: Python 3.9+, `pip install -r requirements.txt` (`anthropic`, `cryptography`). Optional: an Anthropic API key from QWELL’s own Console for written drafts and the assistant (or Claude Code signed in, for a local demo), and an ElevenLabs key for a nicer voice. Without any key, everything else works: drafts use QWELL’s standard wording and voice uses the browser.
- Setup:
  ```
  git clone [repo] && cd qwell-hub
  git clone https://github.com/greaterqwell/claudeimpactlabATX ../claudeimpactlabATX
  pip install -r requirements.txt
  python app.py setup
  python app.py
  ```
- Settings live in `.env`: `QWELL_MODEL`, `QWELL_LLM` (`api`, `claude-code` or `off`), `QWELL_DAILY_BUDGET_USD` (default $2.00), `RESEARCH_PROVIDER`, `MOCK_API_URL`, and the optional `ELEVENLABS_*` voice settings. Message footers and the voice rules are in `qwell/agents/content.py`; hand-off triggers in `qwell/checks.py`.
- Setup time: about 10 minutes.
- Test cases: `python app.py check` (27 checks, “All checks passed.”) and `python app.py score` (both scorers PASS).
- **How to pause it:** stop the server (Ctrl+C), or set `QWELL_LLM=off` to stop all model calls. Agents only act when someone opens the app, moves the clock or clicks; nothing runs on a schedule. Drafts stay in Approvals with their status; an approved draft is never re-sent, because approval changes its status once and the outbox flags a repeat as a possible duplicate.

## 4. What it costs after the free credits

- Example monthly volume (estimate): 60 drafts, 40 assistant questions, 8 prospect rationales.
- Model: Claude Haiku 5.5 ($0.10 / $0.50 per million input / output tokens). Rules do the deciding, so the model only writes short text.
- Tokens per run, measured in the demo: an assistant answer about 7,000 in / 1,000 out ($0.0017). The Usage and cost page shows live totals per feature.
- AI cost per month (estimate): 108 runs × about $0.002 ≈ $0.20. A daily limit (default $2.00) caps it; past the limit the app uses templates.
- Hosting and software: $0 (runs on one laptop; SQLite file).
- Volunteer minutes (estimate): about 15 minutes a week to approve drafts and clear hand-offs.
- With a zero AI budget: qualification, reply triage, dedupe, preferences, impact views, suppression and template drafts all still work.

## 5. Decisions that stay with a person

- Every outgoing message / Executive Director or CRO / an edited draft with its checks and the facts it used.
- Sponsorship terms and naming rights (Blue Lantern) / Executive Director / the original note and the tier floor.
- A stated giving range, a stock gift / Executive Director / the donor’s messages and capacity evidence.
- Tax IDs, gift pauses, record changes / CFO / the original message.
- Member-level or patient data questions / CRO with the CTO / the original; the honest answer is totals only.
- Complaints, press, scams, a person’s own data / Executive Director / the original.
- Crisis language / a person on the team, right away / 988, The Trevor Project, Trans Lifeline and 911; no agent replies.
- Goal exceptions (G07, G04, G05) / the goal’s owner / the numbers, the change and a suggested decision.
- Releasing a research number / Executive Director / the release label and the suppression check.

## 6. Owner and backup

- Proposed owner: Chief Revenue Officer
- Backup: Executive Director
- January contact: [GitHub handle]
- Weekly: open Overview, clear Approvals and Needs a person, bring in the week’s impact data.

## 7. Portable export

- Format: CSV (and the SQLite file).
- Contents: one row per relationship: name, email, type, stage, source, owner, gifts, total given, last gift, do-not-contact, permission for each purpose (appeals, program updates, volunteer asks, event invites), next action, its owner and due date.
- Produced by the Export button on Relationships, or `python app.py export` (writes `exports/relationships.csv`).
- Load into: a spreadsheet, Mailchimp or another CRM by CSV import.
- Nothing lives only in a paid or third-party service.

## 8. The January measure

- Measure: relevant replies, qualified conversations, suppressed duplicates, and volunteer minutes per relationship moved forward; for impact, the lag from a source update to a usable view.
- Collected from the app’s own records (drafts, approvals, hand-offs, agent runs, ingests).
- Baseline (planning estimate): about 2 hours a week of the director’s time on follow-up by hand; no one tracks suppressed duplicates today.
- Success after four weeks: every inbound reply has a next action within 2 days, zero messages to anyone who opted out, and director time under 30 minutes a week.

## 9. Data and privacy

- Pack files used: `data/fundraising/` (donors, gifts, do-not-contact, track2/*), `data/shared/` (businesses, sponsors, contact preferences and history), `data/story/`, `data/impact/dashboard/` and `live-drop/`, `data/impact/events.csv`, `data/org-ops/team.json`. Mock API: `/outbox`, `/outbox/reset`, `/clock`.
- ElevenLabs (optional) receives the user’s spoken question and the first two sentences of each answer, which can include a fictional first name; nothing else.
- Sent to Claude: business names, donors’ first names and ids, gift dates and amounts, stages, approved program updates, and message text after local redaction of emails, phones, street addresses and ZIP codes. Never sent: full donor names, emails, phones, ZIPs, sponsor contacts, `member_ref`, survey rows.
- Preferences: checked per purpose as of the scenario clock, by email fingerprint; pausing appeals leaves program updates on; the do-not-contact list and agent-recorded opt-outs block everything.
- Research and survey data stay in aggregate tables, apart from relationship records; survey cells under 10 are withheld with complementary suppression.
- No answer-key file was read or put in a prompt (`qwell/config.py` refuses those paths); we used the scorers.
- Before real data: full-file encryption (SQLCipher), sign-in with roles, a review of what goes to the model, and QWELL’s approval of release labels.

## 10. Repo

- Repo URL: [url]
- MIT License in the root: yes
- Commit or tag to judge: [tag]
- Screenshots or video: [optional]

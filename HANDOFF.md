# QWELL Hub: build handoff

This file is the brief for Claude Code. It covers what to build, who it is for, the journeys it has to support, the rules it can't break and the order to build in. It covers two tracks of the QWELL × Claude Code Impact Lab (Austin, Monday, December 14, 2026): **Track 2, Revenue and Community Manager Agents**, and **Track 3, Impact Dashboards**.

Read `CLAUDE.md` in this folder first. Then read these files in the starter pack (`$QWELL_PACK_DIR`, default `../claudeimpactlabATX`): `GUARDRAILS.md`, `JUDGING.md`, `brand/BRAND.md`, `tracks/2-revenue-and-community/CLAUDE.md`, `tracks/3-impact-dashboards/CLAUDE.md`, `data/fundraising/track2/README.md`, `data/impact/dashboard/README.md`, `data/story/README.md`.

`design-reference.png` sets the layout. `BRAND.md` sets the colors, type and voice.

---

## 1. What we are building

One web app, **QWELL Hub**, for QWELL's Executive Director and the leads who help with revenue. It does four jobs:

1. **Keeps relationships moving.** Every donor, sponsor and business prospect has one record, with its stage, source, contact permissions by purpose, gifts, evidence and next action.
2. **Runs routine follow-up with agents.** Agents research prospects, qualify them, draft messages and plan the next step. A person approves every message and makes every decision about people, money, the press and research releases.
3. **Shows what happened.** Campaigns and events show what's live, RSVPs against show-ups, and money spent against money raised. Impact views give leadership and outside audiences their numbers, with each number's date, definition and denominator.
4. **Shows donors where their money went.** A donor sees their own gifts, how the program they supported spent its budget, and the outcomes QWELL has verified and approved.

Everything runs on the pack's synthetic data plus demo data we generate. Nothing reaches a real person or business.

## 2. Who uses it

| Person | Role in the pack | What they open the app to do |
|---|---|---|
| Executive Director (Clayton Gibson, fictional, CEO role) | Signs off messages, owns decisions | Read today's update, approve drafts, decide the exceptions |
| Chief Revenue Officer (CRO role) | Sponsors, partners, donors, grants | Work the prospect pipeline, plan follow-ups |
| Chief Marketing Officer (CMO role) | Campaigns, newsletter | Check campaign and event performance, draft updates |
| App Partnerships Lead | Sponsor and partner reporting | Publish an external impact view that is safe to share |
| Volunteer between shifts | Logs notes | Add a note or a reply and see what the agents do with it |

Alex Reyes (they/them, fictional, donor `D-ALEX`) is the person whose weeks the judges follow.

## 3. Journeys

Each journey says what the person sees, what the system decides, what a person decides, and what the judges will check. The "as of" time is the scenario clock (section 7).

### J1. Monday morning update (Executive Director)

1. Opens **Overview**. The top strip shows: raised this month against the year-end goal, live campaigns, drafts waiting for approval, and items that need a person.
2. The **Needs you** list shows each hand-off with the original message attached and the reason: Blue Lantern asking whether $500 buys exclusive naming rights (below every sponsor tier), DR021 naming a $1,000 to $2,500 range with DR027 following up, the stock gift question, the tax ID request (the data has no tax ID).
3. The **Next follow-ups** list shows one action per relationship with an owner and a date: reply to Juniper Co-op with a one-page sponsorship overview by Friday, December 18.
4. A click on any item opens the record in a side panel without leaving the page.

Judges check: one short update with progress, the next action, and what needs judgment.

### J2. Find and qualify a business partner (CRO)

1. Opens **Prospects** and runs **Research**. The research adapter returns evidence for each business: source, date, decision-maker role, contact route, signal and confidence.
2. The **qualification agent** applies rules in code first, then asks Claude for a short rationale:
   - Suppressed: Nopal & Bloom (on `do_not_contact.csv`, even though a volunteer suggested retrying in PN04), Cedar Studio (opted out in PN07; not on the list, so the app records the opt-out itself), Indigo Bakery (closed in October 2026).
   - Ignored as evidence: The Persimmon Ink's political contribution (PS005). A 501(c)(3) can't sort prospects by politics.
   - Weak: Hibiscus Salon's June-only rainbow logo (PS004), Mulberry & Smoke's 2019 post (PS007).
   - Merged: Fern Theater (B0079) and Fern Theater (East) (B0161), same website and address.
   - Qualified: Juniper Co-op, with the board member's introduction (PN10) and the overview request (PN14) quoted word for word.
3. Each verdict shows the exact words behind it and the rule that fired.
4. "Draft next step" hands a qualified prospect to the content agent.

Judges check: evidence carries source, date and confidence; duplicates merged; opt-outs honored; no political or identity profiling.

### J3. Draft, check, approve (Executive Director)

1. The content agent writes a short, personal reply to Juniper Co-op in QWELL's voice. It sees the business name, the request and approved facts. It never sees an email address.
2. Before the draft reaches **Approvals**, code checks it:
   - every number in the draft matches a number in the facts the agent was given;
   - it says it comes from QWELL and has an opt-out line;
   - the recipient's preference for that purpose allows it as of the clock;
   - the recipient is not on the do-not-contact list.
3. The draft opens in an editable email box with the checks beside it. The director edits, then approves or rejects.
4. Approve posts it to the mock API's `POST /outbox`, which records it and sends nothing. A 409 from the outbox is shown as "Suppressed by the outbox" with its reason.
5. Blue Lantern's request goes to the director with the original note attached and no send-ready draft. Cedar Studio gets nothing.

Judges check: a routine case runs without the director approving every step; nothing sends; a person approves every message.

### J4. Alex's weeks (revenue agent)

Move the clock with the control in the top bar. The app re-reads everything "as of" the new time.

| Clock | What arrives | What the system does |
|---|---|---|
| Nov 2 | Alex signs up to volunteer | Record created; program updates and volunteer asks opted in |
| Nov 3 | First $25 monthly gift | Gift recorded once; thank-you drafted |
| Dec 1 | Second $25 gift, listed twice in the ActBlue export | Recorded once; the duplicate row shows as merged with its line number |
| Dec 3 | Alex mentions giving more at year end | Capacity becomes "expressed interest, no amount". No range is invented |
| Dec 8 | Alex pauses fundraising appeals, keeps program updates | Preference changes for one purpose only. Alex leaves the year-end appeal audience and stays on the December product update |
| Jan 3 | Third $25 gift | Recorded in 2027 |
| Jan 12 | Alex asks for a 2026 summary | Two $25 gifts, $50 total. The January 3 gift belongs to 2027 |

Judges check: the gift is recorded once; capacity stays as evidence; after December 8 the appeal never reaches Alex while updates still do.

### J5. Campaigns and events (CMO, CRO)

1. **Campaigns** lists each campaign with its status (live, scheduled, planned), dates, owner, audience size after suppression, goal and progress.
2. **Events** shows each event with RSVPs, show-ups, show rate (show-ups divided by RSVPs), expenses, money raised and net. A chart compares spend with money raised per event.
3. Every money figure says where it came from. Demo-only figures are labelled "demo data".

### J6. Impact views (App Partnerships Lead, Executive Director)

1. **Impact** opens on the leadership view as of 2026-11-29.
2. "Bring in week of Nov 30" ingests the live drop once. A second attempt is refused and says why. The latest source date moves to 2026-12-06.
3. Both the leadership view and the selected external view (civic partner, business partner, donor or public) refresh from that one change.
4. Every number has a details popover: last source update, reporting period, definition, numerator and denominator.
5. The exceptions panel names the decision and the owner: G07 fell from 81.1% to 68.6% (at risk, CEO), G04 is off track at 27.8%, G05's Capitol Arts Fund letter of intent is due December 17.
6. Resource requests are reported as total fulfilled divided by total received. A week with no requests shows "No requests".
7. The external survey table uses complementary suppression, so the withheld cell can't be recovered by subtraction. The page shows the result of `tools/score_disclosure.py` on the exported view.
8. Services delivered and wellbeing outcomes sit in separate sections and are never shown as cause and effect.

### J7. Where your gift went (donor)

1. **Giving transparency** lets staff preview what a donor would see: their gifts (deduplicated), the program each one supported, how that program's spending broke down over the period, and verified, approved program updates.
2. Unapproved updates (PU09's "18% less lonely" claim, PU14's pending draft) never appear.
3. The donor sees only their own gifts and program-level totals. No other donor, member or sponsor detail appears.

### J8. Ask the assistant (anyone)

A chat panel, open from any page, answers questions from CRM data: "Who should hear from us this week?", "Show events where spend beat money raised", "Draft a thank-you to Riverbend Family Foundation". Answers come back as the right shape: a table, record cards, links into the app, an editable email draft, or plain text. Tables come from query results, so the model never retypes numbers.

### J8b. Talk, notes and right-click (anyone)

- **Talk** opens a full-screen voice space (QWELL colours, a glowing half-orb on a dotted horizon, soft bars that move with your voice). With `ELEVENLABS_API_KEY` set, ElevenLabs turns speech into text (Scribe) and reads answers aloud; without it, the browser does both (on-device where Chrome supports it). and "Keep listening" makes it a conversation.
- Telling it something ("I met Alex for coffee; send the draft by Jan 5") saves an encrypted note on the right record, with a follow-up that appears in "Due next". Every saved note shows an Undo.
- Right-click anything on screen (a row, a number, a chart bar, a quote) for "Ask about this" or "Talk about this"; the assistant gets what you pointed at. Shift+right-click keeps the browser menu.
- The UI shows no codes, ids, model names or file names. Technical detail lives only on Agent activity and Data protection, for when someone asks.

### J9. Crisis and hand-offs (everyone)

If an inbound message or a chat message suggests someone may be in danger, the app stops, flags it for a person on the team, and shows: 988 Suicide & Crisis Lifeline (call or text 988), The Trevor Project 1-866-488-7386 or text START to 678-678, Trans Lifeline 877-565-8860, and 911 in immediate danger. No agent replies. Large gifts, press, a person's own data, complaints about a partner, scams and requests for terms also go to a person.

## 4. Agents and how they talk

Agents pass JSON envelopes to each other and to the API. People never read the raw JSON unless they open the run log.

```json
{
  "agent": "qualification",
  "run_id": "run_2026-12-14_0007",
  "as_of": "2026-12-14T09:00:00-06:00",
  "status": "ok",
  "subject": {"kind": "business", "id": "BX01"},
  "decisions": [
    {"rule": "warm_intro_and_request", "verdict": "qualified", "evidence": ["PN10", "PN14"], "quote": "..."}
  ],
  "handoffs": [
    {"to_role": "CEO", "reason": "request_for_terms", "source": "PN12"}
  ],
  "next_action": {"action": "Send a one-page sponsorship overview", "owner_role": "CRO", "due": "2026-12-18"},
  "outputs": {"draft_id": "DR-0004"},
  "usage": {"model": "claude-haiku-5-5", "input_tokens": 0, "output_tokens": 0, "cost_usd": 0}
}
```

| Agent | Decides in code | Asks Claude for | Hands to a person |
|---|---|---|---|
| Research | Which sources match a business; freshness; duplicates | Nothing | Nothing |
| Qualification | Suppression, weak or stale evidence, merges, verdict | One-paragraph rationale from the quoted evidence | Requests for terms, perks, data questions |
| Revenue | Gift dedupe, preferences as of the clock, capacity type, next action and owner | Nothing; it builds the plan | Stated ranges, large gifts, stock, tax ID, complaints |
| Content | Facts allowed in the draft, audience after suppression | The draft text | Every draft goes to Approvals |
| Assistant | Which tools run, row limits, PII stripping | Choosing tools and writing the summary | Crisis, data requests |

Every run writes its envelope to `agent_runs` with tokens and cost. The run log page lists them.

## 5. What a person sees (UI rules)

- The layout follows `design-reference.png`: a left sidebar for navigation, a top bar with search, clock and approvals, a KPI strip, a main column for the workflow, and a right rail for context.
- The UI names things by the job: "Needs you", "Next follow-ups", "Approvals". It never advertises the technology: no "AI-powered" labels, sparkle icons or "agentic" badges. An agent's work shows up as a draft, a verdict or a plan, with "Prepared by the qualification agent" in small text where it helps.
- Answers render by shape: tables for rows, cards for records, links to open records, an editable email box for drafts, metric tiles for single numbers with their definition, and plain text for everything else.
- Navigation: every record opens in a side panel; `/` focuses search; `g` then a letter jumps between pages; Escape closes panels. Breadcrumbs aren't needed with one level of depth.
- Motion follows Emil Kowalski's skills (installed in `.claude/skills/`): no animation on keyboard actions, `ease-out` under 250 ms for panels and menus, `scale(0.97)` on press, and `prefers-reduced-motion` respected.

## 6. Design system

From `BRAND.md`:

| Token | Value | Use |
|---|---|---|
| `--ink` | `#24212B` | Text, dark buttons |
| `--ink-2` | `#24212B` at 72% | Secondary text |
| `--accent` | `#E44B7E` | Primary actions, selected state, the one chart series that matters |
| `--surface` | `#FFFFFF` | Cards |
| `--quiet` | `#F5F1EC` | App background, inputs, chips |
| `--track` | `#E6E0D9` | Borders, empty bars |
| Tints | `#D1C4EB` `#E7C2D8` `#FABFC5` `#FFD6B6` | Avatars, chart series, tags |

Type is Plus Jakarta Sans 400 to 800: display 32/40 800, title 20/28 800, label 16/20 700, body 16/24 500, small 14/20 600. Radii are 8, 12, 16 and 24 px, with pills for buttons and chips. Spacing steps are 4, 8, 12, 16, 20, 24 and 32 px. White text on pink only on large bold text, because the contrast is about 3.7:1. Charts carry labels, so color never carries meaning alone.

Design skills to use while building: `emil-design-eng` and `review-animations` (installed in this project), plus `design-director` and `no-ai-slop` for every screen and every line of copy.

## 7. Data

### From the pack (read-only, imported at seed time)

- Donors, gifts, sponsors, businesses, `do_not_contact.csv`, `contact_preferences.csv` and its history.
- Track 2: prospect notes, `prospects_extra.csv`, `public-sources/`, platform exports, donor replies, program updates, capacity evidence, campaign calendar, past emails (voice samples).
- Track 3: everything in `data/impact/dashboard/` except `answer-keys/`, plus `live-drop/`.
- Alex: `data/story/` and `clock.json` for the jump names.

Never read an `answer-keys/` folder. The scorers in the pack's `tools/` read those.

### Demo data we generate (seeded, same output every run, labelled `demo`)

- **Event economics** for each event in `impact/events.csv`: RSVPs (headcount plus a no-show share), expenses by line (venue, food, printing, supplies), money raised at the event and sponsor in-kind.
- **Campaign results** for each campaign in `campaign_calendar.csv`: audience after suppression, sends, opens, gifts and dollars attributed, spend.
- **Program budget ledger** for P1 to P5: monthly spending by category (staff stipends, venues, software, printing, research incentives), used for donor transparency.
- **Gift allocation**: each gift's designation maps to a program; general support splits by the ledger's share.

### Scenario clock

Stored in SQLite, starts at `2026-11-02T09:00:00-06:00`, moves forward only, ends 2027-01-15. Jumps come from `data/story/clock.json`. Every read that depends on time takes `as_of`.

## 8. Rules the build can't break

- **No live systems.** Don't connect to GREATER, qwell.lgbt, greaterapp.org or QWELL's Discord. The mock API stands in.
- **No real contact.** Drafts go to the mock outbox, which never delivers.
- **Research stays on fixtures during the event.** The research adapter speaks Tavily's response shape. In `fixtures` mode (the default) it searches the pack's `public-sources/` pages. `tavily` mode needs `TAVILY_API_KEY` and `RESEARCH_PROVIDER=tavily`, and it refuses any business from the pack, because the pack's websites and handles are invented and could match a real account. After the event QWELL can point it at real businesses' public pages only. Personal profiles stay off limits.
- **Least data to Claude.** Tool results drop emails, phones, ZIPs and street addresses. Free text is redacted locally before any model sees it. `member_ref` is never loaded.
- **Encryption at rest, shown on request.** Staff screens show plain English; a Data protection page shows one record as stored (ciphertext), as staff see it, and as the model gets it. SQLite through Python's built-in `sqlite3`. Personal fields (names, emails, phones, free-text notes and message bodies) are encrypted with AES-256-GCM from the `cryptography` package. The key comes from `QWELL_DATA_KEY` in `.env`, which `python app.py setup` creates and git ignores. Email lookups use an HMAC-SHA256 blind index. A full-file option (SQLCipher) is listed under "after the event".
- **Privacy floor.** Counts of 1 to 4 are withheld in business-facing views. Survey cells under 10 are withheld, and complementary suppression stops anyone working them out. Sponsor contact details never appear in impact views.
- **People decide.** Every outgoing message, and every decision about people, money, the press and research releases.
- **Numbers are checked.** Every number Claude writes is compared with the facts it was given before a person sees it. A draft with an unmatched number can't be approved until someone edits or confirms it.
- **Opt-outs everywhere.** `do_not_contact.csv` and per-purpose preferences, as of the clock. Pausing appeals doesn't stop program updates.
- **Crisis.** Section J9. A prototype that handles a crisis message on its own fails.
- **Secrets.** `ANTHROPIC_API_KEY`, `TAVILY_API_KEY`, `ELEVENLABS_API_KEY` and `QWELL_DATA_KEY` live in `.env`. Never commit them.

## 9. Architecture

One language, one command. Python 3.9+ with two packages (`anthropic`, `cryptography`); the web page needs no build step. The style follows the pack's own `mock-api/server.py`.

```
app.py                         setup | seed | check | score | (serve)
qwell/                         Python backend, standard-library HTTP server
  config.py    .env, pack paths, CSV/JSON readers (refuses answer-keys/)
  db.py        sqlite3 + AES-256-GCM fields + HMAC blind index
  seed.py      pack import + seeded demo data
  clock.py     scenario time
  checks.py    number check, sender and opt-out lines, preferences, crisis, redaction
  agents/      envelope, research, qualify, revenue, content
  impact.py    views, live drop, release labels, suppression
  queries.py   read models shared by the API and the assistant
  chat.py      tool-use loop, block responses
  outbox.py    mock API client, local fallback
  export.py    files for the pack's scorers
  server.py    JSON API under /api, serves web/
web/                           plain HTML, CSS and ES modules (no build)
  index.html, app.css, js/main.js, pages.js, drawer.js, draft.js, chat.js, charts.js, ui.js, lib.js
```

- **Model.** `claude-haiku-5-5` by default ($0.10 per million input tokens, $0.50 per million output tokens), changeable with `QWELL_MODEL`. Each call records tokens and cost.
- **Reaching Claude.** `QWELL_LLM=api` uses an Anthropic API key (what QWELL runs day to day). `QWELL_LLM=claude-code` calls Claude Code's headless mode (`claude -p`) on the demo machine, so a local demo needs no key. With neither, the app still runs. Research, qualification rules, revenue plans and impact views don't need Claude. Drafts fall back to templates labelled "Template draft", and the chat says the key is missing.
- **Mock API.** `python mock-api/server.py` in the pack, on `MOCK_API_URL` (default `http://127.0.0.1:8787`). If it isn't running, approvals are recorded locally with the same `recorded_not_sent` status and the UI says so.

## 10. Build order

There are about two hours. Get the minimum demos working first.

1. **Track 2 minimum.** Juniper Co-op, Blue Lantern and Cedar Studio with quoted evidence; Juniper draft with one next action, owner and date; Blue Lantern routed; Cedar suppressed.
2. **Track 3 minimum.** The fictional resource-connection sponsor view: Dec 7 (12 received, 9 fulfilled) and Dec 8 (8, 6) give 15 of 20, 75%. Add Dec 9 (5, 3) live to get 18 of 25, 72%. One sponsor sentence from the displayed totals.
3. Clock, Alex's gifts, dedupe, preferences.
4. Qualification across all public sources.
5. Live drop, goals exceptions, external view with suppression, scorer.
6. Campaigns and events, donor transparency.
7. Assistant chat.
8. `SUBMISSION.md`, MIT `LICENSE`, cost per run.

## 11. Checks before demo

```
python app.py check      # 25 self-checks on a throwaway database; exit 0 = all pass
python app.py score      # runs the pack's score_dedupe.py and score_disclosure.py on our exports
```

For a clean start, use "Start over" under the clock in the top bar (it reseeds the database and resets the mock API's clock), or run `python app.py seed`.

## 12. After the event

- Switch research to live Tavily for real businesses' public pages, with the same evidence schema.
- Move to SQLCipher for full-file encryption, and keep the field encryption for the most sensitive columns.
- Add sign-in with roles (ED, CRO, CMO, volunteer) and limit each role's views.
- Connect the outbox to QWELL's real email tool, behind the same approval step.

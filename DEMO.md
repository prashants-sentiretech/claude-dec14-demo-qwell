# Demo scripts

Judges look at each submission for 30 to 45 seconds, so the recording shows the payoff first. Start from a clean state: clock menu, then **Start over**, then jump to **Mon Dec 14, 10:00 am**. Keep the pack's mock API running.

## 2-minute recording (for the form)

**0:00 to 0:40: the payoff**
1. Overview. Say: “This is Clayton’s Monday morning: what needs his decision, what’s due, and what came in.”
2. Point at “Needs your decision”: Blue Lantern asking if $500 buys naming rights. “Agents stop here. A person answers.”
3. Open Juniper Co-op from “Due next”: their exact words, due Friday Dec 18. Click **Draft reply**, edit one word, **Approve**. “Recorded in the test outbox. Nothing is ever sent.”

**0:40 to 1:20: it remembers**
4. Search “Alex”. Summary tab: appeals **no** since Dec 8, program updates **yes**. Gifts tab: Dec 1 counted once though the export lists it twice.
5. Open Cedar Studio: “They asked us to stop. They weren’t on the list, so the agent added them.” Draft is blocked.

**1:20 to 2:00: impact and voice**
6. Impact: **Bring in this week’s numbers**. Help requests fall to 68.6%, at risk, with the decision and owner. Switch to **Public**, tap **Check nothing hidden can be worked out**: passed.
7. Press **Talk**: “I met Alex for coffee; send the newsletter draft by January 5.” It saves the note and a follow-up, with Undo.

## 4-minute live demo (top 3)

Same order, with these added:
- After step 3: right-click a number on Overview and pick **Ask about this**.
- After step 5: Prospects, filter **Do not contact** and **Merged duplicate**: Nopal & Bloom stays off despite a volunteer’s nudge; the two Fern Theaters are one business.
- After step 6: Sponsor update card: 15 of 20, **Add Dec 9**, 18 of 25 (72%), and the sentence updates.
- Close on **Usage and cost**: what it spent, the daily limit, and that rules and impact views still work with no AI budget.

Lines to have ready:
- **Who decides?** Every message, every money, press and data question. The agents sort, check and draft.
- **What does it cost?** About 0.2¢ per answer, measured, capped daily.
- **Can a volunteer run it?** `pip install -r requirements.txt`, `python app.py`. Pause by stopping it or setting `QWELL_LLM=off`.

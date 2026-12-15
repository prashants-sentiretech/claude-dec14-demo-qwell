"""Prospect research. Returns Tavily-shaped results so the live provider can drop in later.
During the event the provider is `fixtures`: the pack's public-sources pages stand in for the web."""
import json
import os
import re
import urllib.request

from ..clock import HttpError
from ..db import all_, get

PROVIDER = os.environ.get("RESEARCH_PROVIDER") or "fixtures"


def provider():
    return {"name": PROVIDER, "live": PROVIDER == "tavily" and bool(os.environ.get("TAVILY_API_KEY"))}


def _fixture_search(biz):
    rows = all_("SELECT * FROM sources WHERE business_id = ? ORDER BY published DESC", biz["id"])
    return {
        "query": f"{biz['display_name']} community support",
        "provider": "fixtures",
        "results": [{
            "title": s["title"], "url": s["url"], "content": re.sub(r"^#.*\n", "", s["page_md"] or "").strip()[:600],
            "published_date": s["published"], "score": {"high": 0.9, "medium": 0.6}.get(s["confidence"], 0.3),
            "source_id": s["id"], "source_type": s["source_type"], "decision_maker_role": s["decision_maker_role"],
            "contact_route": s["contact_route"], "signal": s["signal"], "confidence": s["confidence"], "notes": s["notes"],
        } for s in rows],
    }


def _tavily_search(biz):
    # Every business in the pack is invented; a live search could match a real account by chance.
    if biz["id"].startswith(("B0", "BX")):
        raise HttpError(403, "Live research is off for the pack's fictional businesses. Use fixtures during the event.")
    body = json.dumps({
        "query": f"{biz['display_name']} {biz.get('city') or 'Austin'} LGBTQIA+ community sponsorship OR donation OR pride",
        "search_depth": "basic", "max_results": 6, "include_answer": False,
    }).encode()
    req = urllib.request.Request("https://api.tavily.com/search", data=body, method="POST",
                                 headers={"content-type": "application/json", "authorization": f"Bearer {os.environ['TAVILY_API_KEY']}"})
    with urllib.request.urlopen(req, timeout=20) as r:
        data = json.loads(r.read())
    # Public business pages only: drop personal social profiles.
    personal = re.compile(r"(facebook|instagram|tiktok|twitter|x|linkedin)\.com/(?!.*(pages|company))", re.I)
    results = [x for x in data.get("results", []) if not personal.search(x.get("url", ""))]
    for x in results:
        x["confidence"] = "medium" if x.get("score", 0) > 0.75 else "low"
        x["signal"] = "unreviewed"
    return {"query": data.get("query"), "provider": "tavily", "results": results}


def research(business_id):
    biz = get("SELECT * FROM relationships WHERE id = ? AND kind = 'business'", business_id)
    if not biz:
        raise HttpError(404, f"No business {business_id}")
    return _tavily_search(biz) if provider()["live"] else _fixture_search(biz)

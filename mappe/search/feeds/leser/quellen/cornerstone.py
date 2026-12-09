# Generated file: do not edit. The next update of the job sources overwrites it.
"""Leser für Feeds vom Typ cornerstone."""
from __future__ import annotations

import json
import re
import time

from .. import netz
from ..basis import _feed_hit, _remote_from_location, parse_day


def parse_cornerstone(payload: dict, feed: dict, basis: str) -> list[dict]:
    """Cornerstone OnDemand (rec-job-search/external/jobs): data.requisitions[] mit requisitionId, displayJobTitle,
    locations[] (city, country), postingEffectiveDate."""
    out = []
    for r in (payload.get("data") or {}).get("requisitions") or []:
        title = " ".join((r.get("displayJobTitle") or "").split())
        if not title or not r.get("requisitionId"):
            continue
        orte = [", ".join(x for x in (l.get("city"), l.get("country")) if x) for l in r.get("locations") or []]
        ort = "; ".join(o for o in orte if o)
        out.append(_feed_hit(feed, "cornerstone", id=str(r["requisitionId"]), title=title, location=ort,
                             url=basis.replace("/home", f"/home/requisition/{r['requisitionId']}", 1),
                             remote=_remote_from_location(ort), posted=str(parse_day(r.get("postingEffectiveDate")) or "")))
    return out


def fetch_cornerstone(feed: dict) -> list[dict]:
    """feed_url = öffentliche Karriereseite https://<firma>.csod.com/ux/ats/careersite/<Nr>/home?c=<firma>. Die Seite
    gibt jedem Besucher ein Token für einen anonymen Nutzer mit (csod.context); damit fragt sie selbst die Suche ab
    (POST <cloud>rec-job-search/external/jobs). Freigegeben am 30.11.2026 (OHB, DKV Mobility)."""
    seite = netz.get_text(feed["url"])
    m = re.search(r"csod\.context\s*=\s*(\{.*?\});", seite, re.S)
    if not m:
        raise RuntimeError("Cornerstone: csod.context nicht gefunden")
    ctx = json.loads(m.group(1))
    site = int(re.search(r"/careersite/(\d+)", feed["url"]).group(1))
    api = (ctx.get("endpoints") or {}).get("cloud", "").rstrip("/") + "/rec-job-search/external/jobs"
    hits, ids = [], set()
    for nr in range(1, 30):
        body = {"careerSiteId": site, "careerSitePageId": site, "pageNumber": nr, "pageSize": 50, "cultureId": ctx.get("cultureID", 1),
                "searchText": "", "cultureName": ctx.get("cultureName", "de-DE"), "states": [], "countryCodes": [], "cities": [],
                "placeID": "", "radius": None, "postingsWithinDays": None, "customFieldCheckboxKeys": [],
                "customFieldDropdowns": [], "customFieldRadios": []}
        data = netz.post_json(api, body, {"Authorization": "Bearer " + ctx["token"]})
        neu = [h for h in parse_cornerstone(data, feed, feed["url"]) if h["id"] not in ids]
        ids |= {h["id"] for h in neu}
        hits += neu
        if not neu or len(ids) >= int((data.get("data") or {}).get("totalCount") or 0):
            break
        time.sleep(0.3)
    return hits

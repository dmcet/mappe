# Generated file: do not edit. The next update of the job sources overwrites it.
"""Leser für Feeds vom Typ lever und ashby."""
from __future__ import annotations

import json
import urllib.parse
import urllib.request

from .. import netz
from ..basis import _contract_from, _feed_hit, _remote_from_location, parse_day


def parse_lever(payload: list, feed: dict) -> list[dict]:
    """Lever (GET https://api[.eu].lever.co/v0/postings/<firma>?mode=json): text, categories.location, workplaceType,
    hostedUrl, id, createdAt (ms)."""
    out = []
    for j in payload or []:
        title = " ".join((j.get("text") or "").split())
        if not title or not j.get("id"):
            continue
        ort = (j.get("categories") or {}).get("location") or ", ".join((j.get("categories") or {}).get("allLocations") or [])
        art = (j.get("workplaceType") or "").lower()
        out.append(_feed_hit(feed, "lever", id=j["id"], url=j.get("hostedUrl") or "", title=title, location=ort,
                             remote="remote" if art == "remote" else ("hybrid" if art == "hybrid" else _remote_from_location(ort)),
                             posted=str(parse_day(j.get("createdAt")) or ""),
                             contract=_contract_from((j.get("categories") or {}).get("commitment") or "")))
    return out


def parse_ashby(payload: dict, feed: dict) -> list[dict]:
    """Ashby (GET https://api.ashbyhq.com/posting-api/job-board/<firma>): jobs[] mit id, title, location, workplaceType,
    isRemote, jobUrl, publishedAt."""
    out = []
    for j in payload.get("jobs") or []:
        title = " ".join((j.get("title") or "").split())
        if not title or not j.get("id") or j.get("isListed") is False:
            continue
        ort = ", ".join(x for x in [j.get("location"), *[s.get("location") for s in j.get("secondaryLocations") or [] if isinstance(s, dict)]] if x)
        art = (j.get("workplaceType") or "").lower()
        out.append(_feed_hit(feed, "ashby", id=j["id"], url=j.get("jobUrl") or "", title=title, location=ort,
                             remote="hybrid" if art == "hybrid" else ("remote" if j.get("isRemote") or art == "remote" else _remote_from_location(ort)),
                             posted=str(parse_day(j.get("publishedAt")) or "")))
    return out


def fetch_lever(feed: dict) -> list[dict]:
    """feed_url = Stellenseite https://jobs[.eu].lever.co/<firma>; abgefragt wird die öffentliche JSON-Liste."""
    u = urllib.parse.urlparse(feed["url"])
    firma = u.path.strip("/").split("/")[0]
    api = "https://api.eu.lever.co" if ".eu." in u.netloc else "https://api.lever.co"
    return parse_lever(netz.get_json(f"{api}/v0/postings/{firma}?mode=json"), feed)

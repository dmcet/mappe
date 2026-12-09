# Generated file: do not edit. The next update of the job sources overwrites it.
"""Leser für Feeds vom Typ smartrecruiters."""
from __future__ import annotations

import json
import urllib.parse
import urllib.request

from .. import netz
from ..basis import _contract_from, _feed_hit, _kind_from, _remote_from_location, parse_day


def smartrecruiters_company(url: str) -> str:
    u = urllib.parse.urlparse(url)
    parts = [p for p in u.path.split("/") if p]
    if "companies" in parts:
        return parts[parts.index("companies") + 1]
    return parts[0]


def parse_smartrecruiters(payload: dict, feed: dict, cid: str) -> list[dict]:
    out = []
    for j in payload.get("content") or []:
        loc = j.get("location") or {}
        if (loc.get("country") or "de").lower() != "de":
            continue
        where = loc.get("fullLocation") or ", ".join(x for x in (loc.get("city"), loc.get("country")) if x)
        remote = "remote" if loc.get("remote") else ("hybrid" if loc.get("hybrid") else _remote_from_location(where))
        etype = json.dumps(j.get("typeOfEmployment") or {}, ensure_ascii=False)
        h = _feed_hit(feed, "smartrecruiters", id=str(j.get("id")), url=f"https://jobs.smartrecruiters.com/{cid}/{j.get('id')}",
                      title=(j.get("name") or "").strip(), location=where, remote=remote,
                      contract=_contract_from(etype), posted=str(parse_day(j.get("releasedDate")) or ""))
        h["kind_exclude"] = _kind_from(etype) or _kind_from(json.dumps(j.get("experienceLevel") or {}))
        out.append(h)
    return out


def fetch_smartrecruiters(feed: dict) -> list[dict]:
    cid = smartrecruiters_company(feed["url"])
    api = f"https://api.smartrecruiters.com/v1/companies/{cid}/postings"
    hits = []
    for offset in range(0, 1000, 100):
        data = netz.get_json(api, {"limit": 100, "offset": offset, "country": "de"})
        got = parse_smartrecruiters(data, feed, cid)
        hits += got
        if offset + 100 >= (data.get("totalFound") or 0):
            break
    return hits

# Generated file: do not edit. The next update of the job sources overwrites it.
"""Leser für Feeds vom Typ bite."""
from __future__ import annotations

import html

from .. import netz
from ..basis import _feed_hit, _kind_from, _muster_passt, _param, _remote_from_location, parse_day


def parse_bite(payload: dict, feed: dict) -> list[dict]:
    """b-ite Jobs-API (POST jobs.b-ite.com/api/v1/postings/search): jobPostings[] mit title, url, address, jobSite."""
    out = []
    for j in payload.get("jobPostings") or []:
        title = " ".join(html.unescape(j.get("title") or "").split())
        if not title or not _muster_passt(feed, title, (j.get("employer") or {}).get("name")):
            continue
        where = (j.get("address") or {}).get("city") or j.get("jobSite") or ""
        etype = " ".join(j.get("employmentType") or [])
        h = _feed_hit(feed, "bite", id=str(j.get("id") or j.get("rootHash") or ""), url=j.get("url") or "", title=title,
                      location=where, remote=_remote_from_location(where),
                      posted=str(parse_day(j.get("activatedOn") or j.get("startsOn")) or ""))
        h["kind_exclude"] = "Teilzeit" if etype and "full" not in etype and "part" in etype else _kind_from(etype)
        out.append(h)
    return out


def fetch_bite(feed: dict) -> list[dict]:
    key = _param(feed, "key")
    if not key:
        raise RuntimeError("feed_param.key fehlt (Widget-Schlüssel aus …/jobs-api/<listing>.min.js)")
    body = {"key": key, "channel": 0, "locale": "de", "sort": {"by": "title", "order": "asc"}, "origin": feed["url"],
            "page": {"num": 1000, "offset": 0}, "filter": {}}
    return parse_bite(netz.post_json("https://jobs.b-ite.com/api/v1/postings/search", body), feed)

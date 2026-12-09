# Generated file: do not edit. The next update of the job sources overwrites it.
"""Leser für Feeds vom Typ ruv."""
from __future__ import annotations

import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta

from ..basis import _contract_from, _feed_hit, _remote_from_location, parse_day


def parse_ruv(payload: dict, feed: dict) -> list[dict]:
    """R+V (Magnolia-Suche /.search?index=job): searchResults[] mit jobId, title, location, url, date, typeOfEmployment."""
    u = urllib.parse.urlparse(feed["url"])
    out = []
    for j in payload.get("searchResults") or []:
        title, ort = " ".join((j.get("title") or "").split()), j.get("location") or ""
        if not title or not j.get("url"):
            continue
        out.append(_feed_hit(feed, "ruv", id=j.get("jobId") or j.get("id"), url=f"{u.scheme}://{u.netloc}{j['url']}", title=title,
                             location=ort, remote=_remote_from_location(ort), posted=str(parse_day(j.get("date")) or ""),
                             contract=_contract_from(j.get("typeOfEmployment") or "")))
    return out

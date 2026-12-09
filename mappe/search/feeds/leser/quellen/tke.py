# Generated file: do not edit. The next update of the job sources overwrites it.
"""Leser für Feeds vom Typ tke."""
from __future__ import annotations

import re
import time
import urllib.parse
import urllib.request

from .. import netz
from ..basis import _contract_from, _feed_hit, _kind_from, _muster_passt, _param, _remote_from_location, parse_day


def parse_tke(payload: dict, feed: dict) -> list[dict]:
    """TK Elevator (GET /api/filter/query): jobs[].data mit id, title, city, country, contract, entryLevel, remote."""
    u = urllib.parse.urlparse(feed["url"])
    out = []
    for item in payload.get("jobs") or []:
        j = item.get("data") or {}
        title = " ".join((j.get("title") or "").split())
        if not title or j.get("country") != "Deutschland" or not _muster_passt(feed, title, j.get("company")):
            continue
        where = j.get("city") or ""
        rem = j.get("remote") or ""
        h = _feed_hit(feed, "tke", id=f"TKE-{j.get('id')}", url=f"{u.scheme}://{u.netloc}/de/job/-?id={j.get('id')}", title=title,
                      location=where, remote="remote" if re.search(r"voll|100|full", rem, re.I) else ("hybrid" if rem else _remote_from_location(where)),
                      contract=_contract_from(j.get("contract") or ""), posted=str(parse_day(j.get("postingDate")) or ""))
        h["kind_exclude"] = _kind_from(f"{j.get('entryLevel') or ''} {' '.join(j.get('employmentType') or [])}") or (
            "Teilzeit" if "Teilzeit" in (j.get("employmentType") or []) and "Vollzeit" not in (j.get("employmentType") or []) else None)
        out.append(h)
    return out


def fetch_tke(feed: dict) -> list[dict]:
    hits, seen = [], set()
    for q in _param(feed, "suche") or ["Software", "Developer", "Entwickler"]:
        for page in range(0, 10):
            sep = "&" if "?" in feed["url"] else "?"
            data = netz.get_json(f"{feed['url']}{sep}page={page}&q={urllib.parse.quote(q)}&filter=%7B%7D")
            for h in parse_tke(data, feed):
                if h["id"] not in seen:
                    seen.add(h["id"])
                    hits.append(h)
            if data.get("nextPage") in (None, "", page) or not data.get("jobs"):
                break
            time.sleep(0.3)
    return hits

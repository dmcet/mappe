# Generated file: do not edit. The next update of the job sources overwrites it.
"""Leser für Feeds vom Typ phenom."""
from __future__ import annotations

import json
import re
import time
import urllib.parse
import urllib.request

from .. import netz
from ..basis import _contract_from, _feed_hit, _remote_from_location, parse_day


PHENOM_DDO = re.compile(r"phApp\.ddo\s*=\s*(\{.*?\});\s*phApp\.", re.S)


def parse_phenom(page: str, feed: dict) -> tuple[list[dict], int]:
    """Phenom-Karriereseite (Allianz): Suchergebnis als JSON in phApp.ddo.eagerLoadRefineSearch (10 je Seite)."""
    m = PHENOM_DDO.search(page)
    if not m:
        raise RuntimeError("Phenom: phApp.ddo nicht gefunden")
    e = (json.loads(m.group(1)).get("eagerLoadRefineSearch") or {})
    u = urllib.parse.urlparse(feed["url"])
    pfad = u.path.rsplit("/search-results", 1)[0]
    out = []
    for j in (e.get("data") or {}).get("jobs") or []:
        title = " ".join((j.get("title") or "").split())
        if not title or not j.get("jobId"):
            continue
        ort = j.get("cityStateCountry") or j.get("location") or ""
        h = _feed_hit(feed, "phenom", id=str(j["jobId"]), title=title, location=ort,
                      url=f"{u.scheme}://{u.netloc}{pfad}/job/{j['jobId']}",
                      remote="remote" if re.search(r"fully remote|100 ?% remote", j.get("remote") or "", re.I)
                      else ("hybrid" if re.search(r"hybrid", j.get("remote") or "", re.I) else _remote_from_location(ort)),
                      posted=str(parse_day(j.get("postedDate")) or ""),
                      contract=_contract_from(j.get("employmentType") or ""))
        h["employer"] = j.get("employingEntity") or ""
        out.append(h)
    return out, int(e.get("totalHits") or 0)


def fetch_phenom(feed: dict) -> list[dict]:
    hits, ids, erste = [], set(), None
    for start in range(0, 2000, 10):
        sep = "&" if "?" in feed["url"] else "?"
        got, total = parse_phenom(netz.get_text(f"{feed['url']}{sep}from={start}" if start else feed["url"]), feed)
        erste = total if erste is None else erste
        if total != erste:  # Filter verloren (z. B. alle Stellen weltweit): nicht weiterblättern
            break
        neu = [h for h in got if h["id"] not in ids]
        ids |= {h["id"] for h in neu}
        hits += neu
        if not neu or len(ids) >= total:
            break
        time.sleep(0.3)
    return hits

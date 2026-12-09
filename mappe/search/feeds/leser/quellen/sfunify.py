# Generated file: do not edit. The next update of the job sources overwrites it.
"""Leser für Feeds vom Typ sfunify."""
from __future__ import annotations

import html
import re
import time
import urllib.parse
import urllib.request

from .. import netz
from ..basis import _contract_from, _feed_hit, _param, _remote_from_location


def parse_sfunify(payload: dict, feed: dict) -> list[dict]:
    """SuccessFactors-Karriereseite neuer Art (POST /services/recruiting/v1/jobs): jobSearchResult[].response."""
    u = urllib.parse.urlparse(feed["url"])
    out = []

    def erstes(x):
        return (x[0] if isinstance(x, list) and x else x) or ""
    for r in payload.get("jobSearchResult") or []:
        j = r.get("response") or {}
        title = " ".join((j.get("unifiedStandardTitle") or "").split())
        if not title or not j.get("id"):
            continue
        # Wacker: Orte enden auf "<br/>"
        orte = [" ".join(re.sub(r"<[^>]+>", " ", str(o)).split()) for o in (j.get("jobLocationShort") or [])]
        ort = ", ".join(o for o in orte if o)
        start = j.get("unifiedStandardStart") or ""
        tag = re.match(r"(\d{2})\.(\d{2})\.(\d{2,4})$", start)
        posted = f"{'20' + tag.group(3) if len(tag.group(3)) == 2 else tag.group(3)}-{tag.group(2)}-{tag.group(1)}" if tag else ""
        out.append(_feed_hit(feed, "sfunify", id=str(j["id"]), title=title, location=ort, remote=_remote_from_location(ort),
                             url=f"{u.scheme}://{u.netloc}/job/{html.unescape(j.get('urlTitle') or 'x')}/{j['id']}-{_param(feed, 'locale', 'de_DE')}/",
                             posted=posted, contract=_contract_from(erstes(j.get("custLimitation")))))
    return out


def fetch_sfunify(feed: dict) -> list[dict]:
    u = urllib.parse.urlparse(feed["url"])
    hits, ids = [], set()
    for seite in range(0, 60):
        body = {"locale": _param(feed, "locale", "de_DE"), "pageNumber": seite, "sortBy": "", "keywords": _param(feed, "suche", ""),
                "location": "", "facetFilters": {}, "brand": "", "skills": [], "categoryId": 0, "alertId": "", "rcmCandidateId": ""}
        data = netz.post_json(f"{u.scheme}://{u.netloc}/services/recruiting/v1/jobs", body)
        neu = [h for h in parse_sfunify(data, feed) if h["id"] not in ids]
        ids |= {h["id"] for h in neu}
        hits += neu
        # HDI: Sortierung wechselt zwischen Seiten – nur bei leerer Seite oder erreichter Gesamtzahl aufhören
        if not data.get("jobSearchResult") or len(ids) >= int(data.get("totalJobs") or 0) or (seite + 1) * 10 >= int(data.get("totalJobs") or 0):
            break
        time.sleep(0.3)
    return hits

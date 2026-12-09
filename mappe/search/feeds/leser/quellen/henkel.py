# Generated file: do not edit. The next update of the job sources overwrites it.
"""Leser für Feeds vom Typ henkel."""
from __future__ import annotations

import time
import urllib.parse
import urllib.request

from .. import netz
from ..basis import _feed_hit, _remote_from_location


def fetch_henkel(feed: dict) -> list[dict]:
    """Henkel: …/queryresults/asJson?startIndex=N&loadCount=20 (höchstens 20 je Abruf), results[] mit id, title, location, link."""
    u = urllib.parse.urlparse(feed["url"])
    hits = []
    for start in range(0, 2000, 20):
        data = netz.get_json(f"{feed['url'].split('?')[0]}?startIndex={start}&loadCount=20")
        for j in data.get("results") or []:
            ort = j.get("location") or ""
            hits.append(_feed_hit(feed, "henkel", id=str(j.get("id")), title=" ".join((j.get("title") or "").split()),
                                  url=f"{u.scheme}://{u.netloc}{j.get('link') or ''}", location=ort, remote=_remote_from_location(ort)))
        if not data.get("results") or not data.get("resultsRemaining"):
            break
        time.sleep(0.3)
    return hits

# Generated file: do not edit. The next update of the job sources overwrites it.
"""Leser für Feeds vom Typ schwarz."""
from __future__ import annotations

import time
import urllib.parse
import urllib.request

from .. import netz
from ..basis import _contract_from, _feed_hit, _muster_passt, _remote_from_location


def parse_schwarz(payload: dict, feed: dict) -> list[dict]:
    """Schwarz-Gruppe-Portale: /api/v1/job/search liefert jobs[] mit id, title, location, url, brand."""
    out = []
    for j in payload.get("jobs") or []:
        jid, title, ort = str(j.get("id") or ""), " ".join((j.get("title") or "").split()), " ".join((j.get("location") or "").split())
        if not jid or not title or not _muster_passt(feed, title, j.get("brand") or ""):
            continue
        out.append(_feed_hit(feed, "schwarz", id=f"GT{jid}", url=j.get("url") or feed["url"], title=title, location=ort,
                             remote="remote" if ort.casefold() == "remote" else _remote_from_location(ort),
                             contract=_contract_from(title)))
    return out


def fetch_schwarz(feed: dict) -> list[dict]:
    u = urllib.parse.urlparse(feed["url"])
    hits, seen = [], set()
    for page in range(1, 21):
        data = netz.get_json(f"{u.scheme}://{u.netloc}/api/v1/job/search?page={page}&perPage=100")
        for h in parse_schwarz(data, feed):
            if h["id"] not in seen:
                seen.add(h["id"])
                hits.append(h)
        pg = data.get("pagination") or {}
        if not data.get("jobs") or page * (pg.get("resultsPerPage") or 100) >= (pg.get("totalCount") or 0):
            break
        time.sleep(0.3)
    return hits

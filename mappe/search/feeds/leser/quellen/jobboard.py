# Generated file: do not edit. The next update of the job sources overwrites it.
"""Leser für Feeds vom Typ jobboard."""
from __future__ import annotations

import urllib.parse
import urllib.request

from .. import netz
from ..basis import _feed_hit, _muster_passt, _remote_from_location


def parse_jobboard(payload: dict, feed: dict) -> list[dict]:
    """Jobboard-Schnittstelle (POST /api/filter/map, z. B. jobs.eon.com, jobs.tuv.com): jobMapPins[].data mit idClient,
    title, company, locations[]. Nur Stellen mit einem Ort in Deutschland; feed_muster prüft die Gesellschaft."""
    host = urllib.parse.urlparse(feed["url"]).netloc
    out, seen = [], set()
    for pin in payload.get("jobMapPins") or []:
        d = pin.get("data") or {}
        jid, title, firma = str(d.get("idClient") or ""), " ".join((d.get("title") or "").split()), d.get("company") or ""
        locs = d.get("locations") or ([{"city": d.get("city"), "countryCode": d.get("countryCode") or d.get("country")}] if d.get("city") else [])
        de = [l.get("city") for l in locs if (l.get("countryCode") or "").upper() == "DE" or l.get("country") in ("Deutschland", "Germany")]
        if not jid or not title or jid in seen or not de or not _muster_passt(feed, firma):
            continue
        seen.add(jid)
        where = ", ".join(dict.fromkeys(c for c in de if c))
        h = _feed_hit(feed, "jobboard", id=jid, url=f"https://{host}/de/job/x/{jid}", title=title, location=where,
                      remote=_remote_from_location(where))
        h["employer"] = firma
        out.append(h)
    return out


def fetch_jobboard(feed: dict) -> list[dict]:
    u = urllib.parse.urlparse(feed["url"])
    body = {"locale": "de", "filterSearchParams": {"searchQuery": "", "filter": {}}}
    return parse_jobboard(netz.post_json(f"{u.scheme}://{u.netloc}/api/filter/map", body), feed)

# Generated file: do not edit. The next update of the job sources overwrites it.
"""Leser für Feeds vom Typ pcsx."""
from __future__ import annotations

import time
import urllib.parse
import urllib.request

from .. import netz
from ..basis import _feed_hit, _param, _remote_from_location, parse_day


def parse_pcsx(payload: dict, feed: dict) -> list[dict]:
    """Eightfold PCSX (GET /api/pcsx/search): data.positions[] mit id, name, standardizedLocations, postedTs,
    department, workLocationOption, positionUrl. feed_param.ohne_abteilung: Abteilungen, die nicht zählen (Infineon ATV)."""
    u = urllib.parse.urlparse(feed["url"])
    ohne = {str(a).upper() for a in _param(feed, "ohne_abteilung") or []}
    out = []
    for j in (payload.get("data") or {}).get("positions") or []:
        title = " ".join((j.get("name") or "").split())
        if not title or not j.get("id") or str(j.get("department") or "").upper() in ohne:
            continue
        orte = j.get("standardizedLocations") or j.get("locations") or []
        ort = "; ".join(orte) if isinstance(orte, list) else str(orte)
        art = (j.get("workLocationOption") or "").lower()
        out.append(_feed_hit(feed, "pcsx", id=str(j["id"]), title=title, location=ort,
                             url=f"{u.scheme}://{u.netloc}{j.get('positionUrl') or '/careers/job/' + str(j['id'])}",
                             remote="remote" if art.startswith("remote") else ("hybrid" if art == "hybrid" else _remote_from_location(ort)),
                             posted=str(parse_day(int(j["postedTs"])) if str(j.get("postedTs") or "").isdigit() else "")))
    return out


def fetch_pcsx(feed: dict) -> list[dict]:
    u = urllib.parse.urlparse(feed["url"])
    domain = _param(feed, "domain") or u.netloc.removeprefix("jobs.")
    hits, ids = [], set()
    for suche in _param(feed, "suche") or [""]:
        for start in range(0, 1000, 10):
            q = urllib.parse.urlencode({"domain": domain, "query": suche, "location": _param(feed, "ort", "Germany"), "start": start})
            data = netz.get_json(f"{u.scheme}://{u.netloc}/api/pcsx/search?{q}")
            roh = (data.get("data") or {}).get("positions") or []
            hits += [h for h in parse_pcsx(data, feed) if h["id"] not in ids and not ids.add(h["id"])]
            if len(roh) < 10 or start + 10 >= int((data.get("data") or {}).get("count") or 0):
                break
            time.sleep(0.3)
    return hits

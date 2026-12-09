# Generated file: do not edit. The next update of the job sources overwrites it.
"""Leser für Feeds vom Typ transnetbw."""
from __future__ import annotations

import re

from ..basis import _contract_from, _feed_hit, _kind_from, _remote_from_location, parse_day


def parse_transnetbw(payload: list, feed: dict) -> list[dict]:
    """Umantis-Daten von TransnetBW als JSON: dbjob_title, umantis_stellen_id, umantis_place_of_work, …"""
    out = []
    for j in payload or []:
        title, sid = " ".join((j.get("dbjob_title") or "").split()), str(j.get("umantis_stellen_id") or "")
        if not title or not sid:
            continue
        where = j.get("umantis_place_of_work") or ""
        rem = j.get("umantis_remote_capable") or ""
        pct = re.search(r"(\d+)\s*%", rem)
        h = _feed_hit(feed, "transnetbw", id=f"TBW-{sid}", url=f"https://jobs.transnetbw.de/Vacancies/{sid}/Description/1", title=title,
                      location=where, remote="hybrid" if pct else _remote_from_location(where),
                      contract=_contract_from(j.get("umantis_contract_limit") or ""),
                      posted=str(parse_day(j.get("job_online_since_as_utc") or j.get("dbjob_date")) or ""))
        h["homeoffice_pct"] = int(pct.group(1)) if pct else None
        h["kind_exclude"] = _kind_from(j.get("umantis_entry_level") or "") or (
            "Teilzeit" if re.fullmatch(r"\s*teilzeit\s*", j.get("umantis_job_type") or "", re.I) else None)
        out.append(h)
    return out

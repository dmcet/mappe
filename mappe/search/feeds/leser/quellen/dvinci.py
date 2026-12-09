# Generated file: do not edit. The next update of the job sources overwrites it.
"""Leser für Feeds vom Typ dvinci."""
from __future__ import annotations

import re

from ..basis import _contract_from, _feed_hit, _kind_from, _muster_passt, _remote_from_location, parse_day


def parse_dvinci(payload, feed: dict) -> list[dict]:
    out, seen = [], set()
    for j in payload if isinstance(payload, list) else payload.get("jobPublications") or []:
        jo = j.get("jobOpening") or {}
        key = jo.get("id") or j.get("id")
        if key in seen:  # gleiche Stelle in mehreren Sprachen veröffentlicht
            continue
        seen.add(key)
        # feed_muster wählt die Gesellschaft in einem Konzernportal (PHOENIX-Portal: nur ADG)
        if not _muster_passt(feed, (jo.get("company") or {}).get("name") or ""):
            continue
        names = [l.get("name") for l in jo.get("locations") or [] if l.get("name")]
        loc = jo.get("location") or ", ".join(names)
        period = jo.get("contractPeriod") or {}
        times = " ".join(f"{t.get('name', '')} {t.get('internalName', '')}" for t in jo.get("workingTimes") or [])
        targets = " ".join(f"{t.get('name', '')} {t.get('internalName', '')}" for t in jo.get("targetGroups") or [])
        h = _feed_hit(feed, "dvinci", id=str(key), url=j.get("jobPublicationURL") or "",
                      title=(j.get("position") or jo.get("name") or "").strip(), location=loc,
                      remote=_remote_from_location(loc),
                      contract=_contract_from(f"{period.get('name', '')} {period.get('internalName', '')}"),
                      posted=str(parse_day(jo.get("createdDate") or j.get("startDate")) or ""))
        part_only = times and re.search(r"teilzeit|part", times, re.I) and not re.search(r"vollzeit|full", times, re.I)
        h["kind_exclude"] = "Teilzeit" if part_only else (None if re.search(r"professional|berufserf|erfahren", targets, re.I) else _kind_from(targets))
        out.append(h)
    return out

# Generated file: do not edit. The next update of the job sources overwrites it.
"""Leser für Feeds vom Typ greenhouse."""
from __future__ import annotations

import urllib.parse
import urllib.request

from ..basis import _feed_hit, _remote_from_location, parse_day


def greenhouse_board(url: str) -> str:
    """Board-Name aus boards-api.greenhouse.io/v1/boards/<board>/jobs oder job-boards[.eu].greenhouse.io/<board>."""
    parts = [p for p in urllib.parse.urlparse(url).path.split("/") if p]
    return parts[parts.index("boards") + 1] if "boards" in parts else parts[0]


def parse_greenhouse(payload: dict, feed: dict) -> list[dict]:
    out = []
    for j in payload.get("jobs") or []:
        loc = ((j.get("location") or {}).get("name") or "").strip()
        out.append(_feed_hit(feed, "greenhouse", id=str(j.get("id") or ""), url=j.get("absolute_url") or "",
                             title=(j.get("title") or "").strip(), location=loc, remote=_remote_from_location(loc),
                             posted=str(parse_day(j.get("first_published") or j.get("updated_at")) or "")))
    return out

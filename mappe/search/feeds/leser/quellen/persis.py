# Generated file: do not edit. The next update of the job sources overwrites it.
"""Leser für Feeds vom Typ persis."""
from __future__ import annotations

import html
import re

from ..basis import _contract_from, _feed_hit, _remote_from_location, _sf_text


PERSIS_ROW = re.compile(r'data-row-link="([^"]*projectID=(\d+)[^"]*)"[^>]*>\s*<div class="lead">(.*?)</div>(.*?)(?=data-row-link=|$)', re.I | re.S)
PERSIS_ORT = re.compile(r'Location">[^<]*</lang>:\s*</span>\s*<span[^>]*>(.*?)</span>', re.I | re.S)


def parse_persis(html_text: str, feed: dict) -> list[dict]:
    """persis-Ausschreibungsübersicht (LfA): je Stelle data-row-link mit projectID, Titel in div.lead, Standort danach."""
    base = feed["url"].split("?")[0]
    out, seen = [], set()
    for link, pid, inner, rest in PERSIS_ROW.findall(html_text):
        title = _sf_text(inner)
        if not title or pid in seen:
            continue
        seen.add(pid)
        ort = _sf_text((PERSIS_ORT.search(rest) or [None, ""])[1])
        out.append(_feed_hit(feed, "persis", id=pid, url=base + html.unescape(link), title=title, location=ort,
                             remote=_remote_from_location(ort), contract=_contract_from(rest)))
    return out

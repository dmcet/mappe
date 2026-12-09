# Generated file: do not edit. The next update of the job sources overwrites it.
"""Leser für Feeds vom Typ ldbv."""
from __future__ import annotations

import re

from ..basis import _feed_hit, _remote_from_location, _sf_text


LDBV_ROW = re.compile(r"<tr\b[^>]*>(.*?)</tr>", re.I | re.S)
LDBV_LINK = re.compile(r'<a\b[^>]*href="\?(\d+)"[^>]*>(.*?)</a>', re.I | re.S)
LDBV_CELL = re.compile(r"<td\b[^>]*>(.*?)</td>", re.I | re.S)


def parse_ldbv(html_text: str, feed: dict) -> list[dict]:
    """Stellenliste des LDBV (/api/Job/list/<Bereich>, eine HTML-Tabelle: Stelle, Standort, Frist, Eingruppierung).
    Die Seite für Menschen ist feed_param.seite (Standard: IT-Seite) mit "?<Nr>"; den Text liefert /api/Job/details/<Nr>."""
    seite = (feed.get("param") or {}).get("seite") or "https://www.ldbv.bayern.de/job/stellenangebote/it.html"
    out = []
    for row in LDBV_ROW.findall(html_text):
        m = LDBV_LINK.search(row)
        if not m:
            continue
        nr, title = m.group(1), _sf_text(m.group(2))
        # Zellen nach dem Link: Standort, Frist, Eingruppierung (die erste Zelle endet dort mit </th>)
        cells = [_sf_text(re.sub(r"<br\s*/?>", ", ", c)) for c in LDBV_CELL.findall(row[m.end():])]
        ort = re.sub(r"(,\s*)+", ", ", cells[0]).strip(" ,") if cells else ""
        h = _feed_hit(feed, "ldbv", id=f"LDBV-{nr}", url=f"{seite}?{nr}", title=title, location=ort,
                      remote=_remote_from_location(ort))
        h["ad_url"] = f"https://www.ldbv.bayern.de/api/Job/details/{nr}"
        out.append(h)
    return out

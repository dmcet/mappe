# Generated file: do not edit. The next update of the job sources overwrites it.
"""Leser für Feeds vom Typ interamt."""
from __future__ import annotations

import re

from ..basis import IA_CELL, IA_ROW, _feed_hit, _muster_passt, _sf_date, _sf_text


def parse_interamt(html_text: str, feed: dict) -> list[dict]:
    """Trefferliste einer Behörde bei Interamt (trefferliste?partner=<Kennung>)."""
    out = []
    for row in IA_ROW.findall(html_text):
        cells = {k: v for k, v in IA_CELL.findall(row)}
        sid = re.search(r"\d{4,}", _sf_text(cells.get("StellenangebotId", "")))
        title = _sf_text(cells.get("Stellenbezeichnung", ""))
        if not sid or not title or not _muster_passt(feed, title):
            continue
        ort = " ".join(dict.fromkeys(_sf_text(cells.get(k, "")) for k in ("PLZOrte", "Ort", "Einsatzort") if cells.get(k)))
        dienst = _sf_text(cells.get("Dienstort", ""))
        h = _feed_hit(feed, "interamt", id=f"IA-{sid.group(0)}", url=f"https://interamt.de/koop/app/stelle?id={sid.group(0)}",
                      title=title, location=ort, posted=_sf_date(_sf_text(cells.get("Von", ""))),
                      remote="hybrid" if re.search(r"hybrid", dienst, re.I) else ("remote" if re.search(r"mobil|remote|homeoffice", dienst, re.I) else None))
        out.append(h)
    return out

# Generated file: do not edit. The next update of the job sources overwrites it.
"""Leser für Feeds vom Typ jobitem."""
from __future__ import annotations

import html
import re
import urllib.parse
import urllib.request

from ..basis import _feed_hit, _sf_date, _sf_text, link_basis


JOBITEM = re.compile(r'<div\b[^>]*class="job-item"[^>]*data-job-search-text="([^"]*)"[^>]*>(.*?)(?=<div\b[^>]*class="job-item"|$)', re.I | re.S)


def parse_jobitem(html_text: str, feed: dict, base_url: str) -> list[dict]:
    """Liste aus <div class="job-item" data-job-search-text="Titel"> mit Link /job/<slug>-<Nr>/ (Uniklinikum Erlangen).
    Der Linktext ist nur "Zum Stellenangebot", deshalb kommt der Titel aus dem Attribut."""
    out, seen = [], set()
    base_url = link_basis(html_text, base_url)
    for title, block in JOBITEM.findall(html_text):
        title = _sf_text(title)
        m = re.search(r'href="([^"]*/job/[^"]*)"', block)
        if not title or not m:
            continue
        url = urllib.parse.urljoin(base_url, html.unescape(m.group(1)))
        # Nummer am Ende des Slugs ("…-m-w-d-14202/"); Jahreszahlen wie "…-2027/" sind keine Kennung
        m_id = re.search(r"-(\d{5,})/?$", urllib.parse.urlparse(url).path)
        jid = m_id.group(1) if m_id else url
        if jid in seen:
            continue
        seen.add(jid)
        day = re.search(r"Veröffentlicht:</strong>.*?(\d{2}\.\d{2}\.\d{4})", block, re.S)
        out.append(_feed_hit(feed, "jobitem", id=jid, url=url, title=title, posted=_sf_date(day.group(1)) if day else ""))
    return out

# Generated file: do not edit. The next update of the job sources overwrites it.
"""Leser für Feeds vom Typ successfactors."""
from __future__ import annotations

import html
import re
import time
import urllib.parse
import urllib.request

from .. import netz
from ..basis import _feed_hit, _remote_from_location, _sf_date, _sf_text, link_basis


# SAP SuccessFactors Career Site Builder: Suchseite /search/?q=…&locationsearch=… ist serverseitig
# gerendert, je Seite 25 Zeilen (<tr class="data-row">), weiter mit &startrow=25, 50, …
SF_ROW = re.compile(r'<tr\b[^>]*class="[^"]*data-row[^"]*"[^>]*>(.*?)</tr>', re.I | re.S)
SF_TITLE = re.compile(r'<a\b[^>]*class="[^"]*jobTitle-link[^"]*"[^>]*href="([^"]+)"[^>]*>(.*?)</a>'
                      r'|<a\b[^>]*href="([^"]+)"[^>]*class="[^"]*jobTitle-link[^"]*"[^>]*>(.*?)</a>', re.I | re.S)
SF_SPAN = '<span\\b[^>]*class="[^"]*{}[^"]*"[^>]*>(.*?)</span>'


def parse_successfactors(html_text: str, feed: dict, base_url: str) -> list[dict]:
    out, seen = [], set()
    base_url = link_basis(html_text, base_url)
    rows = SF_ROW.findall(html_text) or [html_text]  # ohne Tabelle: nur die Titel-Links
    for row in rows:
        for m in SF_TITLE.finditer(row):
            href, inner = (m.group(1), m.group(2)) if m.group(1) else (m.group(3), m.group(4))
            url = urllib.parse.urljoin(base_url, html.unescape(href))
            jid = (re.search(r"/(\d{5,})/?(?:\?|$)", url) or re.search(r"(\d{5,})", url) or [None, url])[1]
            title = _sf_text(inner)
            if not title or jid in seen:
                continue
            seen.add(jid)
            loc = _sf_text((re.search(SF_SPAN.format("jobLocation"), row, re.I | re.S) or [None, ""])[1]) if row is not html_text else ""
            day = _sf_text((re.search(SF_SPAN.format("jobDate"), row, re.I | re.S) or [None, ""])[1]) if row is not html_text else ""
            out.append(_feed_hit(feed, "successfactors", id=jid, url=url, title=title, location=loc,
                                 remote=_remote_from_location(loc), posted=_sf_date(day)))
    return out


def fetch_successfactors(feed: dict, max_rows: int = 300) -> list[dict]:
    url, hits, seen = feed["url"], [], set()
    start, groesse = 0, 25
    while start < max_rows:
        page_url = url if not start else f"{url}{'&' if '?' in url else '?'}startrow={start}"
        text = netz.get_text(page_url)
        got = [h for h in parse_successfactors(text, feed, url) if h["id"] not in seen]
        if not got:
            break
        seen.update(h["id"] for h in got)
        hits += got
        # Seitengröße und Gesamtzahl aus "Results 1 – 10 of 79" / "Ergebnisse 1 – 25 von 38" (Uniper: 10 je Seite)
        m = re.search(r"(?:Results|Ergebnisse|Showing|Es werden)\D{0,20}(\d+)\s*(?:to|bis|–|-)\s*(\d+)\s*(?:of|von)\s*(\d+)", text, re.I)
        if m:
            groesse = max(1, int(m.group(2)) - int(m.group(1)) + 1) if not start else groesse
            if int(m.group(2)) >= int(m.group(3)):
                break
        elif len(got) < groesse:
            break
        start += groesse
        time.sleep(0.3)
    return hits

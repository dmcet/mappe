# Generated file: do not edit. The next update of the job sources overwrites it.
"""Leser für Feeds vom Typ concludis: die Gesamtliste offener Stellen eines concludis-Stellenportals."""
from __future__ import annotations

import html
import re
import urllib.parse

from .. import netz
from ..basis import _feed_hit, _muster_passt

# Die Gesamtliste hat bei allen Kunden dieselbe Adresse (steht so im Skript des Portals, bewerber/jobportal.js)
LISTE = "/prj/lst/a181a603769c1f98ad927e7367c7aa51/GesamtlisteOffenePositionen.htm"
ZEILE = re.compile(r"""cJobboard\.openJob\(\s*['"]([^'"]+)['"]\s*\)[^>]*>(.*?)</div>""", re.I | re.S)


def liste_url(url: str) -> str:
    """Adresse der Gesamtliste: eine Listenadresse bleibt, sonst der Host plus LISTE."""
    u = urllib.parse.urlparse(url)
    if "/prj/lst/" in u.path:
        return url
    return f"{u.scheme or 'https'}://{u.netloc}{LISTE}"


def parse_concludis(text: str, feed: dict) -> list[dict]:
    """Stellen aus einer concludis-Liste (direkt abgerufen oder von der Karriereseite im Browser eingebettet)."""
    out, seen = [], set()
    for m in ZEILE.finditer(text):
        url = html.unescape(m.group(1)).strip()
        title = " ".join(html.unescape(re.sub(r"<[^>]+>", " ", m.group(2))).split())
        nr = re.search(r"/prj/shw/[^/]+/(\d+)/", url)
        key = nr.group(1) if nr else url.split("?")[0]
        if not title or key in seen or not _muster_passt(feed, title, url):
            continue
        seen.add(key)
        out.append(_feed_hit(feed, "concludis", id=key, url=url, title=title))
    return out


def fetch_concludis(feed: dict) -> list[dict]:
    return parse_concludis(netz.get_text(liste_url(feed["url"])), feed)

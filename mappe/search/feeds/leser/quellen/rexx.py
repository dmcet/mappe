# Generated file: do not edit. The next update of the job sources overwrites it.
"""Leser für Feeds vom Typ rexx."""
from __future__ import annotations

import html
import re
import urllib.parse
import urllib.request

from ..basis import REXX_HEAD, _feed_hit, _remote_from_location, fetch_seiten, link_basis


# rexx-Portale: jede Stelle hat eine eigene Seite ".../<Titel>-de-j<Nummer>.html" (auch -en-j…, Paessler: -eng-j…)
REXX_LINK = re.compile(r"<a\b[^>]*?href=[\"']([^\"']*?-[a-z]{2,3}-j(\d+)\.html[^\"']*)[\"'][^>]*>(.*?)</a>", re.I | re.S)
REXX_INFO = re.compile(r'<div\b[^>]*class="[^"]*info_item[^"]*"[^>]*>(.*?)</div>', re.I | re.S)


def parse_rexx(html_text: str, feed: dict, base_url: str) -> list[dict]:
    """Stellenliste eines rexx-Portals aus dem HTML (ohne Browser). Ort steht nicht verlässlich im Link."""
    out, seen = [], set()
    base_url = link_basis(html_text, base_url)
    for href, jid, inner in REXX_LINK.findall(html_text):
        # Steht der Titel als Überschrift im Link (ADAC: <h2 class="title">, darunter Ort, Gesellschaft, Kategorie),
        # nur die Überschrift nehmen; der erste Info-Kasten danach ist der Ort
        kopf = REXX_HEAD.search(inner)
        title = " ".join(html.unescape(re.sub(r"<[^>]+>", " ", kopf.group(1) if kopf else inner)).split())
        if not title or jid in seen:
            continue
        seen.add(jid)
        ort = REXX_INFO.search(inner) if kopf else None
        ort = " ".join(html.unescape(re.sub(r"<[^>]+>", " ", ort.group(1))).split()) if ort else ""
        out.append(_feed_hit(feed, "rexx", id=jid, url=urllib.parse.urljoin(base_url, html.unescape(href)), title=title,
                             location=ort, remote=_remote_from_location(ort)))
    return out


def fetch_rexx(feed: dict) -> list[dict]:
    """rexx-Liste; mit feed_param {"seite": NAME} alle Seiten (NAME=2, 3, … bis keine neue Stelle mehr kommt)."""
    return fetch_seiten(feed, lambda text: parse_rexx(text, feed, feed["url"]))

# Generated file: do not edit. The next update of the job sources overwrites it.
"""Leser für Feeds vom Typ avature."""
from __future__ import annotations

import html
import re
import time
import urllib.parse

from .. import netz
from ..basis import _feed_hit, _remote_from_location, link_basis

# Titel-Link einer Stelle: <a … href="…/JobDetail/<slug>/<id>">Titel</a>; "Apply"/"Share" zeigen auf andere Adressen
TITEL = re.compile(r'<a\b[^>]*href="(?P<url>[^"]*/JobDetail/[^"]*?/(?P<id>\d+))"[^>]*>(?P<titel>.*?)</a>', re.I | re.S)
UNTERZEILE = re.compile(r'class="[^"]*__subtitle[^"]*"[^>]*>(?P<text>.*?)</div>', re.I | re.S)
GESAMT = re.compile(r"\bof\s+(\d+)\s+results|\bvon\s+(\d+)\s+(?:Ergebnissen|Treffern)", re.I)


def _text(fragment: str) -> str:
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", fragment or "")).split())


def parse_avature(text: str, feed: dict, basis: str) -> list[dict]:
    """Avature-Stellenliste (…/careers/SearchJobs): je Stelle ein Titel-Link auf JobDetail/<slug>/<id>; die Unterzeile
    danach (Bereich | Land | Ort | Gesellschaft) wird als Ort genommen."""
    out, ids = [], set()
    basis = link_basis(text, basis)
    treffer = list(TITEL.finditer(text))
    for i, m in enumerate(treffer):
        title = _text(m.group("titel"))
        if not title or m.group("id") in ids:
            continue
        ids.add(m.group("id"))
        ende = treffer[i + 1].start() if i + 1 < len(treffer) else len(text)
        u = UNTERZEILE.search(text, m.end(), ende)
        ort = " | ".join(t for t in (x.strip() for x in _text(u.group("text")).split("|")) if t) if u else ""
        out.append(_feed_hit(feed, "avature", id=m.group("id"), title=title, location=ort,
                             url=urllib.parse.urljoin(basis, html.unescape(m.group("url"))), remote=_remote_from_location(ort)))
    return out


def fetch_avature(feed: dict) -> list[dict]:
    """feed_url = Stellenliste https://<firma>/careers/SearchJobs; weitere Seiten über jobOffset (Schritt = Stellen auf der
    ersten Seite), bis die genannte Gesamtzahl erreicht ist oder eine Seite nichts Neues bringt."""
    url = feed["url"].split("?")[0].rstrip("/")
    erste = netz.get_text(url)
    hits = parse_avature(erste, feed, url)
    m = GESAMT.search(_text(erste))
    gesamt = int(m.group(1) or m.group(2)) if m else 0
    schritt, ids = len(hits), {h["id"] for h in hits}
    for n in range(1, 40):
        if not schritt or len(ids) >= gesamt:
            break
        neu = [h for h in parse_avature(netz.get_text(f"{url}/?jobOffset={n * schritt}"), feed, url) if h["id"] not in ids]
        if not neu:
            break
        ids |= {h["id"] for h in neu}
        hits += neu
        time.sleep(0.3)
    return hits

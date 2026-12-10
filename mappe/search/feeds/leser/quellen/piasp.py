# Generated file: do not edit. The next update of the job sources overwrites it.
"""Leser für Feeds vom Typ piasp: Bewerber-Web von P&I (<kunde>.pi-asp.de/bewerber-web), .

Die Seite lädt ihre Stellen verschlüsselt per GWT-RPC; lesbar ist nur die im Browser gezeichnete Tabelle. Der Leser
braucht deshalb Playwright (sammler/browser.py) wie der Typ browser und blättert über "Nächste Seite".
"""
from __future__ import annotations

import html
import importlib
import re

from ..basis import _feed_hit, _remote_from_location

ZEILE = re.compile(r'<tr\b[^>]*data-uin="row-(?P<id>[0-9a-fA-F-]{8,})"[^>]*>(?P<zellen>.*?)</tr>', re.S)
ZELLE = re.compile(r"<td\b[^>]*>(.*?)</td>", re.S)
WEITER = "Nächste Seite"


def _text(fragment: str) -> str:
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", fragment or "")).split())


def piasp_link(url: str, kennung: str) -> str:
    """Direktlink auf eine Stelle: die Listenadresse mit #position,id=<Kennung> (so teilt die Seite selbst)."""
    return f"{url.split('#')[0]}#position,id={kennung}"


def parse_piasp(text: str, feed: dict) -> list[dict]:
    """Gerenderte Positionstabelle: je Zeile data-uin="row-<Kennung>", Zellen Positionsname, Anstellungsort, …"""
    out = []
    for m in ZEILE.finditer(text):
        zellen = [_text(z) for z in ZELLE.findall(m.group("zellen"))]
        if not zellen or not zellen[0]:
            continue
        ort = zellen[1] if len(zellen) > 1 else ""
        out.append(_feed_hit(feed, "piasp", id=m.group("id"), title=zellen[0], location=ort,
                             url=piasp_link(feed["url"], m.group("id")), remote=_remote_from_location(ort)))
    return out


def fetch_piasp(feed: dict) -> list[dict]:
    """feed_url = Liste https://<kunde>.pi-asp.de/bewerber-web/?companyEid=…&tenant=&lang=D (wie auf der Karriereseite)."""
    try:
        browser = importlib.import_module("sammler.browser")  # nur mit Playwright vorhanden (Sammellauf)
    except ImportError as e:
        raise RuntimeError(f"Browser-Abruf nicht möglich: {e}") from e
    hits, ids = [], set()
    for seite in browser.render_seiten(feed["url"], WEITER):
        for h in parse_piasp(seite, feed):
            if h["id"] not in ids:
                ids.add(h["id"])
                hits.append(h)
    return hits

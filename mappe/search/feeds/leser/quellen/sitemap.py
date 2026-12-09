# Generated file: do not edit. The next update of the job sources overwrites it.
"""Leser für Feeds vom Typ sitemap."""
from __future__ import annotations

import html
import re
import urllib.parse
import urllib.request

from .. import netz
from ..basis import _feed_hit, _param


SITEMAP_LOC = re.compile(r"<(?:\w+:)?loc>\s*(.*?)\s*</(?:\w+:)?loc>", re.S)  # auch mit Namensraum-Präfix
SITEMAP_FUELL = {"m", "w", "d", "f", "x"}  # "-m-w-d" am Ende des Slugs


def parse_sitemap(xml_text: str, feed: dict) -> list[dict]:
    """Stellen aus einer Sitemap: jede <loc>, die feed_muster trifft, ist eine Anzeige. Kennung ist die
    Nummer am Ende (feed_param.id_muster), der Titel kommt aus dem Slug (ohne Umlaute, ohne Ort; die Einzelprüfung
    liest die Anzeige selbst)."""
    muster = re.compile(feed["muster"]) if feed.get("muster") else None
    id_muster = re.compile(_param(feed, "id_muster", r"-(\d+)/?$"))
    out, schon = [], set()
    for loc in SITEMAP_LOC.findall(xml_text or ""):
        url = html.unescape(loc)
        if muster and not muster.search(url):
            continue
        m = id_muster.search(url)
        if not m or m.group(1) in schon:
            continue
        schon.add(m.group(1))
        slug = urllib.parse.unquote(url.rstrip("/").rsplit("/", 1)[-1])
        slug = re.sub(rf"[-_]*{re.escape(m.group(1))}$", "", re.sub(r"\.html?$", "", slug))
        teile = [t for t in re.split(r"[-_]+", slug) if t]
        geschlecht = ""
        while teile and teile[-1].lower() in SITEMAP_FUELL:
            teile.pop()
            geschlecht = " (m/w/d)"
        titel = " ".join(teile)
        out.append(_feed_hit(feed, "sitemap", id=m.group(1), url=url, title=(titel[:1].upper() + titel[1:] + geschlecht).strip()))
    return out


def fetch_sitemap(feed: dict) -> list[dict]:
    """feed_url ist eine Sitemap oder ein Sitemap-Index; beim Index gilt der Eintrag, der feed_param.sitemap enthält
    (Adresse jedes Mal neu aus dem Index, weil sich die Prüfsumme darin ändern kann)."""
    text = netz.get_text(feed["url"])
    if re.search(r"<(?:\w+:)?sitemapindex", text):
        teil = _param(feed, "sitemap", "")
        locs = [html.unescape(l) for l in SITEMAP_LOC.findall(text)]
        ziel = next((l for l in locs if teil and teil in l), None)
        if not ziel:
            raise RuntimeError(f"Sitemap-Index ohne Eintrag {teil!r}")
        text = netz.get_text(ziel)
    if not SITEMAP_LOC.search(text):
        raise RuntimeError("keine Sitemap (Sperr- oder Prüfseite?)")
    return parse_sitemap(text, feed)

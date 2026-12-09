# Generated file: do not edit. The next update of the job sources overwrites it.
"""Leser für Feeds vom Typ elastic."""
from __future__ import annotations

import html
import re
import urllib.parse
import urllib.request

from .. import netz
from ..basis import _feed_hit, _muster_passt, _remote_from_location


def _kennung(src: dict, treffer: dict) -> str:
    """Kennung der Stelle. NÜRNBERGER: "uid" ist bei jeder Stelle der Seitentyp ("stellendetail"); eindeutig ist nur die
    Nummer des Treffers im Index (_id). Bis 05.12.2026 hatten deshalb alle Stellen dieselbe Kennung."""
    for k in (src.get("uid"), src.get("id")):
        if k and re.search(r"\d", str(k)):
            return str(k)
    return str(treffer.get("_id") or src.get("uid") or src.get("id") or "")


def parse_elastic(payload: dict, feed: dict, base_url: str) -> list[dict]:
    """Suchindex (Elasticsearch) einer Karriereseite, z. B. NÜRNBERGER: hits.hits[]._source mit title, live_url."""
    out = []
    for hit_ in (payload.get("hits") or {}).get("hits") or []:
        src = hit_.get("_source") or {}
        title = " ".join(html.unescape(str(src.get("title") or "")).split())
        inhalt = src.get("content")
        erster = inhalt[0] if isinstance(inhalt, list) and inhalt and isinstance(inhalt[0], dict) else {}
        if not title or title.casefold() in ("stellenangebote", "stellenangebot", "karriere", "jobs"):
            # NÜRNBERGER: "title" ist der Seitentitel, der Stellentitel steht im Inhalt
            kandidaten = [erster.get(k) for k in ("jobTitle", "jobtitle", "positionTitle", "headline", "title", "name")]
            title = " ".join(html.unescape(str(next((k for k in kandidaten if k), src.get("description") or ""))).split())[:200]
        if not title or not _muster_passt(feed, title, src.get("live_url")):
            continue
        tags = src.get("tags")
        ort = erster.get("location")
        if ort:  # NÜRNBERGER: Ort im Inhalt (Text, Liste oder {"id": …, "name": "Nürnberg"})
            name = lambda o: str(o.get("name") or "") if isinstance(o, dict) else str(o)  # noqa: E731
            where = ", ".join(n for n in map(name, ort if isinstance(ort, list) else [ort]) if n)
        else:
            where = ", ".join(t for t in tags if isinstance(t, str))[:120] if isinstance(tags, list) else str(tags or "")[:120]
        out.append(_feed_hit(feed, "elastic", id=_kennung(src, hit_),
                             url=urllib.parse.urljoin(base_url, src.get("live_url") or ""), title=title, location=where,
                             remote=_remote_from_location(where)))
    return out


def fetch_elastic(feed: dict) -> list[dict]:
    body = {"size": 1000, "from": 0, "query": {"match_all": {}}}
    return parse_elastic(netz.post_json(feed["url"], body), feed, feed["url"])

# Generated file: do not edit. The next update of the job sources overwrites it.
"""Leser für Feeds vom Typ rss."""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET

from ..basis import _feed_hit, _remote_from_location, parse_day


def parse_rss(xml_text: str, feed: dict) -> list[dict]:
    """RSS 2.0, inkl. Teamtailor-Erweiterungen (remoteStatus, tt:locations)."""
    out = []
    for item in ET.fromstring(xml_text).iter("item"):
        def find_local(name):
            return [e for e in item.iter() if e.tag.rsplit("}", 1)[-1] == name]
        get = lambda tag: (item.findtext(tag) or "").strip()  # noqa: E731
        locs = []
        for l in find_local("location"):
            parts = [(e.text or "").strip() for e in l.iter() if e is not l and e.tag.rsplit("}", 1)[-1] in ("city", "name")]
            locs.append(next((p for p in parts if p), " ".join((t or "").strip() for t in l.itertext()).strip()))
        loc = ", ".join(dict.fromkeys(x for x in locs if x))
        status = " ".join((e.text or "") for e in find_local("remoteStatus")).lower()
        remote = "remote" if "fully" in status or "remote" == status.strip() else ("hybrid" if "hybrid" in status else _remote_from_location(loc))
        out.append(_feed_hit(feed, "rss", id=get("guid") or get("link"), url=get("link"), title=get("title"),
                             location=loc, remote=remote, posted=str(parse_day(get("pubDate")) or "")))
    if out:
        return out
    # Atom (rexx: rss_generator-rss0.php?unit=…): <entry> mit title, link href, id, updated
    for e in ET.fromstring(xml_text).iter():
        if e.tag.rsplit("}", 1)[-1] != "entry":
            continue
        kind = {c.tag.rsplit("}", 1)[-1]: c for c in e}
        link = kind.get("link")
        href = link.get("href") if link is not None else ""
        title = " ".join(((kind["title"].text if "title" in kind else "") or "").split())
        if not title or not href:
            continue
        jid = re.search(r"-j(\d+)\.html", href)
        out.append(_feed_hit(feed, "rss", id=jid.group(1) if jid else ((kind["id"].text if "id" in kind else "") or href),
                             url=href, title=title,
                             posted=str(parse_day((kind["updated"].text if "updated" in kind else "") or "") or "")))
    return out

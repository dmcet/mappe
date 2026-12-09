# Generated file: do not edit. The next update of the job sources overwrites it.
"""Leser für Feeds vom Typ personio."""
from __future__ import annotations

import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

from ..basis import _contract_from, _feed_hit, _kind_from, _muster_passt, _remote_from_location, parse_day


def parse_personio(xml_text: str, feed: dict) -> list[dict]:
    host = urllib.parse.urlparse(feed["url"]).netloc
    out = []
    for p in ET.fromstring(xml_text).iter("position"):
        get = lambda tag: (p.findtext(tag) or "").strip()  # noqa: E731
        offices = [get("office"), *[(o.text or "").strip() for o in p.findall("additionalOffices/office")]]
        # feed_muster grenzt ein Personio-Konto auf eine Tochter ein (OPEN MIND → Hummingbird Systems)
        if not _muster_passt(feed, get("subcompany"), get("name"), *offices, get("department")):
            continue
        loc = ", ".join(dict.fromkeys(o for o in offices if o))
        etype, schedule = get("employmentType"), get("schedule")
        h = _feed_hit(feed, "personio", id=get("id"), url=f"https://{host}/job/{get('id')}?language=de",
                      title=get("name"), location=loc, remote=_remote_from_location(loc),
                      contract=_contract_from(etype), posted=str(parse_day(get("createdAt")) or ""))
        h["kind_exclude"] = _kind_from(etype) or ("Teilzeit" if schedule == "part-time" else None)
        out.append(h)
    return out

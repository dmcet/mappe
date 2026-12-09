# Generated file: do not edit. The next update of the job sources overwrites it.
"""Leser für Feeds vom Typ myjobshop."""
from __future__ import annotations

import json
import re
import urllib.parse
import urllib.request

from .. import netz
from ..basis import _feed_hit, _remote_from_location
from ..netz import UA


# my-job-shop (VAG): Typesense mit einem kurzlebigen, auf die Firma beschränkten Suchschlüssel, den die
# Seite selbst ausliefert. Der Schlüssel ist Base64 und enthält ein JSON mit "filter_by".
MJS_KEY = re.compile(r"[A-Za-z0-9+/]{40,}={0,2}")


def myjobshop_key(page_text: str) -> str | None:
    import base64
    for cand in MJS_KEY.findall(urllib.parse.unquote(page_text)):
        try:
            raw = base64.b64decode(cand + "=" * (-len(cand) % 4)).decode("utf-8", "replace")
        except (ValueError, TypeError):
            continue
        if '"filter_by"' in raw:
            return cand
    return None


def parse_myjobshop(payload: dict, feed: dict, base_url: str) -> list[dict]:
    out = []
    for res in payload.get("results") or []:
        for hit_ in res.get("hits") or []:
            d = hit_.get("document") or {}
            title = " ".join(str(d.get("title") or "").split())
            if not title:
                continue
            loc = d.get("location") or d.get("full_address") or ""
            where = ", ".join(loc) if isinstance(loc, list) else str(loc)
            link = (d.get("url") or d.get("link") or d.get("offer_url") or d.get("application_url")
                    or (f"/offer/{d.get('id')}" if d.get("id") else ""))
            out.append(_feed_hit(feed, "myjobshop", id=str(d.get("id") or d.get("external_id") or link), title=title,
                                 url=urllib.parse.urljoin(base_url, link), location=where, remote=_remote_from_location(where)))
    return out


def fetch_myjobshop(feed: dict) -> list[dict]:
    key = myjobshop_key(netz.get_text(feed["url"]))
    if not key:
        raise RuntimeError("Suchschlüssel nicht in der Seite gefunden")
    api = "https://api.my-job-shop.com/api/typesense/multi_search?x-typesense-api-key=" + urllib.parse.quote(key)
    body = json.dumps({"searches": [{"collection": "offers", "q": "*", "query_by": "title", "per_page": 250, "page": 1}]})
    data = json.loads(netz._fetch(api, {**UA, "Content-Type": "text/plain", "Accept": "application/json"}, body.encode()))
    return parse_myjobshop(data, feed, feed["url"])

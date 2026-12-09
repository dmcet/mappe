# Generated file: do not edit. The next update of the job sources overwrites it.
"""Leser für Feeds vom Typ jibe."""
from __future__ import annotations

import re
import urllib.parse
import urllib.request

from .. import netz
from ..basis import _contract_from, _feed_hit, _kind_from, _muster_passt, _remote_from_location, html_to_text, parse_day


def parse_jibe(payload: dict, feed: dict) -> list[dict]:
    """iCIMS/Jibe (GET /api/jobs): jobs[].data mit req_id, slug, title, full_location, posted_date, description.
    Die Beschreibung wird als ad_text mitgegeben (kein zweiter Abruf für den Anzeigentext)."""
    u = urllib.parse.urlparse(feed["url"])
    out = []
    for item in payload.get("jobs") or []:
        j = item.get("data") or {}
        title = " ".join((j.get("title") or "").split())
        if not title or not _muster_passt(feed, title, j.get("department")):
            continue
        where = j.get("full_location") or j.get("city") or ""
        remote = "remote" if re.search(r"remote", f"{j.get('location_type') or ''} {where} {title}", re.I) else _remote_from_location(where)
        h = _feed_hit(feed, "jibe", id=str(j.get("req_id") or j.get("slug") or ""), title=title, location=where, remote=remote,
                      url=f"{u.scheme}://{u.netloc}/careers-home/jobs/{j.get('slug') or j.get('req_id')}?lang={j.get('language') or 'en-us'}",
                      contract=_contract_from(j.get("employment_type") or ""), posted=str(parse_day(j.get("posted_date")) or ""))
        h["kind_exclude"] = _kind_from(j.get("employment_type") or "") or ("Teilzeit" if "PART" in (j.get("employment_type") or "") else None)
        teile: list[str] = []
        for k in ("description", "responsibilities", "qualifications"):  # bei AMD stehen sie teils doppelt
            t = html_to_text(j.get(k) or "")
            if t and not any(t in x for x in teile):
                teile.append(t)
        text = "\n\n".join(teile)
        if text:
            h["ad_text"] = text
        out.append(h)
    return out


def fetch_jibe(feed: dict, limit: int = 100) -> list[dict]:
    hits = []
    for page in range(1, 11):
        sep = "&" if "?" in feed["url"] else "?"
        data = netz.get_json(f"{feed['url']}{sep}page={page}&limit={limit}")
        got = parse_jibe(data, feed)
        hits += got
        if page * limit >= int(data.get("totalCount") or 0) or not data.get("jobs"):
            break
    return hits

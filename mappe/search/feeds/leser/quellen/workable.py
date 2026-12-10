# Generated file: do not edit. The next update of the job sources overwrites it.
"""Leser für Feeds vom Typ workable."""
from __future__ import annotations

import urllib.parse

from .. import netz
from ..basis import _contract_from, _feed_hit, _kind_from, _remote_from_location, parse_day


def workable_konto(url: str) -> str:
    """Konto aus https://apply.workable.com/<konto>/… bzw. …/api/v1/widget/accounts/<konto>."""
    teile = [t for t in urllib.parse.urlparse(url).path.split("/") if t]
    if "accounts" in teile and teile.index("accounts") + 1 < len(teile):
        return teile[teile.index("accounts") + 1]
    return teile[0] if teile else ""


def parse_workable(payload: dict, feed: dict) -> list[dict]:
    """Workable-Widget (GET https://apply.workable.com/api/v1/widget/accounts/<konto>): jobs[] mit title, shortcode,
    url, city, country, locations[], telecommuting, employment_type, published_on."""
    out = []
    for j in payload.get("jobs") or []:
        title = " ".join((j.get("title") or "").split())
        kennung = j.get("shortcode") or j.get("url")
        if not title or not kennung:
            continue
        orte = [", ".join(x for x in (l.get("city"), l.get("country")) if x) for l in j.get("locations") or [] if not l.get("hidden")]
        ort = "; ".join(o for o in orte if o) or ", ".join(x for x in (j.get("city"), j.get("country")) if x)
        art = j.get("employment_type") or ""
        h = _feed_hit(feed, "workable", id=str(kennung), url=j.get("url") or j.get("shortlink") or "", title=title, location=ort,
                      remote="remote" if j.get("telecommuting") else _remote_from_location(ort), contract=_contract_from(art),
                      posted=str(parse_day(j.get("published_on") or j.get("created_at")) or ""))
        h["kind_exclude"] = _kind_from(art) or ("Teilzeit" if "part" in art.lower() else None)
        out.append(h)
    return out


def fetch_workable(feed: dict) -> list[dict]:
    """feed_url = Karriereseite https://apply.workable.com/<konto>/; abgefragt wird das öffentliche Widget des Kontos."""
    return parse_workable(netz.get_json(f"https://apply.workable.com/api/v1/widget/accounts/{workable_konto(feed['url'])}"), feed)

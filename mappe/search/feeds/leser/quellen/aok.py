# Generated file: do not edit. The next update of the job sources overwrites it.
"""Leser für Feeds vom Typ aok."""
from __future__ import annotations


from ..basis import _feed_hit, _muster_passt, _remote_from_location, parse_day


def parse_aok(payload: list, feed: dict) -> list[dict]:
    """AOK-Karriereportal: /karriere/applications.json mit allen Stellen aller AOKs (und kubus IT).
    feed_muster wählt die Gesellschaft (geprüft gegen recruiting_company, job_number, Titel)."""
    out = []
    for j in payload or []:
        firma = j.get("recruiting_company") or ""
        title = (j.get("job_ad_title") or j.get("job_title") or "").strip()
        if not title or not _muster_passt(feed, firma, j.get("job_number"), title):
            continue
        locs = j.get("locations") or []
        where = ", ".join(dict.fromkeys(l.get("city") or l.get("name") or "" for l in locs if l)) or firma
        slug = (j.get("slug") or "").strip("/")
        url = (j.get("url") or (f"https://www.aok.de/karriere/stellenangebote/{slug}/" if slug else "")
               or j.get("application_url") or "")
        out.append(_feed_hit(feed, "aok", id=str(j.get("id") or j.get("job_number") or ""), url=url, title=title,
                             location=where, remote=_remote_from_location(where),
                             posted=str(parse_day(j.get("posting_start_date")) or "")))
    return out

# Generated file: do not edit. The next update of the job sources overwrites it.
"""Leser für Feeds vom Typ softgarden."""
from __future__ import annotations

import html
import re
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta

from .. import netz
from ..basis import _feed_hit, _kind_from, _remote_from_location, parse_day


def parse_softgarden(payload: dict, feed: dict, base_url: str) -> list[dict]:
    out = []
    for j in payload.get("jobs") or []:
        title = " ".join(html.unescape(j.get("title") or "").split())
        if not title:
            continue
        where = j.get("geoLocationName") or ""
        h = _feed_hit(feed, "softgarden", id=str(j.get("jobPostingId") or ""), url=urllib.parse.urljoin(base_url, j.get("link") or ""),
                      title=title, location=where, remote=_remote_from_location(where), posted=str(parse_day(j.get("date")) or ""))
        h["kind_exclude"] = _kind_from(j.get("careerLevel") or "") or (
            "Teilzeit" if re.fullmatch(r"\s*teilzeit\s*", j.get("workTime") or "", re.I) else None)
        out.append(h)
    return out


def parse_jobfeed(payload: dict, feed: dict) -> list[dict]:
    """schema.org-DataFeed mit JobPostings (softgarden-Karriereseiten auf eigener Domain: /jobs.feed.json)."""
    out = []
    for el in payload.get("dataFeedElement") or []:
        j = el.get("item") or el
        title = " ".join(html.unescape(j.get("title") or "").split())
        if not title or not j.get("url"):
            continue
        orte = j.get("jobLocation") or []
        orte = orte if isinstance(orte, list) else [orte]
        where = ", ".join(dict.fromkeys(a.get("addressLocality") for a in ((o or {}).get("address") or {} for o in orte)
                                        if isinstance(a, dict) and a.get("addressLocality")))
        tele = "TELECOMMUTE" in str(j.get("jobLocationType") or "").upper()
        art = " ".join(j.get("employmentType") if isinstance(j.get("employmentType"), list) else [str(j.get("employmentType") or "")])
        kennung = j.get("identifier")
        kennung = kennung.get("value") if isinstance(kennung, dict) else kennung
        h = _feed_hit(feed, "softgarden", id=str(kennung or j["url"]),
                      url=j["url"], title=title, location=where, remote="remote" if tele else _remote_from_location(where),
                      posted=str(parse_day(j.get("datePosted")) or ""))
        h["kind_exclude"] = ("Teilzeit" if re.fullmatch(r"\s*PART_TIME\s*", art) else
                             _kind_from(art.replace("INTERN", "intern").replace("TEMPORARY", "")))
        out.append(h)
    return out


def fetch_softgarden(feed: dict) -> list[dict]:
    """softgarden-Karriereseite. Mit feed_param (userId, projectId, pageId aus der Abfrage des Listen-Widgets):
    dieselbe Abfrage wie das Widget. Ohne: der öffentliche Stellen-Feed /jobs.feed.json der Karriereseite
    (Karriereseiten auf eigener Domain, z. B. karriere.firma.de)."""
    p = feed.get("param") or {}
    if not p.get("userId"):
        u = urllib.parse.urlparse(feed["url"])
        return parse_jobfeed(netz.get_json(f"{u.scheme or 'https'}://{u.netloc}/jobs.feed.json"), feed)
    body = {"userId": p.get("userId"), "projectId": p.get("projectId"), "pageId": p.get("pageId"), "locale": "de",
            "listState": {"search": "", "disableSearchInDescription": False,
                          "location": {"osmLocation": "", "range": 25, "coords": []},
                          "filters": {k: [] for k in ("careerLevel", "category", "location", "company", "partnership", "region",
                                                      "country", "workTime", "remoteStatus", "workExperience", "employmentType")}},
            "isActiveCustomJobPages": True, "isUseLayoutsOfSubsidiaries": False, "filterStatus": {},
            "numberOfJobsOnPage": 500, "pageNumber": "1", "isForCurrentLocale": False, "isGetFilters": False}
    return parse_softgarden(netz.post_json("https://pcw-api.softgarden.de/widgets/job-list/job-ads", body), feed, feed["url"])

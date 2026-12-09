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


def fetch_softgarden(feed: dict) -> list[dict]:
    """softgarden-Karriereseite: dieselbe Abfrage wie das Listen-Widget der Seite. feed_param braucht
    userId, projectId und pageId (stehen in der Abfrage des Widgets)."""
    p = feed.get("param") or {}
    body = {"userId": p.get("userId"), "projectId": p.get("projectId"), "pageId": p.get("pageId"), "locale": "de",
            "listState": {"search": "", "disableSearchInDescription": False,
                          "location": {"osmLocation": "", "range": 25, "coords": []},
                          "filters": {k: [] for k in ("careerLevel", "category", "location", "company", "partnership", "region",
                                                      "country", "workTime", "remoteStatus", "workExperience", "employmentType")}},
            "isActiveCustomJobPages": True, "isUseLayoutsOfSubsidiaries": False, "filterStatus": {},
            "numberOfJobsOnPage": 500, "pageNumber": "1", "isForCurrentLocale": False, "isGetFilters": False}
    return parse_softgarden(netz.post_json("https://pcw-api.softgarden.de/widgets/job-list/job-ads", body), feed, feed["url"])

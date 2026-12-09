# Generated file: do not edit. The next update of the job sources overwrites it.
"""Leser für Feeds vom Typ oracle."""
from __future__ import annotations

import json
import re
import time

from .. import netz
from ..basis import _contract_from, _feed_hit, _kind_from, _param, _remote_from_location, parse_day
from ..netz import UA


def parse_oracle(payload: dict, feed: dict) -> list[dict]:
    """Oracle Recruiting Cloud: items[0].requisitionList[] mit Id, Title, PrimaryLocation, PostedDate."""
    link = _param(feed, "link") or (feed["url"].split("/hcmRestApi")[0] + "/hcmUI/CandidateExperience/de/sites/CX_1/job/{id}")
    out = []
    for item in payload.get("items") or []:
        for j in item.get("requisitionList") or []:
            title = (j.get("Title") or "").strip()
            if not title or (j.get("PrimaryLocationCountry") or "DE") != "DE":
                continue
            where = j.get("PrimaryLocation") or ""
            wt = f"{j.get('WorkplaceType') or ''} {j.get('WorkplaceTypeCode') or ''}"
            remote = "remote" if re.search(r"remote", wt, re.I) else ("hybrid" if re.search(r"hybrid", wt, re.I) else _remote_from_location(where))
            h = _feed_hit(feed, "oracle", id=str(j.get("Id") or ""), url=link.format(id=j.get("Id")), title=title, location=where,
                          remote=remote, contract=_contract_from(j.get("ContractType") or ""), posted=str(parse_day(j.get("PostedDate")) or ""))
            # Die Stellenseite lädt den Text per JavaScript; dieselbe Anzeige gibt es als JSON (Anzeigentext)
            h["ad_url"] = (feed["url"].split("/recruitingCEJobRequisitions")[0] + "/recruitingCEJobRequisitionDetails?expand=all"
                           f"&onlyData=true&finder=ById;Id=%22{j.get('Id')}%22,siteNumber=" + (re.search(r"siteNumber=([^,&]+)", feed["url"]) or [None, "CX_1"])[1])
            h["kind_exclude"] = _kind_from(j.get("JobType") or "") or ("Teilzeit" if re.fullmatch(r"\s*(teilzeit|part[- ]time)\s*", j.get("JobSchedule") or "", re.I) else None)
            out.append(h)
    return out


def fetch_oracle(feed: dict, limit: int = 200) -> list[dict]:
    hits = []
    for offset in range(0, 2000, limit):
        url = feed["url"].replace("findReqs;", f"findReqs;limit={limit},offset={offset},", 1)
        data = netz.get_json(url, headers={**UA, "Accept": "application/json"})
        got = parse_oracle(data, feed)
        hits += got
        total = int(((data.get("items") or [{}])[0]).get("TotalJobsCount") or 0)
        if offset + limit >= total:
            break
    return hits

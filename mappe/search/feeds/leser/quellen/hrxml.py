# Generated file: do not edit. The next update of the job sources overwrites it.
"""Leser für Feeds vom Typ hrxml."""
from __future__ import annotations

import json
import re
import time
import urllib.parse
import urllib.request

from .. import netz
from ..basis import _feed_hit, _param, _remote_from_location, parse_day


def parse_hrxml(payload: dict, feed: dict) -> list[dict]:
    """Suche mit SearchResult.SearchResultItems[].MatchedObjectDescriptor (Stadt Nürnberg)."""
    out = []
    for item in (payload.get("SearchResult") or {}).get("SearchResultItems") or []:
        m = item.get("MatchedObjectDescriptor") or {}
        title = " ".join((m.get("PositionTitle") or "").split())
        if not title:
            continue
        orte = m.get("PositionLocation") or []
        land = _param(feed, "land")
        if land and orte and not any((l.get("CountryCode") or "").upper() == land.upper() for l in orte):
            continue  # Commerzbank: CountryCode-Filter der Suche wirkt nicht, Ausland (Sofia, Prag) hier aussortieren
        where = ", ".join(dict.fromkeys(l.get("CityName") or l.get("PositionLocationCityNameFreetext") or ""
                                        for l in orte if l.get("CityName") or l.get("PositionLocationCityNameFreetext"))) \
            or m.get("PositionLocationCityNameFreetext") or ""
        start = next((c.get("StartDate") for c in m.get("PublicationChannel") or [] if c.get("StartDate")), "")
        art = " ".join(x.get("Name") or "" for x in m.get("PositionOfferingType") or [])
        zeit = " ".join(x.get("Name") or "" for x in m.get("PositionSchedule") or [])
        h = _feed_hit(feed, "hrxml", id=str(m.get("ID") or m.get("PositionID") or ""), url=m.get("PositionURI") or "",
                      title=title, location=where, remote=_remote_from_location(where), posted=str(parse_day(start) or ""),
                      contract="BEFRISTET" if re.fullmatch(r"\s*befristet\s*", art, re.I) else None)
        h["kind_exclude"] = "Teilzeit" if re.fullmatch(r"\s*teilzeit\s*", zeit, re.I) else None
        out.append(h)
    return out


def fetch_hrxml(feed: dict) -> list[dict]:
    """feed_url ist die Suchadresse ohne data; feed_param.kanal ist der PublicationChannel (Nürnberg: 12).
    feed_param.seite: Seitengröße (Commerzbank erlaubt höchstens 50), dann über FirstItem blättern;
    feed_param.land: nur Stellen mit diesem CountryCode (z. B. DE)."""
    groesse = int(_param(feed, "seite", 500))
    hits, ids = [], set()
    for start in range(1, 5001, groesse):
        q = {"SearchParameters": {"FirstItem": start, "CountItem": groesse},
             "SearchCriteria": [{"CriterionName": "PublicationChannel.Code", "CriterionValue": [str(_param(feed, "kanal", "12"))]}]
             + ([{"CriterionName": "ParentOrganization", "CriterionValue": [str(o) for o in _param(feed, "organisation")]}]
                if _param(feed, "organisation") else []),  # Lufthansa Group: nur LHIND (5419)
             "LanguageCode": "DE"}
        data = netz.get_json(feed["url"].split("?")[0] + "?data=" + urllib.parse.quote(json.dumps(q)))
        items = (data.get("SearchResult") or {}).get("SearchResultItems") or []
        hits += [h for h in parse_hrxml(data, feed) if h["id"] not in ids and not ids.add(h["id"])]
        gesamt = int((data.get("SearchResult") or {}).get("SearchResultCountAll") or 0)
        if len(items) < groesse or start + groesse > gesamt:
            break
        time.sleep(0.3)
    return hits

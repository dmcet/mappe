# Generated file: do not edit. The next update of the job sources overwrites it.
"""Leser für Feeds vom Typ workday."""
from __future__ import annotations

import json
import re
import time
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta

from .. import basis
from .. import netz
from ..basis import FOREIGN, _feed_hit, _remote_from_location, html_to_text
from ..netz import UA


WORKDAY_REL = re.compile(r"(\d+)\+?\s*(?:days?|tagen?)", re.I)


def workday_posted(text: str) -> str:
    t = (text or "").lower()
    today = basis.heute_tag()
    if "today" in t or "heute" in t:
        return str(today)
    if "yesterday" in t or "gestern" in t:
        return str(today - timedelta(days=1))
    m = WORKDAY_REL.search(t)
    if m and "+" not in t:  # "30+ Days Ago": echtes Datum unbekannt -> offen lassen
        return str(today - timedelta(days=int(m.group(1)) + (1 if "+" in t else 0)))
    return ""


def workday_endpoint(url: str) -> tuple[str, str, str, list[str], dict]:
    """Öffentliche Workday-URL -> (host, site, cxs-API-URL, Suchtexte, Facetten).

    q = Suchtext (durchsucht nur Titel/Beschreibung, NICHT den Ort); alle anderen Parameter sind
    Workday-Facetten wie auf der Karriereseite, z. B. hiringCompany=<id> oder locationCountry=<id>."""
    u = urllib.parse.urlparse(url)
    host = u.netloc
    tenant = host.split(".")[0]
    parts = [p for p in u.path.split("/") if p]
    if parts and re.fullmatch(r"[a-z]{2}-[A-Z]{2}", parts[0]):
        parts = parts[1:]
    if parts[:2] == ["wday", "cxs"]:  # schon API-URL
        tenant, parts = parts[2], parts[3:]
    site = parts[0]
    params = urllib.parse.parse_qs(u.query)
    q = params.pop("q", [""])[0]
    searches = [s.strip() for s in q.split("|")] if q else [""]
    facets = {k: [x for v in vals for x in v.split(",") if x] for k, vals in params.items()}
    return host, site, f"https://{host}/wday/cxs/{tenant}/{site}/jobs", searches, facets


def _walk_facets(facets: list) -> list[dict]:
    out = []
    for f in facets or []:
        vals = f.get("values") or []
        if any("facetParameter" in v for v in vals):
            out += _walk_facets(vals)
        else:
            out.append(f)
    return out


# Standorte mit Länderkürzel am Ende: "Böblingen, DE" ist Inland, "Tewkesbury, GBR" Ausland. Das allgemeine Muster hält
# jedes Kürzel aus zwei Buchstaben für einen US-Bundesstaat und kennt die aus drei Buchstaben nicht.
INLAND = re.compile(r"(?:,\s*(?:DE|DEU)|\bgermany|\bdeutschland)\s*$", re.I)
LAND3 = re.compile(r",\s*[A-Z]{3}\s*$")


def ausland(ort: str) -> bool:
    """Ob ein Standort einer Workday-Facette erkennbar im Ausland liegt."""
    ort = ort or ""
    if INLAND.search(ort):
        return False
    return bool(LAND3.search(ort) or FOREIGN.search(ort))


def workday_germany_facet(facets: list) -> dict | None:
    """Facette, die auf Deutschland einschränkt: Länderfacette, sonst deutsche Standorte. None: die Karriereseite
    hat erkennbar nur Stellen im Ausland (Fluence, 16.12.2026: sonst kamen alle Auslandsstellen)."""
    flat = _walk_facets(facets)
    for f in flat:
        if re.search(r"country", f.get("facetParameter") or "", re.I):
            ids = [v["id"] for v in f.get("values") or [] if re.fullmatch(r"germany|deutschland", v.get("descriptor") or "", re.I)]
            if ids:
                return {f["facetParameter"]: ids}
            vals = f.get("values") or []
            return None if vals and all(FOREIGN.search(v.get("descriptor") or "") for v in vals) else {}
    for f in flat:
        if (f.get("facetParameter") or "").lower() == "locations":
            vals = f.get("values") or []
            # Nur einschränken, wenn es erkennbar Auslandsorte gibt; dann alle anderen Orte behalten. EWE hat nur deutsche
            # Orte, viele davon unbekannt (Oldenburg, Aurich): früher blieben nur die bekannten (Berlin, Bremen) übrig.
            ids = [v["id"] for v in vals if not ausland(v.get("descriptor"))]
            if ids and len(ids) < len(vals):
                return {"locations": ids}
            if vals and not ids:
                return None
    return {}


def workday_id(bullets: list, path: str) -> str:
    """Kennung einer Workday-Stelle: das erste Aufzählungsfeld mit Ziffern (meist die Stellennummer, DATEV
    "ID15235"). Manche Portale (Debeka) liefern dort zuerst den Ort; dann die Nummer aus der Adresse
    (…_JR12141-1 → JR12141), sonst die Adresse selbst."""
    for b in bullets:
        if isinstance(b, str) and re.search(r"\d{3,}", b):
            return b.strip()
    m = re.search(r"_([A-Za-z]*[-_]?\d{3,})(?:-\d+)?/?$", path or "")
    return m.group(1) if m else (path or (bullets[0] if bullets else ""))


def parse_workday(payload: dict, feed: dict, host: str, site: str, search: str) -> list[dict]:
    out = []
    for j in payload.get("jobPostings") or []:
        path = j.get("externalPath") or ""
        loc = j.get("locationsText") or ""
        out.append(_feed_hit(feed, "workday", id=workday_id(j.get("bulletFields") or [], path), url=f"https://{host}/{site}{path}",
                             title=(j.get("title") or "").strip(), location=loc, remote=_remote_from_location(loc),
                             posted=workday_posted(j.get("postedOn")), query=f"Firmen-Feed workday '{search}'"))
    return out


def fetch_workday(feed: dict) -> list[dict]:
    host, site, api, searches, facets = workday_endpoint(feed["url"])
    if not any(re.search(r"country|locations", k, re.I) for k in facets):
        probe = netz.post_json(api, {"appliedFacets": facets, "limit": 1, "offset": 0, "searchText": ""})
        de = workday_germany_facet(probe.get("facets"))
        if de is None:
            return []
        facets = {**facets, **de}
    hits = []
    for s in searches:
        total = 0
        for offset in range(0, 400, 20):  # max. 400 Treffer je Suchtext
            data = netz.post_json(api, {"appliedFacets": facets, "limit": 20, "offset": offset, "searchText": s})
            got = parse_workday(data, feed, host, site, s)
            hits += got
            # Viele Mandanten nennen "total" nur auf der ersten Seite, danach 0 (DATEV, CGM, Debeka): die Zahl merken,
            # sonst endet das Blättern nach 40 Treffern (30.11.2026)
            total = data.get("total") or total
            if len(got) < 20 or offset + 20 >= total:
                break
            time.sleep(0.3)
    return hits


def workday_ad(url: str) -> str:
    """Workday lädt die Anzeige per JavaScript; dieselbe Seite gibt es als JSON unter /wday/cxs/<tenant>/<site>/job/…"""
    u = urllib.parse.urlparse(url)
    tenant = u.netloc.split(".")[0]
    parts = [p for p in u.path.split("/") if p]
    site, rest = parts[0], "/".join(parts[1:])
    d = netz.get_json(f"https://{u.netloc}/wday/cxs/{tenant}/{site}/{rest}", headers={**UA, "Accept": "application/json"})
    j = d.get("jobPostingInfo") or {}
    extra = [f"{k}: {j[k]}" for k in ("location", "timeType", "remoteType", "postedOn") if j.get(k)]
    return "\n\n".join([html_to_text(j.get("jobDescription") or "")] + (["\n".join(extra)] if extra else []))

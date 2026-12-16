# Generated file: do not edit. The next update of the job sources overwrites it.
"""Leser für Feeds vom Typ hibob (Karriereseiten <firma>.careers.hibob.com).

Die Seite ist eine JavaScript-Anwendung; ihre Liste kommt aus GET /api/job-ad mit dem Header "companyidentifier"
(der Teil vor .careers.hibob.com, abweichend über feed_param "firma"). Die Antwort enthält je Stelle auch den
Anzeigentext; er wird als ad_text mitgegeben, weil die Anzeigenseite ohne JavaScript leer ist.
Nur Stellen mit Standort in Deutschland (Land der Stelle oder eines ihrer Orte)."""
from __future__ import annotations

import urllib.parse

from .. import netz
from ..basis import _contract_from, _feed_hit, _kind_from, _num, _param, html_to_text, parse_day

DEUTSCHLAND = {"germany", "deutschland"}


def hibob_firma(feed: dict) -> str:
    return _param(feed, "firma", "") or urllib.parse.urlparse(feed["url"]).netloc.split(".")[0]


def parse_hibob(payload: dict, feed: dict) -> list[dict]:
    u = urllib.parse.urlparse(feed["url"])
    basis = f"{u.scheme or 'https'}://{u.netloc}"
    out = []
    for j in payload.get("jobAdDetails") or []:
        orte = j.get("postingLocations") or []
        de_orte = [o.get("displayValue") or o.get("name") or o.get("city") for o in orte
                   if (o.get("country") or "").casefold() in DEUTSCHLAND]
        if (j.get("country") or "").casefold() not in DEUTSCHLAND and not de_orte:
            continue
        loc = ", ".join(x for x in de_orte if x) or j.get("site") or ""
        art = (j.get("workspaceType") or "").casefold()
        remote = "remote" if art == "remote" else ("hybrid" if art == "hybrid" else None)
        etype = j.get("employmentType") or ""
        jahr = "year" in (j.get("payTransparencySalaryPayPeriod") or "").casefold()
        h = _feed_hit(feed, "hibob", id=str(j.get("id") or ""), url=f"{basis}/jobs/{j.get('id')}",
                      title=(j.get("title") or "").strip(), location=loc, remote=remote, contract=_contract_from(etype),
                      salary_min=_num(j.get("payTransparencyMinSalary")) if jahr else None,
                      salary_max=_num(j.get("payTransparencyMaxSalary")) if jahr else None,
                      posted=str(parse_day(j.get("publishedAt")) or ""))
        h["kind_exclude"] = _kind_from(etype.replace(" ", "_")) or ("Teilzeit" if "part" in etype.casefold() else None)
        teile = [html_to_text(j.get(k) or "") for k in ("description", "responsibilities", "requirements", "benefits")]
        extra = [f"{k}: {j[k]}" for k in ("site", "workspaceType", "employmentType") if j.get(k)]
        h["ad_text"] = "\n\n".join([t for t in teile if t] + (["\n".join(extra)] if extra else []))
        out.append(h)
    return out


def fetch_hibob(feed: dict) -> list[dict]:
    u = urllib.parse.urlparse(feed["url"])
    headers = {**netz.UA, "Accept": "application/json", "companyidentifier": hibob_firma(feed)}
    return parse_hibob(netz.get_json(f"{u.scheme or 'https'}://{u.netloc}/api/job-ad", headers=headers), feed)

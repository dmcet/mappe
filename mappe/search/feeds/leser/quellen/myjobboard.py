# Generated file: do not edit. The next update of the job sources overwrites it.
"""Leser für Feeds vom Typ myjobboard."""
from __future__ import annotations

import ast
import re
import urllib.parse

from .. import netz
from ..basis import _feed_hit, _param, _remote_from_location, parse_day


def myjobboard_mandant(url: str) -> str:
    """Mandant aus https://myjobboard.de/api/jobs/<mandant> oder einer Stellenseite https://myjobboard.de/<mandant>/<liste>/…"""
    teile = [t for t in urllib.parse.urlparse(url).path.split("/") if t]
    if teile[:2] == ["api", "jobs"] and len(teile) > 2:
        return teile[2]
    return teile[0] if teile else ""


def _liste(wert) -> list:
    """Manche Felder kommen als Python-Darstellung einer Liste ("['Karlsruhe', 'Köln']")."""
    if isinstance(wert, list):
        return wert
    try:
        x = ast.literal_eval(wert) if isinstance(wert, str) and wert.startswith("[") else None
    except (ValueError, SyntaxError):
        x = None
    return x if isinstance(x, list) else []


def parse_myjobboard(payload: list, feed: dict, mandant: str) -> list[dict]:
    """myjobboard (GET https://myjobboard.de/api/jobs/<mandant>): Liste der Stellenlisten, je name und jobs[] mit id,
    title, locations, publishedAt, accessibilityLevel. Eine Stelle steht oft in mehreren Listen: einmal genommen.
    feed_param.liste wählt eine Liste; ohne sie alle außer Listen mit "intern" im Namen. Link /<mandant>/<liste>/<id>."""
    nur = _param(feed, "liste")
    out, ids = [], set()
    for liste in payload or []:
        name = liste.get("name") or ""
        if (nur and name != nur) or (not nur and re.search(r"intern", name, re.I)):
            continue
        for j in liste.get("jobs") or []:
            title = " ".join((j.get("title") or "").split())
            if not title or not j.get("id") or j["id"] in ids or (j.get("accessibilityLevel") or "Public") != "Public":
                continue
            ids.add(j["id"])
            ort = ", ".join(str(o) for o in _liste(j.get("locations")) if o) or (j.get("location") or "")
            out.append(_feed_hit(feed, "myjobboard", id=j["id"], title=title, location=ort,
                                 url=f"https://myjobboard.de/{mandant}/{urllib.parse.quote(name)}/{j['id']}",
                                 remote=_remote_from_location(ort), posted=str(parse_day(j.get("publishedAt")) or "")))
    return out


def fetch_myjobboard(feed: dict) -> list[dict]:
    """feed_url = https://myjobboard.de/api/jobs/<mandant> (öffentliche Liste, die auch die Stellenseite lädt)."""
    mandant = myjobboard_mandant(feed["url"])
    return parse_myjobboard(netz.get_json(f"https://myjobboard.de/api/jobs/{mandant}"), feed, mandant)

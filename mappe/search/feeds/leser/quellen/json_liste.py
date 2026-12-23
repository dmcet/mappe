# Generated file: do not edit. The next update of the job sources overwrites it.
"""Allgemeiner Leser für JSON-Listen (Feed-Typ json, Felder über feed_param)."""
from __future__ import annotations

import json
import urllib.parse
import urllib.request

from ..basis import _feed_hit, _param, _remote_from_location


def _feld(obj, pfad: str):
    for teil in (pfad or "").split("."):
        if not teil:
            continue
        if isinstance(obj, list):  # Helmholtz: content.colPos0.0.content… (Zahl = Stelle in der Liste)
            obj = obj[int(teil)] if teil.isdigit() and int(teil) < len(obj) else None
        else:
            obj = obj.get(teil) if isinstance(obj, dict) else None
    return obj


def parse_json_liste(payload, feed: dict) -> list[dict]:
    """Allgemeine JSON-Stellenliste: feed_param {liste: Pfad zur Liste ("" = oberste Ebene), titel, ort, id, link}.
    link ist ein Feldname oder eine Vorlage mit {feld} (z. B. "https://jobs.elo.com/#!/job/{guid}") – Agenda, ELO."""
    liste = _feld(payload, _param(feed, "liste", "")) if _param(feed, "liste") else payload
    filt = _param(feed, "filter") or {}  # LVM: {"department": "IT"}
    out = []
    for j in liste or []:
        if any(str(_feld(j, k) or "") != str(v) for k, v in filt.items()):
            continue
        title = " ".join(str(_feld(j, _param(feed, "titel", "title")) or "").split())
        link = _param(feed, "link", "url")
        url = link.format(**{k: v for k, v in j.items() if isinstance(v, (str, int))}) if "{" in link else str(_feld(j, link) or "")
        if url.startswith("/"):
            url = urllib.parse.urljoin(feed["url"], url)
        jid = str(_feld(j, _param(feed, "id", "id")) or url)
        if not title or not url:
            continue
        ort = str(_feld(j, _param(feed, "ort", "location")) or "")
        out.append(_feed_hit(feed, "json", id=jid, url=url, title=title, location=ort, remote=_remote_from_location(ort)))
    return out

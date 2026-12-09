# Generated file: do not edit. The next update of the job sources overwrites it.
"""Landes-Jobbörse Niedersachsen."""
from __future__ import annotations

import re

from .. import netz
from ..basis import IA_REMOTE, Zeile, hit, html_to_text


NDS_LISTE = "https://webservice.jobboerse.niedersachsen.de/data/SearchStellen?typ=1"
NDS_GRAPHQL = "https://karriere.niedersachsen.de/graphql"
NDS_ANZEIGE = "https://karriere.niedersachsen.de/stellenausschreibungen/{}.html"
# Die Karriereseite fragt die Adressen der Anzeigen so ab (main.min.js, Funktion für die Trefferliste, 01.12.2026)
NDS_ABFRAGE = ('{ node(identifier: "6d0f9b17-ec6e-4d56-9d97-a05f2baad299") '
               '{ childNodes(filter: "Marktplatz.NDSKP:Document.JobOffer") { properties } } }')
NDS_REMOTE = re.compile(r"100\s*%\s*(?:remote|mobil)|vollständig\s+(?:remote|mobil)|ortsunabh", re.I)


def parse_niedersachsen(liste: list, knoten: list) -> list[dict]:
    """Landes-Jobbörse Niedersachsen: Stellen aus SearchStellen, Adresse der Anzeige aus der GraphQL-Liste
    der Karriereseite (offerId -> uriPathSegment). Der Anzeigentext steckt schon in der Liste (Beschreibung)."""
    pfad = {str((k.get("properties") or {}).get("offerId")): (k.get("properties") or {}).get("uriPathSegment")
            for k in knoten or []}
    hits = []
    for e in liste or []:
        sid = str(e.get("StelleId") or "")
        if not sid or str(e.get("Veroeffentlicht", "1")) != "1":
            continue
        text = html_to_text(e.get("Beschreibung") or "")
        url = NDS_ANZEIGE.format(pfad[sid]) if pfad.get(sid) else f"https://karriere.niedersachsen.de/stellenangebote#NDS-{sid}"
        remote = "remote" if NDS_REMOTE.search(text) else ("hybrid" if IA_REMOTE.search(text) else None)
        befristet = (e.get("BefristetBisText") or "").strip() not in ("", "0", "01.01.1900")
        ort = ", ".join(x for x in (e.get("DienststelleOrt"), e.get("Landkreis")) if x and x != "0")
        h = hit(source="niedersachsen", id=f"NDS-{sid}", url=url, view_url=url, title=(e.get("Kurzbezeichnung") or "").strip(),
                company=(e.get("DienststelleBezeichnung") or e.get("MeldestelleBezeichnung") or "").strip(),
                location=ort, remote=remote, query="Landes-Jobbörse Niedersachsen")
        h["contract"] = "BEFRISTET" if befristet else None
        extra = [f"{k}: {e[k]}" for k in ("Wertigkeiten", "BefristetBisText", "BewerbungBis", "Aktenzeichen") if str(e.get(k) or "").strip() not in ("", "0")]
        h["ad_text"] = "\n\n".join([text] + (["\n".join(extra)] if extra else []))
        hits.append(h)
    return hits


def fetch_niedersachsen(cfg: dict, log: list) -> list[dict]:
    """Alle Stellen der Landesverwaltung Niedersachsen in einem Abruf; die Filter greifen danach wie bei
    service.bund.de. Ohne die GraphQL-Liste fehlen nur die Adressen (Ersatz: Suchseite mit Kennung)."""
    if not cfg.get("niedersachsen", True):
        return []
    try:
        liste = netz.get_json(NDS_LISTE)
    except RuntimeError as e:
        log.append(Zeile(f"niedersachsen FEHLER {str(e)[:120]}", "Landes-Jobbörse Niedersachsen", "niedersachsen", 0, str(e)[:160]))
        return []
    teil = ""
    try:
        knoten = ((netz.post_json(NDS_GRAPHQL, {"query": NDS_ABFRAGE}).get("data") or {}).get("node") or {}).get("childNodes") or []
    except RuntimeError as e:
        knoten, teil = [], f"Adressen fehlen: {str(e)[:100]}"
    hits = parse_niedersachsen(liste, knoten)
    log.append(Zeile(f"niedersachsen Landes-Jobbörse{'':39}{len(hits):4}" + (f"  ({teil})" if teil else ""),
                     "Landes-Jobbörse Niedersachsen", "niedersachsen", len(hits), teil))
    return hits

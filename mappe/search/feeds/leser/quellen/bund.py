# Generated file: do not edit. The next update of the job sources overwrites it.
"""service.bund.de und Interamt: Stichwortsuche im öffentlichen Dienst."""
from __future__ import annotations

import html
import http.client
import json
import http.cookiejar
import re
import time
import urllib.parse
import urllib.request

from .. import netz
from ..basis import IA_CELL, IA_ROW, _sf_text, html_to_text
from ..netz import UA


# ---- service.bund.de und Interamt
# Seit Dezember 2026 TYPO3/Solr (die alte Suche Content/DE/Stellen/Suche/Formular.html liefert 404): GET-Formular mit
# tx_solr[q], Umkreis nur mit Koordinaten (tx_solr[lat]/[lon] aus place-suggest.json; tx_solr[place] allein sucht nur
# den Ortsnamen) und nur mit festen Radien; 15 Treffer je Seite, weiter über tx_solr[page]=N.
BUND_BASIS = "https://service.bund.de"
BUND_SUCHE = BUND_BASIS + "/stellenangebote"
BUND_ORTSSUCHE = BUND_BASIS + "/place-suggest.json"
BUND_RADIEN = (5, 10, 20, 50, 100)  # andere Werte liefern keine Treffer
BUND_ITEM = '<li class="results-list__item"'
BUND_TITEL = re.compile(r'<h3 class="results-list__title">\s*<a href="(/stellenangebote/stellenangebote-detail/([^"/?#]+))"[^>]*>(.*?)</a>', re.S)
BUND_ANBIETER = re.compile(r'<p class="results-list__meta results-list__meta--provider">(.*?)</p>', re.S)
BUND_META = re.compile(r'<span class="results-list__meta-label">([^<]*)</span>(.*?)</li>', re.S)
BUND_LDJSON = re.compile(r'<script type="application/ld\+json"[^>]*>(.*?)</script>', re.S)
BUND_INTERAMT = re.compile(r'href="https?://(?:www\.)?interamt\.de/koop/app/stelle\?id=(\d+)', re.I)
IA_FELDER = ("Einsatzort PLZ / Ort", "Dienstort", "Dienstverhältnis", "Besoldung / Entgelt", "Befristung", "Bewerbungsfrist")


def _bund_text(fragment: str) -> str:
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", fragment)).replace("\xad", "").split())


def parse_bund_liste(html_text: str) -> list[dict]:
    """Trefferliste von service.bund.de: Kennung aus der Adresse (slug), Titel, "Arbeitgeber | Ort", Anstellungsverhältnis.
    Die Liste nennt weder Veröffentlichungstag noch Herkunft (Interamt); beides steht nur auf der Detailseite."""
    out = []
    for teil in html_text.split(BUND_ITEM)[1:]:
        teil = teil.split("</ol>")[0]
        m = BUND_TITEL.search(teil)
        if not m or not _bund_text(m.group(3)):
            continue
        anbieter = BUND_ANBIETER.search(teil)
        firma, _, ort = _bund_text(anbieter.group(1)).rpartition(" | ") if anbieter else ("", "", "")
        meta = {_bund_text(k).rstrip(":").casefold(): _bund_text(v) for k, v in BUND_META.findall(teil)}
        out.append({"slug": m.group(2), "link": BUND_BASIS + m.group(1), "titel": _bund_text(m.group(3)),
                    "firma": firma, "ort": ort, "anstellung": meta.get("anstellungsverhältnis", "")})
    return out


def parse_bund_detail(html_text: str) -> dict:
    """Detailseite von service.bund.de: Interamt-Nummer (Link "Mehr Infos / bewerben" auf interamt.de/…/stelle?id=N),
    Veröffentlichungstag und Einsatzort mit Postleitzahl (JSON-LD JobPosting)."""
    out = {"ia": "", "posted": "", "ort": ""}
    ia = BUND_INTERAMT.search(html_text)
    if ia:
        out["ia"] = ia.group(1)
    for block in BUND_LDJSON.findall(html_text):
        try:
            d = json.loads(block)
        except ValueError:
            continue
        if not isinstance(d, dict) or d.get("@type") != "JobPosting":
            continue
        out["posted"] = (d.get("datePosted") or "")[:10]
        adr = ((d.get("jobLocation") or {}).get("address") or {}) if isinstance(d.get("jobLocation"), dict) else {}
        out["ort"] = " ".join(x for x in (adr.get("postalCode") or "", adr.get("addressLocality") or "") if x)
        break
    return out


def parse_ia_detail(html_text: str) -> dict:
    """Detailfelder einer Interamt-Anzeige (stelle?id=…): Beschriftung, darunter der Wert."""
    zeilen = [z.strip() for z in html_to_text(html_text).splitlines() if z.strip()]
    out = {}
    for i, z in enumerate(zeilen[:-1]):
        if z in IA_FELDER and z not in out:
            out[z] = zeilen[i + 1]
    return out


def _bund_radius(km) -> int:
    """Größter erlaubter Umkreis, der den gewünschten nicht übersteigt (25 km -> 20 km)."""
    return max([r for r in BUND_RADIEN if r <= int(km or 0)] or [BUND_RADIEN[0]])


def _bund_ort(ort: str) -> dict:
    """Ortsname -> Formularfelder für die Umkreissuche (Ortsvorschlag von service.bund.de mit Koordinaten)."""
    treffer = netz.get_json(BUND_ORTSSUCHE, params={"q": ort})
    if not treffer or treffer[0].get("lat") is None:
        raise RuntimeError(f"Ort {ort!r} nicht gefunden")
    t = treffer[0]
    return {"tx_solr[place]": t.get("place") or ort, "tx_solr[lat]": t["lat"], "tx_solr[lon]": t["lon"]}


def _bund_seiten(params: dict, max_seiten: int = 30) -> list[dict]:
    """Alle Seiten einer Suche (15 je Seite, weiter über tx_solr[page]=N, solange es einen Link "Eine Seite vor" gibt)."""
    zeilen, ids = [], set()
    for seite in range(1, max_seiten + 1):
        q = dict(params, **({"tx_solr[page]": seite} if seite > 1 else {}))
        text = netz.get_text(BUND_SUCHE + "?" + urllib.parse.urlencode(q))
        neu = [z for z in parse_bund_liste(text) if z["slug"] not in ids]
        ids |= {z["slug"] for z in neu}
        zeilen += neu
        if not neu or "page-forward" not in text:
            break
        time.sleep(0.5)
    return zeilen


def interamt_suche(term: str, max_nachladen: int = 40) -> list[dict]:
    """Stichwortsuche bei Interamt (trefferliste?suchtext=…): 10 Zeilen, der Rest über "mehr laden" (Wicket-Ajax in
    derselben Sitzung, wie im Browser). Liefert Zeilen aus parse_interamt plus Behörde."""
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
    base = "https://interamt.de/koop/app/"
    q = urllib.parse.quote(term)

    def lade(url, headers=None):
        with opener.open(urllib.request.Request(url, headers={**UA, **(headers or {})}), timeout=30) as r:
            return r.read().decode("utf-8", "replace")

    seite = lade(f"{base}trefferliste?suchtext={q}")
    zeilen, ids = [], set()

    def nimm(text):
        neu = 0
        for row in IA_ROW.findall(text):
            cells = {k: v for k, v in IA_CELL.findall(row)}
            sid = re.search(r"\d{4,}", _sf_text(cells.get("StellenangebotId", "")))
            if sid and sid.group(0) not in ids and _sf_text(cells.get("Stellenbezeichnung", "")):
                ids.add(sid.group(0))
                zeilen.append({"nr": sid.group(0), **{k: _sf_text(v) for k, v in cells.items()}})
                neu += 1
        return neu

    nimm(seite)
    mehr = re.search(r'Wicket\.Ajax\.ajax\(\{"u":"\./(trefferliste\?[^"]*loadMoreLink[^"]*)"', seite)
    for _ in range(max_nachladen if mehr else 0):
        antwort = lade(base + html.unescape(mehr.group(1)), {"Wicket-Ajax": "true", "X-Requested-With": "XMLHttpRequest",
                                                              "Wicket-Ajax-BaseURL": f"trefferliste?0&suchtext={q}"})
        if not nimm(antwort):
            break
        time.sleep(0.3)
    return zeilen

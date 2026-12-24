# Generated file: do not edit. The next update of the job sources overwrites it.
"""Firmen-Feeds: je Bewerbersystem ein Leser in einem eigenen Modul, hier das Verzeichnis LESER (Typ -> Abruf).

Neuer Leser: Modul sammler/quellen/<typ>.py mit parse_/fetch_-Funktion anlegen, unten in LESER eintragen und eine
Antwort aufnehmen (werkzeuge/antwort_aufnehmen.py); tests/test_antworten.py verlangt für jeden Typ in LESER und für
jeden feed_typ in config/firmen.jsonl eine Aufnahme.
"""
from __future__ import annotations

import importlib
import html
import json
import re
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor

from .. import netz
from ..basis import BERUF, GENDER, Zeile, _param, fetch_seiten
from .aok import parse_aok
from .avature import fetch_avature
from .bite import fetch_bite
from .cornerstone import fetch_cornerstone
from .concludis import fetch_concludis, parse_concludis
from .dvinci import parse_dvinci
from .elastic import fetch_elastic
from .greenhouse import greenhouse_board, parse_greenhouse
from .henkel import fetch_henkel
from .hibob import fetch_hibob
from .hrxml import fetch_hrxml
from .interamt import parse_interamt
from .jibe import fetch_jibe
from .jobboard import fetch_jobboard
from .jobitem import parse_jobitem
from .json_liste import parse_json_liste
from .kasten import parse_kasten
from .ldbv import parse_ldbv
from .lever import fetch_lever, parse_ashby
from .links import parse_links
from .myjobboard import fetch_myjobboard
from .myjobshop import fetch_myjobshop
from .oracle import fetch_oracle
from .pcsx import fetch_pcsx
from .persis import parse_persis
from .personio import parse_personio
from .phenom import fetch_phenom
from .piasp import fetch_piasp
from .recruitee import parse_recruitee
from .rexx import fetch_rexx
from .rss import parse_rss
from .ruv import parse_ruv
from .schwarz import fetch_schwarz
from .sfunify import fetch_sfunify
from .sitemap import fetch_sitemap
from .smartrecruiters import fetch_smartrecruiters
from .softgarden import fetch_softgarden
from .successfactors import fetch_successfactors
from .tke import fetch_tke
from .transnetbw import parse_transnetbw
from .workable import fetch_workable
from .workday import fetch_workday


def detect_feed_type(url: str) -> str | None:
    u = urllib.parse.urlparse(url)
    host, path = u.netloc.lower(), u.path.lower()
    if ".jobs.personio." in host:
        return "personio"
    if "myworkdayjobs.com" in host:
        return "workday"
    if "smartrecruiters.com" in host:
        return "smartrecruiters"
    if "/prj/lst/" in path:
        return "concludis"
    if "dvinci" in host or path.endswith("jobpublication/list.json"):
        return "dvinci"
    if path.rstrip("/").endswith("/api/offers") or "recruitee.com" in host:
        return "recruitee"
    if path.endswith(".rss") or path.endswith("/feed") or "teamtailor" in host:
        return "rss"
    if "greenhouse.io" in host:
        return "greenhouse"
    if "lever.co" in host:
        return "lever"
    if "ashbyhq.com" in host:
        return "ashby"
    if host.endswith(".careers.hibob.com"):
        return "hibob"
    if host.endswith(".csod.com") and "/careersite/" in path:
        return "cornerstone"
    if host.endswith("interamt.de") and "trefferliste" in path:
        return "interamt"
    if host == "apply.workable.com":
        return "workable"
    if host.endswith("myjobboard.de"):
        return "myjobboard"
    if host.endswith(".pi-asp.de") and "/bewerber-web" in path:
        return "piasp"
    if path.rstrip("/").endswith("/careers/searchjobs"):
        return "avature"
    return None


def einordnen(hits: list[dict], fehler: str = "") -> str:
    """Wie brauchbar ist das Ergebnis eines Feeds?
    "Fehler", "leer", "doppelte Links" (unter 90 % eindeutig), "Titel fraglich" (unter der Hälfte mit Berufswort
    oder m/w/d: Navigation statt Stellen, oder eine Firma fast ohne passende Stellen), sonst "plausibel"."""
    if fehler:
        return "Fehler"
    if not hits:
        return "leer"
    if len({h.get("url") for h in hits}) < len(hits) * 0.9 and len({h.get("id") for h in hits}) < len(hits) * 0.9:
        return "doppelte Links"
    if sum(1 for h in hits if BERUF.search(h.get("title") or "") or GENDER.search(h.get("title") or "")) < len(hits) * 0.5:
        return "Titel fraglich"
    return "plausibel"


def feed_guete(hits: list[dict]) -> dict:
    """Drei Zahlen je Feed für quellen.jsonl: eindeutige Links, Titel mit Berufswort, Stellen mit Ort."""
    if not hits:
        return {}
    return {"eindeutig": len({h.get("url") for h in hits}),
            "stellenartig": sum(1 for h in hits if BERUF.search(h.get("title") or "") or GENDER.search(h.get("title") or "")),
            "mit_ort": sum(1 for h in hits if h.get("location"))}


def feed_quelle(feed: dict) -> str:
    """Schlüssel eines Firmen-Feeds in quellen.jsonl: Firma und Adresse (eine Firma kann mehrere Feeds haben)."""
    return f"feed {feed['company']} {feed['url']}"


def _one_company_feed(feed: dict) -> tuple[list[dict], str]:
    ftype = feed.get("type") or detect_feed_type(feed["url"])
    label = f"feed {(ftype or '?'):15} {feed['company'][:34]:34}"
    q, art = feed_quelle(feed), f"feed:{ftype or '?'}"
    if not ftype:
        return [], Zeile(f"{label} FEHLER Typ aus URL nicht erkannt: {feed['url']}", q, art, 0, "Typ aus URL nicht erkannt")
    try:
        got = fetch_one_feed(feed, ftype)
        return got, Zeile(f"{label} {len(got):4}", q, art, len(got), mehr=feed_guete(got))
    except Exception as e:  # noqa: BLE001 - ein Feed darf den Lauf nicht stoppen
        return [], Zeile(f"{label} FEHLER {str(e)[:160]}", q, art, 0, str(e)[:160])


def fetch_company_feeds(cfg: dict, log: list, workers: int = 8) -> list[dict]:
    """Alle Firmen-Feeds, bis zu `workers` gleichzeitig (verschiedene Seiten, je ein Abruf). Browser-Feeds
    stellen sich im Browser-Modul ohnehin hintereinander an. Treffer und Protokoll in Feed-Reihenfolge."""
    feeds = [f for f in cfg.get("company_feeds") or [] if f.get("url") and f.get("company")]
    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        results = list(pool.map(_one_company_feed, feeds))
    hits = []
    for got, line in results:
        hits += got
        log.append(line)
    return hits


def _personio(feed: dict) -> list[dict]:
    u = urllib.parse.urlparse(feed["url"])
    return parse_personio(netz.get_text(f"https://{u.netloc}/xml?language=de"), feed)


def _dvinci(feed: dict) -> list[dict]:
    """Ohne Portal: die Liste des ganzen Kontos. Mit Portal (/portal/NAME/… oder Karriereseite /de/p/NAME/…):
    nur dessen Liste; manche Konten liefern ohne Portal einen Fehler (HTTP 422)."""
    u = urllib.parse.urlparse(feed["url"])
    portal = re.search(r"/(?:portal|(?:[a-z]{2}/)?p)/([\w-]+)", u.path)
    pfad = f"/portal/{portal.group(1)}" if portal else ""
    return parse_dvinci(netz.get_json(f"https://{u.netloc}{pfad}/jobPublication/list.json"), feed)


def _greenhouse(feed: dict) -> list[dict]:
    return parse_greenhouse(netz.get_json(f"https://boards-api.greenhouse.io/v1/boards/{greenhouse_board(feed['url'])}/jobs"), feed)


def _ashby(feed: dict) -> list[dict]:
    firma = urllib.parse.urlparse(feed["url"]).path.strip("/").split("/")[-1]
    return parse_ashby(netz.get_json(f"https://api.ashbyhq.com/posting-api/job-board/{firma}"), feed)


JSON_SEITEN = 200  # nur als Bremse, falls eine Seite nie endet; Malteser hat 43 Seiten zu 25 Stellen


def _json(feed: dict) -> list[dict]:
    url = feed["url"]
    if "{seite}" not in url:
        return parse_json_liste(netz.get_json(url), feed)
    hits, ids = [], set()  # TÜV NORD: Seiten über {seite} in der Adresse (1, 2, …) bis keine neue Stelle kommt
    for n in range(1, JSON_SEITEN + 1):
        neu = [h for h in parse_json_liste(netz.get_json(url.replace("{seite}", str(n))), feed) if h["id"] not in ids]
        if not neu:
            break
        ids |= {h["id"] for h in neu}
        hits += neu
        time.sleep(0.3)
    return hits


def _html(feed: dict) -> list[dict]:
    return fetch_seiten(feed, lambda text: parse_links(text, feed, feed["url"], feed.get("muster"), "html"))


def _browser(feed: dict) -> list[dict]:
    try:
        browser = importlib.import_module("sammler.browser")  # nur mit Playwright vorhanden (Sammellauf)
    except ImportError as e:
        raise RuntimeError(f"Browser-Abruf nicht möglich: {e}") from e
    text = browser.render(feed["url"])
    if "cJobboard.openJob" in text:  # eingebettetes concludis-Portal: Stellen stehen in onclick, nicht in Links
        return [dict(h, source="feed:browser", query="Firmen-Feed browser") for h in parse_concludis(text, feed)]
    return parse_links(text, feed, feed["url"], feed.get("muster"), "browser")


# Typen, die Playwright brauchen (Sammellauf): ohne Abnahme beim Eintragen, ohne Aufnahme für die Tests, nicht nach Mappe
BROWSER_TYPEN = frozenset({"browser", "piasp"})

# Typ -> Abruf(feed). Die Reihenfolge ist ohne Bedeutung; tests/test_antworten.py prüft, dass jeder Typ eine Aufnahme hat.
LESER = {
    "personio": _personio,
    "workday": fetch_workday,
    "smartrecruiters": fetch_smartrecruiters,
    "dvinci": _dvinci,
    "concludis": fetch_concludis,
    "recruitee": lambda feed: parse_recruitee(netz.get_json(feed["url"]), feed),
    "rss": lambda feed: parse_rss(netz.get_text(feed["url"]), feed),
    "greenhouse": _greenhouse,
    "rexx": fetch_rexx,
    "successfactors": lambda feed: fetch_successfactors(feed, int(_param(feed, "max_zeilen", 300))),
    "aok": lambda feed: parse_aok(netz.get_json(feed["url"]), feed),
    "softgarden": fetch_softgarden,
    "elastic": fetch_elastic,
    "myjobshop": fetch_myjobshop,
    "interamt": lambda feed: parse_interamt(netz.get_text_session(feed["url"]), feed),
    "ldbv": lambda feed: parse_ldbv(netz.get_text(feed["url"]), feed),
    "sitemap": fetch_sitemap,
    "bite": fetch_bite,
    "oracle": fetch_oracle,
    "jobboard": fetch_jobboard,
    "persis": lambda feed: parse_persis(netz.get_text(feed["url"]), feed),
    "hrxml": fetch_hrxml,
    "jobitem": lambda feed: parse_jobitem(netz.get_text(feed["url"]), feed, feed["url"]),
    "kasten": lambda feed: parse_kasten(netz.get_text(feed["url"]), feed, feed["url"]),
    "transnetbw": lambda feed: parse_transnetbw(netz.get_json(feed["url"]), feed),
    "jibe": fetch_jibe,
    "tke": fetch_tke,
    "schwarz": fetch_schwarz,
    "ruv": lambda feed: parse_ruv(netz.get_json(feed["url"]), feed),
    "sfunify": fetch_sfunify,
    "phenom": fetch_phenom,
    "pcsx": fetch_pcsx,
    "henkel": fetch_henkel,
    "hibob": fetch_hibob,
    "lever": fetch_lever,
    "ashby": _ashby,
    "cornerstone": fetch_cornerstone,
    "workable": fetch_workable,
    "myjobboard": fetch_myjobboard,
    "avature": fetch_avature,
    "piasp": fetch_piasp,
    "json": _json,
    "html": _html,
    "browser": _browser,
}


def fetch_one_feed(feed: dict, ftype: str) -> list[dict]:
    """Einen Firmen-Feed mit dem Leser seines Typs abrufen."""
    if ftype not in LESER:
        raise RuntimeError(f"unbekannter Feed-Typ {ftype!r}")
    return LESER[ftype](feed)

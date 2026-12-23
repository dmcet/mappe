# Generated file: do not edit. The next update of the job sources overwrites it.
"""Bundesagentur für Arbeit: Titelsuche und Arbeitgebersuche."""
from __future__ import annotations

import time

from .. import netz
from ..basis import Zeile, hit, parse_day
from ..netz import UA


BA_API = "https://rest.arbeitsagentur.de/jobboerse/jobsuche-service/pc/v6/jobs"
BA_HEADERS = {"X-API-Key": "jobboerse-jobsuche", **UA}
BA_DETAIL = "https://www.arbeitsagentur.de/jobsuche/jobdetail/{}"


def ba_parse(payload: dict, query: str) -> list[dict]:
    out = []
    for j in payload.get("ergebnisliste") or []:
        ref = j.get("referenznummer")
        if not ref:
            continue
        locs = [((l.get("adresse") or {}).get("ort") or "") for l in j.get("stellenlokationen") or []]
        pct = j.get("homeofficeprozent")
        remote = "remote" if (pct and pct >= 100) else ("hybrid" if j.get("homeofficemoeglich") or pct else None)
        out.append(hit(
            source="ba", id=ref, url=j.get("externeURL") or BA_DETAIL.format(ref),
            view_url=BA_DETAIL.format(ref), title=(j.get("stellenangebotsTitel") or "").strip(),
            company=(j.get("firma") or "").strip(), location=", ".join(l for l in locs if l)[:120],
            remote=remote, homeoffice_pct=pct, contract=j.get("vertragsdauer"),
            salary_min=j.get("gehaltsspanneVon") or j.get("festgehalt"),
            salary_max=j.get("gehaltsspanneBis") or j.get("festgehalt"),
            posted=str(parse_day((j.get("veroeffentlichungszeitraum") or {}).get("von")
                                 or j.get("datumErsteVeroeffentlichung")) or ""),
            query=query,
        ))
    return out


def fetch_ba(cfg: dict, log: list) -> list[dict]:
    hits, fehler = [], 0
    base = {"angebotsart": 1, "veroeffentlichtseit": cfg["max_age_days"], "size": 100, "page": 1,
            # serverseitig: keine Zeitarbeit (ANÜ), keine private Arbeitsvermittlung
            "zeitarbeit": "false", "pav": "false"}
    titles = [*cfg["titles"], *[t for t in (cfg.get("nebenliste") or {}).get("titles", []) if t not in cfg["titles"]]]
    runs = [(t, p, r) for t in titles for p, r in cfg["places"]]
    runs += [(t, None, None) for t in titles]  # bundesweit, nur mit Homeoffice
    for title, place, radius in runs:
        params = dict(base, was=title, wo=place, umkreis=radius)
        if place is None:
            params["homeoffice"] = "prozentual_0;nv_true"
        try:
            got, total = fetch_ba_query(params, f"{title} @ {place or 'bundesweit HO'}", cfg.get("ba_max_pages", 6))
            hits += got
            cut = f"  ABGESCHNITTEN: {total} vorhanden" if total > len(got) else ""
            log.append(f"ba  {title!r:40} {place or 'bundesweit (HO)':18} {len(got):4}{cut}")
        except RuntimeError as e:
            fehler += 1
            log.append(f"ba  FEHLER {e}")
        time.sleep(0.3)
    teil = f"{fehler} von {len(runs)} Abfragen fehlgeschlagen" if fehler else ""
    log.append(Zeile(f"ba  gesamt {len(runs)} Abfragen{'':37}{len(hits):4}" + (f"  ({teil})" if teil else ""),
                     "ba Titelsuche", "ba", len(hits), teil))
    return hits


def fetch_ba_query(params: dict, query: str, max_pages: int) -> tuple[list[dict], int]:
    """Eine BA-Abfrage über alle Seiten (die API liefert höchstens `size` Treffer je Seite)."""
    hits, total = [], 0
    for page in range(1, max_pages + 1):
        data = netz.get_json(BA_API, dict(params, page=page), BA_HEADERS)
        got = ba_parse(data, query)
        hits += got
        total = int(data.get("maxErgebnisse") or 0)
        if len(got) < params["size"] or page * params["size"] >= total:
            break
        time.sleep(0.3)
    return hits, max(total, len(hits))


def ba_employer_names(facets: dict, terms: list[str], ohne: list[str]) -> list[str]:
    """Arbeitgebernamen aus der BA-Facette, die zu einer Firma gehören.

    Die BA führt dieselbe Firma unter wechselnden Schreibweisen ("Finanz Informatik",
    "Finanz Informatik GmbH & Co. KG"). Ein Name zählt, wenn er einen der Begriffe enthält und
    keinen der Ausschlüsse (z. B. "Personaldienstleistungen" bei Siemens)."""
    counts = ((facets or {}).get("arbeitgeber") or {}).get("counts") or {}
    out = []
    for name in counts:
        n = name.casefold()
        if any(t.casefold() in n for t in terms) and not any(o.casefold() in n for o in ohne):
            out.append(name)
    return sorted(out)


def fetch_ba_employers(cfg: dict, log: list) -> list[dict]:
    """Stellen von Firmen ohne Feed über die Arbeitgebersuche der BA (ohne Suchtitel).

    Deckt nur ab, was die Firma selbst bei der BA einstellt; das kann die ganze Stellenliste sein
    oder nur ein Teil. Mit "was" (Liste) wird je Suchbegriff abgefragt und nach ID entdoppelt.
    Die Titel- und Ortsfilter greifen danach wie bei jeder BA-Stelle."""
    hits = []
    base = {"angebotsart": 1, "veroeffentlichtseit": cfg["max_age_days"], "zeitarbeit": "false", "pav": "false"}
    for firm in cfg.get("ba_employers") or []:
        label = f"ba-ag {firm['company'][:40]:40}"
        try:
            names: list[str] = []
            for term in firm["terms"]:
                data = netz.get_json(BA_API, dict(base, was=term, size=1, page=1), BA_HEADERS)
                names += ba_employer_names(data.get("facetten"), [term], firm.get("ohne") or [])
                time.sleep(0.2)
            names = list(dict.fromkeys(names))
            got, ids = [], set()
            for name in names:
                # Mit "was" je Suchbegriff abfragen (große Arbeitgeber, deren Liste sonst abbricht), sonst alle Stellen
                for was in firm.get("was") or [None]:
                    params = dict(base, arbeitgeber=name, size=100)
                    if was:
                        params["was"] = was
                    query = f"Arbeitgeber {name}" + (f" / {was}" if was else "")
                    part, total = fetch_ba_query(params, query, cfg.get("ba_max_pages", 6))
                    if total > len(part):
                        log.append(f"{label} ABGESCHNITTEN bei {name!r}{f' / {was!r}' if was else ''}: {total} vorhanden")
                    for h in part:
                        if h["id"] not in ids:
                            ids.add(h["id"])
                            got.append(h)
                    time.sleep(0.2)
            for h in got:
                h["employer_search"] = True
            hits += got
            # Kein Name heißt meist: die Firma hat bei der BA gerade nichts eingestellt (kein Fehler der Quelle)
            log.append(Zeile(f"{label} {len(names):2} Namen {len(got):4}", f"ba-ag {firm['company']}", "ba-ag", len(got),
                             mehr={"ba_namen": len(names)}))
        except RuntimeError as e:
            log.append(Zeile(f"{label} FEHLER {str(e)[:160]}", f"ba-ag {firm['company']}", "ba-ag", 0, str(e)[:160]))
    return hits

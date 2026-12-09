"""Public-sector job portals: service.bund.de, Interamt and Lower Saxony's job board.

The readers are generated code (``feeds/leser``); this module only calls them and turns
their rows into :class:`JobHit`. They block (urllib, pauses between pages), so every fetch
runs in a thread. A fetch returns the readers' rows as its payload, so the demo samples are
such rows too.
"""

from __future__ import annotations

import asyncio
import re
from typing import Any

import httpx

from mappe.domain.models import RemoteMode
from mappe.search.feeds.leser import basis, netz
from mappe.search.feeds.leser.quellen import bund, niedersachsen
from mappe.search.models import JobHit, SearchQuery
from mappe.search.sources.base import Source, SourceOptions, cached
from mappe.search.text import parse_date

MAX_TITLES = 3  # searched per portal
MAX_PLACES = 2
BUND_PAGES = 2  # 15 listings per page, newest first
INTERAMT_LOADS = 4  # 10 listings per load

INTERAMT_AD = "https://interamt.de/koop/app/stelle?id={}"
PAY_GRADES = ("BesoldungGruppeDisplayString", "TarifEbeneDisplayString")


def _place_of_work(text: str) -> RemoteMode | None:
    """Interamt's "Dienstort": "Vor Ort", "Hybrid", "Mobiles Arbeiten möglich"."""
    if re.search(r"hybrid", text, re.I):
        return "hybrid"
    return "remote" if basis.IA_REMOTE.search(text) else None


# --- service.bund.de --------------------------------------------------------------------


def bund_rows(query: SearchQuery) -> list[dict]:
    """One search per title, around each city (the portal's radius) or nationwide."""
    rows: dict[str, dict] = {}
    places: list[str | None] = list(query.places[:MAX_PLACES]) or [None]
    for title in query.titles[:MAX_TITLES]:
        for place in places:
            params: dict[str, Any] = {"tx_solr[q]": title, "tx_solr[sort]": "created desc"}
            if place:
                try:
                    params.update(bund._bund_ort(place))
                except RuntimeError:  # the portal doesn't know the place: nothing to find there
                    continue
                params["tx_solr[radius]"] = bund._bund_radius(query.radius(place))
            for row in bund._bund_seiten(params, max_seiten=BUND_PAGES):
                rows.setdefault(row["slug"], row)
    return list(rows.values())


async def fetch_bund(client: httpx.AsyncClient, query: SearchQuery, opts: SourceOptions) -> list:
    return [await asyncio.to_thread(bund_rows, query)]


def _rows(payload: Any, *required: str) -> list[dict]:
    """The rows of a payload that have every required field (a broken answer has none)."""
    rows = payload if isinstance(payload, list) else []
    return [r for r in rows if isinstance(r, dict) and all(r.get(k) for k in required)]


def parse_bund(rows: Any) -> list[JobHit]:
    return [
        JobHit(
            source="bund",
            external_id=row["slug"],
            url=row["link"],
            view_url=row["link"],
            title=row["titel"],
            company=row.get("firma") or None,
            location=row.get("ort") or None,
            tags=[row["anstellung"]] if row.get("anstellung") else [],
        )
        for row in _rows(rows, "slug", "link", "titel")
    ]


BUND = Source(
    key="bund",
    label="service.bund.de",
    home="https://service.bund.de/stellenangebote",
    fetch=fetch_bund,
    parse=parse_bund,
    searches_places=True,
    full_text=False,
)

# --- Interamt ---------------------------------------------------------------------------


def interamt_rows(query: SearchQuery) -> list[dict]:
    rows: dict[str, dict] = {}
    for title in query.titles[:MAX_TITLES]:
        for row in bund.interamt_suche(title, max_nachladen=INTERAMT_LOADS):
            rows.setdefault(row["nr"], row)
    return list(rows.values())


async def fetch_interamt(
    client: httpx.AsyncClient, query: SearchQuery, opts: SourceOptions
) -> list:
    return [await asyncio.to_thread(interamt_rows, query)]


def parse_interamt(rows: Any) -> list[JobHit]:
    return [
        JobHit(
            source="interamt",
            external_id=row["nr"],
            url=INTERAMT_AD.format(row["nr"]),
            view_url=INTERAMT_AD.format(row["nr"]),
            title=row["Stellenbezeichnung"],
            company=row.get("Behoerde") or None,
            location=row.get("PLZOrte") or None,
            remote=_place_of_work(row.get("Dienstort", "")),
            # Pay grades ("A11", "TVöD-VKA E 11"): the portal gives no salary figures.
            tags=[row[k] for k in PAY_GRADES if row.get(k)],
            posted_at=parse_date(basis._sf_date(row.get("Von", ""))),
        )
        for row in _rows(rows, "nr", "Stellenbezeichnung")
    ]


INTERAMT = Source(
    key="interamt",
    label="Interamt",
    home="https://interamt.de/koop/app/trefferliste",
    fetch=fetch_interamt,
    parse=parse_interamt,
    full_text=False,
)

# --- Lower Saxony -----------------------------------------------------------------------


def niedersachsen_payload() -> dict:
    """Every job of the state administration in one request, plus the ads' addresses."""
    listing = netz.get_json(niedersachsen.NDS_LISTE)
    try:
        answer = netz.post_json(niedersachsen.NDS_GRAPHQL, {"query": niedersachsen.NDS_ABFRAGE})
        nodes = ((answer.get("data") or {}).get("node") or {}).get("childNodes") or []
    except RuntimeError:  # without them only the links are less precise
        nodes = []
    return {"liste": listing, "knoten": nodes}


async def fetch_niedersachsen(
    client: httpx.AsyncClient, query: SearchQuery, opts: SourceOptions
) -> list:
    async def load() -> dict:
        return await asyncio.to_thread(niedersachsen_payload)

    return [await cached("niedersachsen", opts.cache_minutes, load)]


def _list(payload: Any, key: str) -> list[dict]:
    value = payload.get(key) if isinstance(payload, dict) else None
    return [x for x in value if isinstance(x, dict)] if isinstance(value, list) else []


def parse_niedersachsen(payload: Any) -> list[JobHit]:
    return [
        JobHit(
            source="niedersachsen",
            external_id=row["id"],
            url=row["url"],
            view_url=row["url"],
            title=row["title"],
            company=row.get("company") or None,
            location=row.get("location") or None,
            remote=row.get("remote"),
            description=row.get("ad_text") or "",
        )
        for row in niedersachsen.parse_niedersachsen(
            _list(payload, "liste"), _list(payload, "knoten")
        )
        if row["title"]
    ]


NIEDERSACHSEN = Source(
    key="niedersachsen",
    label="Karriereportal Niedersachsen",
    home="https://karriere.niedersachsen.de/",
    fetch=fetch_niedersachsen,
    parse=parse_niedersachsen,
)

PORTALS = (BUND, INTERAMT, NIEDERSACHSEN)

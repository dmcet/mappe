"""Public-sector job portals: the adapter around the generated readers (no network)."""

import json
from datetime import date

import pytest

from mappe.search.feeds.leser import netz
from mappe.search.feeds.leser.quellen import bund
from mappe.search.models import SearchQuery
from mappe.search.sources import SOURCES, portals
from mappe.search.sources.base import SAMPLES_DIR, SourceOptions, clear_cache
from tests.test_search_web import search
from tests.test_web import confirmed_cv


def sample(key):
    return json.loads((SAMPLES_DIR / f"{key}.json").read_text(encoding="utf-8"))


def test_portals_are_sources_and_searched_by_default(client):
    assert [s.key for s in portals.PORTALS] == ["bund", "interamt", "niedersachsen"]
    assert all(SOURCES[s.key] is s for s in portals.PORTALS)
    assert SOURCES["bund"].searches_places and not SOURCES["bund"].full_text
    assert SOURCES["niedersachsen"].full_text  # its list carries the whole ad
    from mappe.config import get_settings

    assert {"bund", "interamt", "niedersachsen"} <= set(get_settings().search.sources)


def test_bund_sample_becomes_hits():
    hits = portals.parse_bund(sample("bund"))
    assert len(hits) == 8 and all(h.source == "bund" and h.title and h.company for h in hits)
    assert all(
        h.url == h.view_url
        and h.url.startswith("https://service.bund.de/stellenangebote/stellenangebote-detail/")
        for h in hits
    )
    assert all(h.description == "" and h.posted_at is None for h in hits)  # not in the list
    assert any(h.tags == ["befristet"] for h in hits) and any(h.location for h in hits)
    assert portals.parse_bund([{"slug": "a", "link": "https://x", "titel": "T"}])[0].tags == []
    assert portals.parse_bund([{"slug": "a"}, "junk", None]) == []  # incomplete rows are skipped
    assert portals.parse_interamt({"error": "x"}) == [] and portals.parse_niedersachsen([]) == []
    assert portals.parse_niedersachsen({"liste": "junk", "knoten": [1]}) == []


def test_interamt_sample_becomes_hits():
    hits = portals.parse_interamt(sample("interamt"))
    assert len(hits) == 8 and all(h.source == "interamt" and h.title for h in hits)
    first = hits[0]
    assert first.url == f"https://interamt.de/koop/app/stelle?id={first.external_id}"
    assert all(isinstance(h.posted_at, date) for h in hits)
    assert any(h.remote == "hybrid" for h in hits)
    assert any(
        any("TV" in t or t.startswith(("A", "E")) for t in h.tags) for h in hits
    )  # pay grade


def test_place_of_work():
    assert portals._place_of_work("Hybrid") == "hybrid"
    assert portals._place_of_work("Mobiles Arbeiten möglich") == "remote"
    assert portals._place_of_work("Vor Ort") is None and portals._place_of_work("") is None


def test_niedersachsen_sample_becomes_hits_with_text():
    hits = portals.parse_niedersachsen(sample("niedersachsen"))
    assert len(hits) == 6 and all(h.source == "niedersachsen" and h.description for h in hits)
    assert all(h.external_id.startswith("NDS-") for h in hits)
    assert any(
        h.url.startswith("https://karriere.niedersachsen.de/stellenausschreibungen/") for h in hits
    )
    # A job without a title is dropped; without the address list the link is the search page.
    bare = {
        "liste": [{"StelleId": 1, "Kurzbezeichnung": ""}, {"StelleId": 2, "Kurzbezeichnung": "X"}]
    }
    (only,) = portals.parse_niedersachsen(bare)
    assert only.title == "X" and only.url.endswith("#NDS-2") and only.company is None


def test_bund_searches_each_title_around_each_city(monkeypatch):
    asked = []

    def ort(place):
        if place == "Nirgendwo":
            raise RuntimeError("Ort 'Nirgendwo' nicht gefunden")
        return {"tx_solr[place]": place, "tx_solr[lat]": 1.0, "tx_solr[lon]": 2.0}

    def seiten(params, max_seiten):
        asked.append((params, max_seiten))
        return [
            {"slug": "same", "link": "https://x/same", "titel": "Same"},
            {"slug": params["tx_solr[q]"], "link": "https://x/own", "titel": "Own"},
        ]

    monkeypatch.setattr(bund, "_bund_ort", ort)
    monkeypatch.setattr(bund, "_bund_seiten", seiten)
    query = SearchQuery(
        titles=["A", "B", "C", "D"], places=["Berlin", "Nirgendwo", "Third"], radii={"Berlin": 25}
    )
    rows = portals.bund_rows(query)
    assert [r["slug"] for r in rows] == ["same", "A", "B", "C"]  # merged; only three titles
    assert len(asked) == 3 and all(pages == portals.BUND_PAGES for _, pages in asked)
    assert asked[0][0] == {
        "tx_solr[q]": "A",
        "tx_solr[sort]": "created desc",
        "tx_solr[place]": "Berlin",
        "tx_solr[lat]": 1.0,
        "tx_solr[lon]": 2.0,
        "tx_solr[radius]": 20,  # the portal only knows fixed radii: the next smaller one
    }

    asked.clear()
    portals.bund_rows(SearchQuery(titles=["A"]))  # no city: all of Germany
    assert asked == [({"tx_solr[q]": "A", "tx_solr[sort]": "created desc"}, portals.BUND_PAGES)]


def test_interamt_searches_each_title_and_merges(monkeypatch):
    asked = []

    def suche(term, max_nachladen):
        asked.append((term, max_nachladen))
        return [{"nr": "1"}, {"nr": term}]

    monkeypatch.setattr(bund, "interamt_suche", suche)
    rows = portals.interamt_rows(SearchQuery(titles=["A", "B", "C", "D"]))
    assert [r["nr"] for r in rows] == ["1", "A", "B", "C"]
    assert asked == [(t, portals.INTERAMT_LOADS) for t in "ABC"]


async def test_fetch_runs_the_readers_in_a_thread(monkeypatch):
    monkeypatch.setattr(portals, "bund_rows", lambda query: [{"slug": query.titles[0]}])
    monkeypatch.setattr(portals, "interamt_rows", lambda query: [{"nr": query.titles[0]}])
    query, opts = SearchQuery(titles=["A"]), SourceOptions()
    assert await portals.fetch_bund(None, query, opts) == [[{"slug": "A"}]]
    assert await portals.fetch_interamt(None, query, opts) == [[{"nr": "A"}]]


@pytest.fixture
def no_cache():
    clear_cache()
    yield
    clear_cache()


async def test_niedersachsen_is_fetched_once_and_survives_missing_addresses(monkeypatch, no_cache):
    calls = []
    data = sample("niedersachsen")

    def get_json(url, *a, **kw):
        calls.append(url)
        return data["liste"]

    monkeypatch.setattr(netz, "get_json", get_json)
    monkeypatch.setattr(
        netz, "post_json", lambda url, body: {"data": {"node": {"childNodes": data["knoten"]}}}
    )
    query, opts = SearchQuery(titles=["A"]), SourceOptions(cache_minutes=60)
    (payload,) = await portals.fetch_niedersachsen(None, query, opts)
    assert payload == data
    await portals.fetch_niedersachsen(None, query, opts)
    assert len(calls) == 1  # the whole list serves every search for a while

    def broken(url, body):
        raise RuntimeError("HTTP Error 500")

    monkeypatch.setattr(netz, "post_json", broken)
    assert portals.niedersachsen_payload() == {"liste": data["liste"], "knoten": []}


def test_search_finds_public_sector_jobs_and_survives_a_failing_portal(client, job_apis):
    cv_id = confirmed_cv(client)
    job_apis.fail = {"interamt"}
    data = search(
        client, cv_id, titles=["Sachbearbeiter"], sources=["bund", "interamt", "niedersachsen"]
    )
    assert sorted(job_apis.portals) == ["bund", "interamt", "niedersachsen"]
    assert data["sources"]["bund"]["count"] == 8 and data["sources"]["bund"]["error"] is None
    assert data["sources"]["niedersachsen"]["count"] == 6
    assert "503" in data["sources"]["interamt"]["error"]
    sources = {r["hit"]["source"] for r in data["results"]}
    assert sources == {"bund", "niedersachsen"}
    top = data["results"][0]["hit"]
    assert "sachbearbeiter" in top["title"].lower()
    by_source = {r["hit"]["source"]: r["hit"] for r in data["results"]}
    assert by_source["niedersachsen"]["full_text"] and not by_source["bund"]["full_text"]

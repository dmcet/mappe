import dataclasses
import json

import httpx
import pytest

from mappe.domain.author import AuthorCV, BulletChange, apply_draft, full_draft
from mappe.domain.extraction import ExtractedCV
from mappe.llm.client import Usage
from mappe.llm.demo import (
    demo_author_cv,
    demo_author_letter,
    demo_claims,
    demo_listing,
    demo_match,
    demo_recruiter,
    demo_roles,
    sample_cv,
)
from mappe.search import service
from mappe.search.sources import SOURCES
from mappe.search.sources.base import SAMPLES_DIR, clear_cache
from mappe.search.sources.portals import PORTALS

make_extracted = sample_cv


def admin_cv() -> ExtractedCV:
    """A CV outside IT: a clerk in public administration."""
    from mappe.domain.extraction import ExtractedPosition, ExtractedSkill

    return sample_cv(
        name="Erika Beispiel",
        headline="Verwaltungsfachangestellte | Sachbearbeiterin Haushalt | MS Office & Doppik",
        links=[],
        skills=[
            ExtractedSkill(name="Haushaltsrecht", level="Fortgeschritten"),
            ExtractedSkill(name="MS Office", level="Fortgeschritten"),
            ExtractedSkill(name="Doppik", level=""),
        ],
        certifications=[],
        positions=[
            ExtractedPosition(
                company="Stadt Beispielstadt",
                client="",
                role="Sachbearbeiterin Haushalt",
                location="Berlin",
                start="2019-01",
                end="",
                is_current=True,
                responsibilities=["Haushaltsplanung für drei Ämter"],
                achievements=[],
                technologies=["SAP"],
            ),
            ExtractedPosition(
                company="Landratsamt Musterkreis",
                client="",
                role="Verwaltungsfachangestellte",
                location="Potsdam",
                start="2014-09",
                end="2018-12",
                is_current=False,
                responsibilities=["Bearbeitung von Anträgen im Bürgeramt"],
                achievements=[],
                technologies=[],
            ),
        ],
        projects=[],
    )


USAGE = Usage(
    input_tokens=2000, output_tokens=1500, cache_read_input_tokens=0, cache_creation_input_tokens=0
)


def as_draft(target: AuthorCV, previous: AuthorCV | None):
    """``target`` as Claude's answer: a first draft, or a rework that replaces every item."""
    draft = full_draft(target)
    if previous is not None:

        def deletes(prefix, items):
            return [
                BulletChange(
                    action="delete",
                    item=f"{prefix}{n}",
                    after="",
                    position_id="",
                    text="",
                    fact_ids=[],
                )
                for n in range(1, len(items) + 1)
            ]

        draft.bullets = deletes("B", previous.bullets) + draft.bullets
        draft.extra = deletes("E", previous.extra) + draft.extra
    return draft


@pytest.fixture(autouse=True)
def no_career_pages(monkeypatch):
    """No test reads the real career pages: the feed list is empty unless a test sets one."""
    monkeypatch.setattr("mappe.search.feeds.index.load_feeds", lambda path=None: [])


@pytest.fixture
def fake_llm(monkeypatch):
    """Replace Claude with a canned extraction. Set ``fake_llm.result`` or ``.error``."""

    class Fake:
        result: ExtractedCV = make_extracted()
        error: Exception | None = None
        calls: list[dict] = []
        last_cv: AuthorCV | None = None

        async def structured(self, settings, step, output, blocks, task, **kw):
            context = "\n".join(b.text for b in blocks)
            self.calls.append({"step": step, "context": context, "task": task, "blocks": blocks})
            if self.error:
                raise self.error
            if step == "parse_cv":
                return self.result, USAGE
            result = self.results[step]
            if isinstance(result, list):  # a sequence of answers, e.g. draft 1, draft 2
                result = result.pop(0)
            if isinstance(result, AuthorCV):  # tests give the whole CV; Claude returns changes
                rework = task.split("\n", 1)[-1].startswith("Rework your previous CV draft")
                result = as_draft(result, self.last_cv if rework else None)
                self.last_cv = apply_draft(self.last_cv if rework else None, result)
            return result, USAGE

    fake = Fake()
    fake.calls = []
    fake.results = {
        "parse_listing": demo_listing(),
        "match": demo_match(),
        "author_cv": demo_author_cv(),
        "author_letter": demo_author_letter(),
        "claims_check": demo_claims(),
        "recruiter": demo_recruiter(),
        "suggest_roles": demo_roles(),
    }
    monkeypatch.setattr("mappe.llm.client.structured", fake.structured)
    return fake


class FakeEmbedder:
    """Bag-of-words vectors: deterministic, instant, no model download.

    Words are bucketed with crc32, not ``hash()``: that one is salted per process, so the
    vectors (and with them the ranking of near-ties) would change from run to run.
    """

    name = "fake"

    def __init__(self):
        self.calls = 0

    def embed(self, texts):
        import re
        import zlib

        import numpy as np

        self.calls += len(texts)
        out = np.zeros((len(texts), 256), dtype=np.float32)
        for i, text in enumerate(texts):
            for word in re.findall(r"\w+", text.casefold()):
                out[i, zlib.crc32(word.encode("utf-8")) % 256] += 1.0
        return out


@pytest.fixture
def fake_embedder(monkeypatch):
    fake = FakeEmbedder()
    monkeypatch.setattr("mappe.search.semantic.get_embedder", lambda cfg: fake)
    return fake


@pytest.fixture
def client(tmp_path, monkeypatch, fake_llm, fake_embedder):
    from fastapi.testclient import TestClient

    from mappe.config import get_settings
    from mappe.web.app import app

    monkeypatch.setenv("APP_DATA_DIR", str(tmp_path))
    # Independent of the shell: no demo mode.
    monkeypatch.delenv("APP_DEMO", raising=False)
    get_settings.cache_clear()

    with TestClient(app) as c:
        yield c
    get_settings.cache_clear()


HOSTS = {
    "rest.arbeitsagentur.de": "ba",
    "www.arbeitnow.com": "arbeitnow",
    "remotive.com": "remotive",
    "jobicy.com": "jobicy",
    "remoteok.com": "remoteok",
    "himalayas.app": "himalayas",
    "hn.algolia.com": "hn",
}


@pytest.fixture
def job_apis(monkeypatch):
    """Serve the samples; ``job_apis.fail`` makes a source return HTTP 503.

    Like demo mode, the samples' dates are shifted so the newest is today; otherwise they
    age past ``max_age_days`` and the tests start failing on their own.
    """

    class Apis:
        fail: set[str] = set()
        requests: list[httpx.Request] = []
        portals: list[str] = []  # portal sources asked (they don't use httpx)

    apis = Apis()
    apis.fail, apis.requests, apis.portals = set(), [], []

    def handler(request: httpx.Request) -> httpx.Response:
        apis.requests.append(request)
        key = HOSTS[request.url.host]
        if key in apis.fail:
            return httpx.Response(503)
        payload = json.loads((SAMPLES_DIR / f"{key}.json").read_text(encoding="utf-8"))
        if key == "arbeitnow":
            payload["links"] = {"next": None}
        if request.url.path.endswith("/search_by_date"):  # HN: find the thread first
            payload = {"hits": [{"objectID": str(payload["id"]), "title": payload["title"]}]}
        return httpx.Response(200, json=payload)

    apis.handler = handler

    def portal_fetch(source):
        # The portals are read by generated urllib code in a thread: serve the sample instead.
        async def fetch(client, query, opts):
            apis.portals.append(source.key)
            if source.key in apis.fail:
                raise RuntimeError("HTTP Error 503: Service Unavailable")
            return [source.sample()]

        return fetch

    for key, source in SOURCES.items():
        parse = source.parse
        changes = {"parse": lambda p, parse=parse: service._as_of_today(parse(p))}
        if source in PORTALS:
            changes["fetch"] = portal_fetch(source)
        if key == "companies":  # reads the local index, not a sample
            changes = {}
        monkeypatch.setitem(SOURCES, key, dataclasses.replace(source, **changes))
    monkeypatch.setattr(
        "mappe.search.service.make_client",
        lambda timeout: httpx.AsyncClient(transport=httpx.MockTransport(lambda r: apis.handler(r))),
    )
    clear_cache()
    yield apis
    clear_cache()

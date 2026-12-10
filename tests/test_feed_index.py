"""The local index of employers' career pages and the source that searches it (no network)."""

import asyncio
import json
import threading
import time
from datetime import UTC, date, datetime, timedelta

import pytest
from sqlmodel import Session, select

from mappe.config import DEFAULT_CONFIG_PATH, FeedsConfig, load_settings
from mappe.db import FeedJob, FeedState, init_engine
from mappe.runner import activity
from mappe.search.dedupe import dedupe
from mappe.search.feeds import index
from mappe.search.feeds.index import Feed, Indexer
from mappe.search.models import JobHit, SearchQuery
from mappe.search.sources import SOURCES, companies
from tests.test_search_web import search
from tests.test_web import confirmed_cv, wait_for


@pytest.fixture
def db(tmp_path):
    return init_engine(f"sqlite:///{tmp_path / 'test.db'}")


@pytest.fixture
def settings():
    return load_settings(DEFAULT_CONFIG_PATH)


def feed(name="Acme", kind="personio", host="acme.example", sector="Banking"):
    return Feed(f"{name} · https://{host}/jobs", name, kind, host, sector, {"company": name})


def job(n, title="Backend Engineer", **kw):
    return {"id": str(n), "url": f"https://acme.example/{n}", "title": title, **kw}


def stored(db):
    with Session(db) as session:
        return {j.external_id: j for j in session.exec(select(FeedJob)).all()}


def state(db, key):
    with Session(db) as session:
        return session.get(FeedState, key)


# --- the source list ---------------------------------------------------------------------


def test_feeds_come_from_the_source_list(tmp_path, monkeypatch):
    monkeypatch.undo()  # the real load_feeds
    rows = [
        {
            "name": "Acme",
            "branche": "Banking",
            "feed_url": ["https://acme.example/a", "https://acme.example/b"],
            "feed_typ": "html",
            "feed_param": {"seite": "p"},
            "feed_muster": "/job/",
            "ba_arbeitgeber": ["Acme AG"],
            "ba_ohne": ["Acme Bau"],
        },
        {
            "name": "Beta",
            "feed_url": ["https://beta.jobs.personio.de/xml"],
            "feed_typ": "personio",
            "ba_arbeitgeber": ["Beta"],
        },
        {"name": "Gamma", "ba_arbeitgeber": ["Gamma GmbH"], "ba_was": ["Entwickler", "IT"]},
    ]
    path = tmp_path / "quellen.jsonl"
    path.write_text("\n".join(json.dumps(r) for r in rows) + "\n\n", encoding="utf-8")
    feeds = index.load_feeds(path)
    assert [(f.key, f.kind, f.host) for f in feeds] == [
        ("Acme · https://acme.example/a", "html", "acme.example"),
        ("Acme · https://acme.example/b", "html", "acme.example"),
        ("ba:Acme", "ba", index.BA_HOST),  # a link reader can miss jobs: ask the BA too
        ("Beta · https://beta.jobs.personio.de/xml", "personio", "beta.jobs.personio.de"),
        ("ba:Gamma", "ba", index.BA_HOST),  # no feed at all
    ]
    assert feeds[0].spec == {
        "company": "Acme",
        "url": "https://acme.example/a",
        "type": "html",
        "param": {"seite": "p"},
        "muster": "/job/",
    }
    assert feeds[0].sector == "Banking" and feeds[3].sector is None
    assert feeds[2].spec == {"company": "Acme", "terms": ["Acme AG"], "ohne": ["Acme Bau"]}
    assert feeds[4].spec == {
        "company": "Gamma",
        "terms": ["Gamma GmbH"],
        "ohne": [],
        "was": ["Entwickler", "IT"],
    }

    real = index.load_feeds()  # the list that ships with the app
    assert len(real) > 500 and len({f.key for f in real}) == len(real)
    assert all(f.host for f in real)


# --- reading one feed --------------------------------------------------------------------


def test_read_feed_uses_the_reader_of_its_kind(monkeypatch):
    monkeypatch.setattr(
        index.quellen, "fetch_one_feed", lambda spec, kind: [{"id": kind, "spec": spec}]
    )
    assert index.read_feed(feed(), 30) == [{"id": "personio", "spec": {"company": "Acme"}}]
    assert len(index.read_feed(index.DEMO_FEED, 30)) > 10  # the sample that ships


def test_read_feed_asks_the_employer_search_and_raises_what_it_reports(monkeypatch):
    seen = {}

    def employers(cfg, lines):
        seen.update(cfg)
        lines.append("plain line")
        return [job(1)]

    monkeypatch.setattr(index.ba, "fetch_ba_employers", employers)
    ba_feed = Feed(
        "ba:Acme", "Acme", "ba", index.BA_HOST, None, {"company": "Acme", "terms": ["A"]}
    )
    assert index.read_feed(ba_feed, 21) == [job(1)]
    assert seen == {
        "max_age_days": 21,
        "ba_employers": [ba_feed.spec],
        "ba_max_pages": index.BA_PAGES,
    }

    def failing(cfg, lines):
        lines.append(
            index.ba.Zeile("ba-ag Acme FEHLER", "ba-ag Acme", "ba-ag", 0, "HTTP Error 503")
        )
        return []

    monkeypatch.setattr(index.ba, "fetch_ba_employers", failing)
    with pytest.raises(RuntimeError, match="503"):
        index.read_feed(ba_feed, 21)


# --- storing -----------------------------------------------------------------------------


def test_store_mirrors_a_feed_and_keeps_listings_when_it_fails(db):
    f = feed()
    hits = [
        job(1, company=" Acme Tochter ", location=" Berlin ", remote="hybrid", posted="2026-12-01"),
        job(2, title="  Clerk  ", remote="onsite"),
        {"id": "3", "title": "no link"},  # unusable
    ]
    with Session(db) as session:
        index.store(session, f, hits, None, 1.26)
    jobs = stored(db)
    assert set(jobs) == {"1", "2"}
    first = jobs["1"]
    assert (first.company, first.location, first.remote) == ("Acme Tochter", "Berlin", "hybrid")
    assert first.posted_at == date(2026, 12, 1) and first.sector == "Banking"
    assert (jobs["2"].company, jobs["2"].title, jobs["2"].remote) == ("Acme", "Clerk", None)
    assert jobs["2"].location is None and jobs["2"].posted_at is None
    s = state(db, f.key)
    assert (s.count, s.error, s.seconds, s.kind) == (2, None, 1.3, "personio") and s.ok_at

    seen_first = first.first_seen_at
    with Session(db) as session:  # job 2 is gone, job 4 is new, job 1 changed its title
        index.store(session, f, [job(1, title="Staff Engineer"), job(4)], None, 0.5)
    jobs = stored(db)
    assert set(jobs) == {"1", "4"} and jobs["1"].title == "Staff Engineer"
    assert jobs["1"].first_seen_at == seen_first and jobs["1"].id == first.id

    ok_at = state(db, f.key).ok_at
    for hits, error in (([], None), (None, "x" * 500)):  # empty may be an outage; failure
        with Session(db) as session:
            index.store(session, f, hits, error, 0.1)
        assert set(stored(db)) == {"1", "4"}
    s = state(db, f.key)
    assert s.count == 0 and len(s.error) == index.MAX_ERROR and s.ok_at == ok_at


def test_prune_forgets_removed_feeds_and_unconfirmed_listings(db):
    kept, removed = feed("Kept", host="kept.example"), feed("Gone", host="gone.example")
    with Session(db) as session:
        index.store(session, kept, [job(1), job(2)], None, 0)
        index.store(session, removed, [job(3)], None, 0)
        old = session.exec(select(FeedJob).where(FeedJob.external_id == "2")).one()
        old.last_seen_at = datetime.now(UTC) - timedelta(days=30)
        session.add(old)
        session.commit()
        index.prune(session, [kept], keep_days=14)
    assert set(stored(db)) == {"1"}
    assert state(db, removed.key) is None and state(db, kept.key) is not None


# --- the background run ------------------------------------------------------------------


async def test_refresh_reads_all_feeds_survives_failures_and_reports_progress(
    db, settings, monkeypatch
):
    feeds = [feed("A", host="a.example"), feed("B", host="b.example"), feed("C", host="c.example")]
    monkeypatch.setattr(index, "load_feeds", lambda path=None: feeds)
    seen = []

    def read(f, max_age_days):
        seen.append(activity.snapshot())
        if f.company == "B":
            raise ValueError("broken page")
        if f.company == "C":
            time.sleep(0.3)
        return [job(f.company)]

    monkeypatch.setattr(index, "read_feed", read)
    fast = FeedsConfig(timeout_seconds=0.05, concurrency=2)
    ix = Indexer(type(settings)(**{**settings.__dict__, "feeds": fast}))
    with Session(db) as session:
        assert ix.stale(session) and not ix.running
    assert ix.start() and ix.running and not ix.start()  # one run at a time
    await ix.task

    assert not ix.running and ix.progress == {"done": 3, "total": 3, "errors": 2}
    assert seen[0][0]["kind"] == "feeds" and seen[0][0]["progress"]["total"] == 3
    assert activity.snapshot() == []  # the job is gone from the live status
    assert set(stored(db)) == {"A"}
    assert state(db, feeds[1].key).error == "ValueError: broken page"
    assert state(db, feeds[2].key).error == "timed out"
    with Session(db) as session:
        summary = ix.summary(session)
        assert not ix.stale(session) and not ix.ensure_fresh(session)
    assert summary["running"] is False and summary["progress"] is None
    assert (summary["feeds"], summary["failing"], summary["listings"]) == (3, 2, 1)
    assert summary["employers"] == 1 and summary["stale"] is False
    assert [e["company"] for e in summary["errors"]] == ["B", "C"]
    await ix.stop()  # nothing running: no-op


async def test_feeds_of_one_host_are_read_one_after_another(db, settings, monkeypatch):
    feeds = [feed("A"), feed("B"), feed("C", host="other.example")]
    monkeypatch.setattr(index, "load_feeds", lambda path=None: feeds)
    active, most = {"acme.example": 0, "other.example": 0}, {}

    def read(f, max_age_days):
        active[f.host] += 1
        most[f.host] = max(most.get(f.host, 0), active[f.host])
        time.sleep(0.05)
        active[f.host] -= 1
        return [job(f.company)]

    monkeypatch.setattr(index, "read_feed", read)
    await Indexer(settings).refresh()
    assert most == {"acme.example": 1, "other.example": 1} and len(stored(db)) == 3


async def test_a_stale_index_is_refreshed_and_a_running_one_can_be_stopped(
    db, settings, monkeypatch
):
    started = asyncio.Event()

    async def forever(self):
        started.set()
        await asyncio.sleep(60)

    monkeypatch.setattr(Indexer, "refresh", forever)
    ix = Indexer(settings)
    with Session(db) as session:
        assert ix.ensure_fresh(session)  # empty index: stale
        await started.wait()
        assert ix.summary(session)["progress"] == {"done": 0, "total": 0, "errors": 0}
        assert not ix.ensure_fresh(session)  # already running
    await ix.stop()
    assert not ix.running

    with Session(db) as session:  # an old index is stale again
        index.store(session, feed(), [job(1)], None, 0)
        s = session.get(FeedState, feed().key)
        s.fetched_at = datetime.now(UTC) - timedelta(hours=25)
        session.add(s)
        session.commit()
        assert ix.stale(session)


async def test_demo_mode_fills_the_index_from_the_sample(db, settings):
    ix = Indexer(type(settings)(**{**settings.__dict__, "demo": True}))
    await ix.refresh()
    jobs = stored(db)
    assert len(jobs) > 10 and ix.progress == {"done": 1, "total": 1, "errors": 0}
    assert len({j.company for j in jobs.values()}) > 5  # each listing names its employer


def test_the_index_must_be_initialised(monkeypatch):
    monkeypatch.setattr(index, "_indexer", None)
    with pytest.raises(RuntimeError, match="not initialised"):
        index.get_indexer()


# --- searching the index -----------------------------------------------------------------


def fill(db, titles, **kw):
    with Session(db) as session:
        index.store(session, feed(), [job(i, title=t, **kw) for i, t in enumerate(titles)], None, 0)


def test_candidates_match_titles_in_any_gender_form_and_language(db):
    fill(
        db,
        [
            "Sachbearbeiter/in Haushalt (m/w/d)",
            "Sachbearbeiter*in Vergabe",
            "Backend-Entwickler (m/w/d)",
            "Senior Backend Engineer Java",
            "Koch",
        ],
    )
    found = lambda *t: [c["title"] for c in companies.candidates(SearchQuery(titles=list(t)))]  # noqa: E731
    assert found("Sachbearbeiter") == [
        "Sachbearbeiter/in Haushalt (m/w/d)",
        "Sachbearbeiter*in Vergabe",
    ]
    # The German variant of the searched title counts too.
    assert set(found("Backend Engineer")) == {
        "Backend-Entwickler (m/w/d)",
        "Senior Backend Engineer Java",
    }
    assert found("Astronaut") == [] and found("") == []


def test_candidates_skip_old_listings_and_parse_into_hits(db):
    today = date.today()
    with Session(db) as session:
        index.store(
            session,
            feed(),
            [
                job(1, posted=str(today - timedelta(days=5)), location="Berlin", remote="hybrid"),
                job(2, posted=str(today - timedelta(days=90))),
                job(3),  # no date: counts as young
            ],
            None,
            0,
        )
    rows = companies.candidates(SearchQuery(titles=["Backend Engineer"], max_age_days=30))
    assert sorted(r["id"] for r in rows) == ["1", "3"]
    hits = {h.url: h for h in companies.parse(rows)}
    first = hits["https://acme.example/1"]
    assert first.source == "companies" and first.company == "Acme" and first.tags == ["Banking"]
    assert (first.location, first.remote) == ("Berlin", "hybrid")
    assert first.posted_at == today - timedelta(days=5) and first.view_url == first.url
    assert hits["https://acme.example/3"].posted_at is None
    # The ID is stable across index runs and differs per feed.
    assert first.external_id == companies.external_id(feed().key, "1")
    assert companies.external_id("a", "1") != companies.external_id("b", "1")
    assert companies.parse({"error": 1}) == [] and companies.parse([{"id": "1"}, None]) == []
    bare = companies.parse([{"id": "1", "url": "https://x", "title": "T"}])[0]
    assert bare.company is None and bare.tags == []


async def test_fetch_reads_the_index_in_a_thread(db):
    fill(db, ["Backend Engineer"])
    (rows,) = await companies.fetch(None, SearchQuery(titles=["Backend Engineer"]), None)
    assert [r["title"] for r in rows] == ["Backend Engineer"]
    assert SOURCES["companies"] is companies.SOURCE and not companies.SOURCE.full_text


def test_the_employers_own_page_beats_a_portal_for_the_same_listing():
    def hit(source, **kw):
        data = dict(
            source=source,
            external_id=source,
            url=f"https://{source}.example/1",
            view_url="https://x",
            title="Backend Engineer",
            company="Acme GmbH",
            location="Berlin",
        )
        return JobHit(**(data | kw))

    for order in (("ba", "companies"), ("companies", "ba")):
        (kept,) = dedupe([hit(s) for s in order])
        assert kept.source == "companies" and kept.also_on == ["ba"]
    (kept,) = dedupe([hit("companies"), hit("ba", description="the whole ad")])
    assert kept.source == "ba"  # a hit with the text is worth more
    (kept,) = dedupe([hit("ba"), hit("arbeitnow")])
    assert kept.source == "ba"  # otherwise the first one stays


# --- through the API ---------------------------------------------------------------------


def test_search_uses_the_index_and_refreshes_it_in_the_background(client, job_apis, monkeypatch):
    feeds = [feed()]
    monkeypatch.setattr(index, "load_feeds", lambda path=None: feeds)
    searched = threading.Event()

    def read(f, days):
        searched.wait(5)  # the first search must not wait for this
        return [job(1, title="Backend Engineer (m/w/d)", location="Berlin")]

    monkeypatch.setattr(index, "read_feed", read)
    empty = client.get("/api/search/feeds").json()
    assert (empty["feeds"], empty["listings"], empty["stale"]) == (0, 0, True)

    cv_id = confirmed_cv(client)
    first = search(client, cv_id, titles=["Backend Engineer"], sources=["companies"])
    assert first["results"] == []  # the search doesn't wait for the refresh it started
    searched.set()

    done = wait_for(client, "/api/search/feeds", lambda d: d["listings"] == 1 and not d["running"])
    assert (done["feeds"], done["failing"], done["employers"]) == (1, 0, 1) and not done["stale"]
    again = search(client, cv_id, titles=["Backend Engineer"], sources=["companies"])
    (result,) = again["results"]
    hit = result["hit"]
    assert hit["title"] == "Backend Engineer (m/w/d)" and hit["company"] == "Acme"
    assert hit["source_label"] == "Company career pages" and hit["source_home"] is None
    assert result["reasons"]["basis"] == "title only" and not hit["full_text"]


def test_refresh_by_hand_and_not_twice_at_once(client, monkeypatch):
    release = asyncio.Event()

    async def slow(self):
        await release.wait()

    monkeypatch.setattr(Indexer, "refresh", slow)
    started = client.post("/api/search/feeds/refresh")
    assert started.status_code == 202 and started.json()["running"] is True
    assert client.post("/api/search/feeds/refresh").status_code == 409
    client.portal.call(release.set)
    wait_for(client, "/api/search/feeds", lambda d: not d["running"])

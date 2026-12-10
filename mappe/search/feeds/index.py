"""The local index of employers' career pages.

``quellen.jsonl`` lists hundreds of employers with the address of their job list and the
reader that understands it. Reading them all takes minutes, far too long for a search. So a
background run reads every feed and stores its listings, unfiltered, in SQLite
(``feed_job``); the search source "companies" only queries that table.

One run at a time (:class:`Indexer`), started by hand or by a search that finds the index
stale. Feeds are read in threads (the readers block), a few at once but never two from the
same host. A feed that fails keeps its earlier listings. No Claude calls.
"""

from __future__ import annotations

import asyncio
import json
import logging
import time
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from sqlmodel import Session, col, delete, func, select

from mappe.config import Settings
from mappe.db import FeedJob, FeedState, get_engine
from mappe.runner import activity
from mappe.search.feeds.leser import quellen
from mappe.search.feeds.leser.quellen import ba
from mappe.search.sources.base import SAMPLES_DIR
from mappe.search.text import parse_date

log = logging.getLogger(__name__)

SOURCES_FILE = Path(__file__).with_name("quellen.jsonl")
BA_HOST = "rest.arbeitsagentur.de"
# Readers that only follow the links of a page can miss jobs: for those, the employer
# search of the Bundesagentur is read as well.
LINK_READERS = {"html", "sitemap"}
BA_PAGES = 2  # 100 listings each
MAX_ERROR = 200
FAILING_SHOWN = 50


@dataclass(frozen=True)
class Feed:
    key: str  # unique: the employer and the feed's address, or "ba:<employer>"
    company: str
    kind: str  # reader type, "ba" for the employer search, "demo" for the sample
    host: str
    sector: str | None = None
    spec: dict = field(default_factory=dict, hash=False, compare=False)  # what the reader takes


def load_feeds(path: Path | None = None) -> list[Feed]:
    """The feeds of ``quellen.jsonl``: one per career-page address, plus the Bundesagentur's
    employer search for employers without a feed or with one that only follows links."""
    feeds: list[Feed] = []
    lines = (path or SOURCES_FILE).read_text(encoding="utf-8").splitlines()
    for row in (json.loads(line) for line in lines if line.strip()):
        name, kind, sector = row["name"], row.get("feed_typ"), row.get("branche")
        urls = row.get("feed_url") or []
        for url in urls:
            spec = {"company": name, "url": url, "type": kind}
            if row.get("feed_param"):
                spec["param"] = row["feed_param"]
            if row.get("feed_muster"):
                spec["muster"] = row["feed_muster"]
            host = urlparse(url).netloc.lower()
            feeds.append(Feed(f"{name} · {url}", name, kind, host, sector, spec))
        if row.get("ba_arbeitgeber") and (not urls or kind in LINK_READERS):
            spec = {"company": name, "terms": row["ba_arbeitgeber"], "ohne": row.get("ba_ohne", [])}
            if row.get("ba_was"):  # large employers: one query per search term
                spec["was"] = row["ba_was"]
            feeds.append(Feed(f"ba:{name}", name, "ba", BA_HOST, sector, spec))
    return feeds


DEMO_FEED = Feed("demo", "", "demo", "demo")


def read_feed(feed: Feed, max_age_days: int) -> list[dict]:
    """Every listing of one feed, as the reader returns it. Blocks; raises on failure."""
    if feed.kind == "demo":
        return json.loads((SAMPLES_DIR / "companies.json").read_text(encoding="utf-8"))
    if feed.kind == "ba":
        lines: list = []
        cfg = {"max_age_days": max_age_days, "ba_employers": [feed.spec], "ba_max_pages": BA_PAGES}
        hits = ba.fetch_ba_employers(cfg, lines)
        failed = next((line.fehler for line in lines if getattr(line, "fehler", "")), "")
        if failed:  # the reader reports instead of raising
            raise RuntimeError(failed)
        return hits
    return quellen.fetch_one_feed(feed.spec, feed.kind)


def _now() -> datetime:
    return datetime.now(UTC)


def store(session: Session, feed: Feed, hits: list[dict] | None, error: str | None, seconds: float):
    """Record one attempt. With listings, the feed's rows mirror them: new ones are added,
    known ones refreshed, the rest deleted. Without (failure, or an empty answer that may be
    an outage), earlier rows stay as they are."""
    now = _now()
    usable = {
        str(h["id"]): h for h in hits or [] if h.get("id") and h.get("url") and h.get("title")
    }
    if usable:
        known = {
            job.external_id: job
            for job in session.exec(select(FeedJob).where(FeedJob.feed == feed.key))
        }
        for gone in set(known) - set(usable):
            session.delete(known[gone])
        for external_id, hit in usable.items():
            job = known.get(external_id) or FeedJob(
                feed=feed.key, external_id=external_id, company="", url="", title=""
            )
            job.company = (hit.get("company") or feed.company).strip()
            job.sector = feed.sector
            job.url, job.title = hit["url"], hit["title"].strip()
            job.location = (hit.get("location") or "").strip() or None
            job.remote = hit["remote"] if hit.get("remote") in ("remote", "hybrid") else None
            job.posted_at = parse_date(hit.get("posted"))
            job.last_seen_at = now
            session.add(job)
    state = session.get(FeedState, feed.key) or FeedState(
        feed=feed.key, company=feed.company, kind=feed.kind
    )
    state.company, state.kind = feed.company, feed.kind
    state.fetched_at, state.count, state.seconds = now, len(usable), round(seconds, 1)
    state.error = error[:MAX_ERROR] if error else None
    if usable:
        state.ok_at = now
    session.add(state)
    session.commit()


def prune(session: Session, feeds: list[Feed], keep_days: int) -> None:
    """Forget feeds that left the list, and listings no feed has confirmed for a while."""
    keys = {f.key for f in feeds}
    for state in session.exec(select(FeedState)).all():
        if state.feed not in keys:
            session.exec(delete(FeedJob).where(col(FeedJob.feed) == state.feed))
            session.delete(state)
    too_old = _now() - timedelta(days=keep_days)
    session.exec(delete(FeedJob).where(col(FeedJob.last_seen_at) < too_old))
    session.commit()


class Indexer:
    """Runs the index refresh in the background, one at a time."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.task: asyncio.Task[None] | None = None
        self.progress = {"done": 0, "total": 0, "errors": 0}

    @property
    def running(self) -> bool:
        return self.task is not None and not self.task.done()

    def start(self) -> bool:
        """Start a refresh unless one is running. Must be called on the event loop."""
        if self.running:
            return False
        self.task = asyncio.create_task(self.refresh(), name="feed-index")
        return True

    async def stop(self) -> None:
        if self.task is not None:
            self.task.cancel()
            await asyncio.gather(self.task, return_exceptions=True)

    def stale(self, session: Session) -> bool:
        newest = session.exec(select(func.max(FeedState.fetched_at))).one()
        if newest is None:
            return True
        age = _now() - newest.replace(tzinfo=UTC)
        return age > timedelta(hours=self.settings.feeds.refresh_hours)

    def ensure_fresh(self, session: Session) -> bool:
        """Start a refresh if the index is stale. The caller doesn't wait for it."""
        return not self.running and self.stale(session) and self.start()

    async def refresh(self) -> None:
        cfg = self.settings.feeds
        feeds = [DEMO_FEED] if self.settings.demo else load_feeds()
        self.progress = {"done": 0, "total": len(feeds), "errors": 0}
        activity.begin("feeds", 1, "Company career pages")
        activity.update(f"Reading {len(feeds)} career pages", progress=dict(self.progress))
        slots = asyncio.Semaphore(max(1, cfg.concurrency))
        hosts: dict[str, asyncio.Lock] = defaultdict(asyncio.Lock)

        async def one(feed: Feed) -> None:
            # The host first: feeds waiting for a busy host must not hold a slot.
            async with hosts[feed.host], slots:
                started, hits, error = time.monotonic(), None, None
                try:
                    hits = await asyncio.wait_for(
                        asyncio.to_thread(read_feed, feed, self.settings.search.max_age_days),
                        cfg.timeout_seconds,
                    )
                except TimeoutError:
                    error = "timed out"
                except Exception as exc:  # noqa: BLE001 - one feed must never stop the run
                    error = f"{type(exc).__name__}: {exc}"
                with Session(get_engine()) as session:
                    store(session, feed, hits, error, time.monotonic() - started)
            self.progress["done"] += 1
            self.progress["errors"] += bool(error)
            activity.update(
                f"Reading career pages · {self.progress['done']}/{len(feeds)}",
                progress=dict(self.progress),
            )

        try:
            await asyncio.gather(*(one(feed) for feed in feeds))
            with Session(get_engine()) as session:
                prune(session, feeds, cfg.keep_days)
            log.info("Feed index: %(done)s feeds read, %(errors)s failed", self.progress)
        finally:
            activity.end()

    def summary(self, session: Session) -> dict:
        states = session.exec(select(FeedState).order_by(FeedState.company)).all()
        failing = [s for s in states if s.error]
        newest = max((s.fetched_at for s in states), default=None)
        return {
            "running": self.running,
            "progress": dict(self.progress) if self.running else None,
            "feeds": len(states),
            "failing": len(failing),
            "listings": session.exec(select(func.count()).select_from(FeedJob)).one(),
            "employers": session.exec(select(func.count(func.distinct(FeedJob.company)))).one(),
            "updated_at": newest,
            "stale": self.stale(session),
            "errors": [
                {"company": s.company, "kind": s.kind, "error": s.error, "at": s.fetched_at}
                for s in failing[:FAILING_SHOWN]
            ],
        }


_indexer: Indexer | None = None


def init(settings: Settings) -> Indexer:
    global _indexer
    _indexer = Indexer(settings)
    return _indexer


def get_indexer() -> Indexer:
    if _indexer is None:
        raise RuntimeError("Feed index not initialised; call init() first")
    return _indexer


def rows(session: Session, max_age_days: int, today: date | None = None) -> list[Any]:
    """Listings young enough to be searched (those without a date count as young)."""
    oldest = (today or date.today()) - timedelta(days=max_age_days)
    stmt = select(FeedJob).where((col(FeedJob.posted_at) == None) | (FeedJob.posted_at >= oldest))  # noqa: E711
    return list(session.exec(stmt).all())

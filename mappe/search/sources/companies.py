"""Employers' career pages, searched in the local index (``search/feeds/index.py``).

No request leaves the machine here: the index is filled in the background. A search picks
the listings whose title resembles one of the searched titles; ranking then works as for
any source. The listings have no text (like the Bundesagentur's), so they are fetched when
the user applies.
"""

from __future__ import annotations

import asyncio
import hashlib
from typing import Any

import httpx
from rapidfuzz import fuzz, process
from sqlmodel import Session

from mappe.db import get_engine
from mappe.search.feeds import index
from mappe.search.models import JobHit, SearchQuery
from mappe.search.queries import clean_title, title_variants
from mappe.search.sources.base import Source, SourceOptions
from mappe.search.text import parse_date

MIN_SIMILARITY = 80  # token_set_ratio: "Sachbearbeiter" finds "Sachbearbeiter Haushalt"
MAX_CANDIDATES = 300


def _key(title: str) -> str:
    return clean_title(title).replace("-", " ").replace("/", " ").casefold()


def candidates(query: SearchQuery) -> list[dict]:
    """The index listings closest to the searched titles (and their DE/EN variants)."""
    with Session(get_engine()) as session:
        jobs = index.rows(session, query.max_age_days)
    wanted = {_key(t) for t in query.titles}
    wanted |= {_key(v) for t in query.titles for v in title_variants(clean_title(t))}
    keys = [_key(job.title) for job in jobs]
    best: dict[int, float] = {}
    for title in sorted(w for w in wanted if w):
        found = process.extract(
            title, keys, scorer=fuzz.token_set_ratio, score_cutoff=MIN_SIMILARITY, limit=None
        )
        for _, score, i in found:
            best[i] = max(best.get(i, 0.0), score)
    top = sorted(best, key=lambda i: (-best[i], jobs[i].id))[:MAX_CANDIDATES]
    return [
        {
            "feed": jobs[i].feed,
            "id": jobs[i].external_id,
            "url": jobs[i].url,
            "title": jobs[i].title,
            "company": jobs[i].company,
            "sector": jobs[i].sector,
            "location": jobs[i].location,
            "remote": jobs[i].remote,
            "posted": jobs[i].posted_at.isoformat() if jobs[i].posted_at else None,
        }
        for i in top
    ]


async def fetch(client: httpx.AsyncClient, query: SearchQuery, opts: SourceOptions) -> list[Any]:
    return [await asyncio.to_thread(candidates, query)]


def external_id(feed: str, job_id: str) -> str:
    """Stable across index runs, so a dismissed listing stays dismissed."""
    return hashlib.sha1(f"{feed}\n{job_id}".encode()).hexdigest()[:20]


def parse(payload: Any) -> list[JobHit]:
    rows = payload if isinstance(payload, list) else []
    return [
        JobHit(
            source="companies",
            external_id=external_id(row.get("feed", ""), str(row["id"])),
            url=row["url"],
            view_url=row["url"],
            title=row["title"],
            company=row.get("company") or None,
            location=row.get("location") or None,
            remote=row.get("remote"),
            tags=[row["sector"]] if row.get("sector") else [],
            posted_at=parse_date(row.get("posted")),
        )
        for row in rows
        if isinstance(row, dict) and row.get("id") and row.get("url") and row.get("title")
    ]


SOURCE = Source(
    key="companies",
    label="Company career pages",
    home="",  # no portal: the hit links to the employer's own listing
    fetch=fetch,
    parse=parse,
    full_text=False,
)

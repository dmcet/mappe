"""The generated job source readers (mappe/search/feeds/leser) and the source list.

They are never edited here, so they are excluded from coverage; instead every reader type
replays a response recorded from the real site and must return what it returned then.
"""

import json
from datetime import date
from pathlib import Path

import pytest

from mappe.search.feeds.leser import basis, netz, quellen

FEEDS = Path(quellen.__file__).resolve().parents[2]
ANSWERS = Path(__file__).resolve().parent / "feeds" / "antworten"
RECORDINGS = sorted(ANSWERS.glob("*.json"))
FIELDS = (
    "id",
    "url",
    "title",
    "location",
    "remote",
    "contract",
    "posted",
    "kind_exclude",
    "ad_url",
)
SOURCE_FIELDS = {
    "name",
    "branche",
    "karriereseite",
    "feed_url",
    "feed_typ",
    "feed_param",
    "feed_muster",
    "ba_arbeitgeber",
    "ba_ohne",
    "ba_was",
}


def sources() -> list[dict]:
    lines = (FEEDS / "quellen.jsonl").read_text(encoding="utf-8").splitlines()
    return [json.loads(line) for line in lines if line.strip()]


def replay(rec: dict, monkeypatch) -> list[dict]:
    """Run the reader of ``rec`` against its recorded requests, in order."""
    left = list(rec["abrufe"])
    day = date.fromisoformat(rec["aufgenommen"])

    def answer(url, body):
        assert left, f"unexpected request {url}"
        expected = left.pop(0)
        assert (expected["url"], expected.get("body")) == (url, body)
        return expected["antwort"]

    def fetch(url, headers=None, data=None, retries=2):
        return answer(url, data.decode() if data else None).encode()

    monkeypatch.setattr(netz, "_fetch", fetch)
    monkeypatch.setattr(netz, "get_text_session", lambda url: answer(url, None))
    monkeypatch.setattr(basis, "heute_tag", lambda: day)  # some sites only say "3 days ago"
    monkeypatch.setattr("time.sleep", lambda seconds: None)
    hits = quellen.fetch_one_feed(rec["feed"], rec["typ"])
    assert not left, f"{len(left)} recorded requests were not made"
    return hits


@pytest.mark.parametrize("path", RECORDINGS, ids=lambda p: p.stem)
def test_reader_returns_what_it_returned_when_recorded(path, monkeypatch):
    rec = json.loads(path.read_text(encoding="utf-8"))
    hits = replay(rec, monkeypatch)
    assert rec["erwartet"], "a recording without jobs proves nothing"
    got = [{k: h.get(k) for k in FIELDS if h.get(k) not in (None, "")} for h in hits]
    assert got == rec["erwartet"]


def test_every_source_has_a_reader_and_every_reader_a_recording():
    recorded = {json.loads(p.read_text(encoding="utf-8"))["typ"] for p in RECORDINGS}
    used = {s["feed_typ"] for s in sources() if s.get("feed_typ")}
    assert used <= set(quellen.LESER)
    # Browser readers need a browser Mappe doesn't have: no recording, and no source uses them.
    assert (set(quellen.LESER) | used) - recorded == quellen.BROWSER_TYPEN
    assert not used & quellen.BROWSER_TYPEN


def test_source_list_has_only_the_known_fields():
    rows = sources()
    assert len(rows) > 500
    assert all(set(row) <= SOURCE_FIELDS for row in rows)
    assert all(row.get("feed_url") or row.get("ba_arbeitgeber") for row in rows)
    assert all(isinstance(row.get("feed_url", []), list) for row in rows)
    names = [row["name"] for row in rows]
    assert names == sorted(names, key=str.casefold) and len(set(names)) == len(names)


def test_unknown_reader_type_is_an_error():
    with pytest.raises(RuntimeError, match="unbekannter Feed-Typ"):
        quellen.fetch_one_feed({"company": "X", "url": "https://x.example"}, "nope")

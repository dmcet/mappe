# Generated file: do not edit. The next update of the job sources overwrites it.
"""Leser für Feeds vom Typ kasten."""
from __future__ import annotations

import re

from ..basis import _feed_hit, _sf_text


KASTEN = re.compile(r'id="kasten_button_(\d+)"[^>]*>(.*?)</a>', re.I | re.S)


def parse_kasten(html_text: str, feed: dict, base_url: str) -> list[dict]:
    """Stellen als Aufklappkästen auf einer Seite (ESTW): Link ist die Seite mit Sprungmarke."""
    out, seen = [], set()
    for nr, inner in KASTEN.findall(html_text):
        title = _sf_text(inner)
        if title and nr not in seen:
            seen.add(nr)
            out.append(_feed_hit(feed, "kasten", id=f"kasten-{nr}", url=f"{base_url.split('#')[0]}#kasten_{nr}", title=title))
    return out

# Generated file: do not edit. The next update of the job sources overwrites it.
"""Leser für Feeds vom Typ recruitee."""
from __future__ import annotations


from ..basis import _contract_from, _feed_hit, _kind_from, _num, parse_day


def parse_recruitee(payload: dict, feed: dict) -> list[dict]:
    out = []
    for j in payload.get("offers") or []:
        countries = {j.get("country_code"), *[l.get("country_code") for l in j.get("locations") or []]}
        if "DE" not in countries:
            continue
        de_locs = [l.get("city") or l.get("name") for l in j.get("locations") or [] if l.get("country_code") == "DE"]
        loc = ", ".join(x for x in de_locs if x) or j.get("city") or j.get("location") or ""
        remote = "remote" if j.get("remote") else ("hybrid" if j.get("hybrid") else None)
        sal = j.get("salary") or {}
        yearly = (sal.get("period") or "year") == "year"
        etype = j.get("employment_type_code") or ""
        h = _feed_hit(feed, "recruitee", id=str(j.get("id")), url=j.get("careers_url") or "", title=(j.get("title") or "").strip(),
                      location=loc, remote=remote, contract=_contract_from(etype),
                      salary_min=_num(sal.get("min")) if yearly else None, salary_max=_num(sal.get("max")) if yearly else None,
                      posted=str(parse_day(j.get("published_at") or j.get("created_at")) or ""))
        h["kind_exclude"] = _kind_from(etype) or ("Teilzeit" if "parttime" in etype else None)
        out.append(h)
    return out

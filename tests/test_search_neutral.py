"""The job search outside IT: titles, gendered forms, sources and ranking for any career."""

from datetime import date

from mappe.checks.skills import normalize_skill
from mappe.config import DEFAULT_CONFIG_PATH, load_settings
from mappe.domain.extraction import to_parsed_cv
from mappe.search.dedupe import dedupe
from mappe.search.models import JobHit
from mappe.search.queries import clean_title, headline_titles, looks_technical, suggest_titles
from mappe.search.rank import rank, title_fit
from mappe.search.service import available_sources, default_sources
from mappe.search.sources import SOURCES, ba
from mappe.search.sources.base import SAMPLES_DIR
from tests.conftest import admin_cv, make_extracted

TODAY = date(2026, 11, 3)
ADMIN = to_parsed_cv(admin_cv())
TECH = to_parsed_cv(make_extracted())


def hit(title, **kw):
    data = dict(
        source="ba",
        external_id=title,
        url=f"https://example.com/{title.replace(' ', '-')}",
        view_url="https://example.com",
        title=title,
        posted_at=TODAY,
    )
    return JobHit(**(data | kw))


def test_gendered_forms_are_one_title():
    same = [
        "Sachbearbeiter",
        "Sachbearbeiter (m/w/d)",
        "Sachbearbeiter/in (m/w/d)",
        "Sachbearbeiter/-in",
        "Sachbearbeiter*in",
        "Sachbearbeiter:in",
        "Sachbearbeiter_in",
        "Sachbearbeiter(in)",
        "Sachbearbeiter/Sachbearbeiterin",
        "Sachbearbeiterin/Sachbearbeiter (all genders)",
    ]
    assert {clean_title(t) for t in same} == {"Sachbearbeiter"}
    assert clean_title("Verwaltungsfachangestellte/r") == "Verwaltungsfachangestellte"
    assert clean_title("Verwaltungsfachangestellte(r) (gn)") == "Verwaltungsfachangestellte"
    assert clean_title("Kaufmann/-frau für Büromanagement") == "Kaufmann für Büromanagement"
    assert clean_title("Entwickler:innen Backend") == "Entwickler Backend"
    # Not gender forms: upper-case abbreviations and languages stay.
    assert clean_title("HR/IT Manager") == "HR/IT Manager"
    assert clean_title("C/C++ Developer") == "C/C++ Developer"


def test_gendered_forms_merge_and_match():
    a = hit("Sachbearbeiter/in Haushalt (m/w/d)", company="Stadt X", location="Berlin")
    b = hit(
        "Sachbearbeiter*in Haushalt",
        company="Stadt X",
        location="Berlin",
        source="arbeitnow",
        url="https://example.org/other",
    )
    assert len(dedupe([a, b])) == 1
    assert title_fit("Sachbearbeiter/in Haushalt (m/w/d)", ["Sachbearbeiter Haushalt"]) == 1.0


def test_headline_titles_need_no_tech_noun():
    skills = {"kotlin"}
    assert headline_titles("Verwaltungsfachangestellte | Sachbearbeiterin Haushalt", skills) == [
        "Verwaltungsfachangestellte",
        "Sachbearbeiterin Haushalt",
    ]
    assert headline_titles("Referent/Referentin Personal · 10 Jahre Erfahrung") == [
        "Referent Personal"
    ]
    # Skill lists, single skills, slogans and long phrases are no titles.
    assert headline_titles("Kotlin | Software Architect | Python & Cloud", skills) == [
        "Software Architect"
    ]
    assert headline_titles("Passionate about clean code") == []
    assert headline_titles("Erfahrene Sachbearbeiterin der Stadtverwaltung Beispielstadt") == []
    assert headline_titles(" | ") == []
    assert headline_titles(None) == []


def test_titles_are_suggested_for_a_cv_outside_it():
    assert suggest_titles(ADMIN) == ["Verwaltungsfachangestellte", "Sachbearbeiterin Haushalt"]


def test_tech_only_sources_are_preselected_only_for_technical_cvs():
    settings = load_settings(DEFAULT_CONFIG_PATH)
    assert looks_technical(TECH) and not looks_technical(ADMIN)
    assert SOURCES["hn"].tech_only

    assert "hn" in default_sources(settings) and "hn" in default_sources(settings, True)
    assert "hn" not in default_sources(settings, technical=False)
    assert "ba" in default_sources(settings, technical=False)

    by_key = {s["key"]: s for s in available_sources(settings, technical=False)}
    assert by_key["hn"] == by_key["hn"] | {"tech_only": True, "default": False}
    assert by_key["ba"]["default"] and not by_key["ba"]["tech_only"]
    assert {s["key"]: s for s in available_sources(settings)}["hn"]["default"]


def test_a_technical_skill_alone_makes_a_cv_technical():
    cv = ADMIN.model_copy(
        update={"skills": [ADMIN.skills[0].model_copy(update={"name": "Kotlin"})]}
    )
    assert not any("Kotlin" in p.role for p in cv.positions)
    assert looks_technical(cv)


def test_the_occupation_counts_for_the_title_fit():
    occupation = "Verwaltungsfachangestellte/r - Kommunalverwaltung"
    slogan = hit("Verstärkung für unser Bürgeramt gesucht", occupations=[occupation])
    plain = hit("Verstärkung für unser Team gesucht")
    ranked = {r.hit.title: r for r in rank([slogan, plain], ADMIN, [], today=TODAY)}
    assert ranked[slogan.title].title_fit == 1.0
    assert ranked[slogan.title].score > ranked[plain.title].score
    assert ranked[plain.title].title_fit < 0.6


def test_bundesagentur_sample_has_jobs_outside_it_with_their_occupation():
    import json

    hits = ba.parse(json.loads((SAMPLES_DIR / "ba.json").read_text(encoding="utf-8")))
    admin = [
        h for h in hits if "Verwaltungsfachangestellte/r - Kommunalverwaltung" in h.occupations
    ]
    assert len(admin) == 2
    ranked = rank(hits, ADMIN, [], max_age_days=10_000, today=TODAY)
    assert {r.hit.external_id for r in ranked[:2]} == {h.external_id for h in admin}


def test_office_skills_have_one_name():
    assert normalize_skill("MS Office") == normalize_skill("Microsoft Office") == "microsoft office"
    assert normalize_skill("MS-Excel") == normalize_skill("Excel") == "excel"


def test_search_form_and_default_search_leave_tech_sources_out(client, fake_llm, job_apis):
    from tests.test_search_web import search
    from tests.test_web import confirmed_cv

    fake_llm.result = admin_cv()
    cv_id = confirmed_cv(client)
    data = client.get(f"/api/search/suggestions?cv_id={cv_id}").json()
    assert data["titles"] == ["Verwaltungsfachangestellte", "Sachbearbeiterin Haushalt"]
    sources = {s["key"]: s for s in data["sources"]}
    assert sources["hn"]["tech_only"] and not sources["hn"]["default"]
    assert sources["ba"]["default"]

    found = search(client, cv_id)  # no sources given: the defaults for this CV
    assert "hn" not in found["sources"] and "ba" in found["sources"]
    top = found["results"][0]
    assert top["hit"]["title"] == "Sachbearbeiter/in Haushalt und Finanzen (m/w/d)"
    assert not any(h.url.host == "hn.algolia.com" for h in job_apis.requests)

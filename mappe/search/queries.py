"""Search queries from a parsed CV and the user's requirements."""

from __future__ import annotations

import re

from mappe.checks.requirements import parse_places
from mappe.checks.skills import STUDENT_ROLES
from mappe.domain.models import ParsedCV, Requirement
from mappe.domain.roles import SuggestedRole

MAX_TITLES = 8
MAX_ROLES = 6

_GENDER = re.compile(
    r"\(\s*[mwfdxi](?:\s*[/|,]\s*[mwfdxi]+)+\s*\)|\b[mwf]/[mwf]/[dx]\b"
    r"|\(\s*(?:all genders|alle geschlechter|gn\*?|mensch)\s*\)",
    re.I,
)
# Gendered endings of German titles: "Sachbearbeiter/in", "Referent*in", "Entwickler:innen",
# "Verwaltungsfachangestellte/r", "Kaufmann/-frau". Lower case only ("HR/IT" stays).
_GENDER_ENDING = re.compile(
    r"(?<=[a-zäöüß])(?:[*:_]in(?:nen)?|/-?in(?:nen)?|\(in\)|/-?(?:frau|[rn])|\([rn]\))(?![a-zäöüß])"
)
# "Referent/Referentin", "Referentin/Referent": the same title twice.
_GENDER_PAIR = re.compile(r"\b([A-ZÄÖÜ][a-zäöüß-]+?)(?:in)?\s*/\s*\1(?:in)?(?![a-zäöüß])")
_SENIORITY = re.compile(
    r"\b(senior|junior|sr\.?|jr\.?|principal|head of|staff|expert|mid[- ]level)\b"
    r"|^\s*lead\b(?=\s+\w)",  # "Lead Developer", but keep "Tech Lead"
    re.I,
)
# "<field> Engineer/Developer" -> "<field>-Entwickler" only for these fields: a "System
# Engineer" is a "Systemingenieur", not a developer.
_DEV_FIELDS = {
    "rust",
    "swift",
    "flutter",
    "scala",
    "ruby",
    "angular",
    "vue",
    "node.js",
    "backend",
    "frontend",
    "fullstack",
    "full stack",
    "android",
    "ios",
    "mobile",
    "app",
    "web",
    "java",
    "kotlin",
    "python",
    "go",
    "golang",
    ".net",
    "c#",
    "c++",
    "php",
    "javascript",
    "typescript",
    "react",
    "embedded",
    "game",
    "unity",
    "salesforce",
    "sap",
}
_EN_FOR_DE = {
    "entwickler": "Developer",
    "entwicklerin": "Developer",
}
# Titles with an established form in the other language; [] = none (keep the original).
_WHOLE = {
    "software engineer": ["Softwareentwickler"],
    "software developer": ["Softwareentwickler"],
    "softwareentwickler": ["Software Engineer", "Software Developer"],
    "softwareentwicklerin": ["Software Engineer"],
    "softwarearchitekt": ["Software Architect"],
    "software architect": ["Softwarearchitekt"],
    "fullstack developer": ["Fullstack-Entwickler"],
    "full stack developer": ["Fullstack-Entwickler"],
    "system engineer": ["Systemingenieur"],
    "systems engineer": ["Systemingenieur"],
    "systemingenieur": ["System Engineer"],
    "solution architect": ["Lösungsarchitekt"],
    "solutions architect": ["Lösungsarchitekt"],
    "lösungsarchitekt": ["Solution Architect"],
    "it architect": ["IT-Architekt"],
    "it-architekt": ["IT Architect"],
    "cloud architect": ["Cloud-Architekt"],
    "cloud-architekt": ["Cloud Architect"],
    "it consultant": ["IT-Berater"],
    "it-berater": ["IT Consultant"],
    "technical architect": [],
}
# A headline segment that ends with one of these is a job title for sure.
_ROLE_NOUN = re.compile(
    r"(engineer|developer|architect|consultant|manager|lead|administrator|scientist|analyst|"
    r"designer|tester|owner|master|cto|entwickler(in)?|ingenieur(in)?|architekt(in)?|"
    r"berater(in)?|leiter(in)?)$",
    re.I,
)


def strip_gender(title: str) -> str:
    """'Sachbearbeiter/in (m/w/d)' -> 'Sachbearbeiter ': gender suffixes and endings removed."""
    title = _GENDER.sub(" ", title)
    title = _GENDER_PAIR.sub(r"\1", title)
    return _GENDER_ENDING.sub("", title)


def clean_title(title: str) -> str:
    """'Senior Backend Engineer (m/w/d)' -> 'Backend Engineer'."""
    title = strip_gender(title)
    title = re.split(r"\s+(?:@|at|bei)\s+|[|·•]", title)[0]
    title = _SENIORITY.sub(" ", title)
    title = re.sub(r"\s+", " ", title).strip(" -,/")
    return title


def title_variants(title: str) -> list[str]:
    """The other language's form: 'Backend Developer' <-> 'Backend-Entwickler'."""
    key = title.casefold()
    if key in _WHOLE:
        return list(_WHOLE[key])
    words = title.replace("-", " ").split()
    if len(words) < 2:
        for de, en in _EN_FOR_DE.items():  # "Androidentwickler"
            if key.endswith(de) and len(key) > len(de):
                return [f"{title[: -len(de)].rstrip('-').capitalize()} {en}"]
        return []
    field, role = " ".join(words[:-1]), words[-1].casefold()
    if role in ("engineer", "developer") and field.casefold() in _DEV_FIELDS:
        return [f"{field}-Entwickler"]
    if role in _EN_FOR_DE:
        return [f"{field} {_EN_FOR_DE[role]}"]
    return []


# Words that make a headline segment a list or a phrase, not a job title.
_NOT_A_TITLE = re.compile(
    r"[&+,;.!?\d]|\b(und|and|mit|with|für|for|about|aus|from|in|im|seit|since|years?|jahren?)\b",
    re.I,
)
MAX_TITLE_WORDS = 4


def _is_title(segment: str, skills: set[str]) -> bool:
    """A role noun for sure; otherwise a short segment that is neither a list or phrase
    ("Python & Cloud", "10 Jahre Erfahrung") nor one of the CV's skills ("Kotlin")."""
    title = clean_title(segment)
    if not title:
        return False
    if _ROLE_NOUN.search(title):
        return True
    return (
        len(title.split()) <= MAX_TITLE_WORDS
        and not _NOT_A_TITLE.search(title)
        and title.casefold() not in skills
    )


def headline_titles(headline: str | None, skills: set[str] | None = None) -> list[str]:
    """'Software Architect | System Engineer | Python & Cloud' -> the two job titles.

    ``skills`` are the CV's skill names (casefolded): a segment that only names one isn't a
    title. Gendered pairs ("Referent/Referentin") are joined before the headline is split.
    """
    headline = _GENDER_ENDING.sub("", _GENDER_PAIR.sub(r"\1", headline or ""))
    segments = re.split(r"\s*[|·•/]\s*|\s+-\s+", headline)
    return [seg for seg in segments if _is_title(seg, skills or set())]


def suggest_titles(cv: ParsedCV) -> list[str]:
    """Headline titles and the two most recent roles (no student jobs), plus DE/EN variants."""
    skills = {s.name.casefold() for s in cv.skills}
    skills |= {t.casefold() for p in cv.positions for t in p.technologies}
    raw = headline_titles(cv.headline, skills)
    recent = sorted(cv.positions, key=lambda p: (p.end is None, p.end or "", p.start), reverse=True)
    raw += [p.role for p in recent if not STUDENT_ROLES.search(p.role)][:2]

    titles: list[str] = []
    seen: set[str] = set()

    def add(title: str) -> None:
        if title and title.casefold() not in seen and len(titles) < MAX_TITLES:
            seen.add(title.casefold())
            titles.append(title)

    cleaned = [clean_title(t) for t in raw]
    skill_title = _skill_title(cv)
    if skill_title and not any(skill_title.split()[0].casefold() in t.casefold() for t in cleaned):
        cleaned.append(skill_title)
    for title in cleaned:
        add(title)
    for title in cleaned:
        for variant in title_variants(title):
            add(variant)
    return titles


# Skills that make a common job title ("Kotlin Developer", "Android-Entwickler").
_TITLE_SKILLS = {
    "kotlin",
    "java",
    "android",
    "ios",
    "swift",
    "python",
    "go",
    "golang",
    "rust",
    "c#",
    ".net",
    "c++",
    "php",
    "javascript",
    "typescript",
    "react",
    "angular",
    "vue",
    "node.js",
    "ruby",
    "scala",
    "flutter",
    "salesforce",
    "sap",
    "embedded",
}


def _skill_title(cv: ParsedCV) -> str | None:
    """'<skill> Developer' for the CV's first advanced skill that names a job (else first)."""
    candidates = [s for s in cv.skills if s.name.casefold() in _TITLE_SKILLS]
    best = next((s for s in candidates if s.level == "advanced"), None) or next(
        iter(candidates), None
    )
    return f"{best.name} Developer" if best else None


_TECH_TITLE = re.compile(
    r"software|entwickl|developer|engineer|devops|programm|informatik|\bit\b|\bdata\b|daten"
    r"|architect|architekt|admin|\bsre\b|\bqa\b|cloud|security|machine learning"
    r"|\bml\b|\bki\b|\bai\b",
    re.I,
)


def looks_technical(cv: ParsedCV) -> bool:
    """Whether the CV reads like a tech career: a tech word in a title, or a skill that
    names a tech job. Only decides which sources are preselected, never what is found."""
    if any(_TECH_TITLE.search(t) for t in suggest_titles(cv)):
        return True
    return any(s.name.casefold() in _TITLE_SKILLS | _DEV_FIELDS for s in cv.skills)


def fact_ids(cv: ParsedCV) -> set[str]:
    ids = set()
    for p in cv.positions:
        ids.add(p.id)
        ids |= {f.id for f in p.responsibilities + p.achievements}
    ids |= {e.id for e in cv.education} | {c.id for c in cv.certifications}
    ids |= {f.id for f in cv.projects + cv.publications + cv.volunteering}
    return ids


def _tidy(title: str) -> str:
    """Strip gender suffixes and stray punctuation, but keep "Lead" and the like."""
    return re.sub(r"\s+", " ", strip_gender(title)).strip(" -,/")


def filter_roles(cv: ParsedCV, roles: list[SuggestedRole]) -> list[dict]:
    """Keep suggestions that rest on real CV facts and add something new.

    Dropped: unknown fact IDs (and suggestions left without any), titles the CV already
    suggests on its own, duplicates. Alternative titles that repeat a known one are blanked.
    """
    known = fact_ids(cv)
    taken = {clean_title(t).casefold() for t in suggest_titles(cv)}
    kept: list[dict] = []
    for role in roles:
        title, alt = _tidy(role.title), _tidy(role.title_alt)
        ids = [i for i in dict.fromkeys(role.fact_ids) if i in known]
        key = clean_title(title).casefold()
        if not title or not ids or key in taken:
            continue
        taken.add(key)
        if alt and clean_title(alt).casefold() in taken:
            alt = ""
        elif alt:
            taken.add(clean_title(alt).casefold())
        kept.append(
            {"title": title, "title_alt": alt, "reason": role.reason.strip(), "fact_ids": ids}
        )
        if len(kept) == MAX_ROLES:
            break
    return kept


def places_from(requirements: list[Requirement]) -> dict[str, int | None]:
    """The cities to search, each with its own radius (None = the configured default)."""
    places: dict[str, int | None] = {}
    for req in requirements:
        if req.kind == "location":
            for name, km in parse_places(req.value):
                places.setdefault(name, km)
    return places


def no_remote(requirements: list[Requirement]) -> bool:
    """Fully remote jobs are excluded as a must-have: remote-only sources are skipped."""
    return any(
        r.kind == "remote" and r.must_have and r.value.strip().lower() == "no" for r in requirements
    )


def remote_only(requirements: list[Requirement]) -> bool:
    """Only when fully remote is a must-have; otherwise onsite jobs are filtered later."""
    return any(
        r.kind == "max_onsite_days" and r.must_have and r.value.strip() == "0" for r in requirements
    )

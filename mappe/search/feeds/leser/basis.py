# Generated file: do not edit. The next update of the job sources overwrites it.
"""Gemeinsames der Quellen und des Filters: Treffer, Protokollzeile, kleine Helfer."""
from __future__ import annotations

import email.utils
import html
import json
import re
import time
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta
from pathlib import Path

from . import netz


# Auslandsorte in Firmen-Feeds globaler Konzerne (Workday & Co. liefern keine Länderangabe)
FOREIGN = re.compile(r"united states|\busa?\b|united kingdom|\buk\b|england|london|netherlands|nederland|amsterdam|utrecht|france|paris|españa|spain|madrid|barcelona|ital(y|ia)|milan|india|bangalore|bengaluru|gurgaon|pune|hyderabad|chennai|china|shanghai|beijing|shenzhen|hong kong|japan|tokyo|singapore|australia|sydney|melbourne|brisbane|adelaide|canberra|new south wales|queensland|tasmania|new zealand|auckland|canada|toronto|vancouver|brazil|brasil|são paulo|mexico|méxico|poland|polska|warsaw|krak[oó]w|wroc[lł]aw|romania|bucharest|bulgaria|sofia|sweden|stockholm|norway|oslo|finland|helsinki|denmark|copenhagen|austria|österreich|wien|vienna|switzerland|schweiz|zürich|zurich|belgium|belgi[eë]|brussels|czech|prague|praha|hungary|budapest|portugal|lisbon|lisboa|ireland|dublin|turkey|istanbul|philippines|manila|malaysia|kuala lumpur|vietnam|korea|seoul|peru|chile|colombia|argentina|dubai|uae|south africa|israel|boston|new york|chicago|atlanta|dallas|houston|seattle|san francisco|los angeles|portland|denver|miami|slovakia|croatia|serbia|ukraine|estonia|latvia|lithuania|, [A-Z]{2}$|, [A-Z]{2},", re.I)
GERMANY_WIDE = re.compile(r"deutschlandweit|bundesweit|throughout germany|germany[- ]wide|remote|ortsunabh", re.I)


def parse_day(value) -> date | None:
    if not value:
        return None
    if isinstance(value, (int, float)):
        return datetime.fromtimestamp(value / 1000 if value > 1e11 else value).date()
    s = str(value).strip()
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00").replace(" UTC", "")[:19]).date()
    except ValueError:
        pass
    try:  # RFC 822 (RSS pubDate)
        return email.utils.parsedate_to_datetime(s).date()
    except (TypeError, ValueError):
        return None


def hit(**kw) -> dict:
    base = dict(source="", id="", url="", view_url="", title="", company="", location="",
                remote=None, homeoffice_pct=None, contract=None, salary_min=None,
                salary_max=None, posted=None, query="")
    base.update(kw)
    return base


class Zeile(str):
    """Protokollzeile, die zugleich das Ergebnis einer Quelle trägt (Schutz gegen stille Ausfälle).

    Verhält sich überall wie der Text; write_repo liest daraus quelle, art, anzahl und fehler."""

    def __new__(cls, text: str, quelle: str, art: str, anzahl: int, fehler: str = "", mehr: dict | None = None):
        z = super().__new__(cls, text)
        z.quelle, z.art, z.anzahl, z.fehler = quelle, art, anzahl, fehler
        z.mehr = mehr or {}  # weitere Felder für quellen.jsonl: Güte eines Feeds, ba_namen
        return z
IA_REMOTE = re.compile(r"mobil|remote|homeoffice|home-office|telearbeit|ortsunabh", re.I)


def _feed_hit(feed: dict, ftype: str, **kw) -> dict:
    kw.setdefault("query", f"Firmen-Feed {ftype}")
    h = hit(source=f"feed:{ftype}", company=feed["company"], **kw)
    h["feed"] = True
    h["view_url"] = h["view_url"] or h["url"]
    return h


BASE_TAG = re.compile(r"<base\b([^>]*)>", re.I)


def link_basis(html_text: str, base_url: str) -> str:
    """Adresse, gegen die relative Links einer Seite gelten: <base href>, wenn die Seite eins setzt, sonst ihre eigene."""
    for m in BASE_TAG.finditer(re.sub(r"<!--.*?-->", "", html_text or "", flags=re.S)):
        if (h := HREF.search(m.group(1))):
            return urllib.parse.urljoin(base_url, html.unescape(next((g for g in h.groups() if g), "")).strip())
    return base_url


def _remote_from_location(loc: str) -> str | None:
    return "remote" if GERMANY_WIDE.search(loc or "") else None


def _contract_from(text: str) -> str | None:
    # (?<!un): "unbefristet"/"unlimited" dürfen nicht als befristet gelten
    return "BEFRISTET" if re.search(r"(?<!un)befrist|temporar|fixed[ _-]?term|(?<!un)limited", text or "", re.I) else None


def _kind_from(text: str) -> str | None:
    t = (text or "").lower()
    for key, label in (("working_student", "Werkstudent"), ("werkstudent", "Werkstudent"), ("intern", "Praktikum"),
                       ("praktik", "Praktikum"), ("trainee", "Trainee"), ("apprentice", "Ausbildung"),
                       ("ausbildung", "Ausbildung"), ("freelance", "Freelance"), ("freiberuf", "Freelance")):
        if key in t:
            return label
    return None


def _num(v):
    try:
        return int(float(v)) if v not in (None, "") else None
    except (TypeError, ValueError):
        return None
REXX_HEAD = re.compile(r"<h[1-4]\b[^>]*>(.*?)</h[1-4]>", re.I | re.S)


def fetch_seiten(feed: dict, lies) -> list[dict]:
    """Erste Seite, mit feed_param {"seite": NAME} auch NAME=2, 3, … bis eine Seite keine neue Stelle bringt."""
    url, seite = feed["url"], _param(feed, "seite")
    hits = lies(netz.get_text(url))
    if not seite:
        return hits
    ids = {h["id"] for h in hits}
    praefix = _param(feed, "seite_praefix", "")  # Umantis (Deutsche Welle): ?tc1152481=p2
    # seite_start/seite_schritt: Versatz statt Seitennummer (UniCredit: jobOffset=15, 30, …)
    start, schritt = int(_param(feed, "seite_start", 2)), int(_param(feed, "seite_schritt", 1))
    for n in range(start, start + 40 * schritt, schritt):
        sep = "&" if "?" in url else "?"
        u = f"{url}{sep}{urllib.parse.quote(seite)}={praefix}{n}"
        try:
            text = netz.get_text(u)
        except RuntimeError:  # BSH: Seite hinter der letzten gibt 404 – Listenende, kein Fehler der Quelle
            break
        neu = [h for h in lies(text) if h["id"] not in ids]
        if not neu:
            break
        ids |= {h["id"] for h in neu}
        hits += neu
        time.sleep(0.3)
    return hits


def _sf_text(fragment: str) -> str:
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", fragment or "")).split())


def _sf_date(text: str) -> str:
    for fmt in ("%d.%m.%Y", "%b %d, %Y", "%d %b %Y", "%m/%d/%Y", "%Y-%m-%d"):
        try:
            return str(datetime.strptime(text.strip(), fmt).date())
        except ValueError:
            continue
    return ""
# Allgemeiner Leser für Karriereseiten ohne Schnittstelle (Feed-Typen "html" und "browser")
ANCHOR = re.compile(r"<a\b([^>]*)>(.*?)</a>", re.I | re.S)
HREF = re.compile(r"""href\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s>]+))""", re.I)
GENDER = re.compile(r"\(\s*(?:[mwfdxi]\s*/\s*){2,3}[mwfdxi]\s*\)|\b(?:m/w/d|w/m/d|m/f/d|f/m/d|d/m/w|w/d/m|m/w/x|w/m/x)\b|"
                    r"\(\s*(?:all genders|gn\*?|alle geschlechter)\s*\)|\*in\b|:in\b|/-?in\b", re.I)
# Berufswörter: woran der Leser für Karriereseiten und die Abnahme einer Quelle einen Stellentitel erkennen, wenn die
# Gender-Kennung fehlt. Für alle Berufe, nicht nur Büro und IT. Bewusst eng gefasst, wo ein Wort auch in der Navigation
# einer Firmenseite steht ("Wasserkraft", "Anleitung", "Bürgermeister", "Techniker Krankenkasse", "Pädagogik"):
# tests/test_sammler.py, Klasse Berufswoerter, hält beide Listen fest. Reicht das für eine Quelle nicht, nimmt
# feed_param.alle_titel mit feed_muster jeden Link.
BERUF = re.compile(
    # Büro, IT, Verwaltung
    r"entwickler|developer|engineer|architekt|architect|software|informatik|programmier|"
    r"consultant|berater|administrator|referent|sachbearbeit|spezialist|specialist|manager|"
    r"leiter|lead\b|analyst|tester|scrum|product owner|devops|werkstudent|praktik|ausbildung|"
    r"kaufmann|kauffrau|kaufleute|buchhalter|controller\b|\w+prüfer(?:in)?\b|jurist(?:in)?\b|sekretär|"
    r"redakteur|designer(?:in)?\b|koordinator|coordinator|einkäufer|\w+wirt(?:in)?\b|"
    # Gesundheit, Soziales, Bildung
    r"(?:fach|hilfs|pflege|lehr|reinigungs|service|büro|führungs|nachwuchs|betreuungs|küchen|verkaufs|sicherheits|"
    r"aushilfs|schreib|assistenz|produktions|lager|honorar|zusatz|präsenz)kr(?:aft|äfte)\b|"
    r"pfleger(?:in)?\b|krankenschwester|hebamme|\b(?:\w+)?(?:arzt|ärztin|ärzte)\b|therapeut(?:in|en)?\b|sanitäter|"
    r"erzieher(?:in)?\b|pädagog(?:e|in|en)\b|\w+lehrer(?:in)?\b|dozent(?:in)?\b|\w*helfer(?:in)?\b|"
    r"assisten(?:t|tin|z)\b|\bassistant\b|apotheker|laborant|"
    # Technik, Handwerk, Logistik, Handel, Gastronomie
    r"techniker(?:in)?\b(?! krankenkasse)|technician|mechaniker|mechatroniker|elektriker|elektroniker|monteur|"
    r"installateur|schlosser|schweißer|\w+(?<!bürger)meister(?:in)?\b|\w+führer(?:in)?\b|\w*fahrer(?:in)?\b|"
    r"tischler|schreiner|maurer|\bmaler(?:in)?\b|lackierer|dachdecker|zimmerer|klempner|\w+leger(?:in)?\b|"
    r"\w+bauer(?:in)?\b|\w+macher(?:in)?\b|bäcker|konditor|metzger|fleischer|friseur|gärtner|"
    r"köchin|\w+koch\b|\bkoch\s*[/(]|kellner|lagerist|logistiker|disponent|verkäufer|kassierer|"
    # Wissenschaft, Leitung, Einstieg, englische Titel
    r"ingenieur|wissenschaftl|scientist|researcher|chemiker|physiker|biolog(?:e|in)\b|"
    r"(?:team|abteilungs|bereichs|gruppen|projekt|pflegedienst|stations|schicht|filial|markt|küchen|bau|werk|betriebs|"
    r"einrichtungs|kita|schul|heim|wohnbereichs|praxis|standort|niederlassungs|sachgebiets|referats|amts|haus)leitung\b|"
    r"aushilfe|minijob|trainee|volontär|auszubildende|azubi|duales studium|"
    r"\bnurse\b|\bteacher\b|accountant|\bofficer\b|\bclerk\b|\boperator\b|supervisor|recruiter|\bdirector\b|\bhead of\b",
    re.I)


def _muster_passt(feed: dict, *texte) -> bool:
    m = feed.get("muster")
    return not m or bool(re.search(m, " ".join(t or "" for t in texte), re.I))
IA_ROW = re.compile(r'<tr\b[^>]*class="[^"]*ia-e-table__row[^"]*"[^>]*>(.*?)</tr>', re.I | re.S)
IA_CELL = re.compile(r'<td\b[^>]*data-field="([^"]+)"[^>]*>(.*?)</td>', re.I | re.S)


def _param(feed: dict, key: str, default=None):
    return (feed.get("param") or {}).get(key, default)


def norm(s: str) -> str:
    s = re.sub(r"\((?:[mwdfx]\s*/\s*){1,3}[mwdfx]\)|\(all genders?\)|\*in\b|:in\b", " ", s or "", flags=re.I)
    return re.sub(r"[^a-z0-9äöüß+#.]+", " ", s.lower()).strip()


def contains_any(text: str, needles: list[str]) -> str | None:
    """Erster Eintrag, der in text vorkommt (Teilstring, Groß/Klein egal). "wort:xyz" trifft xyz nur als ganzes Wort
    (kurze Namen wie "zeb", die sonst auch "Zebra" träfen)."""
    t = (text or "").casefold()
    for n in needles:
        k = n.casefold()
        if k.startswith("wort:"):
            if re.search(rf"(?<![a-z0-9äöüß]){re.escape(k[5:])}(?![a-z0-9äöüß])", t):
                return n
        elif k in t:
            return n
    return None
FUNDE_COLUMNS = ["Stellen-ID", "URL", "Firma", "Titel", "Quelle", "Gefunden am", "Liste", "Score",
                 "Ort", "Homeoffice", "Gehalt", "Vertrag", "Veröffentlicht", "Marker"]


def read_jsonl(path: Path) -> list[dict]:
    """Ein JSON-Objekt pro Zeile; leere Zeilen werden übersprungen, eine kaputte Zeile ist ein Fehler."""
    if not path.exists():
        return []
    rows = []
    for no, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if line.strip():
            try:
                rows.append(json.loads(line))
            except json.JSONDecodeError as e:
                raise ValueError(f"{path}:{no}: {e}") from e
    return rows


def append_jsonl(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as f:
        for row in rows:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
INBOX_COLUMNS = FUNDE_COLUMNS  # Blatt 'Eingang' im alten Ablauf: dieselben Spalten
ANZEIGE_TAGE = 60
UNSICHTBAR = re.compile(r"<(script|style|noscript|template|svg|nav|header|footer|form|iframe)\b.*?</\1>", re.I | re.S)
BLOCK = re.compile(r"</?(p|div|br|li|ul|ol|h[1-6]|tr|section|article|dd|dt)\b[^>]*>", re.I)


def html_to_text(fragment: str) -> str:
    t = BLOCK.sub("\n", UNSICHTBAR.sub(" ", fragment or ""))
    t = html.unescape(re.sub(r"<[^>]+>", " ", t))
    lines = [" ".join(l.split()) for l in t.splitlines()]
    out, leer = [], False
    for l in lines:
        if l:
            out.append(l)
            leer = False
        elif not leer and out:
            out.append("")
            leer = True
    return "\n".join(out).strip()
AUSFALL_SCHWELLE = 3   # Tage hintereinander, ab denen ein Ausfall als dauerhaft gilt (filter.json: ausfall_schwelle)


def heute_tag() -> date:
    """Heute. Eine Stelle für alle Module, damit Tests den Tag festlegen können (Workday nennt nur \"vor 3 Tagen\")."""
    return date.today()

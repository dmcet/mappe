# Generated file: do not edit. The next update of the job sources overwrites it.
"""Allgemeiner Leser für Karriereseiten ohne Schnittstelle (Feed-Typen html und browser)."""
from __future__ import annotations

import html
import http.client
import http.cookiejar
import re
import urllib.parse
import urllib.request

from ..basis import ANCHOR, BERUF, GENDER, HREF, REXX_HEAD, _feed_hit, _param, link_basis


LABEL = re.compile(r"""\b(?:aria-label|title)\s*=\s*(?:"([^"]*)"|'([^']*)')""", re.I)
# Teilen-Schaltflächen einer Anzeige (Siemens/Avature: "… auf Facebook teilen") sind keine Stellen
TEILEN_HOST = re.compile(r"(?:^|\.)(?:facebook\.com|twitter\.com|x\.com|linkedin\.com|wa\.me|whatsapp\.com|xing\.com|t\.me|telegram\.me)$", re.I)
TEILEN_PFAD = re.compile(r"/(?:share|sharejob|sharing|sharer)\b", re.I)
DETAIL = re.compile(r"job|stelle|karriere|career|position|vacanc|offer|ausschreibung|\d{5,}", re.I)  # Jahreszahlen zählen nicht


def parse_links(html_text: str, feed: dict, base_url: str, muster: str | None = None, ftype: str = "html") -> list[dict]:
    """Stellen-Links aus einer beliebigen Listenseite. Ohne muster: Gender-Kennung im Linktext, oder
    Berufswort im Text plus eine Adresse, die nach Detailseite aussieht. Mit muster: nur Links, auf
    deren Adresse oder Text der Ausdruck passt (und die nach einer Stelle aussehen)."""
    out, seen = [], set()
    base, basis = urllib.parse.urlparse(base_url), link_basis(html_text, base_url)
    rx = re.compile(muster, re.I) if muster else None
    for treffer in ANCHOR.finditer(html_text):
        attrs, inner = treffer.group(1), treffer.group(2)
        m = HREF.search(attrs)
        href = html.unescape(next((g for g in m.groups() if g), "")).strip() if m else ""
        if not href or href.startswith(("#", "mailto:", "tel:", "javascript:")):
            continue
        url = urllib.parse.urljoin(basis, href)
        u = urllib.parse.urlparse(url)
        if u.scheme not in ("http", "https") or (u.netloc == base.netloc and u.path.rstrip("/") == base.path.rstrip("/") and not u.query):
            continue
        if (TEILEN_HOST.search(u.hostname or "") and u.netloc != base.netloc) or TEILEN_PFAD.search(u.path):
            continue
        title = " ".join(html.unescape(re.sub(r"<[^>]+>", " ", inner)).split())[:200]
        title = re.sub(r"\s*(Externer Link|\(Öffnet neues Fenster\)|Jetzt bewerben)\s*", " ", title).strip()  # KBA, dbh
        title = re.sub(r"^(?:Zur Person|Interner Link zu der Seite)\s*:\s*", "", title)  # KBS, KKH
        if re.fullmatch(r"(?:(?:mehr erfahren|weiterlesen|mehr|details(?: ansehen)?|zur stelle(?:nausschreibung)?|zum stellenangebot|zum job|job ansehen|stelle ansehen|more|read more|learn more)\W*)+",
                        title, re.I):
            # DSV, OGE, AUCOTEC ("Details ansehen"), VGN ("zur Stellenausschreibung"): Linktext ist nur "Mehr erfahren", der Titel steht in der Überschrift davor (höchstens 1500 Zeichen).
            # MB-Satellite: Tabelle, der Titel steht in der ersten Zelle derselben Zeile – die nähere Fundstelle gilt.
            stueck = html_text[max(0, treffer.start() - 1500):treffer.start()]
            davor = list(re.finditer(r"<h[1-4]\b[^>]*>(.*?)</h[1-4]>", stueck, re.I | re.S))
            zeile = list(re.finditer(r"<tr\b[^>]*>\s*<t[dh]\b[^>]*>(.*?)</t[dh]>", stueck, re.I | re.S))
            kandidat = max(davor[-1:] + zeile[-1:], key=lambda t: t.start(), default=None)
            if kandidat:
                title = " ".join(html.unescape(re.sub(r"<[^>]+>", " ", kandidat.group(1))).split())[:200]
        # aria-label/title des Links, wenn er selbst wie eine Stelle aussieht: sauberer als der Linktext, wenn
        # das Innere Attribute mit "<br>" enthält (guidecom-Portal der SDK) oder Ort und Kategorie mitliefert
        kopf = REXX_HEAD.search(inner)
        if kopf:
            k = " ".join(html.unescape(re.sub(r"<[^>]+>", " ", kopf.group(1))).split())[:200]
            if len(k) >= 6 and (GENDER.search(k) or BERUF.search(k)):
                title = k
        lab = LABEL.search(attrs)
        lab = " ".join(html.unescape(next((g for g in lab.groups() if g), "")).split())[:200] if lab else ""
        lab = re.sub(r"^(?:Zur Person|Interner Link zu der Seite|Externer Link zu)\s*:\s*", "", lab)  # KBS, KKH
        lab = re.sub(r"^Zur Detailseite\s*['\"„](.*?)['\"“]?$", r"\1", lab)  # service.bund.de (DWD)
        if len(lab) >= 6 and (GENDER.search(lab) or BERUF.search(lab)):
            title = lab
        if len(title) < 6:
            continue
        # feed_param.alle_titel: mit feed_muster jeden Link nehmen, auch ohne Gender-Kennung/Berufswort (HHLA)
        looks_like_job = (GENDER.search(title) or (BERUF.search(title) and DETAIL.search(u.path + "?" + u.query))
                          or (rx and _param(feed, "alle_titel")))
        # feed_muster prüft auch den ganzen Linktext: Titel aus der Überschrift lässt Firmen-Etiketten weg (Diehl)
        roh = " ".join(html.unescape(re.sub(r"<[^>]+>", " ", inner)).split())
        if not looks_like_job or (rx and not rx.search(f"{url} {title} {roh}")):
            continue
        key = url.split("#")[0]
        if key in seen:
            continue
        seen.add(key)
        nums = re.findall(r"\d{5,}", u.path + "?" + u.query)  # 4 Ziffern sind oft Jahreszahlen (DRV: 2026-11-23-…)
        eigen = re.search(_param(feed, "id_muster"), key) if _param(feed, "id_muster") else None
        hid = eigen.group(1) if eigen else (nums[-1] if nums else key)
        if eigen and hid in {h["id"] for h in out}:  # EDEKA: dieselbe Stelle je Standort als eigener Link
            continue
        out.append(_feed_hit(feed, ftype, id=hid, url=key, title=title))
    return out

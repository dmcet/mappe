# Generated file: do not edit. The next update of the job sources overwrites it.
"""Abrufe über das Netz. Alle Leser rufen diese Funktionen als netz.<name> auf, damit Tests sie an einer Stelle ersetzen können."""
from __future__ import annotations

import gzip
import http.client
import http.cookiejar
import json
import time
import urllib.parse
import urllib.request


UA = {"User-Agent": "Mozilla/5.0 (compatible; mappe/0.1; personal job search tool)"}


def _fetch(url: str, headers: dict | None = None, data: bytes | None = None, retries: int = 2) -> bytes:
    last = None
    gzip_noetig = False
    for attempt in range(retries + 1):
        try:
            h = dict(headers or UA)
            if gzip_noetig:
                # Manche Server brechen große unkomprimierte Antworten ab (CHECK24, 02.12.2026: IncompleteRead
                # bei ~130 KB); komprimiert kommt die Seite vollständig.
                h["Accept-Encoding"] = "gzip"
            req = urllib.request.Request(url, headers=h, data=data)
            with urllib.request.urlopen(req, timeout=30) as r:
                body = r.read()
                if (r.headers.get("Content-Encoding") or "").lower() == "gzip":
                    body = gzip.decompress(body)
                return body
        except http.client.IncompleteRead as e:
            last = e
            gzip_noetig = True
            time.sleep(2 * (attempt + 1))
        except Exception as e:  # noqa: BLE001 - eine Quelle darf den Lauf nicht stoppen
            last = e
            time.sleep(2 * (attempt + 1))
    raise RuntimeError(f"{url[:120]}: {last}")


def get_json(url: str, params: dict | None = None, headers: dict | None = None, retries: int = 2):
    if params:
        url = url + ("&" if "?" in url else "?") + urllib.parse.urlencode({k: v for k, v in params.items() if v is not None})
    return json.loads(_fetch(url, headers, retries=retries))


def get_text(url: str, headers: dict | None = None) -> str:
    raw = _fetch(url, headers)
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:  # ältere Seiten in ISO-8859-1 (ESTW)
        return raw.decode("cp1252", "replace")


def post_json(url: str, payload: dict, headers: dict | None = None):
    h = {**UA, "Content-Type": "application/json", "Accept": "application/json",
         "Accept-Language": "en-US", **(headers or {})}
    return json.loads(_fetch(url, h, json.dumps(payload).encode()))


def get_text_session(url: str) -> str:
    """Wie get_text, aber mit Sitzungs-Cookie (Interamt leitet ohne Cookie im Kreis)."""
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
    last = None
    for attempt in range(3):
        try:
            with opener.open(urllib.request.Request(url, headers=UA), timeout=30) as r:
                return r.read().decode("utf-8", "replace")
        except Exception as e:  # noqa: BLE001
            last = e
            time.sleep(2 * (attempt + 1))
    raise RuntimeError(f"{url[:120]}: {last}")

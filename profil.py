#!/usr/bin/env python3
"""The caller's own content: who they are, what they sell, their facts, script, objection answers.

Everything a new user enters in the setup screen (/einrichten) is stored in daten/profil/, next to
the leads and the call log. Nothing of it is in Git, so one copy of this repository serves any
caller at any company:

    daten/profil/profil.json      name, company, offer, call goal, target group, phone app, ...
    daten/profil/wissen.md        facts the assistant may state
    daten/profil/unterlagen/*.txt text taken from uploaded documents (part of the facts)
    daten/profil/leitfaden.json   the call script, [{schritt, satz, tipp}]
    daten/profil/karten.json      objection cards, [{id, titel, antwort, hinweis, stichworte}]

As long as a file is missing, the example content of the repository is used (texte.json,
karten.json, wissen.md).
"""
from __future__ import annotations

import base64
import json
import os
import pathlib
import re
import subprocess
import tempfile

import eintragen

HIER = eintragen.HIER
PROFIL = eintragen.DATEN / "profil"
DATEI = PROFIL / "profil.json"
WISSEN = PROFIL / "wissen.md"
UNTERLAGEN = PROFIL / "unterlagen"
LEITFADEN = PROFIL / "leitfaden.json"
KARTEN = PROFIL / "karten.json"
SCHLUESSEL = eintragen.DATEN / "anthropic-schluessel.txt"

FELDER = ("name", "firma", "produkt", "ziel", "zielgruppe", "telefon_app", "laendervorwahl", "sprache", "ki_modell")
MAX_DATEI = 15 * 1024 * 1024          # one uploaded document
MAX_TEXT = 200_000                    # characters kept per document
FAKTEN_VIEL = 40_000                  # above this the setup screen warns: slower and dearer answers
OFFICE = (".docx", ".doc", ".rtf", ".odt", ".html", ".htm")
TEXT = (".txt", ".md", ".csv")


def _json(pfad: pathlib.Path, standard):
    try:
        return json.loads(pfad.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return standard


def _schreiben(pfad: pathlib.Path, text: str) -> None:
    pfad.parent.mkdir(parents=True, exist_ok=True)
    tmp = pfad.with_suffix(pfad.suffix + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(pfad)


def laden() -> dict:
    d = _json(DATEI, {})
    return d if isinstance(d, dict) else {}


def eingerichtet() -> bool:
    return bool(laden().get("eingerichtet"))


def speichern(felder: dict, fertig: bool | None = None) -> dict:
    d = laden()
    for k in FELDER:
        if k in felder:
            d[k] = str(felder[k]).strip()[:2000]
    if d.get("laendervorwahl"):
        d["laendervorwahl"] = re.sub(r"\D", "", d["laendervorwahl"])[:4]
    if fertig is not None:
        d["eingerichtet"] = bool(fertig)
    _schreiben(DATEI, json.dumps(d, ensure_ascii=False, indent=2) + "\n")
    return d


# ------------------------------------------------------------------ facts and documents
def unterlagen() -> list[dict]:
    aus = []
    if UNTERLAGEN.is_dir():
        for f in sorted(UNTERLAGEN.glob("*.txt")):
            try:
                aus.append({"name": f.stem, "zeichen": len(f.read_text(encoding="utf-8"))})
            except OSError:
                continue
    return aus


def wissen_eigen() -> str:
    try:
        return WISSEN.read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def wissen_gesamt() -> str | None:
    """Facts for the prompt: the caller's own text plus all documents. None: no profile content yet,
    so the example fact sheet of the repository applies."""
    if not WISSEN.exists() and not unterlagen() and not eingerichtet():
        return None
    teile = [wissen_eigen()]
    if UNTERLAGEN.is_dir():
        for f in sorted(UNTERLAGEN.glob("*.txt")):
            try:
                teile.append(f"UNTERLAGE „{f.stem}“:\n" + f.read_text(encoding="utf-8").strip())
            except OSError:
                continue
    return "\n\n".join(t for t in teile if t)


def wissen_speichern(text: str) -> None:
    _schreiben(WISSEN, str(text).strip()[:MAX_TEXT] + "\n")


def _name_sauber(name: str) -> str:
    stamm = pathlib.PurePath(str(name).replace("\\", "/")).name
    stamm = re.sub(r"[^\w .()+-]", "_", stamm, flags=re.UNICODE).strip(" .")[:80]
    return stamm or "Unterlage"


def pdf_geht() -> bool:
    return (HIER / "pdftext").is_file() and os.access(HIER / "pdftext", os.X_OK)


def text_aus_datei(name: str, inhalt: bytes) -> str:
    """Plain text of an uploaded document. Office formats go through macOS textutil, PDFs through the
    small pdftext helper (built together with the app). Raises ValueError with a message for the user."""
    endung = pathlib.PurePath(name).suffix.lower()
    if endung in TEXT:
        for kod in ("utf-8-sig", "cp1252"):
            try:
                return inhalt.decode(kod)
            except UnicodeDecodeError:
                continue
        raise ValueError("Die Datei ist kein lesbarer Text.")
    if endung not in OFFICE and endung != ".pdf":
        raise ValueError("Dieses Format geht nicht. Möglich sind PDF, Word (.docx), RTF, Text und Markdown.")
    if endung == ".pdf" and not pdf_geht():
        raise ValueError("PDF-Lesen ist auf diesem Mac noch nicht gebaut (app/bauen.sh). Bitte den Text einfügen.")
    with tempfile.TemporaryDirectory() as ordner:
        pfad = pathlib.Path(ordner) / ("datei" + endung)
        pfad.write_bytes(inhalt)
        cmd = [str(HIER / "pdftext"), str(pfad)] if endung == ".pdf" else ["/usr/bin/textutil", "-convert", "txt", "-stdout", str(pfad)]
        try:
            r = subprocess.run(cmd, capture_output=True, timeout=60)
        except (OSError, subprocess.TimeoutExpired) as ex:
            raise ValueError(f"Die Datei ließ sich nicht lesen ({ex}).") from ex
    text = r.stdout.decode("utf-8", "replace").strip()
    if r.returncode != 0 or not text:
        raise ValueError("In der Datei wurde kein Text gefunden. Bei gescannten PDFs bitte den Text einfügen.")
    return text


def unterlage_dazu(name: str, b64: str) -> dict:
    try:
        inhalt = base64.b64decode(b64 or "", validate=False)
    except (ValueError, TypeError) as ex:
        raise ValueError("Die Datei kam nicht vollständig an.") from ex
    if not inhalt:
        raise ValueError("Die Datei ist leer.")
    if len(inhalt) > MAX_DATEI:
        raise ValueError("Die Datei ist größer als 15 MB.")
    sauber = _name_sauber(name)
    text = re.sub(r"\n{3,}", "\n\n", text_aus_datei(sauber, inhalt)).strip()
    gekuerzt = len(text) > MAX_TEXT
    _schreiben(UNTERLAGEN / (pathlib.PurePath(sauber).stem + ".txt"), text[:MAX_TEXT] + "\n")
    return {"name": pathlib.PurePath(sauber).stem, "zeichen": min(len(text), MAX_TEXT), "gekuerzt": gekuerzt}


def unterlage_weg(name: str) -> None:
    f = UNTERLAGEN / (pathlib.PurePath(_name_sauber(name)).name + ".txt")
    if f.parent == UNTERLAGEN and f.is_file():
        f.unlink()


# ------------------------------------------------------------------ script and cards
def leitfaden() -> list[dict] | None:
    d = _json(LEITFADEN, None)
    return [x for x in d if isinstance(x, dict) and x.get("satz")] if isinstance(d, list) else None


def leitfaden_speichern(zeilen: list) -> list[dict]:
    aus, namen = [], set()
    for i, z in enumerate(zeilen if isinstance(zeilen, list) else []):
        if not isinstance(z, dict) or not str(z.get("satz", "")).strip():
            continue
        schritt = str(z.get("schritt", "")).strip()[:60] or f"Schritt {i + 1}"
        while schritt in namen:              # step names are the key for corrections after a call
            schritt += " ·"
        namen.add(schritt)
        aus.append({"schritt": schritt, "satz": str(z["satz"]).strip()[:600], "tipp": str(z.get("tipp", "")).strip()[:300]})
    _schreiben(LEITFADEN, json.dumps(aus, ensure_ascii=False, indent=2) + "\n")
    return aus


def karten() -> list[dict] | None:
    d = _json(KARTEN, None)
    return [x for x in d if isinstance(x, dict) and x.get("id") and x.get("titel")] if isinstance(d, list) else None


def _kennung(titel: str, vergeben: set) -> str:
    basis = re.sub(r"[^a-z0-9]+", "_", titel.lower().replace("ä", "ae").replace("ö", "oe").replace("ü", "ue").replace("ß", "ss")).strip("_")[:40] or "karte"
    k, n = basis, 2
    while k in vergeben:
        k, n = f"{basis}_{n}", n + 1
    return k


def stichworte_aus(titel: str) -> list[str]:
    fuell = {"sie", "das", "die", "der", "ist", "mir", "wir", "uns", "ich", "nicht", "schon", "gerade", "haben", "eine", "einen", "kein", "keine"}
    return [w for w in re.findall(r"[a-zäöüß]{4,}", titel.lower()) if w not in fuell][:6]


def karten_speichern(liste: list) -> list[dict]:
    aus, vergeben = [], set()
    for k in liste if isinstance(liste, list) else []:
        if not isinstance(k, dict) or not str(k.get("titel", "")).strip() or not str(k.get("antwort", "")).strip():
            continue
        titel = str(k["titel"]).strip()[:80]
        kid = str(k.get("id", "")).strip()
        if not re.fullmatch(r"[a-z0-9_]{1,50}", kid) or kid in vergeben:
            kid = _kennung(titel, vergeben)
        vergeben.add(kid)
        worte = k.get("stichworte")
        if isinstance(worte, str):
            worte = worte.split(",")
        worte = [str(w).strip().lower()[:40] for w in (worte or []) if str(w).strip()][:20] or stichworte_aus(titel)
        aus.append({"id": kid, "titel": titel, "antwort": str(k["antwort"]).strip()[:800],
                    "hinweis": str(k.get("hinweis", "")).strip()[:300], "stichworte": worte})
    _schreiben(KARTEN, json.dumps(aus, ensure_ascii=False, indent=2) + "\n")
    return aus


# ------------------------------------------------------------------ API key
def schluessel_quelle() -> str:
    """"umgebung", "datei" or "" (none). The key itself is never handed to the browser."""
    if (os.environ.get("ANTHROPIC_API_KEY") or "").strip():
        return "umgebung"
    try:
        if any(z.strip() and not z.strip().startswith("#") for z in SCHLUESSEL.read_text(encoding="utf-8").splitlines()):
            return "datei"
    except OSError:
        pass
    return ""


def schluessel_speichern(schluessel: str) -> None:
    k = "".join(str(schluessel).split())
    if not re.fullmatch(r"[A-Za-z0-9_\-]{20,300}", k):
        raise ValueError("Das sieht nicht nach einem API-Schlüssel aus.")
    eintragen.daten_anlegen()
    tmp = SCHLUESSEL.with_suffix(".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)   # readable by this user only
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(k + "\n")
    os.chmod(tmp, 0o600)
    tmp.replace(SCHLUESSEL)


def schluessel_loeschen() -> None:
    try:
        SCHLUESSEL.unlink()
    except OSError:
        pass

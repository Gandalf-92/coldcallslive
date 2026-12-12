#!/usr/bin/env python3
"""Record call results: log -> leads.json.

The order is fixed so nothing ever gets lost:
  1. daten/anrufe.jsonl   one line per call, append only (the source of truth)
  2. daten/leads.json     the same lead, found by "id", gets its status and last call

Usage:
  python3 eintragen.py pruefen      # compare the log with leads.json
  python3 eintragen.py nachtragen   # apply missing entries from the log
  python3 eintragen.py zeige [N]    # show the last N calls

ANRUFE_DATEN=<folder> puts all runtime data in another folder (e.g. for tests).
"""
from __future__ import annotations

import json
import os
import pathlib
import shutil
import sys
import tempfile
import threading
from datetime import datetime

HIER = pathlib.Path(__file__).resolve().parent
DATEN = pathlib.Path(os.environ.get("ANRUFE_DATEN") or HIER / "daten")
LOG = DATEN / "anrufe.jsonl"
LEADS = DATEN / "leads.json"
ZUSTAND = DATEN / "anrufe-zustand.json"
SPERRE = DATEN / "sperre.json"
EINSTELLUNGEN = HIER / "einstellungen.json"

_sperre = threading.RLock()

STATUS_FEST = {"kunde", "termin", "excluded_optout"}  # never overwritten by a call
STATUS_WARM = {"angerufen_interesse", "wiedervorlage", "termin", "kunde"}

ERGEBNIS_TEXT = {
    "interesse": "Interesse",
    "nein": "Nein",
    "nicht_erreicht": "Nicht erreicht",
    "spaeter": "Später",
}


def einstellungen() -> dict:
    """einstellungen.json; if it is missing, it is created from einstellungen.beispiel.json."""
    beispiel = HIER / "einstellungen.beispiel.json"
    if not EINSTELLUNGEN.exists():
        try:
            shutil.copyfile(beispiel, EINSTELLUNGEN)
        except OSError:
            pass
    d = {}
    for f in (EINSTELLUNGEN, beispiel):
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
            break
        except OSError:
            continue
        except json.JSONDecodeError as ex:
            print(f"{f.name} is not valid JSON ({ex}), using the example values.", file=sys.stderr)
    # what the caller entered in the setup screen (daten/profil/profil.json) goes first
    try:
        p = json.loads((DATEN / "profil" / "profil.json").read_text(encoding="utf-8"))
        if isinstance(p, dict) and isinstance(d, dict):
            d = {**d, **{k: v for k, v in p.items() if k != "eingerichtet" and v not in ("", None)}}
    except (OSError, json.JSONDecodeError):
        pass
    return d if isinstance(d, dict) else {}


def daten_anlegen() -> None:
    DATEN.mkdir(parents=True, exist_ok=True)
    if not SPERRE.exists():
        SPERRE.write_text("[]\n", encoding="utf-8")


def karten_titel() -> dict:
    try:
        return {k["id"]: k["titel"] for k in json.loads((HIER / "karten.json").read_text(encoding="utf-8"))}
    except Exception:
        return {}


# ---------------------------------------------------------------- Helpers
def jetzt_iso() -> str:
    return datetime.now().astimezone().replace(microsecond=0).isoformat()


def neue_id() -> str:
    return datetime.now().strftime("%Y%m%d-%H%M%S") + "-" + os.urandom(2).hex()


def atomar_schreiben(pfad: pathlib.Path, text: str) -> None:
    pfad.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(pfad.parent), prefix=".tmp-", suffix=pfad.suffix)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
        os.replace(tmp, pfad)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def neuer_status(alt: str, ergebnis: str, opt_out: bool = False) -> str:
    if opt_out:
        return "excluded_optout"
    if alt in STATUS_FEST:
        return alt
    if ergebnis == "interesse":
        return "angerufen_interesse"
    if ergebnis == "nein":
        return "angerufen_nein"
    if ergebnis == "spaeter":
        return "wiedervorlage"
    if ergebnis == "nicht_erreicht":
        return alt if alt in STATUS_WARM else "nicht_erreicht"
    return alt


# ---------------------------------------------------------------- Log
def log_anhaengen(eintrag: dict) -> None:
    with _sperre:
        LOG.parent.mkdir(parents=True, exist_ok=True)
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(json.dumps(eintrag, ensure_ascii=False) + "\n")


def log_lesen() -> list[dict]:
    if not LOG.exists():
        return []
    aus = []
    for zeile in LOG.read_text(encoding="utf-8").splitlines():
        zeile = zeile.strip()
        if not zeile:
            continue
        try:
            aus.append(json.loads(zeile))
        except json.JSONDecodeError:
            continue
    return aus


def anrufe_je_lead() -> dict[str, list[dict]]:
    """All call entries per lead ID, with cleanup and WhatsApp status merged in."""
    anrufe: dict[str, dict] = {}
    for e in log_lesen():
        typ = e.get("typ", "anruf")
        if typ == "anruf":
            anrufe[e["id"]] = dict(e)
        elif typ == "glaettung" and e.get("anruf_id") in anrufe:
            anrufe[e["anruf_id"]]["glaettung"] = e
        elif typ == "whatsapp_gesendet" and e.get("anruf_id") in anrufe:
            anrufe[e["anruf_id"]]["whatsapp_gesendet"] = e.get("zeit")
    aus: dict[str, list[dict]] = {}
    for a in anrufe.values():
        aus.setdefault(a.get("lead_id", ""), []).append(a)
    for l in aus.values():
        l.sort(key=lambda a: a.get("zeit_start", ""))
    return aus


def felder_fuer_lead(a: dict, alt_status: str, anzahl: int) -> dict:
    w = a.get("whatsapp") or {}
    felder = {
        "status": neuer_status(alt_status, a.get("ergebnis", ""), bool(w.get("opt_out"))),
        "angerufen_am": a.get("zeit_start", "")[:10],
        "anrufe": anzahl,
        "ergebnis": a.get("ergebnis", ""),
        "aufnahme_modus": a.get("modus", "diktat"),
        "letzter_anruf": a["id"],
    }
    # not reached: a due follow-up date stays, otherwise the new date applies (or none)
    if a.get("wiedervorlage") or a.get("ergebnis") != "nicht_erreicht":
        felder["wiedervorlage"] = a.get("wiedervorlage") or None
    if a.get("ansprechpartner"):
        felder["ansprechpartner"] = a["ansprechpartner"]
    if w.get("ok"):
        felder["whatsapp_ok"] = True
        felder["whatsapp_ok_am"] = w.get("am", "")
        felder["whatsapp_ok_von"] = w.get("von", "")
        felder["whatsapp_nummer"] = w.get("nummer", "")
    elif w.get("opt_out"):
        felder["whatsapp_ok"] = False
        felder["whatsapp_ok_am"] = w.get("am", "")
    return felder


# ---------------------------------------------------------------- leads.json
def leads_laden() -> list[dict]:
    with _sperre:
        if not LEADS.exists():
            return []
        return json.loads(LEADS.read_text(encoding="utf-8"))


def leads_speichern(liste: list[dict]) -> None:
    with _sperre:
        atomar_schreiben(LEADS, json.dumps(liste, ensure_ascii=False, indent=1))


def leads_aktualisieren(lead_id: str, felder: dict) -> bool:
    with _sperre:
        liste = leads_laden()
        treffer = False
        for e in liste:
            if e.get("id") == lead_id:
                e.update(felder)
                treffer = True
        if treffer:
            leads_speichern(liste)
        return treffer


def status_von(lead_id: str) -> str:
    return next((e.get("status", "") for e in leads_laden() if e.get("id") == lead_id), "")


# ---------------------------------------------------------------- UI state
def zustand_laden() -> dict:
    if ZUSTAND.exists():
        try:
            return json.loads(ZUSTAND.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            pass
    return {}


def zustand_speichern(z: dict) -> None:
    atomar_schreiben(ZUSTAND, json.dumps(z, ensure_ascii=False, indent=1))


# ---------------------------------------------------------------- Main path
def anruf_eintragen(a: dict) -> dict:
    """Full write path for one call. Returns {id, anzahl, status, leads_ok}."""
    a.setdefault("typ", "anruf")
    a.setdefault("id", neue_id())
    a.setdefault("zeit_ende", jetzt_iso())
    log_anhaengen(a)
    anzahl = len(anrufe_je_lead().get(a["lead_id"], [])) or 1
    erg = {"id": a["id"], "anzahl": anzahl, "leads_ok": False, "status": ""}
    try:
        felder = felder_fuer_lead(a, status_von(a["lead_id"]), anzahl)
        erg["leads_ok"] = leads_aktualisieren(a["lead_id"], felder)
        erg["status"] = felder["status"]
    except Exception as ex:  # the log is already written, "nachtragen" applies it later
        erg["fehler_leads"] = str(ex)
    return erg


def glaettung_eintragen(a_id: str, g: dict) -> None:
    g = dict(g)
    g.update({"typ": "glaettung", "anruf_id": a_id, "zeit": jetzt_iso()})
    log_anhaengen(g)


def whatsapp_gesendet(a_id: str, lead_id: str) -> None:
    z = jetzt_iso()
    log_anhaengen({"typ": "whatsapp_gesendet", "anruf_id": a_id, "zeit": z})
    try:
        leads_aktualisieren(lead_id, {"whatsapp_gesendet_am": z})
    except Exception:
        pass


# ---------------------------------------------------------------- Check
def pruefen(still: bool = False) -> list[str]:
    probleme = []
    je = anrufe_je_lead()
    leads = {e.get("id"): e for e in leads_laden()}
    for lead_id, liste in je.items():
        e = leads.get(lead_id)
        if not e:
            probleme.append(f"MISSING IN LEADS.JSON: {lead_id}")
        elif e.get("letzter_anruf") != liste[-1]["id"]:
            probleme.append(f"LEADS.JSON out of date: {lead_id}")
    if not still:
        if probleme:
            print("\n".join(probleme))
            print(f"{len(probleme)} mismatch(es). 'python3 eintragen.py nachtragen' fixes them.")
        else:
            print(f"All consistent: {sum(len(l) for l in je.values())} calls, {len(je)} leads.")
    return probleme


def nachtragen() -> None:
    n = 0
    for lead_id, liste in anrufe_je_lead().items():
        if leads_aktualisieren(lead_id, felder_fuer_lead(liste[-1], status_von(lead_id), len(liste))):
            n += 1
    print(f"{n} leads updated.")
    pruefen()


def zeige(n: int = 10) -> None:
    alle = [a for l in anrufe_je_lead().values() for a in l]
    alle.sort(key=lambda a: a.get("zeit_start", ""))
    for a in alle[-n:]:
        w = a.get("whatsapp") or {}
        print(f"{a.get('zeit_start', '')[:16]}  {ERGEBNIS_TEXT.get(a.get('ergebnis'), '?'):<15} {a.get('name', '')[:40]:<40} "
              f"{'WA' if w.get('ok') else '  '}  {(a.get('diktat') or '')[:60]}")


if __name__ == "__main__":
    befehl = sys.argv[1] if len(sys.argv) > 1 else "pruefen"
    if befehl == "pruefen":
        raise SystemExit(1 if pruefen() else 0)
    if befehl == "nachtragen":
        nachtragen()
    elif befehl == "zeige":
        zeige(int(sys.argv[2]) if len(sys.argv) > 2 else 10)
    else:
        print(__doc__)

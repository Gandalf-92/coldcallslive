#!/usr/bin/env python3
"""Builds today's call list from daten/leads.json and the call log.

Order:
  1. Follow-ups due today or earlier
  2. Leads not reached yet (not tried today, at most 3 attempts)
  3. New leads in the order of leads.json
Numbers in daten/sperre.json are never shown.

    python3 tagesliste.py [--anzahl 40]     # prints the list
"""
from __future__ import annotations

import json
import re
import sys
from datetime import date

import eintragen

MAX_VERSUCHE = 3
NIE_ANRUFEN = {"excluded_optout", "kunde", "termin"}
# Country calling code for numbers without a +prefix, e.g. "1" (US/Canada) or "49" (Germany)
VORWAHL = "+" + (str(eintragen.einstellungen().get("laendervorwahl") or "49").strip().lstrip("+") or "49")


def tel_e164(t: str) -> str:
    t = (t or "").split(";")[0].split(",")[0].split(" / ")[0].strip()  # several numbers: take the first
    t = re.sub(r"[^\d+]", "", t.replace("(0)", ""))
    if not t:
        return ""
    if t.startswith("00"):
        t = "+" + t[2:]
    elif t.startswith("0"):  # national trunk prefix, e.g. 030 ... in Germany
        t = VORWAHL + t[1:]
    elif not t.startswith("+"):
        # US/Canada numbers are often written with the leading 1 (1-212-...)
        t = "+" + t if VORWAHL == "+1" and len(t) == 11 and t.startswith("1") else VORWAHL + t
    return t if len(t) >= 9 else ""


def tel_anzeige(t: str) -> str:
    """The number as written in the lead list (first one only), or "" if it is not dialable."""
    roh = (t or "").split(";")[0].split(",")[0].split(" / ")[0].strip()
    return roh if tel_e164(roh) else ""


def sperre_laden() -> set:
    """daten/sperre.json: list of phone numbers that are never called."""
    try:
        roh = json.loads(eintragen.SPERRE.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return set()
    return {tel_e164(str(n)) for n in roh if tel_e164(str(n))} if isinstance(roh, list) else set()


def eintrag(x: dict, grund: str, anrufe: list[dict]) -> dict:
    letzte = anrufe[-1] if anrufe else None
    return {
        "id": x.get("id", ""),
        "name": x.get("name", ""),
        "ort": x.get("ort", ""),
        "branche": x.get("branche", ""),
        "website": x.get("website", ""),
        "notiz": x.get("notiz", ""),
        "tel": tel_e164(x.get("telefon", "")),
        "tel_anzeige": tel_anzeige(x.get("telefon", "")),
        "hinweise": [],
        "status": x.get("status", ""),
        "grund": grund,
        "versuche": len(anrufe),
        "letzter": {
            "zeit": letzte.get("zeit_start", "")[:16].replace("T", " "),
            "ergebnis": letzte.get("ergebnis", ""),
            "diktat": (letzte.get("diktat") or "")[:200],
            "einwaende": letzte.get("einwaende") or [],
        } if letzte else None,
        "ansprechpartner": x.get("ansprechpartner") or (letzte or {}).get("ansprechpartner") or "",
    }


def tagesliste(anzahl: int = 40, heute_str: str | None = None) -> dict:
    heute_str = heute_str or date.today().isoformat()
    sperre = sperre_laden()
    leads = eintragen.leads_laden()
    je = eintragen.anrufe_je_lead()
    heute_erledigt = {d for d, l in je.items() if any(a.get("zeit_start", "").startswith(heute_str) for a in l)}

    wieder, nochmal, neu = [], [], []
    for x in leads:
        d, st, anr = x.get("id", ""), x.get("status") or "neu", je.get(x.get("id", ""), [])
        tel = tel_e164(x.get("telefon", ""))
        if not tel or tel in sperre or st in NIE_ANRUFEN or d in heute_erledigt:
            continue
        if x.get("wiedervorlage") and x["wiedervorlage"] <= heute_str:
            wieder.append(eintrag(x, "Wiedervorlage " + x["wiedervorlage"], anr))
        elif st == "nicht_erreicht" and len(anr) < MAX_VERSUCHE:
            nochmal.append(eintrag(x, f"{len(anr) + 1}. Versuch", anr))
        elif st == "neu" and len(neu) < anzahl:
            neu.append(eintrag(x, "Neu", anr))
    wieder.sort(key=lambda e: e["grund"])
    nochmal.sort(key=lambda e: e["versuche"])  # stable: otherwise file order

    by_id = {x.get("id"): x for x in leads}
    erledigt = [eintrag(by_id[d], "Heute erledigt", je.get(d, [])) for d in heute_erledigt if d in by_id]
    erledigt.sort(key=lambda e: (e["letzter"] or {}).get("zeit", ""), reverse=True)

    return {"datum": heute_str, "wiedervorlage": wieder, "nochmal": nochmal, "neu": neu, "erledigt": erledigt}


if __name__ == "__main__":
    n = 40
    if "--anzahl" in sys.argv:
        n = int(sys.argv[sys.argv.index("--anzahl") + 1])
    t = tagesliste(n)
    for teil in ("wiedervorlage", "nochmal", "neu"):
        if t[teil]:
            print(f"== {teil} ({len(t[teil])})")
            for e in t[teil]:
                print(f"  {e['name'][:36]:<36} {e['branche'][:22]:<22} {e['ort'][:14]:<14} {e['tel_anzeige']:<18} {e['grund']}")
    print(f"== done today: {len(t['erledigt'])}")

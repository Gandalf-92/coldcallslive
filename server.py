#!/usr/bin/env python3
"""Anrufe: local server on the Mac, the phone connects over Wi-Fi.

  /              Phone: list, call, result, dictation, review
  /schreibtisch  Mac (desk): current lead in large type, objection cards, live transcript
  /leiste        Mac (side tab): the whole call in a narrow panel, live script and answers
  /auswertung    Stats over all calls
  /api/...       JSON, Server-Sent Events at /api/ereignisse

Start: ./start.sh   (or python3 server.py [--port 8791])
Python standard library only. Data lives in daten/ (or $ANRUFE_DATEN).
"""
from __future__ import annotations

import json
import os
import pathlib
import queue
import re
import socket
import subprocess
import sys
import threading
import time
import urllib.parse
from datetime import date, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import auswertung
import eintragen
import glaetten
import infos
import profil
import tagesliste
import vorschlag

HIER = pathlib.Path(__file__).resolve().parent
PROTOKOLL = eintragen.DATEN / "anrufe-server.log"
PORT_AKTIV = 8791


def lade_json(name: str, standard):
    try:
        return json.loads((HIER / name).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return standard


def lade_text(name: str) -> str:
    try:
        return (HIER / name).read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def karten_laden() -> list[dict]:
    """The caller's own objection cards (setup screen) or the example cards, with the answers
    corrected after calls."""
    eigen = profil.karten()
    return vorschlag.karten_mit_anpassungen(eigen if eigen is not None else lade_json("karten.json", []))


def texte_laden() -> dict:
    """texte.json plus einstellungen.json plus the caller's profile; {name} and {firma} are filled in in all texts."""
    e = eintragen.einstellungen()
    t = {**lade_json("texte.json", {}), **{k: v for k, v in e.items() if k not in ("ki_befehl", "port")}}
    eigen = profil.leitfaden()
    if eigen is not None:
        t["leitfaden"] = eigen
    for k, v in t.items():
        if isinstance(v, str):
            t[k] = v.replace("{name}", str(e.get("name", ""))).replace("{firma}", str(e.get("firma", "")))
        elif k == "leitfaden" and isinstance(v, list):
            t[k] = [{a: str(b).replace("{name}", str(e.get("name", ""))).replace("{firma}", str(e.get("firma", ""))) for a, b in x.items()} for x in v]
    return t


def protokoll(text: str) -> None:
    try:
        with open(PROTOKOLL, "a", encoding="utf-8") as f:
            f.write(f"{datetime.now().strftime('%Y-%m-%d %H:%M:%S')} {text}\n")
    except OSError:
        pass


# ------------------------------------------------------------------ Hoerer  (mic listener)
class Hoerer:
    """Starts ./hoeren (Mac mic -> transcript) and passes its lines to the state."""

    def __init__(self, zustand: "Zustand", kanal: str = "ich"):
        self.z = zustand
        self.kanal = kanal          # "ich" = Mac microphone, "kunde" = what the phone app plays
        self.proz: subprocess.Popen | None = None
        self.zweck = ""
        self.final: dict | None = None
        self.lock = threading.Lock()

    def laeuft(self) -> bool:
        return self.proz is not None and self.proz.poll() is None

    def start(self, zweck: str, stille: float, maximal: float) -> bool:
        with self.lock:
            self.stop_intern(warten=2)
            bin_ = HIER / "hoeren"
            if not bin_.exists():
                self.z.setze(mikro="hoeren is missing: swiftc -O hoeren.swift -o hoeren")
                return False
            cmd = [str(bin_), "--stille", str(stille), "--max", str(maximal),
                   "--sprache", str(self.z.texte.get("sprache") or "en-US")]
            if self.kanal == "kunde":
                cmd += ["--quelle", "system", "--app", str(os.environ.get("ANRUFE_TELEFON_APP")      # tests: "alle"
                                                              or self.z.texte.get("telefon_app") or "de.placetel.phone.osx")]
            else:
                geraet = self.z.texte.get("mikro_geraet")
                if geraet:
                    cmd += ["--geraet", str(geraet)]
            try:
                self.proz = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                             stderr=subprocess.DEVNULL, text=True, bufsize=1)
            except OSError as ex:
                self.z.setze(**{"kunde_ton" if self.kanal == "kunde" else "mikro": f"hoeren does not start: {ex}"})
                return False
            self.zweck = zweck
            self.final = None
            if self.kanal == "kunde":
                self.z.setze(kunde_ton="starting", pegel_kunde=-100)
                threading.Thread(target=self._lesen_kunde, args=(self.proz,), daemon=True).start()
            else:
                self.z.setze(mikro="starting", transkript="", pegel=-100)
                threading.Thread(target=self._lesen, args=(self.proz, zweck), daemon=True).start()
            return True

    def _lesen_kunde(self, proz: subprocess.Popen) -> None:
        """The prospect's side: only feeds the dialog, never the dictation."""
        beginn, laut = time.time(), False
        for zeile in proz.stdout:
            try:
                m = json.loads(zeile)
            except json.JSONDecodeError:
                continue
            t = m.get("t")
            if t == "bereit":
                self.z.setze(kunde_ton="ready: " + str(m.get("geraet", "")))
            elif t == "pegel":
                db = m.get("db", -100)
                laut = laut or db > -90
                if not laut and time.time() - beginn > 10 and self.z.lese("kunde_ton") != "stumm":
                    # the tap delivers pure silence: macOS has not allowed system audio recording
                    self.z.setze(kunde_ton="stumm")
                elif laut and self.z.lese("kunde_ton") == "stumm":
                    self.z.setze(kunde_ton="ready")
                self.z.setze(pegel_kunde=db, still=True)
            elif t == "zwischen":
                self.z.dialog_text("kunde", m.get("text", ""))
            elif t == "fehler":
                self.z.setze(kunde_ton="ERROR: " + str(m.get("text", "")))
                protokoll("hoeren kunde: " + str(m.get("text", "")))
            elif t == "final":
                self.final = m
                self.z.dialog_text("kunde", m.get("text", ""))
        proz.wait()
        if not str(self.z.lese("kunde_ton") or "").startswith("ERROR"):
            self.z.setze(kunde_ton="off", pegel_kunde=-100)

    def _lesen(self, proz: subprocess.Popen, zweck: str) -> None:
        for zeile in proz.stdout:
            try:
                m = json.loads(zeile)
            except json.JSONDecodeError:
                continue
            t = m.get("t")
            if zweck == "gespraech" and t in ("zwischen", "final"):
                self.z.dialog_text("ich", m.get("text", ""))
            if t == "bereit":
                self.z.setze(mikro="ready: " + str(m.get("geraet", "")))
            elif t == "hinweis":
                self.z.setze(mikro=str(m.get("text", "")))
            elif t == "pegel":
                self.z.setze(pegel=m.get("db", -100), still=True)
            elif t == "zwischen":
                self.z.setze(transkript=m.get("text", ""))
            elif t == "fehler":
                self.z.setze(mikro="ERROR: " + str(m.get("text", "")))
                protokoll("hoeren: " + str(m.get("text", "")))
            elif t == "final":
                self.final = m
                self.z.setze(transkript=m.get("text", ""), mikro="off", pegel=-100)
                self.z.hoerer_fertig(zweck, m)
        proz.wait()
        if self.final is None:
            self.z.setze(mikro="off", pegel=-100)
            self.z.hoerer_fertig(zweck, {"text": self.z.lese("transkript"), "grund": "abbruch"})

    def stop_intern(self, warten: float = 8) -> dict | None:
        p = self.proz
        if p is None:
            return self.final
        if p.poll() is None:
            try:
                p.stdin.close()
            except OSError:
                pass
            ende = time.time() + warten
            while p.poll() is None and time.time() < ende:
                time.sleep(0.05)
            if p.poll() is None:
                p.kill()
        self.proz = None
        return self.final

    def stop(self) -> dict | None:
        with self.lock:
            return self.stop_intern()


# ------------------------------------------------------------------ Zustand  (state)
class Zustand:
    PHASEN = ("liste", "anruf", "ansage", "aufnahme", "diktat", "pruefen")

    def __init__(self):
        self.lock = threading.RLock()
        self.v = 0
        self.abos: list[queue.Queue] = []
        self.karten = karten_laden()
        self.texte = texte_laden()
        self.d = {
            "phase": "liste", "modus": "diktat", "aktiv": None, "anruf": None,
            "transkript": "", "gespraech": "", "pegel": -100, "mikro": "off",
            "meldung": "", "glaettung_laeuft": [],
            # live help (side tab)
            "dialog": [], "pegel_kunde": -100, "kunde_ton": "off",
            "skript": [], "schritt": 0, "vorschlag": None, "probe": False,
        }
        self._kanal: dict[str, dict] = {}
        self._schritt_ab = 0
        self._vnr = 0
        self._probe_nr = 0
        self._probe_antwort = ""
        alt = eintragen.zustand_laden()
        for k in ("phase", "modus", "aktiv", "anruf", "transkript", "gespraech"):
            if k in alt:
                self.d[k] = alt[k]
        if (self.d.get("anruf") or {}).get("probe"):
            # a practice call does not survive a restart
            self.d.update(phase="liste", aktiv=None, anruf=None, transkript="", gespraech="")
        if self.d["phase"] in ("diktat", "aufnahme"):
            # the mic is not running after a restart: fall back cleanly to review
            self.d["phase"] = "pruefen" if self.d["phase"] == "diktat" else "anruf"
        self.liste = {}
        self.hoerer = Hoerer(self)
        self.hoerer_kunde = Hoerer(self, "kunde")
        if self.d.get("aktiv"):
            self.d["skript"] = vorschlag.skript_fuer(self.d["aktiv"].get("id", ""), self.texte)
        self.liste_neu()

    # --- Basics
    def lese(self, k):
        with self.lock:
            return self.d.get(k)

    def setze(self, still: bool = False, **kw) -> None:
        with self.lock:
            self.d.update(kw)
            if not still:
                self.v += 1
                self._sichern()
        self._melden()

    def _sichern(self) -> None:
        try:
            eintragen.zustand_speichern({k: self.d[k] for k in ("phase", "modus", "aktiv", "anruf", "transkript", "gespraech")})
        except OSError:
            pass

    def _melden(self) -> None:
        with self.lock:
            abos = list(self.abos)
        for q in abos:
            try:
                q.put_nowait(1)
            except queue.Full:
                pass

    def abonnieren(self) -> queue.Queue:
        q: queue.Queue = queue.Queue(maxsize=50)
        with self.lock:
            self.abos.append(q)
        return q

    def abbestellen(self, q: queue.Queue) -> None:
        with self.lock:
            if q in self.abos:
                self.abos.remove(q)

    # --- List
    def liste_neu(self) -> None:
        anzahl = int(self.texte.get("anzahl_neu", 40))
        weg = uebersprungen_heute()
        try:
            l = tagesliste.tagesliste(anzahl + len(weg))
        except Exception as ex:
            protokoll(f"tagesliste: {ex}")
            l = {"datum": date.today().isoformat(), "wiedervorlage": [], "nochmal": [], "neu": [], "erledigt": []}
        # drop leads skipped today; "neu" is refilled from the ones further down
        for teil in ("wiedervorlage", "nochmal", "neu"):
            l[teil] = [e for e in l.get(teil, []) if e["id"] not in weg]
        l["neu"] = l["neu"][:anzahl]
        l["uebersprungen"] = len(weg)
        vor = vorrang_eintraege()
        if vor:
            ids = {e["id"] for e in vor}
            for teil in ("wiedervorlage", "nochmal", "neu"):
                l[teil] = [e for e in l.get(teil, []) if e["id"] not in ids]
            l["wiedervorlage"] = vor + l["wiedervorlage"]
        l["nachfassen"] = self.nachfassen()
        cache = infos.laden()
        for e in infos.fuer_liste(l):
            e["info_text"] = (cache.get(e["id"]) or {}).get("beschreibung", "")
        if (self.texte.get("website_infos", True) and any(e["id"] not in cache for e in infos.fuer_liste(l))
                and not getattr(self, "_infos_laeuft", False)):
            self._infos_laeuft = True
            threading.Thread(target=self._infos_holen, args=(infos.fuer_liste(l),), daemon=True).start()
        with self.lock:
            self.liste = l
            self.v += 1
        self._melden()

    def _infos_holen(self, leads: list[dict]) -> None:
        try:
            n = infos.holen(leads)
            protokoll(f"infos: {n} websites fetched")
        except Exception as ex:
            protokoll(f"infos: {ex!r}")
        finally:
            self._infos_laeuft = False
        self.liste_neu()

    def nachfassen(self) -> list[dict]:
        aus = []
        for lead_id, anrufe in eintragen.anrufe_je_lead().items():
            for a in anrufe:
                w = a.get("whatsapp") or {}
                if w.get("ok") and not a.get("whatsapp_gesendet"):
                    g = a.get("glaettung") or {}
                    aus.append({
                        "anruf_id": a["id"], "lead_id": lead_id, "name": a.get("name", ""),
                        "nummer": w.get("nummer", ""), "von": w.get("von", ""),
                        "zeit": a.get("zeit_start", "")[:16].replace("T", " "),
                        "entwurf": g.get("whatsapp_entwurf", ""),
                        "laeuft": a["id"] in self.d.get("glaettung_laeuft", []),
                    })
        aus.sort(key=lambda x: x["zeit"], reverse=True)
        return aus

    def lead_finden(self, id_: str) -> dict | None:
        with self.lock:
            for teil in ("wiedervorlage", "nochmal", "neu", "erledigt"):
                for e in self.liste.get(teil, []):
                    if e["id"] == id_:
                        return e
        # not on today's list: straight from leads.json
        for x in eintragen.leads_laden():
            if x.get("id") == id_:
                return tagesliste.eintrag(x, "Direct", eintragen.anrufe_je_lead().get(id_, []))
        return None

    def ueberspringen(self, id_: str) -> None:
        """Take a lead off the list for today. No call, no log entry; it is back tomorrow."""
        if not id_:
            return
        with self.lock:
            if self.d.get("aktiv") and self.d["aktiv"].get("id") == id_ and self.d.get("phase") != "liste":
                raise ValueError("This lead is on a call right now")
        d = uebersprungen_laden()
        heute = date.today().isoformat()
        liste = d.get(heute, [])
        if id_ not in liste:
            liste.append(id_)
        UEBERSPRUNGEN.write_text(json.dumps({heute: liste}, ensure_ascii=False, indent=1), encoding="utf-8")
        protokoll(f"skipped: {id_}")
        self.liste_neu()

    def ueberspringen_zurueck(self) -> None:
        """Put all leads skipped today back on the list."""
        UEBERSPRUNGEN.write_text("{}", encoding="utf-8")
        self.liste_neu()

    # --- Call flow
    def start(self, id_: str, modus: str) -> bool:
        lead = self.lead_finden(id_)
        if not lead:
            return False
        modus = "ansage" if modus == "ansage" else "diktat"
        self.alle_stoppen()
        with self.lock:
            self._kanal, self._schritt_ab = {}, 0
            self._vnr += 1
        skript = vorschlag.skript_fuer(lead["id"], self.texte)
        anruf = {
            "id": eintragen.neue_id(), "zeit_start": eintragen.jetzt_iso(),
            "lead_id": lead["id"], "name": lead["name"], "telefon": lead["tel"],
            "branche": lead["branche"], "ort": lead["ort"],
            "modus": modus, "einwaende": [], "einwilligung_aufnahme": None,
        }
        self.setze(phase="ansage" if modus == "ansage" else "anruf", aktiv=lead, anruf=anruf,
                   modus=modus, transkript="", gespraech="", meldung="",
                   dialog=[], skript=skript, schritt=0, vorschlag=None, kunde_ton="off", pegel_kunde=-100, probe=False)
        protokoll(f"start {lead['name']} ({modus})")
        if vorschlag.schluessel():
            threading.Thread(target=self._vorwaermen, args=(lead, skript), daemon=True).start()
        return True

    def _vorwaermen(self, lead: dict, skript: list[dict]) -> None:
        try:
            u = vorschlag.vorwaermen(self.texte, self.karten, lead, skript)
            protokoll(f"ki vorgewaermt: {u.get('cache_creation_input_tokens', 0)} geschrieben, {u.get('cache_read_input_tokens', 0)} gelesen")
        except Exception as ex:
            protokoll(f"ki vorwaermen: {ex}")

    def neu_laden(self) -> None:
        """After the setup screen changed the profile: texts, script and cards anew."""
        with self.lock:
            self.texte = texte_laden()
            self.karten = karten_laden()
            if self.d.get("aktiv") and not self.d.get("probe"):
                self.d["skript"] = vorschlag.skript_fuer(self.d["aktiv"].get("id", ""), self.texte)
        self.liste_neu()
        self.setze()

    # --- Practice call: a played conversation, no phone, no microphone, nothing saved
    def probe_start(self) -> dict:
        if self.lese("phase") != "liste":
            return {"ok": False, "fehler": "Erst den laufenden Anruf beenden."}
        p = lade_json("beispiel/probeanruf.json", {})
        ablauf = [x for x in p.get("ablauf") or [] if isinstance(x, dict)]
        if not ablauf:
            return {"ok": False, "fehler": "beispiel/probeanruf.json fehlt oder ist leer."}
        self.alle_stoppen()
        lead = {"id": "probe", "name": "Probe: " + str((p.get("lead") or {}).get("name", "Probeanruf")), "tel": "", "tel_anzeige": "",
                "branche": "", "ort": "", "notiz": "", "ansprechpartner": "", "letzter": None, **{k: v for k, v in (p.get("lead") or {}).items() if k != "name"}}
        skript = vorschlag.skript_fuer("", self.texte)
        with self.lock:
            self._kanal, self._schritt_ab = {}, 0
            self._vnr += 1
            self._probe_nr += 1
            nr = self._probe_nr
            self._probe_antwort = ""
        anruf = {"id": "probe", "zeit_start": eintragen.jetzt_iso(), "lead_id": "probe", "name": lead["name"], "telefon": "",
                 "branche": lead["branche"], "ort": lead["ort"], "modus": "ansage", "einwaende": [], "probe": True}
        self.setze(phase="aufnahme", aktiv=lead, anruf=anruf, modus="ansage", transkript="", gespraech="", meldung="",
                   dialog=[], skript=skript, schritt=0, vorschlag=None, kunde_ton="off", pegel_kunde=-100, probe=True)
        threading.Thread(target=self._probe_lauf, args=(nr, ablauf), daemon=True).start()
        return {"ok": True}

    def _probe_lauf(self, nr: int, ablauf: list[dict]) -> None:
        """Speaks the conversation word by word into the dialog, the same way the two listeners do."""
        ganz = {"ich": "", "kunde": ""}
        lebt = lambda: self._probe_nr == nr and self.lese("phase") == "aufnahme" and self.lese("probe")
        time.sleep(1.2)
        for x in ablauf:
            wer = "ich" if x.get("wer") == "ich" else "kunde"
            if x.get("skript"):
                sk, i = self.lese("skript") or [], self.lese("schritt") or 0
                text = sk[i].get("satz", "") if i < len(sk) else ""
            else:
                text = str(x.get("text", ""))
            for wort in text.split():
                if not lebt():
                    return
                ganz[wer] = (ganz[wer] + " " + wort).strip()
                self.setze(still=True, **{"pegel" if wer == "ich" else "pegel_kunde": -30})
                self.dialog_text(wer, ganz[wer])
                time.sleep(0.16)
            self.setze(still=True, pegel=-100, pegel_kunde=-100)
            if x.get("antwort") and lebt():
                time.sleep(0.5)
                self._probe_antwort = str(x["antwort"])
                self.vorschlag_start()
                while lebt() and (self.lese("vorschlag") or {}).get("laeuft"):
                    time.sleep(0.1)
                time.sleep(float(x.get("lesen", 7)))       # time to read the answer
                if lebt():
                    self.vorschlag_weg()
            time.sleep(1.0)
        if lebt():
            self.setze(meldung="Probeanruf zu Ende. Jetzt ein Ergebnis antippen, um die Nachbereitung zu sehen.")

    def _probe_strom(self, text: str):
        time.sleep(0.45)                                   # stands in for the wait for the first word
        for wort in re.findall(r"\S+\s*", text):
            time.sleep(0.035)
            yield "text", wort
        yield "ende", {"stop": "end_turn"}

    def alle_stoppen(self) -> dict | None:
        """Stops both listeners at the same time; returns the microphone's final result."""
        t = threading.Thread(target=self.hoerer_kunde.stop, daemon=True)
        t.start()
        fin = self.hoerer.stop()
        t.join(timeout=10)
        return fin

    # --- Live help: dialog of both channels, script position, answers
    def dialog_text(self, kanal: str, text: str) -> None:
        """Each helper reports its whole running text. Turns are cut where the other side starts."""
        weiter = False
        with self.lock:
            if self.d.get("phase") != "aufnahme":
                return
            k = self._kanal.setdefault(kanal, {"ganz": "", "ab": 0})
            k["ganz"] = text
            dialog = self.d["dialog"]
            offen = dialog[-1] if dialog else None
            neu = text[k["ab"]:].strip()
            if offen and offen["wer"] == kanal:
                offen["text"] = neu
            elif len(neu) >= 2:
                if offen:
                    o = self._kanal.get(offen["wer"])
                    if o:
                        o["ab"] = len(o["ganz"])
                dialog.append({"wer": kanal, "text": neu})
            else:
                return
            if kanal == "ich":
                skript, i = self.d.get("skript") or [], self.d.get("schritt", 0)
                if i < len(skript) - 1 and vorschlag.schritt_gesagt(skript[i].get("satz", ""), text[self._schritt_ab:]):
                    weiter = True
        if weiter:
            self.schritt(1)
        else:
            self.setze(still=True)

    def schritt(self, richtung: int = 1, auf: int | None = None) -> None:
        with self.lock:
            n = len(self.d.get("skript") or [])
            if not n:
                return
            i = auf if auf is not None else self.d.get("schritt", 0) + richtung
            i = max(0, min(n - 1, int(i)))
            self._schritt_ab = len((self._kanal.get("ich") or {}).get("ganz", ""))
        self.setze(schritt=i)

    def kunde_zuletzt(self) -> str:
        """What the prospect said last. Short interjections of mine ("ja", "mhm") or overlapping speech
        cut a sentence into pieces, so pieces are joined across them, but not across a real sentence of mine."""
        with self.lock:
            teile = []
            for d in reversed(self.d.get("dialog") or []):
                if d["wer"] == "kunde":
                    teile.insert(0, d["text"])
                    if len(teile) >= 3:
                        break
                elif teile and len(d["text"]) >= 25:
                    break           # I really said something in between: that was an earlier thought
            return " ".join(teile).strip()

    def vorschlag_start(self, text: str = "") -> dict:
        with self.lock:
            a = self.d.get("anruf")
            if not a or self.d.get("phase") not in ("anruf", "ansage", "aufnahme"):
                return {"ok": False, "fehler": "kein laufender Anruf"}
            lead, skript, i = self.d.get("aktiv"), list(self.d.get("skript") or []), self.d.get("schritt", 0)
            dialog = [dict(x) for x in self.d.get("dialog") or []]
            self._vnr += 1
            nr = self._vnr
        kunde = (text or "").strip()[:800] or self.kunde_zuletzt()
        if not kunde:
            self.setze(vorschlag={"nr": nr, "kunde": "", "text": "", "laeuft": False, "karte": "",
                                  "fehler": "Noch nichts vom Kunden gehört. Karte unten antippen oder Stichwort eintippen."})
            return {"ok": False}
        karte = vorschlag.karte_finden(kunde, self.karten)
        v = {"nr": nr, "zeit": eintragen.jetzt_iso(), "kunde": kunde, "text": "", "laeuft": True, "fehler": "", "ms": None,
             "karte": karte["id"] if karte else "", "karte_titel": karte.get("titel", "") if karte else "",
             "karte_antwort": karte.get("antwort", "") if karte else ""}
        if karte:
            with self.lock:
                e = a.setdefault("einwaende", [])
                if karte["id"] not in e:
                    e.append(karte["id"])
        probe = bool(a.get("probe")) and not text and bool(self._probe_antwort)
        if probe:
            v["probe"] = True
        if not vorschlag.schluessel() and not probe:
            v.update(laeuft=False, fehler="" if karte else "Kein KI-Schlüssel hinterlegt (daten/anthropic-schluessel.txt). Karten funktionieren trotzdem.")
            self.setze(vorschlag=v)
            self._vorschlag_merken(a, v)
            return {"ok": True}
        self.setze(vorschlag=v)
        inhalt = vorschlag.nachricht(dialog, kunde, karte, skript[i] if i < len(skript) else None)
        quelle = self._probe_strom(self._probe_antwort) if probe else None
        threading.Thread(target=self._vorschlag_lauf, args=(nr, v, a, lead, skript, inhalt, quelle), daemon=True).start()
        return {"ok": True}

    def _vorschlag_lauf(self, nr: int, v: dict, a: dict, lead, skript, inhalt: str, quelle=None) -> None:
        t0, letzte = time.time(), 0.0
        try:
            for art, x in (quelle or vorschlag.strom(self.texte, self.karten, lead, skript, inhalt)):
                if self._vnr != nr:
                    return      # cleared or replaced by a newer one
                if art == "text":
                    if v["ms"] is None:
                        v["ms"] = int((time.time() - t0) * 1000)
                    v["text"] += x
                    if time.time() - letzte > 0.06:
                        letzte = time.time()
                        self.setze(still=True, vorschlag=dict(v))
                elif x.get("stop") == "refusal":
                    v["fehler"] = "Die KI hat hier keine Antwort gegeben."
        except vorschlag.Fehler as ex:
            v["fehler"] = str(ex)
        except Exception as ex:
            v["fehler"] = "KI-Antwort abgebrochen."
            protokoll(f"vorschlag: {ex!r}")
        if self._vnr != nr:
            return
        v["laeuft"] = False
        v["text"] = v["text"].strip()
        v["ms_gesamt"] = int((time.time() - t0) * 1000)
        self.setze(vorschlag=dict(v))
        self._vorschlag_merken(a, v)
        protokoll(f"vorschlag: erstes Wort {v['ms']} ms, fertig {v['ms_gesamt']} ms" + (f", {v['fehler']}" if v["fehler"] else ""))

    def _vorschlag_merken(self, a: dict, v: dict) -> None:
        with self.lock:
            if (self.d.get("anruf") or {}).get("id") != a.get("id"):
                return
            a.setdefault("vorschlaege", []).append(
                {k: v.get(k) for k in ("zeit", "kunde", "karte", "text", "ms", "ms_gesamt") if v.get(k) not in (None, "")}
                | ({"text": v["karte_antwort"], "nur_karte": True} if not v.get("text") and v.get("karte_antwort") else {}))
        self.setze(anruf=a)

    def vorschlag_weg(self) -> None:
        with self.lock:
            self._vnr += 1
        self.setze(vorschlag=None)

    def waehlen(self, id_: str) -> dict:
        """Hands the lead's number to the phone app on this Mac (Placetel) as a tel: link."""
        lead = self.lead_finden(id_)
        nummer = (lead or {}).get("tel", "")
        if not re.fullmatch(r"\+?\d{6,15}", nummer or ""):
            return {"ok": False, "fehler": "Keine gültige Nummer"}
        app = str(self.texte.get("telefon_app") if "telefon_app" in self.texte else "de.placetel.phone.osx")
        cmd = ["open"] + (["-b", app] if app and app != "alle" else []) + ["tel:" + nummer]
        if os.environ.get("ANRUFE_NICHT_WAEHLEN"):      # for tests: never hand a number to the phone app
            protokoll(f"waehlen (test, nicht gewaehlt) {lead['name']}")
            return {"ok": True, "test": True}
        try:
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=8)
        except (OSError, subprocess.TimeoutExpired) as ex:
            return {"ok": False, "fehler": str(ex)}
        protokoll(f"waehlen {lead['name']}: {'ok' if r.returncode == 0 else r.stderr.strip()}")
        return {"ok": r.returncode == 0, "fehler": r.stderr.strip()[:200]}

    def einwand(self, karte: str) -> None:
        with self.lock:
            a = self.d.get("anruf")
            if not a:
                return
            e = a.setdefault("einwaende", [])
            if karte in e:
                e.remove(karte)
            else:
                e.append(karte)
        self.setze(anruf=a)

    def ja_erhalten(self) -> None:
        with self.lock:
            a = self.d.get("anruf")
            if not a:
                return
            a["einwilligung_aufnahme"] = {"zeit": eintragen.jetzt_iso(), "ansage": self.texte.get("ansage", "")}
        with self.lock:
            self._kanal = {}
            self._schritt_ab = 0
        self.setze(anruf=a, phase="aufnahme", dialog=[])
        maximal = float(self.texte.get("gespraech_max_sekunden", 900))
        self.hoerer.start("gespraech", 0, maximal)
        if self.texte.get("kunde_hoeren", True):
            self.hoerer_kunde.start("gespraech", 0, maximal)

    def ohne_aufnahme(self) -> None:
        with self.lock:
            a = self.d.get("anruf")
            if a:
                a["modus"] = "diktat"
                a["ansage_versucht"] = True
        self.setze(anruf=a, phase="anruf")

    def ergebnis(self, erg: str) -> None:
        if erg not in ("interesse", "nein", "nicht_erreicht", "spaeter"):
            return
        with self.lock:
            a = self.d.get("anruf")
            if not a:
                return
            a["ergebnis"] = erg
            a["zeit_ende_gespraech"] = eintragen.jetzt_iso()
            phase = self.d["phase"]
        if a.get("probe"):
            with self.lock:
                self._probe_nr += 1
                self._vnr += 1
                dialog = [x for x in self.d.get("dialog") or [] if x.get("text")]
            self.setze(anruf=a, phase="pruefen", vorschlag=None, meldung="",
                       gespraech="\n".join(("Ich: " if x["wer"] == "ich" else "Kunde: ") + x["text"] for x in dialog),
                       transkript="Probe: hier steht sonst Ihr Diktat nach dem Anruf.")
            return
        if phase == "aufnahme":
            fin = self.alle_stoppen()
            with self.lock:
                dialog = [x for x in self.d.get("dialog") or [] if x.get("text")]
                self._vnr += 1
            if any(x["wer"] == "kunde" for x in dialog):
                text = "\n".join(("Ich: " if x["wer"] == "ich" else "Kunde: ") + x["text"] for x in dialog)
            else:
                text = (fin or {}).get("text", self.lese("transkript"))
            self.setze(gespraech=text, transkript="", vorschlag=None)
        if erg == "nicht_erreicht":
            self.setze(anruf=a, phase="pruefen", transkript="")
        else:
            self.setze(anruf=a, phase="diktat", transkript="")
            self.hoerer.start("diktat", float(self.texte.get("stille_sekunden", 4)),
                              float(self.texte.get("diktat_max_sekunden", 120)))

    def hoerer_fertig(self, zweck: str, fin: dict) -> None:
        if zweck == "diktat" and self.lese("phase") == "diktat":
            self.setze(phase="pruefen", transkript=fin.get("text", ""), aufnahme_grund=fin.get("grund", ""))

    def diktat_stopp(self) -> None:
        fin = self.hoerer.stop()
        if self.lese("phase") == "diktat":
            self.setze(phase="pruefen", transkript=(fin or {}).get("text", self.lese("transkript")))

    def diktat_nochmal(self) -> None:
        self.hoerer.stop()
        self.setze(phase="diktat", transkript="")
        self.hoerer.start("diktat", float(self.texte.get("stille_sekunden", 4)),
                          float(self.texte.get("diktat_max_sekunden", 120)))

    def diktat_ueberspringen(self) -> None:
        self.hoerer.stop()
        self.setze(phase="pruefen", transkript="")

    def probe_ende(self, meldung: str) -> None:
        with self.lock:
            self._probe_nr += 1
            self._vnr += 1
        self.setze(phase="liste", aktiv=None, anruf=None, transkript="", gespraech="", meldung=meldung,
                   dialog=[], skript=[], schritt=0, vorschlag=None, probe=False)

    def abbrechen(self) -> None:
        if (self.lese("anruf") or {}).get("probe"):
            return self.probe_ende("Probeanruf beendet, nichts gespeichert.")
        self.alle_stoppen()
        with self.lock:
            self._vnr += 1
        a = self.lese("anruf")
        if a:
            eintragen.log_anhaengen({"typ": "abbruch", "anruf_id": a.get("id"), "lead_id": a.get("lead_id"),
                                     "name": a.get("name"), "zeit": eintragen.jetzt_iso(),
                                     "transkript": self.lese("transkript") or ""})
        self.setze(phase="liste", aktiv=None, anruf=None, transkript="", gespraech="", meldung="Abgebrochen, nichts gespeichert.",
                   dialog=[], skript=[], schritt=0, vorschlag=None)

    def speichern(self, f: dict) -> dict:
        if (self.lese("anruf") or {}).get("probe"):
            self.probe_ende("Probeanruf beendet. Es wurde nichts gespeichert und nichts gelernt.")
            return {"ok": True, "probe": True}
        self.alle_stoppen()
        with self.lock:
            a = dict(self.d.get("anruf") or {})
        if not a:
            return {"ok": False, "fehler": "no active call"}
        a["ergebnis"] = f.get("ergebnis") or a.get("ergebnis") or "nein"
        a["diktat"] = str(f.get("diktat") or self.lese("transkript") or "").strip()
        if self.lese("gespraech"):
            a["gespraech"] = self.lese("gespraech")
        a["ansprechpartner"] = str(f.get("ansprechpartner") or "").strip()[:120]
        gueltig = {k["id"] for k in self.karten}
        a["einwaende"] = [e for e in (f.get("einwaende") or a.get("einwaende") or []) if e in gueltig]
        a["nicht_erreicht_grund"] = str(f.get("nicht_erreicht_grund") or "")[:60] if a["ergebnis"] == "nicht_erreicht" else ""
        wv = str(f.get("wiedervorlage") or "")
        a["wiedervorlage"] = wv if re.fullmatch(r"\d{4}-\d{2}-\d{2}", wv) else None
        w = f.get("whatsapp") or {}
        if w.get("opt_out"):
            a["whatsapp"] = {"ok": False, "opt_out": True, "am": eintragen.jetzt_iso()}
        elif w.get("ok"):
            a["whatsapp"] = {
                "ok": True, "am": eintragen.jetzt_iso(),
                "von": str(w.get("von") or "")[:120],
                "nummer": tagesliste.tel_e164(str(w.get("nummer") or "")),
                "frage": self.texte.get("whatsapp_frage", ""),
                "umfang": self.texte.get("whatsapp_umfang", ""),
                "beleg": "transcript" if a.get("gespraech") else "dictation",
            }
        else:
            a["whatsapp"] = None
        a["zeit_ende"] = eintragen.jetzt_iso()
        # what you corrected in the review: stored for the next calls, and noted on this call
        try:
            gelernt = vorschlag.lernen(f.get("korrekturen") or [], a)
        except Exception as ex:
            protokoll(f"lernen: {ex!r}")
            gelernt = 0
        if gelernt:
            a["korrekturen"] = gelernt
            self.karten = karten_laden()
        erg = eintragen.anruf_eintragen(a)
        protokoll(f"gespeichert {a['name']}: {a['ergebnis']} -> {erg}")
        meldung = f"{a['name']}: {eintragen.ERGEBNIS_TEXT.get(a['ergebnis'], a['ergebnis'])} gespeichert"
        if gelernt:
            meldung += f", {gelernt} Korrektur{'en' if gelernt != 1 else ''} gelernt"
        if not erg.get("leads_ok"):
            meldung += " (leads.json nicht aktualisiert, steht im Protokoll)"
        if eintragen.einstellungen().get("ki_befehl") and (a["diktat"] or a.get("gespraech") or (a["whatsapp"] and a["whatsapp"].get("ok"))):
            with self.lock:
                self.d["glaettung_laeuft"] = list(self.d.get("glaettung_laeuft", [])) + [a["id"]]
            threading.Thread(target=self._glaetten, args=(a,), daemon=True).start()
        self.setze(phase="liste", aktiv=None, anruf=None, transkript="", gespraech="", meldung=meldung,
                   dialog=[], skript=[], schritt=0, vorschlag=None)
        self.liste_neu()
        return {"ok": True, **erg}

    def _glaetten(self, a: dict) -> None:
        try:
            g = glaetten.glaetten(a, self.karten, self.texte)
        except Exception as ex:
            protokoll(f"glaetten: {ex}")
            g = None
        if g:
            eintragen.glaettung_eintragen(a["id"], g)
            protokoll(f"cleaned up {a['name']}")
        else:
            protokoll(f"cleanup failed {a['name']}")
        with self.lock:
            self.d["glaettung_laeuft"] = [x for x in self.d.get("glaettung_laeuft", []) if x != a["id"]]
        self.liste_neu()

    def whatsapp_gesendet(self, anruf_id: str) -> None:
        for n in self.nachfassen():
            if n["anruf_id"] == anruf_id:
                eintragen.whatsapp_gesendet(anruf_id, n["lead_id"])
                protokoll(f"whatsapp sent {n['name']}")
        self.liste_neu()

    def fuer_client(self) -> dict:
        with self.lock:
            heute = self.liste.get("datum", "")
            erledigt = self.liste.get("erledigt", [])
            return {
                "v": self.v, **self.d, "liste": self.liste, "karten": self.karten, "texte": self.texte,
                "heute_anrufe": len(erledigt), "hoerer_laeuft": self.hoerer.laeuft(),
                "kunde_laeuft": self.hoerer_kunde.laeuft(), "ki_bereit": bool(vorschlag.schluessel()),
                "eingerichtet": profil.eingerichtet(),
                "heute": heute, "zeit": datetime.now().strftime("%H:%M"),
                "url_handy": handy_url(PORT_AKTIV),
            }


# ------------------------------------------------------------------ setup screen (/einrichten)
TELEFON_APPS = [("de.placetel.phone.osx", "Placetel"), ("com.sipgate.sipgate-softphone", "sipgate Softphone"),
                ("us.zoom.xos", "Zoom Phone"), ("com.microsoft.teams2", "Microsoft Teams"),
                ("com.apple.FaceTime", "iPhone über FaceTime")]


def app_da(kennung: str) -> bool:
    try:
        r = subprocess.run(["/usr/bin/mdfind", f"kMDItemCFBundleIdentifier == '{kennung}'"], capture_output=True, text=True, timeout=4)
        return bool(r.stdout.strip())
    except (OSError, subprocess.TimeoutExpired):
        return False


def profil_stand() -> dict:
    e = eintragen.einstellungen()
    roh = lade_json("texte.json", {})
    eigen_l, eigen_k = profil.leitfaden(), profil.karten()
    leitfaden = vorschlag.skript_fuer("", {"leitfaden": eigen_l if eigen_l is not None else roh.get("leitfaden") or []})
    fertig = profil.eingerichtet()
    felder = {k: str(e.get(k, "") or "") for k in profil.FELDER}
    eigen = profil.laden()
    muster = lade_json("einstellungen.beispiel.json", {})
    for k in ("name", "firma"):                       # the placeholder person is not a real caller
        if not eigen.get(k) and felder[k] == str(muster.get(k, "")):
            felder[k] = ""
    wissen = profil.wissen_eigen()
    unterlagen = profil.unterlagen()
    return {
        "eingerichtet": fertig, "felder": felder,
        "platzhalter": {"produkt": str(roh.get("produkt", "")), "ziel": str(roh.get("ziel", "")),
                        "wissen": lade_text("wissen.md")},
        "beispiel": {"profil": not profil.DATEI.exists(), "wissen": not profil.WISSEN.exists() and not fertig,
                     "leitfaden": eigen_l is None, "karten": eigen_k is None},
        "wissen": wissen, "unterlagen": unterlagen,
        "fakten_zeichen": len(wissen) + sum(u["zeichen"] for u in unterlagen), "fakten_viel": profil.FAKTEN_VIEL,
        "leitfaden": [{k: x.get(k, "") for k in ("schritt", "satz", "tipp")} for x in leitfaden],
        "karten": [{"id": k.get("id", ""), "titel": k.get("titel", ""), "antwort": k.get("antwort", ""),
                    "hinweis": k.get("hinweis", ""), "stichworte": k.get("stichworte") or []} for k in karten_laden()],
        "leads": len(eintragen.leads_laden()), "schluessel": profil.schluessel_quelle(),
        "telefon_apps": [{"id": i, "name": n, "da": app_da(i)} for i, n in TELEFON_APPS],
        "pdf": profil.pdf_geht(),
    }


def profil_aktion(akt: str, b: dict) -> dict:
    if akt == "profil_speichern":
        if isinstance(b.get("felder"), dict):
            profil.speichern(b["felder"])
        if isinstance(b.get("wissen"), str) and (b["wissen"].strip() or profil.WISSEN.exists()):
            profil.wissen_speichern(b["wissen"])
        # the example script and cards never become the caller's own just by clicking through
        gleich = lambda neu, alt, feld: [str(x.get(feld, "")).strip() for x in neu if isinstance(x, dict)] == [str(x.get(feld, "")).strip() for x in alt]
        if isinstance(b.get("leitfaden"), list) and not (
                profil.leitfaden() is None and gleich(b["leitfaden"], lade_json("texte.json", {}).get("leitfaden") or [], "satz")):
            profil.leitfaden_speichern(b["leitfaden"])
            vorschlag.SKRIPT_ANPASSUNGEN.unlink(missing_ok=True)   # the screen showed them already applied
        if isinstance(b.get("karten"), list) and not (
                profil.karten() is None and gleich(b["karten"], lade_json("karten.json", []), "antwort")):
            profil.karten_speichern(b["karten"])
            vorschlag.KARTEN_ANPASSUNGEN.unlink(missing_ok=True)
        if b.get("fertig"):
            e = profil.laden()
            fehlt = [n for n, da in (("Sie", e.get("name") and e.get("firma")), ("Angebot", e.get("produkt") and e.get("ziel")),
                                     ("Skript", profil.leitfaden())) if not da]
            if fehlt:
                return {"ok": False, "fehler": "Es fehlt noch: " + ", ".join(fehlt) + ". Diese Schritte brauchen Ihre eigenen Angaben."}
            if profil.karten() is None:
                profil.karten_speichern([])                # example objections do not fit another offer
            profil.speichern({}, fertig=True)
        elif "fertig" in b:
            profil.speichern({}, fertig=False)
        Z.neu_laden()
        return {"ok": True}
    if akt == "profil_unterlage":
        try:
            u = profil.unterlage_dazu(str(b.get("name", "")), str(b.get("b64", "")))
        except ValueError as ex:
            return {"ok": False, "fehler": str(ex)}
        return {"ok": True, **u}
    if akt == "profil_unterlage_weg":
        profil.unterlage_weg(str(b.get("name", "")))
        return {"ok": True}
    if akt == "profil_leads":
        import leads_import
        import tempfile
        if b.get("beispiel"):
            e = leads_import.importieren(str(HIER / "beispiel" / "leads.csv"))
            Z.liste_neu()
            return {"ok": True, **e}
        text = str(b.get("csv", ""))
        kopf = text.lstrip("\ufeff").split("\n", 1)[0].lower()
        if "name" not in kopf or "telefon" not in kopf:
            return {"ok": False, "fehler": "Die erste Zeile muss die Spalten name und telefon enthalten."}
        with tempfile.NamedTemporaryFile("w", suffix=".csv", encoding="utf-8", delete=False) as f:
            f.write(text)
        try:
            e = leads_import.importieren(f.name)
        finally:
            os.unlink(f.name)
        Z.liste_neu()
        return {"ok": True, **e}
    if akt == "profil_schluessel":
        if b.get("loeschen"):
            profil.schluessel_loeschen()
        else:
            try:
                profil.schluessel_speichern(str(b.get("schluessel", "")))
            except ValueError as ex:
                return {"ok": False, "fehler": str(ex)}
        Z.setze()
        return {"ok": True, "schluessel": profil.schluessel_quelle()}
    if akt == "profil_ki_test":
        satz = "Das klingt interessant, aber schicken Sie mir erst einmal Unterlagen."
        t0, erstes, text = time.time(), None, ""
        try:
            for art, x in vorschlag.strom(Z.texte, Z.karten, None, vorschlag.skript_fuer("", Z.texte),
                                          vorschlag.nachricht([], satz, vorschlag.karte_finden(satz, Z.karten), None)):
                if art == "text":
                    erstes = erstes or time.time() - t0
                    text += x
        except vorschlag.Fehler as ex:
            return {"ok": False, "fehler": str(ex)}
        return {"ok": True, "kunde": satz, "text": text.strip(), "erstes_ms": int((erstes or 0) * 1000), "gesamt_ms": int((time.time() - t0) * 1000)}
    if akt == "profil_entwurf":
        try:
            return {"ok": True, "liste": vorschlag.entwurf(texte_laden(), str(b.get("was", "")))}
        except vorschlag.Fehler as ex:
            return {"ok": False, "fehler": str(ex)}
    return {"ok": False, "fehler": "unknown"}


# ------------------------------------------------------------------ HTML (web/)
WEB = HIER / "web"
STATISCH = {".css": "text/css; charset=utf-8", ".js": "application/javascript; charset=utf-8",
            ".html": "text/html; charset=utf-8", ".svg": "image/svg+xml", ".png": "image/png"}


def seite(mode: str) -> str:
    return (WEB / ("handy.html" if mode == "handy" else "mac.html")).read_text(encoding="utf-8")


def handy_url(port: int) -> str:
    host = ""
    try:
        host = subprocess.run(["scutil", "--get", "LocalHostName"], capture_output=True, text=True, timeout=3).stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        pass
    if not host:
        host = socket.gethostname().split(".")[0]
    return f"http://{host}.local:{port}/"


def qr_svg(port: int) -> bytes | None:
    """QR code for the phone address as SVG, via segno (uv, if installed), made once and stored in daten/."""
    ziel = eintragen.DATEN / "handy-qr.svg"
    url = handy_url(port)
    if ziel.exists() and url in ziel.read_text(encoding="utf-8", errors="ignore"):
        return ziel.read_bytes()
    for uv in (pathlib.Path.home() / ".local/bin/uv", pathlib.Path("/opt/homebrew/bin/uv")):
        if not uv.exists():
            continue
        try:
            r = subprocess.run([str(uv), "run", "--with", "segno", "python3", "-c",
                                "import segno,sys; print(segno.make(sys.argv[1]).svg_inline(scale=4, dark='#111', light='#fff'))", url],
                               capture_output=True, text=True, timeout=20)
        except (subprocess.TimeoutExpired, OSError):
            continue
        if r.returncode == 0 and "<svg" in r.stdout:
            svg = r.stdout.strip().replace("<svg ", "<svg data-url=\"" + url + "\" ", 1) + "<!-- " + url + " -->"
            try:
                ziel.write_text(svg, encoding="utf-8")
            except OSError:
                pass
            return svg.encode("utf-8")
    return None


# ------------------------------------------------------------------ Server
Z: Zustand


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):  # quiet, only errors go to the log
        if args and str(args[1:2]) not in ("('200',)", "('204',)"):
            protokoll("http " + (fmt % args))

    def _send(self, code: int, body: bytes, ct: str = "application/json; charset=utf-8") -> None:
        self.send_response(code)
        self.send_header("Content-Type", ct)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, obj, code: int = 200) -> None:
        self._send(code, json.dumps(obj, ensure_ascii=False).encode("utf-8"))

    def do_GET(self):
        p = urllib.parse.urlparse(self.path).path
        if p == "/":
            return self._send(200, seite("handy").encode("utf-8"), "text/html; charset=utf-8")
        lokal = self.client_address[0] in ("127.0.0.1", "::1")
        if p == "/schreibtisch":
            if lokal and not profil.eingerichtet():       # first start: the setup screen comes first
                self.send_response(302)
                self.send_header("Location", "/einrichten")
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            return self._send(200, seite("mac").encode("utf-8"), "text/html; charset=utf-8")
        if p == "/einrichten":
            return self._send(200, (WEB / "einrichten.html").read_bytes(), "text/html; charset=utf-8")
        if p == "/api/profil":
            if not lokal:
                return self._json({"ok": False, "fehler": "only on this Mac"}, 403)
            return self._json(profil_stand())
        if p == "/leiste":
            return self._send(200, (WEB / "leiste.html").read_bytes(), "text/html; charset=utf-8")
        if p == "/auswertung":
            return self._send(200, auswertung.html().encode("utf-8"), "text/html; charset=utf-8")
        if p == "/api/zustand":
            return self._json(Z.fuer_client())
        if p == "/api/auswertung":
            return self._json(auswertung.zahlen())
        if p == "/api/ereignisse":
            return self._sse()
        if p == "/gesund":
            return self._send(200, b"ok", "text/plain")
        if p.startswith("/web/") and "/.." not in p:
            f = WEB / p[5:]
            if f.is_file() and f.suffix in STATISCH:
                return self._send(200, f.read_bytes(), STATISCH[f.suffix])
        if p == "/qr.svg":
            svg = qr_svg(self.server.server_address[1])
            return self._send(200, svg, "image/svg+xml") if svg else self._send(404, b"", "text/plain")
        return self._send(404, b"not found", "text/plain")

    def _sse(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Connection", "keep-alive")
        self.end_headers()
        q = Z.abonnieren()
        try:
            self.wfile.write(b"data: hallo\n\n")
            self.wfile.flush()
            while True:
                try:
                    q.get(timeout=15)
                    while True:
                        try:
                            q.get_nowait()
                        except queue.Empty:
                            break
                    self.wfile.write(b"data: v\n\n")
                except queue.Empty:
                    self.wfile.write(b": leben\n\n")
                self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError, OSError):
            pass
        finally:
            Z.abbestellen(q)

    def do_POST(self):
        p = urllib.parse.urlparse(self.path).path
        n = int(self.headers.get("Content-Length") or 0)
        if n > 25 * 1024 * 1024:
            return self._json({"ok": False, "fehler": "too large"}, 413)
        roh = self.rfile.read(n) if n else b""
        # a page of another website must not be able to post to this server from the browser
        herkunft = self.headers.get("Origin")
        if herkunft and urllib.parse.urlparse(herkunft).netloc != (self.headers.get("Host") or ""):
            return self._json({"ok": False, "fehler": "foreign origin"}, 403)
        try:
            b = json.loads(roh.decode("utf-8")) if roh.strip() else {}
        except json.JSONDecodeError:
            b = {}
        if not isinstance(b, dict):
            b = {}
        akt = p[len("/api/"):] if p.startswith("/api/") else ""
        if (akt in ("vorschlag", "waehlen") or akt.startswith("profil_")) and self.client_address[0] not in ("127.0.0.1", "::1"):
            return self._json({"ok": False, "fehler": "only on this Mac"}, 403)   # costs money / dials / holds the key
        try:
            if akt.startswith("profil_"):
                return self._json(profil_aktion(akt, b))
            if akt == "start":
                return self._json({"ok": Z.start(str(b.get("id", "")), str(b.get("modus", "diktat")))})
            if akt == "modus":
                Z.setze(modus="ansage" if b.get("modus") == "ansage" else "diktat")
            elif akt == "einwand":
                Z.einwand(str(b.get("karte", "")))
            elif akt == "vorschlag":
                return self._json(Z.vorschlag_start(str(b.get("text", ""))))
            elif akt == "probe":
                return self._json(Z.probe_start())
            elif akt == "vorschlag_weg":
                Z.vorschlag_weg()
            elif akt == "schritt":
                Z.schritt(-1 if b.get("richtung") == -1 else 1, b.get("auf") if isinstance(b.get("auf"), int) else None)
            elif akt == "waehlen":
                return self._json(Z.waehlen(str(b.get("id", ""))))
            elif akt == "ja_erhalten":
                Z.ja_erhalten()
            elif akt == "ohne_aufnahme":
                Z.ohne_aufnahme()
            elif akt == "ergebnis":
                Z.ergebnis(str(b.get("ergebnis", "")))
            elif akt == "diktat_stopp":
                Z.diktat_stopp()
            elif akt == "diktat_nochmal":
                Z.diktat_nochmal()
            elif akt == "diktat_ueberspringen":
                Z.diktat_ueberspringen()
            elif akt == "abbrechen":
                Z.abbrechen()
            elif akt == "speichern":
                return self._json(Z.speichern(b))
            elif akt == "whatsapp_gesendet":
                Z.whatsapp_gesendet(str(b.get("anruf_id", "")))
            elif akt == "liste_neu":
                Z.liste_neu()
            elif akt == "ueberspringen":
                Z.ueberspringen(str(b.get("id", "")))
            elif akt == "ueberspringen_zurueck":
                Z.ueberspringen_zurueck()
            else:
                return self._json({"ok": False, "fehler": "unknown"}, 404)
        except Exception as ex:
            protokoll(f"ERROR {akt}: {ex!r}")
            return self._json({"ok": False, "fehler": str(ex)}, 500)
        return self._json({"ok": True})


UEBERSPRUNGEN = eintragen.DATEN / "anrufe-uebersprungen.json"


def uebersprungen_laden() -> dict:
    try:
        d = json.loads(UEBERSPRUNGEN.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def uebersprungen_heute() -> set:
    return set(uebersprungen_laden().get(date.today().isoformat(), []))


VORRANG = eintragen.DATEN / "anrufe-vorrang.json"


def vorrang_eintraege() -> list[dict]:
    """daten/anrufe-vorrang.json: [{id, telefon, hinweis, seit}], top of the list, with its own number.
    Drops out as soon as a call to the lead is saved after "seit"."""
    try:
        roh = json.loads(VORRANG.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []
    if not isinstance(roh, list) or not roh:
        return []
    je = eintragen.anrufe_je_lead()
    leads = {x.get("id"): x for x in eintragen.leads_laden()}
    offen, aus = [], []
    for v in roh:
        d, seit = v.get("id", ""), v.get("seit", "")
        if any(a.get("zeit_start", "") > seit for a in je.get(d, [])) or d not in leads:
            continue
        offen.append(v)
        e = tagesliste.eintrag(leads[d], "Priority · " + (v.get("hinweis") or "new number"), je.get(d, []))
        if v.get("telefon"):
            e["tel"], e["tel_anzeige"] = tagesliste.tel_e164(v["telefon"]), tagesliste.tel_anzeige(v["telefon"])
        aus.append(e)
    if len(offen) != len(roh):
        VORRANG.write_text(json.dumps(offen, ensure_ascii=False, indent=1), encoding="utf-8")
    return aus


def eigene_ip() -> str:
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("10.254.254.254", 80))  # UDP: sends nothing, only looks up the route
        ip = s.getsockname()[0]
        s.close()
        return ip
    except OSError:
        return "127.0.0.1"


def main() -> int:
    global Z, PORT_AKTIV
    eintragen.daten_anlegen()
    port = int(eintragen.einstellungen().get("port") or 8791)
    if "--port" in sys.argv:
        port = int(sys.argv[sys.argv.index("--port") + 1])
    PORT_AKTIV = port
    if not eintragen.LEADS.exists() and (HIER / "leads.csv").exists():
        import leads_import
        print(f"No leads yet, importing leads.csv: {leads_import.importieren(str(HIER / 'leads.csv'))}")
    # no leads.csv: the list starts empty; contacts (or the example list) come in through the setup screen
    Z = Zustand()
    srv = ThreadingHTTPServer(("0.0.0.0", port), Handler)
    srv.daemon_threads = True
    print("Anrufe is running.")
    print(f"  Phone:   {handy_url(port)}    or  http://{eigene_ip()}:{port}/")
    print(f"  Mac:     http://localhost:{port}/schreibtisch")
    print(f"  Tab:     http://localhost:{port}/leiste")
    print(f"  Stats:   http://localhost:{port}/auswertung")
    print(f"  Log:     {PROTOKOLL}")
    protokoll(f"server start port {port}")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        Z.alle_stoppen()
        protokoll("server ende")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

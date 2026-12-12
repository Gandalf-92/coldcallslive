[English](README.md) · **Deutsch**

> **Dieser Zweig (`live-assistent`) ist der Live-Assistent:** eine Leiste am rechten Bildschirmrand
> zeigt während des Anrufs Ihr Skript und auf Tastendruck eine Antwort auf das, was der
> Gesprächspartner gerade gesagt hat. Jeder Anrufer richtet die App beim ersten Start selbst ein
> (Angebot, Fakten, Skript, Einwände, Kontakte, KI-Schlüssel). Installation und Ablauf stehen im
> [englischen README](README.md). Der Text unten beschreibt das ursprüngliche Werkzeug; der
> Abschnitt „Rechtliches“ gilt unverändert.


# Anrufe

Ein kleines Werkzeug für Kaltakquise am Telefon. Das Handy zeigt die Liste des Tages und ruft
mit einem Tipp an, der Mac zeigt dabei Leitfaden und Antworten auf Einwände. Nach dem Auflegen
sprichst du ins Mac-Mikrofon, was war; das Diktat wird auf dem Mac mitgeschrieben und zum Lead
gespeichert.

https://github.com/user-attachments/assets/520c11c0-ba36-42e6-8264-3cf83f801a71

*Erklärvideo, 38 Sekunden. Die Sprecherstimme ist KI-generiert.*

<img src="docs/schreibtisch.png" alt="Schreibtisch am Mac: nächster Anruf, Einwand-Karten, Liste" width="68%"> <img src="docs/handy.png" alt="Anrufliste auf dem Handy" width="24%">

*Mit den erfundenen Beispiel-Leads aus `beispiel/leads.csv`, Oberfläche auf Englisch.*

## Sprache

Oberfläche, Leitfaden und Einwand-Karten sind ab Werk auf Englisch. Das Werkzeug läuft in jeder
Sprache: Sag deinem KI-Agenten beim Einrichten, dass du auf Deutsch telefonierst. Er übersetzt
Texte und Oberfläche und setzt in `einstellungen.json` `"sprache": "de-DE"` und
`"laendervorwahl": "49"` (siehe [`AGENTS.md`](AGENTS.md)).

## Was du brauchst

- Einen Mac mit **macOS 26** (für die Spracherkennung auf dem Gerät; ohne sie geht alles außer dem Diktat)
- Ein Handy im selben WLAN, egal welches
- Python 3 vom System oder aus Homebrew
- Die Xcode-Kommandozeilenwerkzeuge (`xcode-select --install`), um das Mikrofon-Programm und die App zu bauen
- Optional: eine KI-Kommandozeile wie `claude` oder `codex`, die Diktate glättet und WhatsApp-Entwürfe schreibt
- Optional: [`uv`](https://docs.astral.sh/uv/), damit Terminal und Seite einen QR-Code zeigen (die App kann das auch ohne)

Windows und Linux werden nicht unterstützt.

## Schnellstart

1. Repo klonen oder als ZIP herunterladen und entpacken.
2. Im Ordner starten:
   ```bash
   ./start.sh            # Server im Terminal
   ```
   oder die Mac-App bauen und öffnen:
   ```bash
   app/bauen.sh start
   ```
3. Den QR-Code mit dem Handy scannen (in der App oben rechts „Handy“), die Seite in Safari
   öffnen und „Zum Home-Bildschirm“ wählen.

Beim ersten Start werden acht ausgedachte Beispiel-Leads (US-Betriebe) aus `beispiel/leads.csv`
geladen, damit du alles ausprobieren kannst. Die Nummern liegen im Bereich 555-0100 bis 555-0199,
der nie vergeben wird.

Mikrofon testen: `./start.sh mikro`. Server beenden: `./start.sh stop`.

## Mit deiner KI einrichten

Öffne den Ordner in Claude Code, Codex oder einem anderen Agenten und sag:
„Richte dieses Werkzeug für mich ein.“ Der Agent liest [`AGENTS.md`](AGENTS.md), fragt dich, was
du verkaufst, an wen und in welcher Sprache du telefonierst, schreibt Leitfaden und Einwand-Karten
in deiner Sprache, übersetzt die Oberfläche, wandelt deine Lead-Liste in `leads.csv` um und
importiert sie.

Von Hand geht es auch:

- `texte.json`: Leitfaden (fünf Sätze), Ziel des Anrufs, Ansagetext
- `karten.json`: Einwände mit kurzen Antworten
- `einstellungen.json`: dein Name, deine Firma, Port, Sprache (`sprache`, z. B. `de-DE`),
  Ländervorwahl für Nummern ohne `+` (`laendervorwahl`, z. B. `49`), KI-Befehl, WhatsApp-Vorlage
- Leads: `leads.csv` mit den Spalten `name,telefon,ort,branche,website,notiz`
  (Pflicht nur `name` und `telefon`), dann `python3 leads_import.py leads.csv`

## Ablauf pro Anruf

Die Knopfnamen hier sind die der deutschen Oberfläche, nachdem dein Agent sie übersetzt hat.

1. Handy: **Anrufen** antippen. Der Mac springt auf den Lead.
2. Modus wählen: **Diktat danach** (Standard, es wird nur deine Stimme nach dem Gespräch
   aufgenommen) oder **Mit Ansage aufnehmen** (Ansage vorlesen, Aufnahme erst nach einem klaren Ja).
3. Während des Gesprächs gehörte Einwände antippen; die Karte zeigt die Antwort.
4. Nach dem Auflegen: **Interesse / Nein / Nicht erreicht / Später**.
5. Ins Mac-Mikrofon sprechen, was war. Stoppt nach vier Sekunden Stille.
6. Am Handy prüfen und **Speichern**.

Wer heute nicht dran sein soll: **Heute überspringen**. Zahlen über alle Anrufe:
`/auswertung`.

## Daten und Datenschutz

Alles liegt in `daten/` im Repo-Ordner und wird nicht von Git erfasst:

| Datei | Inhalt |
|---|---|
| `anrufe.jsonl` | eine Zeile je Anruf, wird nur angehängt |
| `leads.json` | deine Leads mit Status und letztem Anruf |
| `sperre.json` | Nummern, die nie angerufen werden (JSON-Liste) |
| `anrufe-zustand.json`, `anrufe-uebersprungen.json`, `anrufe-vorrang.json` | Zustand der Oberfläche |
| `lead-infos.json` | Kurzbeschreibungen von den Websites der Leads |
| `*.log` | Protokolle von Server und App |

Der Server spricht nur mit Geräten in deinem WLAN. Ins Internet geht nur zweierlei, beides
abschaltbar:

- `website_infos`: ein normaler Abruf der Startseite eines Leads, um die Beschreibung zu zeigen.
- `ki_befehl`: Diktat und Notizen gehen an den Anbieter der KI, die du einträgst. Leer lassen,
  wenn du das nicht willst.

Prüfen, ob Log und Leads zusammenpassen: `python3 eintragen.py pruefen`.
Einen anderen Datenordner nutzen: `ANRUFE_DATEN=/pfad ./start.sh`.

## Rechtliches

Kein Rechtsrat, nur die wichtigsten Punkte für Deutschland. Verantwortlich bist du. Für andere
Länder siehe die [englische README](README.md#legal).

- **Anrufe bei Unternehmen** brauchen mindestens eine mutmaßliche Einwilligung
  (§ 7 Abs. 2 Nr. 1 UWG): Es muss ein konkreter, sachlicher Grund bestehen, anzunehmen, dass
  der Betrieb an deinem Angebot interessiert ist.
- **Privatpersonen** (Verbraucher) nie ohne vorherige ausdrückliche Einwilligung anrufen.
- **Aufnahmen** nur mit Ansage und Zustimmung (§ 201 StGB). Der Modus „Mit Ansage“ startet die
  Aufnahme erst nach einem Tipp auf „Ja erhalten“ und speichert Zeit und Ansagetext.
- **WhatsApp** nur mit ausdrücklicher Erlaubnis im Gespräch; die Oberfläche speichert, wer sie
  wann gegeben hat.
- Will jemand nicht mehr angerufen werden: „Will keine Nachrichten“ wählen oder die Nummer in
  `daten/sperre.json` eintragen.

## Grenzen

- Das Mikrofon läuft nur am Mac. Safari gibt das Handy-Mikrofon nur über HTTPS frei, der lokale
  Server spricht http.
- `tel:`-Links können keine Leitung wählen; es ruft die Standardleitung des Handys an.
- Die Spracherkennung nutzt die Sprache aus `"sprache"` in `einstellungen.json` (ab Werk `en-US`).
  Dafür muss macOS das Sprachpaket dieser Sprache haben.
- Wird der Ordner verschoben, `app/bauen.sh` noch einmal ausführen.

## Lizenz

MIT, siehe [LICENSE](LICENSE).

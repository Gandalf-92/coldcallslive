# Guide for AI agents (Claude Code, Codex and others)

This repo is **Anrufe**, a local tool for cold calling. A Python server (standard library only)
runs on the Mac, the phone dials through `tel:` links, the Mac shows the call script and
objection cards and transcribes the dictation after the call (Mac microphone, on-device speech
recognition). Results go to `daten/`.

Your job: set the tool up for the person using you right now. Go through the steps in order
and ask whenever something is missing.

File names, settings keys and code identifiers are German (`einstellungen.json`, `ki_befehl`,
`texte.json` …). Leave them as they are, or things break. All content is English.

## Language

Ask the person which language they make their calls in. If it isn't English:

1. Translate `texte.json` and `karten.json` (values only, keep keys and `id`s).
2. Translate the UI strings in `web/app.js`, `web/handy.html` and `web/mac.html`
   (text the user sees, not identifiers, CSS classes or API names). Set `<html lang>`.
   For a fully translated UI, also translate the few visible strings in `tagesliste.py`
   (list reasons such as "Follow-up", "Attempt 2"; keep the `'New'` check in `web/app.js`
   in sync), `eintragen.py` (`ERGEBNIS_TEXT`), `server.py` (messages) and `auswertung.py` (stats page).
3. In `einstellungen.json` set `"sprache"` (BCP-47 tag, e.g. `de-DE`, `es-ES`, `fr-FR`) and
   `"laendervorwahl"` (country calling code used for numbers without `+`, e.g. `49` for Germany).
   `sprache` controls dates in the UI and the speech recognition language.
4. Tell the person that on-device dictation needs the macOS speech pack for that language.
   Test with `./start.sh mikro`.

## Step 1: Questions

Ask before you change anything:

1. What do you sell? (product or service, in two sentences)
2. To whom? (industry, size of the businesses, region)
3. What's your name, and what's your company called?
4. What should a good call end with? (e.g. a demo appointment, a callback, details sent on WhatsApp)
5. Which objections do you hear a lot?
6. Which lead list do you have, and in what format?

## Step 2: Texts in their voice

**`texte.json`**

- `produkt`: one sentence on what is sold. Goes into the prompt for the AI cleanup.
- `ziel`: the concrete next step, e.g. "Goal: a 15-minute demo".
- `leitfaden`: exactly five steps `{schritt, satz, tipp}`. Hello, say honestly that it's a sales
  call, what you do (one sentence), an open question, next step.
  `satz` is meant to be read out loud: short and spoken, no marketing speak.
  `{name}` and `{firma}` are filled in from `einstellungen.json`.
- `ansage`: text for the "Record with notice" mode. Must say that the call is recorded and ask
  for consent. If an AI is used (`ki_befehl`), the notice must mention that too.
- `whatsapp_regeln`: style rules for the AI draft of the WhatsApp message.
- You can leave the other fields (`diktat_tipp`, `stille_sekunden` …) as they are.

**`karten.json`**: 8 to 12 objections, each `{id, titel, antwort, hinweis}`.

- `id`: short, lowercase, no spaces; once used, never change it (it's in the log).
- `titel`: the objection the way the customer says it ("I don't have time right now").
- `antwort`: 1 to 3 spoken sentences, ideally ending with a question.
- `hinweis` (optional): note for the caller only, what to tap afterwards.
- "Don't call me again" always stays in.

## Step 3: Import leads

Turn the person's list (Excel, CRM export, text, business cards …) into `leads.csv` in the
repo folder:

```
name,telefon,ort,branche,website,notiz
```

(name, phone, city, industry, website, note.) Only `name` and `telefon` are required.
Separator `,` or `;`, UTF-8. Then:

```bash
python3 leads_import.py leads.csv
```

- Running it again is safe; leads are matched by phone number.
- If `daten/leads.json` still holds the eight example leads ("Maple Street Bakery" …) and there
  is no `daten/anrufe.jsonl` yet, delete the `daten/` folder first, or they stay on the list.
- Set `laendervorwahl` before importing, so numbers without `+` get the right country code.
- Stop the server first (`./start.sh stop` or quit the app).
- Business numbers of businesses only. No private persons (see Legal in the README).

## Step 4: Settings

`einstellungen.json` (created from `einstellungen.beispiel.json` on first start, or copy it yourself):

| Key | Meaning |
|---|---|
| `name`, `firma` | For call script, notice and WhatsApp template |
| `port` | Default 8791 |
| `sprache` | BCP-47 language tag, default `en-US`. Dates in the UI and speech recognition |
| `laendervorwahl` | Country calling code for numbers without `+`, default `1` |
| `ki_befehl` | AI command line for the cleanup, prompt on stdin, text on stdout. E.g. `["claude", "-p"]` or `["codex", "exec"]`. Empty = no cleanup, everything else still works |
| `website_infos` | `true`: fetches the short description from a lead's website. `false`: no requests to the internet |
| `mikro_geraet` | Empty = default mic. `./hoeren --liste` shows the names |
| `zeiten_hinweis` | A sentence about good times to call, shown above the list |
| `whatsapp_vorlage` | Message used when there is no AI draft. `{gruss}`, `{name}`, `{firma}` are filled in |

Before setting `ki_befehl`, tell the person: dictations and notes then go to that AI's provider.

## Step 5: Start

```bash
./start.sh          # server in the terminal, shows address and QR code
app/bauen.sh start  # or: build, install and open the Mac app
```

The person scans the QR code with their phone (same Wi-Fi), opens the page in Safari and adds
it to the home screen. On the Mac: `http://localhost:8791/schreibtisch`.
Test the mic: `./start.sh mikro`.

## Rules for you

- Leads, call log, dictations and notes stay on this computer. Don't upload them anywhere,
  don't send them to any service, don't put them in Git (`daten/` and `leads.csv` are ignored).
- Numbers in `daten/sperre.json` (JSON list, e.g. `["(212) 555-0101"]`) are never called.
  If someone doesn't want calls anymore, their number goes in there. Never remove a number
  unless the person explicitly says so.
- `daten/anrufe.jsonl` is append only, never edited. It is the source of truth;
  `daten/leads.json` is derived from it. Check: `python3 eintragen.py pruefen`,
  repair: `python3 eintragen.py nachtragen`.
- Remind the person of the "Legal" section in the README before they start.

## Where things are

| File | Job |
|---|---|
| `server.py` | HTTP + Server-Sent Events. `/` phone, `/schreibtisch` Mac desk, `/auswertung` stats |
| `web/` | Interface (`app.js` holds the logic for phone and Mac, `stil.css`) |
| `tagesliste.py` | Today's list: due follow-ups, not reached (max. 3 attempts, not twice a day), then new ones in file order |
| `eintragen.py` | Write path log → `leads.json`, `pruefen`, `nachtragen`, `zeige` |
| `leads_import.py` | CSV → `daten/leads.json` |
| `glaetten.py` | AI cleanup via `ki_befehl` |
| `infos.py` | Short description from a lead's website |
| `auswertung.py` | Stats across all calls |
| `hoeren.swift` | Mac mic → text (macOS 26, on-device, language from `sprache`) |
| `app/` | SwiftUI window around the server, `bauen.sh` builds it |

Lead status in `leads.json`: `neu` (new), `nicht_erreicht` (not reached), `wiedervorlage`
(follow-up), `angerufen_interesse` (interested), `angerufen_nein` (no), `excluded_optout`.
`kunde` (customer) or `termin` (appointment) set by hand are never overwritten and never called again.

Testing without real data: `ANRUFE_DATEN=/tmp/anrufe-test python3 server.py --port 8792`.

## Live help during the call (branch `live-assistent`)

The Mac app opens a narrow panel at the right screen edge (`/leiste`, `web/leiste.*`). It runs the
whole call: next lead, **Anrufen** (hands the number to the phone app set in `telefon_app`,
default Placetel), the consent notice, the live script, answers, result, dictation, review.

- **Live script**: one line at a time from `texte.json` → `leitfaden`. A lead can have its own
  lines, hook and facts in `daten/skripte/<lead id>.json`
  (`{"aufhaenger": "", "fakten": [], "leitfaden": [{schritt, satz, tipp}]}`). The line moves on when
  the caller has said most of it (only while listening), or with ⌃⌥D / ⌃⌥S.
- **Answers**: ⌃⌥A (or the Antwort button). The matching objection card shows at once (keywords in
  `karten.json` → `stichworte`); then 2–4 generated sentences stream in. ⌃⌥X hides them.
  Code: `vorschlag.py`. Model call: Anthropic API, model in `ki_modell`. This is the only place
  where call text leaves the computer. Key: `daten/anthropic-schluessel.txt` (one line, the user
  creates it; never commit it, never paste it into a chat) or `ANTHROPIC_API_KEY`.
- **Facts**: `wissen.md`. The model may only state what is written there.
- **Listening**: only after **Ja erhalten**. Two `hoeren` processes: the microphone ("ich") and
  `--quelle system --app <telefon_app>` ("kunde"). The second needs the macOS permission
  "System Audio Recording Only" for Anrufe.app. Do not add a way around the consent step.
- **Learning**: in the review the caller can rewrite any suggested answer and any script line.
  `vorschlag.lernen()` stores them: `daten/gelernt.jsonl` (examples in the prompt),
  `daten/karten-anpassungen.json` and `daten/skript-anpassungen.json` (overlays; `texte.json` and
  `karten.json` stay untouched). Each call in the log carries `vorschlaege`.
- **After the calls**: `python3 nachbereitung.py` prints a brief for a Claude session with the CRM
  connector (entries only after the user's yes, boss message as a draft); `nachbereitung.py coaching`
  prints the coaching brief.
- **Setup screen** (`/einrichten`, `web/einrichten.*`, `profil.py`): each caller enters their own
  name, offer, facts, documents, script, objection cards, contacts and API key. It is stored in
  `daten/profil/` (never in Git) and goes before `texte.json`, `karten.json` and `wissen.md`, which
  are only examples. Until the setup is finished, `/schreibtisch` redirects there. Do not put a
  caller's content into the repository files. Profile endpoints (`/api/profil*`) answer only to
  this Mac; POSTs with a foreign `Origin` are refused. The key is written by `profil.schluessel_speichern`
  and is never sent back to the browser.
- Uploaded documents become text: `textutil` for Word/RTF, the `pdftext` helper (`pdftext.swift`) for PDFs.
- **Practice call**: the button **Probeanruf ansehen** in the panel plays `beispiel/probeanruf.json`
  (a mock prospect call with written example answers). No phone, no microphone, no model call;
  nothing is saved or learned. The example answers match the sample offer in `wissen.md`.
- Tests: `ANRUFE_DATEN=/tmp/x ANRUFE_NICHT_WAEHLEN=1 python3 server.py --port 8792` never dials.

**English** · [Deutsch](README.de.md)

# Anrufe: live help for cold calls

A Mac app for people who make cold calls. During the call a narrow tab at the right screen edge
shows **your script, one line at a time**, and on a key press **an answer to what the prospect
just said**: first your own objection card, then two to four sentences written by an AI model
from your facts. After the call you correct any line or answer, and the next call uses it.

Each caller sets the app up for their own company in a setup screen: who they are, what they
sell, the facts the AI may state, the script, the objection answers, the contacts. Nothing of
that is in this repository, so one copy of the code serves any caller at any company.

<img src="docs/einrichten.png" alt="Setup screen: the script step" width="62%"> <img src="docs/leiste.png" alt="Side tab during a call" width="24%">

*Left: the setup screen. Right: the side tab during the built-in practice call. The interface is German.*

Built on [kaang66/anrufe](https://github.com/kaang66/anrufe) (MIT): the call list, the call log,
the consent step and the on-device speech recognition come from there.

## What you need

- A Mac with **macOS 26 or newer** (on-device speech recognition and per-app audio capture)
- The **Xcode command line tools** (`xcode-select --install`); they bring Swift and Python
- A softphone on the Mac (Placetel, sipgate, Zoom Phone, Teams, or any other app)
- For generated answers: an **Anthropic API key** per caller (console.anthropic.com, pay per use).
  Without a key, script and objection cards still work.

## Install

```sh
git clone https://github.com/Gandalf-92/coldcallslive.git
cd coldcallslive
git checkout live-assistent
./app/bauen.sh start
```

This builds `Anrufe.app`, puts it in `/Applications` and opens it. The app remembers the path of
this folder; if you move the folder, build again.

## First start: the setup screen

The app opens the setup screen until it is finished. Seven steps:

| Step | What the caller enters | Needed to finish |
|---|---|---|
| 1 Sie | name, company, phone app, country calling code | yes |
| 2 Angebot | the offer in two sentences, who they call, the goal of the call | yes |
| 3 Fakten | a fact sheet, plus documents (PDF, Word, RTF, text) | no |
| 4 Skript | the script lines, in their own words | yes |
| 5 Einwände | objections, their answers, keywords to recognise them | no |
| 6 Kontakte | a CSV file `name,telefon,ort,branche,website,notiz` | no |
| 7 KI und Test | the API key, a test answer with the time to the first word | no |

The example script and cards that ship with the code describe a made-up product. They are shown
as examples and are never saved as a caller's own content. With a key in place, steps 4 and 5 can
ask the model for a first draft from the caller's offer and facts.

Everything can be changed later: **Einrichten** in the app's toolbar, or the link at the bottom
of the side tab.

## During a call

| | |
|---|---|
| **Anrufen** | hands the number to the phone app |
| Consent | read the notice; only after **Ja erhalten** does the app listen (your microphone and the phone app's audio) |
| ⌃⌥A | answer to what the prospect just said |
| ⌃⌥D / ⌃⌥S | next / previous script line (it also moves on by itself when you say a line) |
| ⌃⌥X | hide the answer |
| After hanging up | result, a short dictation, then correct script lines and answers for next time |

**Probeanruf ansehen** in the side tab plays a mock call without phone, microphone or AI service.

The first time, macOS asks for the microphone and for system audio recording. Allow both for
Anrufe. After every rebuild macOS may ask again, because the app is signed locally.

## Data and privacy

Everything a caller enters stays on their Mac in `daten/` inside this folder and is ignored by Git:

| Path | Contents |
|---|---|
| `profil/` | profile, fact sheet, document texts, script, objection cards |
| `anthropic-schluessel.txt` | the API key, readable by the user only |
| `leads.json`, `anrufe.jsonl` | contacts and the call log (append only) |
| `gelernt.jsonl`, `*-anpassungen.json`, `skripte/` | corrections after calls, per-contact scripts |
| `sperre.json` | numbers that are never called |

What leaves the Mac:

- **On ⌃⌥A (and the test and draft buttons):** the conversation so far, the caller's facts, script
  and cards go to the Anthropic API under the caller's own key. Check your company's rules and
  Anthropic's terms before using it with real calls.
- `website_infos` (optional): a plain request for a contact's home page.

The local server refuses requests from other websites and only accepts profile changes from this Mac.

Another data folder: `ANRUFE_DATEN=/path ./start.sh`.

## Legal

Not legal advice. Rules for cold calls differ by country, and you are responsible. Check the
rules where you and the people you call are. Some points that come up almost everywhere:

- **Businesses, not consumers.** Many countries have do-not-call lists and strict consent rules
  for calls to private people. This tool is meant for calls to businesses at their business numbers.
- **Recording** needs consent. In some countries and states (for example Germany and several US states)
  everyone on the call has to agree. The app only starts listening after
  you tap "Ja erhalten", and it saves the time and the notice text.
- **WhatsApp** only with clear permission given on the call; the interface saves who gave it and when.
- **Opt-outs:** if someone doesn't want to be called again, choose "Wants no messages" or add
  the number to `daten/sperre.json`.

For Germany, see the legal section of the [German README](README.de.md#rechtliches).

- **Live transcription counts as recording** in this sense. The consent step is built in and
  cannot be skipped from the interface; do not remove it.

## Rolling it out to a team

- Every caller needs their own Mac, their own copy of this folder and their own API key.
  There is no central server and no shared account.
- The app is built from source and signed locally. To hand out a ready-made app instead, it needs
  an Apple Developer ID signature and notarisation, and Python has to be bundled. That is not done.
- The interface, the prompt and the speech recognition are set up for German. Other languages
  need the texts in `web/`, the prompt in `vorschlag.py` and `"sprache"` changed.
- Not yet tested with real calls: capturing a softphone's audio during a live call, dialling
  through each softphone, and answer speed with a real key.

## For developers

[`AGENTS.md`](AGENTS.md) describes the parts. Test without touching real data and without dialling:

```sh
ANRUFE_DATEN=/tmp/anrufe-test ANRUFE_NICHT_WAEHLEN=1 python3 server.py --port 8792
```

## License

MIT, see [LICENSE](LICENSE).

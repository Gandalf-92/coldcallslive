// Anrufe: the setup screen. A new caller enters who they are, what they sell, their facts, script,
// objection answers, contacts and the AI key. Everything is stored on this Mac in daten/profil/.
'use strict';

const $ = s => document.querySelector(s);
const esc = s => String(s == null ? '' : s).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const SCHRITTE = ['Sie', 'Angebot', 'Fakten', 'Skript', 'Einwände', 'Kontakte', 'KI und Test'];
const schmal = () => window.innerWidth < 520;

let P = null;          // state from the server, edited locally until the next save
let nr = 0;            // current step
let probe = null;      // result of the last AI test
let beschaeftigt = '';

async function api(akt, body) {
  try {
    const r = await fetch('/api/' + akt, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body || {}) });
    return await r.json();
  } catch (e) {
    return { ok: false, fehler: 'Keine Verbindung zum Programm.' };
  }
}
function melde(text, fehler) {
  const m = $('#meldung');
  m.textContent = text || '';
  m.hidden = !text;
  m.classList.toggle('fehler', !!fehler);
}
async function lade() {
  const r = await fetch('/api/profil');
  P = await r.json();
  P.karten.forEach(k => { k.stichworte = (k.stichworte || []).join(', '); });
}

/* ---------- what counts as done, per step ---------- */
function fertig(i) {
  const f = P.felder, b = P.beispiel;
  return [
    !b.profil && !!f.name && !!f.firma,
    !b.profil && !!f.produkt && !!f.ziel,
    P.wissen.trim().length > 0 || P.unterlagen.length > 0,
    !b.leitfaden && P.leitfaden.length > 0,
    !b.karten && P.karten.length > 0,
    P.leads > 0,
    !!P.schluessel,
  ][i];
}

/* ---------- steps ---------- */
const bsp = (an, text) => an ? '<div class="e-bsp">' + text + '</div>' : '';
const feld = (id, titel, wert, hilfe, platz) => '<label class="f" for="' + id + '">' + titel + (hilfe ? '<small>' + hilfe + '</small>' : '') +
  '</label><input type="text" id="' + id + '" value="' + esc(wert) + '" placeholder="' + esc(platz || '') + '" autocomplete="off">';

function sSie() {
  const f = P.felder, bekannt = P.telefon_apps.some(a => a.id === f.telefon_app);
  const wahl = bekannt ? f.telefon_app : (f.telefon_app === 'alle' || !f.telefon_app ? 'alle' : 'eigene');
  return '<h1>Wer ruft an?</h1><p class="einl">Name und Firma stehen in der Begrüßung Ihres Skripts. Die Telefon-App ist das Programm, mit dem Sie am Mac telefonieren: Dorthin gibt Anrufe die Nummer, und von dort hört es Ihren Gesprächspartner.</p>' +
    '<div class="e-zwei"><div>' + feld('f-name', 'Ihr Name', f.name, '', 'Vorname Nachname') + '</div><div>' +
    feld('f-firma', 'Ihre Firma', f.firma, '', 'Firmenname') + '</div></div>' +
    '<div class="e-zwei"><div><label class="f" for="f-app">Telefon-App</label><select id="f-app" onchange="appWahl()">' +
    P.telefon_apps.map(a => '<option value="' + esc(a.id) + '"' + (wahl === a.id ? ' selected' : '') + '>' + esc(a.name) + (a.da ? '' : ' (nicht installiert)') + '</option>').join('') +
    '<option value="alle"' + (wahl === 'alle' ? ' selected' : '') + '>Andere: alles, was der Mac abspielt</option>' +
    '<option value="eigene"' + (wahl === 'eigene' ? ' selected' : '') + '>Andere: Bundle-ID eingeben</option></select>' +
    '<div id="app-eigen"' + (wahl === 'eigene' ? '' : ' hidden') + '>' + feld('f-app-id', 'Bundle-ID der App', wahl === 'eigene' ? f.telefon_app : '', '', 'com.firma.app') + '</div></div><div>' +
    feld('f-vorwahl', 'Ländervorwahl', f.laendervorwahl || '49', 'für Nummern ohne +', '49') + '</div></div>' +
    '<div class="e-info"><p>Bei „alles, was der Mac abspielt“ hört Anrufe auch Musik oder Videos mit. Wählen Sie das nur, wenn Ihre Telefon-App nicht in der Liste steht.</p></div>';
}
function appWahl() { $('#app-eigen').hidden = $('#f-app').value !== 'eigene'; }

function sAngebot() {
  const f = P.felder, b = !f.produkt && !f.ziel, pl = P.platzhalter;
  return '<h1>Was bieten Sie an, und wem?</h1><p class="einl">Drei kurze Angaben. Die KI richtet jede Antwort daran aus.</p>' +
    '<label class="f" for="f-produkt">Ihr Angebot in ein, zwei Sätzen</label><textarea id="f-produkt" placeholder="z. B. ' + esc(pl.produkt) + '">' + esc(f.produkt) + '</textarea>' +
    '<label class="f" for="f-zielgruppe">Wen rufen Sie an?<small>Rolle, Branche, Firmengröße</small></label><textarea id="f-zielgruppe" placeholder="z. B. Leiter Prozessmanagement in Konzernen ab 1.000 Mitarbeitern">' + esc(f.zielgruppe) + '</textarea>' +
    '<label class="f" for="f-ziel">Ziel des Anrufs<small>Was soll am Ende des Gesprächs feststehen?</small></label><textarea id="f-ziel" placeholder="z. B. ' + esc(pl.ziel) + '">' + esc(f.ziel) + '</textarea>';
}

function sFakten() {
  const viel = P.fakten_zeichen > P.fakten_viel;
  return '<h1>Was darf die KI sagen?</h1><p class="einl">Die KI nennt am Telefon nur Fakten, die hier stehen: Preise, Zahlen, Referenzen, Zusagen. Was fehlt, erfindet sie nicht, sondern bietet an, es nachzureichen. Schreiben Sie auch hinein, was <b>nicht</b> gesagt werden darf.</p>' +
    '<label class="f" for="f-wissen">Faktenblatt</label><textarea id="f-wissen" class="gross" oninput="P.wissen=this.value" placeholder="Angebot, Preise, Laufzeiten, Referenzkunden, typische Ergebnisse, was Sie zusagen dürfen und was nicht">' + esc(P.wissen) + '</textarea>' +
    '<label class="f">Unterlagen<small>Produktblatt, Preisliste, Leitfaden. Der Text daraus zählt zu den Fakten. Möglich: ' + (P.pdf ? 'PDF, ' : '') + 'Word, RTF, Text.</small></label>' +
    (P.unterlagen.length ? '<ul class="e-liste">' + P.unterlagen.map(u => '<li><span>' + esc(u.name) + '</span><span class="g">' + u.zeichen.toLocaleString('de-DE') + ' Zeichen · <button onclick="unterlageWeg(\'' + esc(u.name).replace(/\\/g, '\\\\') + '\')">entfernen</button></span></li>').join('') + '</ul>' : '') +
    '<div class="e-reihe"><label class="e-datei"><input type="file" multiple accept=".pdf,.docx,.doc,.rtf,.odt,.txt,.md" onchange="unterlagen(this)">' + (beschaeftigt === 'datei' ? 'Wird gelesen …' : 'Dateien hinzufügen') + '</label></div>' +
    '<div class="e-zaehler' + (viel ? ' viel' : '') + '">Fakten gesamt: ' + P.fakten_zeichen.toLocaleString('de-DE') + ' Zeichen.' +
    (viel ? ' Das ist viel: Jede Antwort wird langsamer und teurer. Kürzen Sie auf das, was am Telefon zählt.' : '') + '</div>' +
    '<details class="e-auf"><summary>So kann ein Faktenblatt aussehen (Beispiel)</summary><pre>' + esc(P.platzhalter.wissen) + '</pre></details>';
}

function werkzeug(liste, i) {
  return '<span class="werk"><button title="nach oben" ' + (i === 0 ? 'disabled' : '') + ' onclick="schieben(\'' + liste + '\',' + i + ',-1)">↑</button>' +
    '<button title="nach unten" ' + (i === P[liste].length - 1 ? 'disabled' : '') + ' onclick="schieben(\'' + liste + '\',' + i + ',1)">↓</button>' +
    '<button title="entfernen" onclick="entfernen(\'' + liste + '\',' + i + ')">✕</button></span>';
}
const entwurfKnopf = was => '<button class="leise" ' + (P.schluessel ? '' : 'disabled title="Erst im letzten Schritt den KI-Schlüssel hinterlegen"') + ' onclick="entwurf(\'' + was + '\')">' +
  (beschaeftigt === was ? 'KI schreibt …' : 'Entwurf von der KI schreiben lassen') + '</button>';

function sSkript() {
  return '<h1>Ihr Skript</h1><p class="einl">Die Zeilen, die während des Anrufs groß in der Leiste stehen, eine nach der anderen. Schreiben Sie, wie Sie sprechen. <code>{name}</code> und <code>{firma}</code> werden eingesetzt. Sie müssen sich am Telefon nicht daran halten, und nach jedem Anruf können Sie einzelne Zeilen nachschärfen.</p>' +
    bsp(P.beispiel.leitfaden, 'Das ist ein Beispielskript für ein ausgedachtes Angebot. Ersetzen Sie die Sätze durch Ihre eigenen. Unverändert wird es nicht übernommen.') +
    P.leitfaden.map((z, i) => '<div class="e-zeile"><div class="kopf"><span class="nr">' + (i + 1) + '</span>' +
      '<input type="text" value="' + esc(z.schritt) + '" placeholder="Name des Schritts" aria-label="Name des Schritts" oninput="P.leitfaden[' + i + '].schritt=this.value">' + werkzeug('leitfaden', i) + '</div>' +
      '<label class="f">Was Sie sagen</label><textarea oninput="P.leitfaden[' + i + '].satz=this.value">' + esc(z.satz) + '</textarea>' +
      '<label class="f">Hinweis für Sie <small>erscheint klein unter dem Satz</small></label><input type="text" value="' + esc(z.tipp) + '" oninput="P.leitfaden[' + i + '].tipp=this.value"></div>').join('') +
    '<div class="e-reihe"><button class="btn" onclick="dazu(\'leitfaden\')">Zeile hinzufügen</button>' + entwurfKnopf('skript') + '</div>';
}

function sKarten() {
  return '<h1>Einwände und Ihre Antworten</h1><p class="einl">Fällt im Gespräch einer dieser Einwände, zeigt die Leiste Ihre Antwort sofort, noch bevor die KI fertig ist. An den Stichworten erkennt Anrufe den Einwand im Gesprochenen.</p>' +
    bsp(P.beispiel.karten, 'Das sind Beispielkarten für ein ausgedachtes Angebot. Ersetzen Sie sie durch die Einwände, die Sie wirklich hören. Unverändert werden sie nicht übernommen.') +
    P.karten.map((k, i) => '<div class="e-zeile"><div class="kopf"><span class="nr">' + (i + 1) + '</span>' +
      '<input type="text" value="' + esc(k.titel) + '" placeholder="Einwand in den Worten des Kunden" aria-label="Einwand" oninput="P.karten[' + i + '].titel=this.value">' + werkzeug('karten', i) + '</div>' +
      '<label class="f">Ihre Antwort</label><textarea oninput="P.karten[' + i + '].antwort=this.value">' + esc(k.antwort) + '</textarea>' +
      '<div class="e-zwei"><div><label class="f">Stichworte <small>mit Komma getrennt</small></label><input type="text" value="' + esc(k.stichworte) + '" placeholder="werden sonst aus dem Titel gebildet" oninput="P.karten[' + i + '].stichworte=this.value"></div>' +
      '<div><label class="f">Hinweis für Sie <small>freiwillig</small></label><input type="text" value="' + esc(k.hinweis) + '" oninput="P.karten[' + i + '].hinweis=this.value"></div></div></div>').join('') +
    '<div class="e-reihe"><button class="btn" onclick="dazu(\'karten\')">Einwand hinzufügen</button>' + entwurfKnopf('karten') + '</div>';
}

function sKontakte() {
  return '<h1>Wen rufen Sie an?</h1><p class="einl">Eine CSV-Datei aus Ihrem CRM oder aus Excel. Erste Zeile: <code>name,telefon,ort,branche,website,notiz</code>. Pflicht sind nur <code>name</code> und <code>telefon</code>. Ein zweiter Import ergänzt, bekannte Nummern werden nicht doppelt angelegt.</p>' +
    '<div class="e-status ' + (P.leads ? 'ok' : 'fehlt') + '">' + (P.leads ? P.leads.toLocaleString('de-DE') + ' Kontakte in der Liste' : 'Noch keine Kontakte') + '</div>' +
    '<div class="e-reihe"><label class="e-datei"><input type="file" accept=".csv,.txt" onchange="leadsDatei(this)">CSV-Datei wählen</label>' +
    (P.leads ? '' : '<button class="leise" onclick="leadsBeispiel()">Beispielkontakte zum Ausprobieren laden</button>') + '</div>' +
    '<label class="f" for="f-csv">Oder hier einfügen</label><textarea id="f-csv" placeholder="name,telefon,ort,branche,website,notiz&#10;Nordwerk AG,040 1234567,Hamburg,Maschinenbau,,Dr. Lehmann, Leiter Prozessmanagement"></textarea>' +
    '<div class="e-reihe"><button class="btn" onclick="leadsText()">Eingefügte Kontakte übernehmen</button></div>' +
    '<div class="e-info"><p>Die Kontakte bleiben auf diesem Mac. Nummern auf der Sperrliste werden nie angerufen.</p></div>';
}

function sKi() {
  const q = P.schluessel;
  const offen = SCHRITTE.map((s, i) => i).filter(i => i < 6 && !fertig(i));
  return '<h1>KI-Antworten einschalten</h1><p class="einl">Für die Antworten auf <kbd>⌃⌥A</kbd> braucht Anrufe einen eigenen Schlüssel für die Anthropic-API. Abgerechnet wird nach Verbrauch direkt bei Anthropic. Ohne Schlüssel arbeiten Skript und Einwandkarten trotzdem.</p>' +
    '<div class="e-status ' + (q ? 'ok' : 'fehlt') + '">' + (q === 'datei' ? 'Schlüssel ist auf diesem Mac hinterlegt' : q === 'umgebung' ? 'Schlüssel kommt aus der Umgebung (ANTHROPIC_API_KEY)' : 'Noch kein Schlüssel') + '</div>' +
    (q === 'umgebung' ? '' : '<label class="f" for="f-key">' + (q ? 'Schlüssel ersetzen' : 'API-Schlüssel') + '<small>Anlegen unter console.anthropic.com, „API Keys“. Er wird nur auf diesem Mac gespeichert und nie wieder angezeigt.</small></label>' +
      '<input type="password" id="f-key" autocomplete="off" spellcheck="false" placeholder="sk-ant-…">' +
      '<div class="e-reihe"><button class="btn" onclick="keySpeichern()">Schlüssel speichern</button>' + (q ? '<button class="leise" onclick="keyWeg()">Schlüssel entfernen</button>' : '') + '</div>') +
    (q ? '<div class="e-reihe"><button class="btn" onclick="kiTest()">' + (beschaeftigt === 'test' ? 'KI antwortet …' : 'Antwort testen') + '</button></div>' : '') +
    (probe ? '<div class="e-probe"><div class="k">Kunde: ' + esc(probe.kunde) + '</div><div class="t">' + esc(probe.text) + '</div><div class="z">Erstes Wort nach ' + (probe.erstes_ms / 1000).toFixed(1).replace('.', ',') + ' s, fertig nach ' + (probe.gesamt_ms / 1000).toFixed(1).replace('.', ',') + ' s.</div></div>' : '') +
    '<div class="e-info"><p><b>Was Ihren Mac verlässt:</b> Nur wenn Sie eine Antwort anfordern, geht der bisherige Gesprächstext zusammen mit Ihren Fakten an Anthropic. Kontakte, Anrufliste und Aufnahmen bleiben hier.</p>' +
    '<p><b>Mithören:</b> Anrufe hört erst mit, wenn Ihr Gesprächspartner zugestimmt hat und Sie „Ja erhalten“ tippen. Beim ersten Mal fragt macOS nach Mikrofon und Systemaudio. Beides erlauben.</p></div>' +
    '<h1>Bereit?</h1><ul class="e-pruef">' + SCHRITTE.map((s, i) => '<li class="' + (fertig(i) ? 'ok' : '') + '">' + esc(s) +
      (fertig(i) ? '' : i === 6 ? ' <span class="mut">(freiwillig)</span>' : [2, 4, 5].includes(i) ? ' <span class="mut">(später möglich)</span> <a href="#" onclick="gehe(' + i + ');return false">ergänzen</a>' : ' <a href="#" onclick="gehe(' + i + ');return false">ergänzen</a>') + '</li>').join('') + '</ul>' +
    (offen.length ? '<p class="mut">Sie, Angebot und Skript brauchen Ihre eigenen Angaben. Alles andere können Sie später ergänzen: Ohne Fakten nennt die KI keine Zahlen und Zusagen, ohne Einwandkarten antwortet nur die KI.</p>' : '') +
    '<div class="e-info"><p>Tipp: In der Leiste spielt „Probeanruf ansehen“ ein Beispielgespräch ab, ohne Telefon und ohne Mikrofon.</p></div>';
}
const ANSICHT = [sSie, sAngebot, sFakten, sSkript, sKarten, sKontakte, sKi];

/* ---------- draw ---------- */
function zeichne() {
  $('#schritte').innerHTML = SCHRITTE.map((s, i) => '<button class="' + (i === nr ? 'akt ' : '') + (fertig(i) ? 'ok' : '') + '" onclick="gehe(' + i + ')"' + (i === nr ? ' aria-current="step"' : '') + '>' +
    '<span class="nr">' + (i + 1) + '</span><span class="wort">' + esc(s) + '</span></button>').join('');
  $('#inhalt').innerHTML = ANSICHT[nr]();
  const letzter = nr === SCHRITTE.length - 1;
  $('#fuss').innerHTML = '<div class="in">' + (nr ? '<button class="btn" onclick="gehe(' + (nr - 1) + ')">Zurück</button>' : '<span></span>') +
    (letzter ? '<button class="btn haupt" onclick="abschliessen()">' + (P.eingerichtet ? 'Speichern' : 'Fertig, zur Anrufliste') + '</button>'
             : '<button class="btn haupt" onclick="gehe(' + (nr + 1) + ')">Speichern und weiter</button>') + '</div>';
  const z = $('#zurueck');
  z.hidden = !P.eingerichtet;
  z.href = schmal() ? '/leiste' : '/schreibtisch';
  z.textContent = schmal() ? 'Zur Leiste' : 'Zur Anrufliste';
}

/* ---------- save ---------- */
function sammeln() {
  const w = id => ($(id) ? $(id).value.trim() : null);
  if (nr === 0) {
    const wahl = w('#f-app');
    return { felder: { name: w('#f-name'), firma: w('#f-firma'), laendervorwahl: w('#f-vorwahl'), telefon_app: wahl === 'eigene' ? (w('#f-app-id') || 'alle') : wahl } };
  }
  if (nr === 1) return { felder: { produkt: w('#f-produkt'), zielgruppe: w('#f-zielgruppe'), ziel: w('#f-ziel') } };
  if (nr === 2) return { wissen: P.wissen };
  if (nr === 3) return { leitfaden: P.leitfaden };
  if (nr === 4) return { karten: P.karten.map(k => ({ ...k, stichworte: String(k.stichworte || '').split(',').map(s => s.trim()).filter(Boolean) })) };
  return null;
}
function pruefen() {
  if (nr === 0 && (!$('#f-name').value.trim() || !$('#f-firma').value.trim())) return 'Bitte Name und Firma eintragen.';
  if (nr === 1 && (!$('#f-produkt').value.trim() || !$('#f-ziel').value.trim())) return 'Bitte Angebot und Ziel des Anrufs eintragen.';
  if (nr === 3 && !P.leitfaden.some(z => z.satz.trim())) return 'Das Skript braucht mindestens eine Zeile.';
  if (nr === 4 && P.karten.some(k => k.titel.trim() && !k.antwort.trim())) return 'Zu jedem Einwand gehört eine Antwort.';
  return '';
}
async function sichern(streng) {
  const fehler = streng ? pruefen() : '';
  if (fehler) { melde(fehler, true); return false; }
  const body = sammeln();
  if (!body) return true;
  if (!streng && pruefen()) return true;          // going back with a half-filled step: do not save, do not block
  const r = await api('profil_speichern', body);
  if (!r.ok) { melde(r.fehler || 'Speichern hat nicht geklappt.', true); return false; }
  await lade();
  return true;
}
async function gehe(i) {
  if (i === nr) return;
  if (!(await sichern(i > nr))) return;
  nr = i;
  melde('');
  zeichne();
  window.scrollTo(0, 0);
}
async function abschliessen() {
  const r = await api('profil_speichern', { fertig: true });
  if (!r.ok) return melde(r.fehler || 'Speichern hat nicht geklappt.', true);
  location.href = schmal() ? '/leiste' : '/schreibtisch';
}

/* ---------- rows ---------- */
function dazu(liste) {
  P[liste].push(liste === 'leitfaden' ? { schritt: '', satz: '', tipp: '' } : { id: '', titel: '', antwort: '', hinweis: '', stichworte: '' });
  zeichne();
  const z = document.querySelectorAll('.e-zeile');
  if (z.length) { z[z.length - 1].scrollIntoView({ block: 'center' }); z[z.length - 1].querySelector('input').focus(); }
}
function entfernen(liste, i) { P[liste].splice(i, 1); zeichne(); }
function schieben(liste, i, r) { const a = P[liste]; [a[i], a[i + r]] = [a[i + r], a[i]]; zeichne(); }

async function entwurf(was) {
  const liste = was === 'skript' ? 'leitfaden' : 'karten';
  if (P[liste].length && !P.beispiel[liste] && !confirm('Der Entwurf ersetzt, was jetzt hier steht. Fortfahren?')) return;
  beschaeftigt = was; zeichne();
  const r = await api('profil_entwurf', { was: was });
  beschaeftigt = '';
  if (!r.ok) { zeichne(); return melde(r.fehler || 'Der Entwurf hat nicht geklappt.', true); }
  P[liste] = was === 'skript'
    ? r.liste.map(x => ({ schritt: x.schritt || '', satz: x.satz || '', tipp: x.tipp || '' }))
    : r.liste.map(x => ({ id: '', titel: x.titel || '', antwort: x.antwort || '', hinweis: x.hinweis || '', stichworte: (x.stichworte || []).join(', ') }));
  zeichne();
  melde('Entwurf eingesetzt. Bitte lesen und in Ihre Worte bringen, gespeichert wird erst mit „Speichern und weiter“.');
}

/* ---------- documents ---------- */
const alsB64 = datei => new Promise((ok, nein) => {
  const l = new FileReader();
  l.onload = () => ok(String(l.result).split(',', 2)[1] || '');
  l.onerror = () => nein(l.error);
  l.readAsDataURL(datei);
});
async function unterlagen(eingabe) {
  const dateien = [...eingabe.files];
  if (!dateien.length) return;
  await api('profil_speichern', { wissen: P.wissen });
  beschaeftigt = 'datei'; zeichne();
  const fehler = [], gut = [];
  for (const d of dateien) {
    if (d.size > 15 * 1024 * 1024) { fehler.push(d.name + ': größer als 15 MB'); continue; }
    const r = await api('profil_unterlage', { name: d.name, b64: await alsB64(d) });
    if (r.ok) gut.push(r.name + (r.gekuerzt ? ' (gekürzt)' : '')); else fehler.push(d.name + ': ' + (r.fehler || 'nicht lesbar'));
  }
  beschaeftigt = '';
  await lade(); zeichne();
  melde(fehler.length ? fehler.join(' · ') : gut.length + (gut.length === 1 ? ' Unterlage' : ' Unterlagen') + ' gelesen: ' + gut.join(', '), fehler.length > 0);
}
async function unterlageWeg(name) {
  await api('profil_speichern', { wissen: P.wissen });
  await api('profil_unterlage_weg', { name: name });
  await lade(); zeichne();
}

/* ---------- contacts ---------- */
async function leadsFertig(r) {
  if (!r.ok) return melde(r.fehler || 'Der Import hat nicht geklappt.', true);
  await lade(); zeichne();
  melde(r.neu + ' neu, ' + r.aktualisiert + ' aktualisiert' + (r.fehler.length ? ', ' + r.fehler.length + ' Zeilen übersprungen (Name oder Telefon fehlt)' : '') + '. ' + r.gesamt + ' Kontakte gesamt.', false);
}
async function leadsDatei(eingabe) {
  const d = eingabe.files[0];
  if (d) leadsFertig(await api('profil_leads', { csv: await d.text() }));
}
async function leadsText() {
  const t = $('#f-csv').value.trim();
  if (!t) return melde('Bitte erst Kontakte einfügen.', true);
  leadsFertig(await api('profil_leads', { csv: t }));
}
async function leadsBeispiel() { leadsFertig(await api('profil_leads', { beispiel: true })); }

/* ---------- AI key ---------- */
async function keySpeichern() {
  const k = $('#f-key').value.trim();
  if (!k) return melde('Bitte den Schlüssel einfügen.', true);
  const r = await api('profil_schluessel', { schluessel: k });
  $('#f-key').value = '';
  if (!r.ok) return melde(r.fehler || 'Speichern hat nicht geklappt.', true);
  probe = null;
  await lade(); zeichne();
  melde('Schlüssel gespeichert. Jetzt „Antwort testen“.');
}
async function keyWeg() {
  if (!confirm('Schlüssel von diesem Mac entfernen?')) return;
  await api('profil_schluessel', { loeschen: true });
  probe = null;
  await lade(); zeichne();
  melde('Schlüssel entfernt.');
}
async function kiTest() {
  beschaeftigt = 'test'; probe = null; zeichne();
  const r = await api('profil_ki_test');
  beschaeftigt = '';
  if (r.ok) { probe = r; melde(''); } else melde(r.fehler || 'Der Test hat nicht geklappt.', true);
  zeichne();
}

(async function start() {
  await lade();
  if (P.eingerichtet) { const erster = SCHRITTE.findIndex((s, i) => !fertig(i)); nr = erster < 0 ? 0 : erster; }
  const wunsch = parseInt(location.hash.slice(1), 10);          // /einrichten#4 opens the script step
  if (wunsch >= 1 && wunsch <= SCHRITTE.length) nr = wunsch - 1;
  zeichne();
})();

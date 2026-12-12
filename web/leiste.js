/* Anrufe: the side tab (/leiste). The whole call in a narrow panel on the Mac:
   next lead -> call -> notice -> live script and answers -> result -> dictation -> review with corrections.
   State comes from the server (/api/zustand), changes via Server-Sent Events, actions via POST /api/<action>.
   The page is only redrawn when its structure changes; running values (timer, level, answer text,
   what was just said) are filled into existing elements, so a click or a typed word never gets lost. */
let Z = null, gez = '';
let form = { ergebnis: '', diktat: null, ansprechpartner: '', wiedervorlage: '' };
let offeneKarte = null;
const $ = s => document.querySelector(s);
const esc = s => String(s == null ? '' : s).replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
const ERG = { interesse: 'Interesse', spaeter: 'Später', nein: 'Nein', nicht_erreicht: 'Nicht erreicht' };

async function lade() { try { const r = await fetch('/api/zustand', { cache: 'no-store' }); Z = await r.json(); render(); } catch (e) { } }
function sse() { const es = new EventSource('/api/ereignisse'); es.onmessage = () => lade(); es.onerror = () => { es.close(); setTimeout(sse, 2000); }; }
async function post(p, b) {
  let j = {};
  try { const r = await fetch('/api/' + p, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(b || {}) }); j = await r.json(); } catch (e) { }
  await lade();
  return j;
}
setInterval(() => { if (!document.hidden) lade(); }, 3000);
setInterval(() => { const t = $('#timer'); if (t) t.textContent = Z && Z.anruf && Z.phase !== 'pruefen' ? dauer(Z.anruf.zeit_start) : (Z ? Z.zeit : ''); }, 1000);
function dauer(iso) { const s = Math.max(0, Math.round((Date.now() - new Date(iso).getTime()) / 1000)); return Math.floor(s / 60) + ':' + ('0' + (s % 60)).slice(-2); }
function offene() { const L = Z.liste || {}; return [].concat(L.wiedervorlage || [], L.nochmal || [], L.neu || []); }
function mitHoeren() { return localStorage.getItem('leiste_mithoeren') !== '0'; }

/* ---------- actions ---------- */
async function anrufen(id) {
  const r = await post('start', { id: id, modus: mitHoeren() ? 'ansage' : 'diktat' });
  if (r.ok === false) return;
  const w = await post('waehlen', { id: id });
  if (!w.ok) { const h = $('#wahl-hinweis'); if (h) { h.hidden = false; h.textContent = 'Die Telefon-App hat die Nummer nicht übernommen. Bitte dort selbst wählen.'; } }
}
function vorschlagen() { const f = $('#stichwort'); const t = f ? f.value.trim() : ''; if (f) f.value = ''; offeneKarte = null; post('vorschlag', { text: t }); }
function karteKlick(id) {
  const an = Z.anruf && (Z.anruf.einwaende || []).includes(id);
  offeneKarte = offeneKarte === id ? null : id;
  if (!an) post('einwand', { karte: id }); else render(true);
}
function ergebnis(e) { form = { ergebnis: e, diktat: null, ansprechpartner: (Z.aktiv && Z.aktiv.ansprechpartner) || '', wiedervorlage: '' }; post('ergebnis', { ergebnis: e }); }
function abbrechen() { if (Z.probe) return post('abbrechen'); if (confirm('Anruf abbrechen? Es wird nichts gespeichert.')) post('abbrechen'); }

function speichern() {
  const kor = [];
  document.querySelectorAll('textarea[data-art]').forEach(t => {
    const neu = t.value.trim(), alt = t.dataset.alt || '';
    if (!neu || neu === alt) return;
    if (t.dataset.art === 'skript') kor.push({ art: 'skript', schritt: t.dataset.schritt, alt: alt, neu: neu, nur_lead: !!($('#nur-lead') && $('#nur-lead').checked), basis: Z.skript });
    else kor.push({ art: 'antwort', kunde: t.dataset.kunde || '', karte: t.dataset.karte || '', alt: alt, neu: neu });
  });
  const b = {
    ergebnis: form.ergebnis || (Z.anruf && Z.anruf.ergebnis), diktat: $('#diktat') ? $('#diktat').value : '',
    ansprechpartner: $('#partner') ? $('#partner').value : '', wiedervorlage: $('#wv') && !$('#wv-feld').hidden ? $('#wv').value : '',
    einwaende: (Z.anruf && Z.anruf.einwaende) || [], korrekturen: kor,
  };
  post('speichern', b);
}

/* ---------- views ---------- */
const PROBE_KNOPF = '<button class="leise" onclick="post(\'probe\')" title="Gespieltes Gespräch ohne Telefon und Mikrofon. Nichts wird gespeichert.">Probeanruf ansehen</button>';
const EINR = () => Z.eingerichtet ? '' : '<div class="hinweis">Anrufe ist noch nicht eingerichtet: Skript, Einwände und Fakten sind Beispiele. <a href="/einrichten">Jetzt einrichten</a></div>';
const EINST = '<div class="neben"><a class="leise" href="/einrichten">Skript, Fakten und Einstellungen</a></div>';
function vListe() {
  const alle = offene(), l = alle[0];
  if (!l) return EINR() + '<p class="leer">Für heute steht niemand mehr auf der Liste.</p><div class="neben"><button class="leise" onclick="post(\'liste_neu\')">Liste neu laden</button>' + PROBE_KNOPF + '</div>' + EINST;
  const le = l.letzter;
  return EINR() + '<h2>Als Nächstes · noch ' + alle.length + '</h2>' +
    '<div class="lead-name">' + esc(l.name) + '</div><div class="mut">' + [l.branche, l.ort].filter(Boolean).map(esc).join(' · ') + '</div>' +
    '<div class="lead-tel">' + esc(l.tel_anzeige) + '</div>' +
    '<div class="mut klein">' + esc(l.grund || '') + (l.ansprechpartner ? ' · ' + esc(l.ansprechpartner) : '') + '</div>' +
    (l.notiz ? '<div class="zettel">' + esc(l.notiz) + '</div>' : '') +
    (l.info_text ? '<div class="zettel">' + esc(l.info_text) + '</div>' : '') +
    (le ? '<div class="zettel">Letzter Anruf ' + esc(le.zeit) + ': ' + esc(ERG[le.ergebnis] || le.ergebnis) + (le.diktat ? '. ' + esc(le.diktat) : '') + '</div>' : '') +
    '<button class="btn haupt voll" onclick="anrufen(\'' + esc(l.id) + '\')">Anrufen</button>' +
    '<label class="wahl"><input type="checkbox" id="mh" ' + (mitHoeren() ? 'checked' : '') + ' onchange="localStorage.setItem(\'leiste_mithoeren\', this.checked ? \'1\' : \'0\')"> Mit Mithören nach Einwilligung</label>' +
    '<div class="neben"><button class="leise" onclick="post(\'ueberspringen\',{id:\'' + esc(l.id) + '\'})">Heute überspringen</button>' + PROBE_KNOPF + '</div>' +
    (alle[1] ? '<h2>Danach</h2>' + alle.slice(1, 4).map(x => '<div class="mut klein">' + esc(x.name) + ' · ' + esc(x.ort || x.branche || '') + '</div>').join('') : '') + EINST;
}

function skriptHtml() {
  const s = Z.skript || [], i = Math.min(Z.schritt || 0, s.length - 1);
  if (!s.length) return '';
  const x = s[i], dann = s[i + 1];
  return '<div class="skript"><div class="sk-kopf"><span>' + (i + 1) + ' / ' + s.length + ' · ' + esc(x.schritt || '') + '</span><span>' +
    '<button onclick="post(\'schritt\',{richtung:-1})" ' + (i === 0 ? 'disabled' : '') + ' aria-label="Zeile zurück">‹</button>' +
    '<button onclick="post(\'schritt\',{richtung:1})" ' + (i >= s.length - 1 ? 'disabled' : '') + ' aria-label="Nächste Zeile">›</button></span></div>' +
    '<div class="sk-satz">' + esc(x.satz || '') + '</div>' + (x.tipp ? '<div class="sk-tipp">' + esc(x.tipp) + '</div>' : '') +
    (dann ? '<div class="sk-dann">Dann: ' + esc(dann.satz || '') + '</div>' : '') + '</div>';
}

function antwortHtml() {
  const v = Z.vorschlag;
  if (v) {
    return '<div class="antwort"><div class="aw-kopf"><span>' + (v.probe ? '<b>Beispielantwort.</b> ' : '') + (v.kunde ? 'Kunde: ' + esc(v.kunde.length > 110 ? '…' + v.kunde.slice(-110) : v.kunde) : '') + '</span><button onclick="post(\'vorschlag_weg\')" aria-label="Antwort ausblenden">✕</button></div>' +
      (v.karte_antwort ? '<div class="aw-karte"><b>Karte: ' + esc(v.karte_titel) + '</b>' + esc(v.karte_antwort) + '</div>' : '') +
      '<div class="aw-text" id="aw-text"></div><div class="aw-fehler" id="aw-fehler" hidden></div></div>';
  }
  const k = offeneKarte && (Z.karten || []).find(x => x.id === offeneKarte);
  if (k) return '<div class="antwort"><div class="aw-kopf"><span>Karte: ' + esc(k.titel) + '</span><button onclick="offeneKarte=null;render(true)" aria-label="Karte schließen">✕</button></div><div class="aw-text">' + esc(k.antwort || '') + '</div>' + (k.hinweis ? '<div class="sk-tipp">' + esc(k.hinweis) + '</div>' : '') + '</div>';
  return '';
}

function vAnruf() {
  const ph = Z.phase, a = Z.anruf || {}, e = a.einwaende || [];
  let s = '';
  if (ph === 'ansage') s += '<div class="ansage-box"><b>Vor dem Mithören fragen:</b><br>' + esc(Z.texte.ansage || '') +
    '<div class="paar"><button class="btn haupt" onclick="post(\'ja_erhalten\')">Ja erhalten</button><button class="btn" onclick="post(\'ohne_aufnahme\')">Ohne</button></div></div>';
  s += antwortHtml() + skriptHtml();   // the answer to what was just said comes first
  s += '<div class="frag"><input type="text" id="stichwort" placeholder="' + (ph === 'aufnahme' ? 'oder Stichwort eintippen' : 'Was sagt der Kunde?') + '" onkeydown="if(event.key===\'Enter\')vorschlagen()"><button class="btn' + (ph === 'ansage' ? '' : ' haupt') + '" onclick="vorschlagen()">Antwort</button></div>' +
    '<div class="kurz">⌃⌥A Antwort · ⌃⌥D nächste Zeile · ⌃⌥S zurück · ⌃⌥X ausblenden</div>';
  if (Z.probe) s = '<div class="hinweis">Probeanruf: ein gespieltes Gespräch. Kein Telefon, kein Mikrofon, die Antworten sind vorbereitete Beispiele.' + (Z.meldung ? '<br><b>' + esc(Z.meldung) + '</b>' : '') + '</div>' + s;
  if (ph === 'aufnahme') s += '<div class="hinweis" id="ton-hinweis" hidden></div><div class="mit" id="mit"></div>';
  s += '<h2>Einwand gehört?</h2><div class="kk">' + (Z.karten || []).map(k => '<button class="' + (e.includes(k.id) ? 'an' : '') + '" onclick="karteKlick(\'' + esc(k.id) + '\')">' + esc(k.titel) + '</button>').join('') + '</div>';
  s += '<h2>Aufgelegt? Ergebnis</h2><div class="erg4">' + Object.keys(ERG).map(k => '<button class="btn" onclick="ergebnis(\'' + k + '\')"><span class="erg ' + k + '"></span>' + ERG[k] + '</button>').join('') + '</div>' +
    '<div class="neben"><button class="leise" onclick="abbrechen()">Abbrechen, nichts speichern</button></div>';
  return s;
}

function vDiktat() {
  return '<div class="gross">Jetzt diktieren</div><p class="mut klein">' + esc(Z.texte.diktat_tipp || '') + '</p><div class="pegel"><i id="pg"></i></div><div class="tx" id="tx"></div>' +
    '<button class="btn haupt voll" onclick="post(\'diktat_stopp\')">Fertig</button>' +
    '<div class="neben"><button class="leise" onclick="post(\'diktat_nochmal\')">Neu anfangen</button><button class="leise" onclick="post(\'diktat_ueberspringen\')">Ohne Diktat</button></div>';
}

function vPruefen() {
  const a = Z.anruf || {}, erg = form.ergebnis || a.ergebnis || 'nein';
  form.ergebnis = erg;
  const v = (a.vorschlaege || []).filter(x => x.text), sk = Z.skript || [];
  let s = '<h2>Ergebnis</h2><div class="erg4">' + Object.keys(ERG).map(k => '<button class="btn' + (k === erg ? ' an' : '') + '" data-erg="' + k + '" onclick="setErg(\'' + k + '\')"><span class="erg ' + k + '"></span>' + ERG[k] + '</button>').join('') + '</div>';
  s += '<h2>Notiz</h2><textarea id="diktat" placeholder="Was kam heraus?">' + esc(form.diktat != null ? form.diktat : (Z.transkript || '')) + '</textarea>';
  s += '<h2>Ansprechpartner</h2><input type="text" id="partner" value="' + esc(form.ansprechpartner || '') + '">';
  s += '<div id="wv-feld"' + (erg === 'spaeter' || erg === 'interesse' ? '' : ' hidden') + '><h2>Wiedervorlage</h2><input type="date" id="wv" value="' + esc(form.wiedervorlage || '') + '"></div>';
  s += '<details class="lern" ' + (v.length ? 'open' : '') + '><summary>Skript und Antworten für das nächste Mal anpassen</summary>';
  if (v.length) s += v.map(x => '<div class="lern-z"><label>Kunde: ' + esc(x.kunde || '') + '</label><textarea data-art="antwort" data-kunde="' + esc(x.kunde || '') + '" data-karte="' + esc(x.karte || '') + '" data-alt="' + esc(x.text) + '" oninput="gruen(this)">' + esc(x.text) + '</textarea></div>').join('');
  else s += '<p class="mut klein" style="margin-top:8px">In diesem Anruf wurde keine Antwort vorgeschlagen.</p>';
  s += '<h2>Skriptzeilen</h2>' + sk.map(x => '<div class="lern-z"><label>' + esc(x.schritt || '') + '</label><textarea data-art="skript" data-schritt="' + esc(x.schritt || '') + '" data-alt="' + esc(x.satz || '') + '" oninput="gruen(this)">' + esc(x.satz || '') + '</textarea></div>').join('') +
    '<label class="wahl"><input type="checkbox" id="nur-lead"> Skriptänderung nur für diesen Kunden</label>' +
    '<p class="mut klein" style="margin-top:6px">Was Sie hier ändern, gilt ab dem nächsten Anruf: geänderte Antworten als Vorbild für die KI, geänderte Zeilen als neues Skript.</p></details>';
  if (Z.probe) return '<div class="hinweis">Probeanruf: So sieht die Nachbereitung aus. Hier wird nichts gespeichert und nichts gelernt.</div>' + s +
    '<button class="btn haupt voll" onclick="speichern()">Probe beenden</button>';
  s += '<button class="btn haupt voll" onclick="speichern()">Speichern, nächster</button>' +
    '<div class="neben"><button class="leise" onclick="merken();post(\'diktat_nochmal\')">Neu diktieren</button><button class="leise" onclick="abbrechen()">Verwerfen</button></div>';
  return s;
}
function setErg(k) {   // no redraw here: corrections already typed below must stay
  form.ergebnis = k;
  document.querySelectorAll('.erg4 .btn[data-erg]').forEach(b => b.classList.toggle('an', b.dataset.erg === k));
  const w = $('#wv-feld'); if (w) w.hidden = !(k === 'spaeter' || k === 'interesse');
}
function gruen(t) { t.classList.toggle('neu', t.value.trim() !== (t.dataset.alt || '')); }
function merken() { if ($('#diktat')) form.diktat = $('#diktat').value; if ($('#partner')) form.ansprechpartner = $('#partner').value; if ($('#wv')) form.wiedervorlage = $('#wv').value; }

/* ---------- drawing ---------- */
function live() {
  const ph = Z.phase, hoert = ph === 'aufnahme' || ph === 'diktat';
  const ich = $('#l-ich'), ku = $('#l-kunde'), ki = $('#l-ki');
  ich.className = 'lampe' + (Z.hoerer_laeuft || Z.probe ? ' an' + (Z.pegel > -45 ? ' spricht' : '') : '');
  const stumm = Z.kunde_ton === 'stumm', kfehler = String(Z.kunde_ton || '').startsWith('ERROR');
  ku.className = 'lampe' + (kfehler ? ' aus' : stumm ? ' warn' : Z.kunde_laeuft || Z.probe ? ' an' + (Z.pegel_kunde > -45 ? ' spricht' : '') : '');
  ki.className = 'lampe' + (Z.ki_bereit ? ' an' : ' warn');
  ki.title = Z.ki_bereit ? 'KI-Antworten bereit' : 'Kein KI-Schlüssel hinterlegt: nur Skript und Karten';
  const pg = $('#pg'); if (pg) pg.style.width = Math.max(0, Math.min(100, (Z.pegel + 60) * 1.8)) + '%';
  const tx = $('#tx'); if (tx) tx.textContent = Z.transkript || '';
  const v = Z.vorschlag, at = $('#aw-text');
  if (v && at) {
    at.textContent = v.text || ''; at.classList.toggle('laeuft', !!v.laeuft); at.hidden = !v.text && !v.laeuft;
    const f = $('#aw-fehler'); f.textContent = v.fehler || ''; f.hidden = !v.fehler;
  }
  const mit = $('#mit');
  if (mit) mit.innerHTML = (Z.dialog || []).slice(-3).map(d => '<div class="' + d.wer + '"><b>' + (d.wer === 'ich' ? 'Ich' : 'Kunde') + '</b><span>&lrm;' + esc(d.text) + '&lrm;</span></div>').join('');
  const th = $('#ton-hinweis');
  if (th) {
    th.hidden = !(stumm || kfehler);
    th.textContent = kfehler ? 'Der Ton des Kunden kann nicht mitgehört werden: ' + String(Z.kunde_ton).slice(7)
      : 'Vom Kunden kommt noch kein Ton an. Bleibt das im Gespräch so: in den Systemeinstellungen unter Datenschutz & Sicherheit → Bildschirm- & Systemaudioaufnahme „Nur Systemaudio" für Anrufe erlauben, dann Anrufe neu starten. Bis dahin: Stichwort eintippen.';
  }
  void hoert;
}

function render(zwang) {
  if (!Z) return;
  const ph = Z.phase, a = Z.anruf, v = Z.vorschlag;
  const l0 = offene()[0];
  const key = ph === 'liste' ? ['liste', l0 && l0.id, offene().length].join('|')
    : ph === 'pruefen' ? ['pruefen', a && a.id].join('|')
      : [ph, a && a.id, Z.schritt, v ? v.nr : 0, ((a && a.einwaende) || []).join(','), offeneKarte, Z.probe ? Z.meldung : ''].join('|');
  $('#k-name').textContent = Z.aktiv && ph !== 'liste' ? Z.aktiv.name : 'Anrufe · ' + (Z.heute_anrufe || 0) + ' heute';
  const me = $('#meldung'); me.textContent = ph === 'liste' ? (Z.meldung || '') : ''; me.hidden = !me.textContent;
  if (zwang || key !== gez) {
    const fokus = document.activeElement && document.activeElement.id === 'stichwort' ? $('#stichwort').value : null;
    $('#inhalt').innerHTML = ph === 'liste' ? vListe() + '<p class="hinweis" id="wahl-hinweis" hidden></p>' : ph === 'diktat' ? vDiktat() : ph === 'pruefen' ? vPruefen() : vAnruf();
    if (fokus !== null && $('#stichwort')) { $('#stichwort').value = fokus; $('#stichwort').focus(); }
    gez = key;
  }
  live();
}
lade(); sse();

/* Anrufe: shared logic for phone and Mac. State comes from the server (/api/zustand),
   changes via Server-Sent Events (/api/ereignisse), actions via POST /api/<action>.
   UI rule: one filled button per step, everything else only on click.
   Language: all visible strings are in this file and web/*.html; dates follow "sprache" in einstellungen.json. */
const MODE = document.body.dataset.mode;
let Z = null, gez = { phase: null, id: null, v: -1 };
const $ = s => document.querySelector(s);
const esc = s => String(s == null ? '' : s).replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
const idq = s => esc(s).replace(/'/g, "\\'");
const ERG = { interesse: 'Interested', nein: 'No', nicht_erreicht: 'Not reached', spaeter: 'Later' };
const SPRACHE = () => (Z && Z.texte && Z.texte.sprache) || 'de-DE';

async function lade() { try { const r = await fetch('/api/zustand', { cache: 'no-store' }); Z = await r.json(); render(); } catch (e) { } }
function sse() { const es = new EventSource('/api/ereignisse'); es.onmessage = () => lade(); es.onerror = () => { es.close(); setTimeout(sse, 2000); }; }
async function post(p, b) { try { await fetch('/api/' + p, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(b || {}) }); } catch (e) { } await lade(); }
document.addEventListener('visibilitychange', () => { if (!document.hidden) lade(); });
setInterval(() => { if (!document.hidden) lade(); }, 3000);
setInterval(() => { const t = $('#timer'); if (t && Z && Z.anruf) t.textContent = dauer(Z.anruf.zeit_start); }, 1000);

function startAnruf(id) {
  const b = JSON.stringify({ id: id, modus: Z.modus });
  try { navigator.sendBeacon('/api/start', new Blob([b], { type: 'application/json' })); } catch (e) { fetch('/api/start', { method: 'POST', body: b }); }
  setTimeout(lade, 700);
  return true;
}
function dauer(iso) { if (!iso) return ''; const s = Math.max(0, Math.round((Date.now() - new Date(iso).getTime()) / 1000)); return Math.floor(s / 60) + ':' + ('0' + (s % 60)).slice(-2); }
function datumLang() { return new Date().toLocaleDateString(SPRACHE(), { weekday: 'long', day: 'numeric', month: 'long' }); }
function zeitKurz(z) { return z ? new Date(z.replace(' ', 'T')).toLocaleString(SPRACHE(), { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' }) : ''; }  // "2026-12-07 10:12" -> "Dec 7, 10:12 AM"
function offeneLeads() { const L = Z.liste || {}; return [].concat(L.wiedervorlage || [], L.nochmal || [], L.neu || []); }
function heuteSatz() {
  const e = (Z.liste && Z.liste.erledigt) || [];
  if (!e.length) return 'No calls yet today';
  const erreicht = e.filter(l => l.letzter && l.letzter.ergebnis !== 'nicht_erreicht').length;
  const interesse = e.filter(l => l.letzter && l.letzter.ergebnis === 'interesse').length;
  return 'Today ' + e.length + (e.length === 1 ? ' call, ' : ' calls, ') + erreicht + ' reached, ' + interesse + ' interested';
}

/* ---------- Building blocks ---------- */
function leadMeta(l) { return [l.branche, l.ort].filter(Boolean).map(esc).join(' · '); }
function ergMarke(e) { return '<span class="erg ' + esc(e || '') + '"></span>' + esc(ERG[e] || e || ''); }
function anlass(l) { return l.grund && l.grund !== 'Neu' ? '<span class="marker">' + esc(l.grund) + '</span>' : ''; }
function zuletzt(l) { return l.letzter ? 'Last ' + zeitKurz(l.letzter.zeit) + ': ' + esc(ERG[l.letzter.ergebnis] || l.letzter.ergebnis) + (l.letzter.diktat ? ' · “' + esc(l.letzter.diktat) + '”' : '') : ''; }
/* Expander that keeps its open/closed state across redraws */
const auf = {};
function det(id, titel, inhalt) {
  return '<details id="' + id + '"' + (auf[id] ? ' open' : '') + ' ontoggle="auf[this.id]=this.open"><summary>' + titel + '</summary>' + inhalt + '</details>';
}
function ergebnisRaster() {
  return '<div class="ausgang">' + [['interesse', 'wants to know more'], ['spaeter', 'call again'], ['nein', 'no need'], ['nicht_erreicht', 'nobody picked up']].map(([k, t]) =>
    '<button class="btn" onclick="post(\'ergebnis\',{ergebnis:\'' + k + '\'})"><span class="erg ' + k + '"></span>' + ERG[k] + '<small>' + t + '</small></button>').join('') + '</div>';
}
function waVorlage(n) {
  const v = Z.texte.whatsapp_vorlage || ''; if (!v) return '';
  const p = (n.von || '').split(',')[0].trim();
  const gruss = /^(Mr|Mrs|Ms|Dr)\.? /.test(p) ? 'Hi ' + p : 'Hi';
  return v.replace('{gruss}', gruss);
}
function nachfassenKarte(n) {
  const vorlage = !n.entwurf && !n.laeuft;
  const text = n.entwurf || (vorlage ? waVorlage(n) : '');
  const wa = 'https://wa.me/' + n.nummer.replace(/\D/g, '') + (text ? '?text=' + encodeURIComponent(text) : '');
  let s = '<div class="nf"><div class="zn">WhatsApp to ' + esc(n.name) + '</div><div class="mut klein">' + esc(n.von) + ' · ' + esc(n.nummer) + '</div>';
  if (text) s += det('nf-' + n.anruf_id, 'Show text', '<div class="wa-text">' + esc(text) + '</div>' + (vorlage ? '<p class="mut klein">' + esc(Z.texte.whatsapp_vorlage_hinweis || 'Template') + '</p>' : ''));
  else s += '<p class="mut klein">' + (n.laeuft ? 'The text is being written …' : 'No draft. Write the text yourself.') + '</p>';
  return s + '<div class="paar"><a class="btn haupt" href="' + wa + '">Open WhatsApp</a><button class="btn" onclick="post(\'whatsapp_gesendet\',{anruf_id:\'' + n.anruf_id + '\'})">Mark as sent</button></div></div>';
}
function erledigtZeilen() {
  const e = (Z.liste && Z.liste.erledigt) || [];
  return e.map(l => '<div class="z"><span class="nr">' + esc(l.letzter ? l.letzter.zeit.slice(11) : '') + '</span><div class="zm"><div class="zn">' + esc(l.name) + '</div><div class="mut klein">' + ergMarke((l.letzter || {}).ergebnis) + (l.letzter && l.letzter.diktat ? ' · ' + esc(l.letzter.diktat) : '') + '</div></div></div>').join('');
}

/* ---------- Phone ---------- */
function hListe() {
  const L = Z.liste || {}, nf = L.nachfassen || [], alle = offeneLeads(), erl = L.erledigt || []; let s = '';
  if (Z.meldung) s += '<p class="meld">' + esc(Z.meldung) + '</p>';
  s += '<p class="mut klein">' + heuteSatz() + '</p>';
  if (!erl.length && Z.texte.zeiten_hinweis) s += '<p class="mut klein">' + esc(Z.texte.zeiten_hinweis) + '</p>';
  if (nf.length) s += '<h2>Still to send</h2>' + nf.map(nachfassenKarte).join('');
  if (!alle.length) s += '<p class="leer">The list is empty for today.</p>';
  else {
    const l = alle[0], n = [anlass(l), esc(l.notiz), zuletzt(l)].filter(Boolean);
    s += '<h2>Up next</h2><div class="name">' + esc(l.name) + '</div><div class="mut">' + leadMeta(l) + '</div>' + (n.length ? '<div class="klein notizen">' + n.join('<br>') + '</div>' : '');
    /* If a WhatsApp is still waiting, it comes first: then the call button is outline only */
    s += '<a class="btn ' + (nf.length ? '' : 'haupt ') + 'voll tel" href="tel:' + esc(l.tel) + '" onclick="return startAnruf(\'' + idq(l.id) + '\')">Call ' + esc(l.tel_anzeige) + '</a>';
    s += '<div class="neben"><button class="leise" onclick="post(\'ueberspringen\',{id:\'' + idq(l.id) + '\'})">Skip today</button></div>';
    s += '<div class="chips modus"><span class="chip' + (Z.modus === 'diktat' ? ' an' : '') + '" onclick="post(\'modus\',{modus:\'diktat\'})">Dictate after</span><span class="chip' + (Z.modus === 'ansage' ? ' an' : '') + '" onclick="post(\'modus\',{modus:\'ansage\'})">Record with notice</span></div>';
    if (Z.modus === 'ansage') s += '<p class="mut klein">' + esc(Z.texte.ansage_hinweis || '') + '</p>';
    if (alle.length > 1) s += '<h2>After that</h2>' + alle.slice(1).map((x, i) => '<div class="z"><span class="nr">' + (i + 2) + '</span><div class="zm"><div class="zn">' + esc(x.name) + '</div><div class="mut klein">' + esc(x.ort || x.branche) + (anlass(x) ? ' · ' + anlass(x) : '') + '</div></div><a class="tel-nr" href="tel:' + esc(x.tel) + '" onclick="return startAnruf(\'' + idq(x.id) + '\')">' + esc(x.tel_anzeige) + '</a></div>').join('');
  }
  if (L.uebersprungen) s += '<p class="mut klein" style="margin-top:14px">' + L.uebersprungen + ' skipped today · <a href="#" onclick="post(\'ueberspringen_zurueck\');return false">bring back</a></p>';
  if (erl.length) s += det('erledigt', 'Done today (' + erl.length + ')', erledigtZeilen());
  return s;
}
function hKopf(l) {
  const n = [esc(l.notiz), l.ansprechpartner ? 'Contact: ' + esc(l.ansprechpartner) : '', zuletzt(l)].filter(Boolean);
  return '<div class="name">' + esc(l.name) + '</div><div class="mut">' + leadMeta(l) + '</div>' + (n.length ? '<div class="klein notizen">' + n.join('<br>') + '</div>' : '');
}
function hAnruf() {
  const l = Z.aktiv, a = Z.anruf;
  let s = '<h2>' + (a && a.einwilligung_aufnahme ? '<span class="punkt"></span> Recording' : 'On the call') + ' · <span id="timer">' + dauer(a && a.zeit_start) + '</span></h2>' + hKopf(l);
  s += '<h2>How did it go?</h2>' + ergebnisRaster();
  s += '<h2>Heard an objection?</h2><div class="chips">' + (Z.karten || []).map(k => '<span class="chip' + (a && a.einwaende.includes(k.id) ? ' an' : '') + '" onclick="this.classList.toggle(\'an\');post(\'einwand\',{karte:\'' + k.id + '\'})">' + esc(k.titel) + '</span>').join('') + '</div>';
  return s + '<div class="neben"><button class="leise" onclick="if(confirm(\'Discard this call? It is only logged as cancelled.\'))post(\'abbrechen\')">Wrong number, cancel call</button></div>';
}
function hAnsage() {
  return '<h2>Read the notice · ' + esc(Z.aktiv ? Z.aktiv.name : '') + '</h2><div class="ansage">' + esc(Z.texte.ansage || '') + '</div>' +
    '<button class="btn haupt voll" onclick="post(\'ja_erhalten\')">Got a yes, start recording</button><button class="btn voll" onclick="post(\'ohne_aufnahme\')">No yes, continue without recording</button>' +
    '<p class="mut klein" style="margin-top:14px">' + esc(Z.texte.ansage_hinweis || '') + '</p><div class="neben"><button class="leise" onclick="post(\'abbrechen\')">Cancel</button></div>';
}
function hDiktat() {
  const l = Z.aktiv, a = Z.anruf || {};
  return '<h2>Dictation · ' + esc(l ? l.name : '') + ' · ' + ergMarke(a.ergebnis) + '</h2><div class="name">Speak into the Mac mic now</div><p class="mut" style="margin-top:8px">' + esc(Z.texte.diktat_tipp || '') + '</p>' +
    '<div class="pegel"><i id="pg"></i></div><div class="tx" id="tx">' + esc(Z.transkript || '…') + '</div>' +
    '<button class="btn haupt voll" onclick="post(\'diktat_stopp\')">Done</button>' +
    '<p class="mut klein" style="margin-top:10px">Stops by itself after ' + (Z.texte.stille_sekunden || 4) + ' seconds of silence. Mic: <span id="mk">' + esc(Z.mikro) + '</span></p>' +
    '<div class="neben"><button class="leise" onclick="post(\'diktat_nochmal\')">Start over</button><button class="leise" onclick="post(\'diktat_ueberspringen\')">Continue without dictation</button></div>';
}
/* Review: up front only what belongs to this result. The rest sits under "More details",
   but stays in the form so speichern() always finds the same fields. */
function hPruefen() {
  const l = Z.aktiv, a = Z.anruf || {}, erg = a.ergebnis || '';
  const chips = (name, arr, multi) => '<div class="chips" data-f="' + name + '" data-multi="' + (multi ? 1 : 0) + '">' + arr.map(([v, t]) => '<span class="chip" data-v="' + esc(v) + '">' + esc(t) + '</span>').join('') + '</div>';
  const h = new Date(); const d = n => { const x = new Date(h.getTime() + n * 86400000); return x.toISOString().slice(0, 10); };
  const B = {
    grund: '<h2>Why not reached?</h2>' + chips('grund', [['keiner_ran', 'No answer'], ['besetzt', 'Busy'], ['mailbox', 'Voicemail'], ['nummer_falsch', 'Wrong number'], ['geschlossen', 'Closed?']], false),
    wer: '<h2>Who picked up?</h2>' + chips('rolle', [['Owner', 'Owner'], ['Manager', 'Manager'], ['Staff', 'Staff'], ['unbekannt', 'Unknown']], false),
    wa: '<h2>WhatsApp allowed?</h2>' + chips('wa', [['ok', 'Yes, got a number'], ['nein', 'No, or not asked'], ['optout', 'Wants no messages']], false) +
      '<div id="wablock" style="display:none"><input type="tel" id="wanr" placeholder="WhatsApp number" value="' + (l && l.tel ? esc(l.tel) : '') + '"><p class="mut klein">The permission is saved with time and name.</p></div>',
    wv: '<h2>When to call again?</h2>' + chips('wv', [['', 'Never'], [d(1), 'Tomorrow'], [d(3), 'In 3 days'], [d(7), 'Next week'], [d(14), 'In 2 weeks']], false) + '<input type="date" id="wvdat" aria-label="Other date">',
    einw: '<h2>Objections heard</h2>' + chips('einwaende', (Z.karten || []).map(k => [k.id, k.titel]), true),
  };
  const titel = { wer: 'Role', wa: 'WhatsApp', wv: 'Follow-up', einw: 'Objections' };
  const vorn = { spaeter: ['wv'], nicht_erreicht: ['grund'] }[erg] || ['wa'];
  const mehr = (erg === 'nicht_erreicht' ? ['wv'] : ['wer', 'wa', 'wv', 'einw']).filter(k => !vorn.includes(k));
  let s = '<h2>Call note</h2><div class="name">' + esc(l ? l.name : '') + '</div><div style="margin-top:6px">' + ergMarke(erg) + '</div>';
  if (erg !== 'nicht_erreicht') {
    s += '<h2>Dictation</h2><textarea id="tx">' + esc(Z.transkript || '') + '</textarea><div class="neben"><button class="leise" onclick="post(\'diktat_nochmal\')">Dictate again</button></div>';
    if (Z.gespraech) s += '<p class="mut klein">Call recorded (' + Z.gespraech.split(' ').length + ' words), saved along with it.</p>';
    s += '<h2>Who did you talk to?</h2><input type="text" id="apname" placeholder="Name, if given" autocomplete="off">';
  }
  s += vorn.map(k => B[k]).join('') + '<button class="btn haupt voll" id="speichern" onclick="speichern()">Save</button>';
  s += '<details><summary>More details: ' + mehr.map(k => titel[k]).join(', ') + '</summary>' + mehr.map(k => B[k]).join('') + '</details>';
  return s + '<div class="neben"><button class="leise" onclick="if(confirm(\'Really discard?\'))post(\'abbrechen\')">Discard</button></div>';
}
function initForm() {
  document.querySelectorAll('.chips[data-f]').forEach(g => {
    const multi = g.dataset.multi === '1';
    g.querySelectorAll('.chip').forEach(c => c.onclick = () => {
      if (!multi) g.querySelectorAll('.chip').forEach(x => x.classList.remove('an'));
      c.classList.toggle('an');
      if (g.dataset.f === 'wa') { const b = $('#wablock'); if (b) b.style.display = (c.dataset.v === 'ok' && c.classList.contains('an')) ? 'block' : 'none'; }
      if (g.dataset.f === 'wv') { const i = $('#wvdat'); if (i) i.value = c.dataset.v; }
    });
  });
  const a = Z.anruf || {};
  (a.einwaende || []).forEach(id => { const c = document.querySelector('.chips[data-f=einwaende] .chip[data-v="' + id + '"]'); if (c) c.classList.add('an'); });
  if (a.ergebnis === 'spaeter') { const c = document.querySelector('.chips[data-f=wv] .chip:nth-child(2)'); if (c) c.click(); }
  const wvd = $('#wvdat'); if (wvd) wvd.onchange = () => { document.querySelectorAll('.chips[data-f=wv] .chip').forEach(x => x.classList.remove('an')); };
  const wn = document.querySelector('.chips[data-f=wa] .chip[data-v=nein]'); if (wn) wn.classList.add('an');
  const ru = document.querySelector('.chips[data-f=rolle] .chip[data-v=unbekannt]'); if (ru) ru.classList.add('an');
}
function wert(f) { const c = document.querySelector('.chips[data-f=' + f + '] .chip.an'); return c ? c.dataset.v : ''; }
function werte(f) { return Array.from(document.querySelectorAll('.chips[data-f=' + f + '] .chip.an')).map(c => c.dataset.v); }
async function speichern() {
  const a = Z.anruf || {}; const tx = $('#tx'); const name = $('#apname');
  const rolle = wert('rolle'); const ap = (rolle && rolle !== 'unbekannt' ? rolle : '') + (name && name.value.trim() ? (rolle && rolle !== 'unbekannt' ? ', ' : '') + name.value.trim() : '');
  const wa = wert('wa'); const wanr = $('#wanr');
  if (wa === 'ok' && (!wanr || wanr.value.replace(/\D/g, '').length < 8)) { alert('WhatsApp number is missing.'); return; }
  const wvd = $('#wvdat');
  const b = { ergebnis: a.ergebnis, diktat: tx ? tx.value : '', ansprechpartner: ap, einwaende: werte('einwaende'), nicht_erreicht_grund: wert('grund'), wiedervorlage: wvd && wvd.value ? wvd.value : wert('wv'), whatsapp: { ok: wa === 'ok', opt_out: wa === 'optout', von: ap || 'unknown', nummer: wanr ? wanr.value : '' } };
  const btn = $('#speichern'); if (btn) { btn.textContent = 'Saving …'; btn.disabled = true; }
  await post('speichern', b);
}

/* ---------- Mac ---------- */
function schritte(ph) {
  const ix = { liste: 0, ansage: 1, aufnahme: 1, anruf: 1, diktat: 2, pruefen: 3 }[ph] || 0;
  return '<div class="schritte">' + ['Ready', 'Call', 'Dictation', 'Review'].map((x, i) => '<span' + (i === ix ? ' class="an"' : '') + '>' + x + '</span>').join('') + '</div>';
}
function angaben(l) {
  let s = ''; const feld = (k, v) => { if (v) s += '<div class="feld"><span>' + k + '</span><div>' + v + '</div></div>'; };
  feld('Reason', anlass(l));
  feld('Last call', zuletzt(l).replace(/^Last /, ''));
  feld('Contact', esc(l.ansprechpartner));
  feld('Note', esc(l.notiz));
  feld('Heads-up', (l.hinweise || []).map(esc).join('<br>'));
  feld('Industry', esc(l.branche));
  feld('City', esc(l.ort));
  feld('Website', l.website ? '<a href="' + esc(/^https?:/.test(l.website) ? l.website : 'http://' + l.website) + '" target="_blank" rel="noopener">' + esc(l.website.replace(/^https?:\/\/(www\.)?/, '').replace(/\/$/, '')) + '</a>' : '');
  feld('About', esc(l.info_text));
  return s;
}
function leitfadenHtml() {
  const lf = Z.texte.leitfaden || []; if (!lf.length) return '';
  return (Z.texte.ziel ? '<p class="ziel"><span class="marker">' + esc(Z.texte.ziel) + '</span></p>' : '') + '<ol class="leitfaden">' + lf.map(x => '<li><div class="st">' + esc(x.schritt) + '</div><div class="sz">' + esc(x.satz) + '</div>' + (x.tipp ? '<div class="tp mut">' + esc(x.tipp) + '</div>' : '') + '</li>').join('') + '</ol>';
}
/* Live values (timer, level, transcript) are empty here and filled by liveTeile(),
   otherwise the sheet would redraw on every word and a click could get lost. */
function mPhase(ph, l, a) {
  if (ph === 'liste') return '<p class="dran">Tap “Call” on your phone. This page switches over then.</p><div class="neben"><button class="leise" onclick="post(\'ueberspringen\',{id:\'' + idq(l.id) + '\'})">Skip today</button></div>';
  if (ph === 'ansage') return '<h2>Read the notice</h2><div class="ansage">' + esc(Z.texte.ansage || '') + '</div>';
  if (ph === 'aufnahme') return '<h2><span class="punkt"></span> Recording · <span id="timer"></span></h2><div class="pegel"><i id="pg"></i></div><div class="tx" id="tx"></div><p class="mut klein">Mic: <span id="mk"></span></p>';
  if (ph === 'anruf') return '<h2>On the call · <span id="timer"></span></h2><p class="mut">After you hang up, tap the result on your phone.</p>';
  if (ph === 'diktat') return '<h2>Dictation · ' + ergMarke(a.ergebnis) + '</h2><div class="gross">Speak now</div><p class="mut">' + esc(Z.texte.diktat_tipp || '') + '</p><div class="pegel"><i id="pg"></i></div><div class="tx" id="tx"></div>' +
    '<button class="btn haupt" onclick="post(\'diktat_stopp\')">Done</button><p class="mut klein" style="margin-top:10px">Stops by itself after ' + (Z.texte.stille_sekunden || 4) + ' seconds of silence. Mic: <span id="mk"></span></p><div class="neben"><button class="leise" onclick="post(\'diktat_nochmal\')">Start over</button></div>';
  return '<h2>Dictation · ' + ergMarke(a.ergebnis) + '</h2><div class="tx">' + esc(Z.transkript || 'No dictation.') + '</div>' + (Z.gespraech ? '<p class="mut klein">Call recorded (' + Z.gespraech.split(' ').length + ' words).</p>' : '') + '<p class="dran">Now review and save on your phone.</p>';
}
function mJetzt() {
  const ph = Z.phase, l = Z.aktiv || offeneLeads()[0], a = Z.anruf || {};
  const kopf = '<div class="kopfz"><h2>' + (ph === 'liste' ? 'Call next' : 'Call note') + '</h2>' + schritte(ph) + '</div>';
  if (!l) return kopf + '<p class="leer">The list is empty for today.</p>';
  const s = kopf + '<div class="name">' + esc(l.name) + '</div><div class="meta">' + leadMeta(l) + '</div><div class="tel-nr">' + esc(l.tel_anzeige) + '</div>';
  if (ph === 'liste') return s + angaben(l) + mPhase(ph, l, a) + det('leitfaden', 'Call script', leitfadenHtml());
  return s + mPhase(ph, l, a) + (ph === 'anruf' ? leitfadenHtml() : '') + det('angaben', 'About the business', angaben(l));
}
/* Tapping an objection: during a call it is marked as heard (and shows the answer), otherwise it only opens the answer */
let offeneKarte = null;
function karteKlick(id) {
  if (Z.anruf) { offeneKarte = null; return post('einwand', { karte: id }); }
  offeneKarte = offeneKarte === id ? null : id; render();
}
function kartenHtml(a) {
  return (Z.karten || []).map(k => {
    const an = !!(a && a.einwaende && a.einwaende.includes(k.id)), offen = an || offeneKarte === k.id;
    return '<div class="karte' + (an ? ' an' : '') + '"><button class="kt" aria-expanded="' + offen + '" onclick="karteKlick(\'' + k.id + '\')">' + (a ? '<span class="box"></span>' : '') + esc(k.titel) + '</button>' +
      (offen ? '<div class="ka">' + esc(k.antwort || 'No answer yet.') + '</div>' + (k.hinweis ? '<div class="kh"><span class="marker">' + esc(k.hinweis) + '</span></div>' : '') : '') + '</div>';
  }).join('');
}
function mNaechste() {
  const L = Z.liste || {}, alle = offeneLeads(), nf = L.nachfassen || [], erl = L.erledigt || [];
  const rest = Z.aktiv ? alle.filter(x => x.id !== Z.aktiv.id) : alle.slice(1);
  let s = '<h2>Next on the list</h2>';
  if (!rest.length) s += '<p class="mut">Nobody else on the list today.</p>';
  else s += rest.slice(0, 7).map((l, i) => '<div class="z"><span class="nr">' + (i + 2) + '</span><span class="zn">' + esc(l.name) + '</span><span class="zb mut klein">' + esc(l.ort || l.branche) + (anlass(l) ? ' · ' + anlass(l) : '') + '</span><span class="tel-nr">' + esc(l.tel_anzeige) + '</span></div>').join('') + (rest.length > 7 ? '<p class="mut klein" style="margin-top:10px">and ' + (rest.length - 7) + ' more</p>' : '');
  if (nf.length) s += det('nachfassen', 'WhatsApp still to send (' + nf.length + ')', nf.map(n => '<div class="z"><span class="zn">' + esc(n.name) + '</span><span class="zb mut klein">' + esc(n.von) + ' · ' + esc(n.nummer) + (n.laeuft ? ' · text being written' : '') + '</span></div>').join('') + '<p class="mut klein" style="margin-top:10px">Messages are sent from the phone.</p>');
  if (erl.length) s += det('erledigt', 'Done today (' + erl.length + ')', erledigtZeilen());
  return s;
}

/* ---------- Render ---------- */
const gezeichnet = {};
function setz(sel, html) { if (gezeichnet[sel] !== html) { gezeichnet[sel] = html; $(sel).innerHTML = html; } }
function liveTeile() {
  const t = $('#tx'); if (t && t.tagName !== 'TEXTAREA') t.textContent = Z.transkript || '…';
  const m = $('#mk'); if (m) m.textContent = Z.mikro;
  const pg = $('#pg'); if (pg) { const p = Math.max(0, Math.min(100, (Z.pegel + 60) * 100 / 55)); pg.style.width = p + '%'; }
  const ti = $('#timer'); if (ti && Z.anruf) ti.textContent = dauer(Z.anruf.zeit_start);
}
function render() {
  if (!Z) return;
  const ph = Z.phase, id = Z.anruf ? Z.anruf.id : null;
  const neu = gez.phase !== ph || gez.id !== id;
  const live = ph === 'diktat' || ph === 'aufnahme' || ph === 'anruf';
  document.body.dataset.phase = ph;
  if (MODE === 'handy') {
    const app = $('#app');
    $('#kopfstatus').innerHTML = (Z.hoerer_laeuft ? '<span class="punkt"></span> Mic on · ' : '') + esc(Z.zeit);
    if (ph === 'pruefen') { if (neu) { app.innerHTML = hPruefen(); initForm(); window.scrollTo(0, 0); } }
    else if (live) { if (neu || (ph === 'anruf' && Z.v !== gez.v)) app.innerHTML = ph === 'diktat' ? hDiktat() : hAnruf(); liveTeile(); }
    else if (neu || Z.v !== gez.v) { app.innerHTML = ph === 'liste' ? hListe() : hAnsage(); if (neu) window.scrollTo(0, 0); }
  } else {
    const nf = ((Z.liste || {}).nachfassen || []).length;
    $('#datum').textContent = datumLang();
    $('#zeit').textContent = Z.zeit;
    $('#st-mikro').hidden = !Z.hoerer_laeuft;
    $('#stats').textContent = heuteSatz() + (nf ? ' · ' + nf + ' WhatsApp to send' : '');
    setz('#jetzt', mJetzt()); setz('#karten', kartenHtml(live || ph === 'ansage' ? Z.anruf : null)); setz('#naechste', mNaechste());
    const me = $('#meldung'); me.textContent = Z.meldung || ''; me.hidden = !Z.meldung;
    if (Z.url_handy) $('#url').textContent = Z.url_handy;
    liveTeile();
  }
  gez = { phase: ph, id: id, v: Z.v };
}
lade(); sse();

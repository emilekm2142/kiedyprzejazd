'use strict';

// Ile przed/po przejeździe pociągu rogatki są opuszczone (szacunek).
const CLOSE_BEFORE = 150; // s
const OPEN_AFTER = 30;    // s
const MERGE_GAP = 45;     // s - krótsze przerwy łączymy w jedno zamknięcie
const SOON = 5 * 60;      // s - "zaraz się zamknie"
const PAGE = 20;

const TZ = 'Europe/Warsaw';
const $ = (id) => document.getElementById(id);

const partsFmt = new Intl.DateTimeFormat('en-US', {
  timeZone: TZ, hourCycle: 'h23', year: 'numeric', month: '2-digit', day: '2-digit',
  hour: '2-digit', minute: '2-digit', second: '2-digit',
});
const hmFmt = new Intl.DateTimeFormat('pl-PL', { timeZone: TZ, hour: '2-digit', minute: '2-digit' });
const dayFmt = new Intl.DateTimeFormat('pl-PL', { timeZone: TZ, weekday: 'long', day: 'numeric', month: 'long' });

function warsawParts(ms) {
  const o = {};
  for (const p of partsFmt.formatToParts(new Date(ms))) o[p.type] = +p.value;
  return o;
}
function tzOffset(ms) {
  const p = warsawParts(ms);
  return Date.UTC(p.year, p.month - 1, p.day, p.hour, p.minute, p.second) - Math.floor(ms / 1000) * 1000;
}
// GTFS: dzień YYYYMMDD + sekundy od północy czasu lokalnego (mogą przekraczać 24h)
function toEpoch(ymd, sec) {
  const y = +ymd.slice(0, 4), m = +ymd.slice(4, 6), d = +ymd.slice(6, 8);
  const guess = Date.UTC(y, m - 1, d, 12) - 12 * 3600e3 + sec * 1000;
  let t = guess - tzOffset(guess);
  const off2 = tzOffset(t);
  if (guess - off2 !== t) t = guess - off2;
  return t;
}
function dayKey(ms) {
  const p = warsawParts(ms);
  return p.year * 10000 + p.month * 100 + p.day;
}
const hm = (ms) => hmFmt.format(new Date(ms));

function inText(sec) {
  if (sec < 60) return 'za chwilę';
  const m = Math.round(sec / 60);
  if (m < 60) return `za ${m} min`;
  const h = Math.floor(m / 60), r = m % 60;
  return r ? `za ${h} h ${r} min` : `za ${h} h`;
}

function trainLabel(p) {
  const op = p.op === 'KW' ? 'KW' : p.op === 'PR' ? 'Polregio' : p.op === 'IC' ? (p.cat.includes('EC') ? 'EC' : p.cat === 'EIC' ? 'EIC' : 'IC') : p.op;
  return `${op} ${p.no.split('/')[0]}${p.name ? ' ' + p.name : ''}`;
}

let data = null;
let windows = [];  // {start, end, trains:[{at, p}]}
let shown = PAGE;
let builtDay = 0;
let ci = 0;        // indeks wybranego przejazdu w data.crossings
const STORE = 'przejazd';

const store = {
  get(k) { try { return localStorage.getItem(k); } catch { return null; } },
  set(k, v) { try { localStorage.setItem(k, v); } catch { /* tryb prywatny */ } },
};

function build() {
  const events = [];
  builtDay = dayKey(Date.now());
  const from = toEpoch(String(builtDay), 0) - 3600e3; // od początku dzisiejszego dnia
  for (const p of data.passes) {
    const t = p.t[ci];
    if (t == null) continue;
    for (const i of p.d) {
      const at = toEpoch(data.days[i], t);
      if (at >= from) events.push({ at, p });
    }
  }
  events.sort((a, b) => a.at - b.at);
  windows = [];
  for (const e of events) {
    const s = e.at - CLOSE_BEFORE * 1000, en = e.at + OPEN_AFTER * 1000;
    const last = windows[windows.length - 1];
    if (last && s <= last.end + MERGE_GAP * 1000) {
      last.end = Math.max(last.end, en);
      last.trains.push(e);
    } else {
      windows.push({ start: s, end: en, trains: [e] });
    }
  }
}

function render() {
  if (!data) return;
  const now = Date.now();
  const cur = windows.find((w) => w.start <= now && now < w.end);
  const upcoming = windows.filter((w) => w.end > now);
  const next = windows.find((w) => w.start > now);

  // Duży kafel TAK/NIE
  const st = $('status');
  st.classList.remove('open', 'closed', 'soon');
  if (cur) {
    st.classList.add('closed');
    $('answer').textContent = 'TAK';
    $('when').textContent = `otworzy się ok. ${hm(cur.end)} · ${inText((cur.end - now) / 1000)}`;
  } else if (next) {
    const sec = (next.start - now) / 1000;
    st.classList.add(sec <= SOON ? 'soon' : 'open');
    $('answer').textContent = 'NIE';
    $('when').textContent = `zamknie się ok. ${hm(next.start)} · ${inText(sec)}`;
  } else {
    st.classList.add('open');
    $('answer').textContent = 'NIE';
    $('when').textContent = 'brak danych o kolejnych pociągach';
  }

  // Kafelki
  const tile = cur ? windows[windows.indexOf(cur) + 1] : next;
  $('next-label').textContent = cur ? 'kolejne zamknięcie' : 'następne zamknięcie';
  $('next-time').textContent = tile ? hm(tile.start) : '--:--';
  $('next-train').textContent = tile ? trainLabel(tile.trains[0].p) + (tile.trains.length > 1 ? ` +${tile.trains.length - 1}` : '') : '';

  const today = dayKey(now);
  const todays = windows.flatMap((w) => w.trains).filter((e) => dayKey(e.at) === today);
  const left = todays.filter((e) => e.at > now).length;
  $('today-count').textContent = todays.length || '–';
  $('today-left').textContent = todays.length ? `jeszcze ${left}` : '';

  // Lista
  const list = $('list');
  const frag = document.createDocumentFragment();
  let lastDay = null;
  const tomorrow = dayKey(now + 864e5);
  for (const w of upcoming.slice(0, shown)) {
    const dk = dayKey(w.start);
    if (dk !== lastDay) {
      lastDay = dk;
      const li = document.createElement('li');
      li.className = 'day';
      li.textContent = dk === today ? 'dziś' : dk === tomorrow ? 'jutro · ' + dayFmt.format(new Date(w.start)) : dayFmt.format(new Date(w.start));
      frag.appendChild(li);
    }
    const li = document.createElement('li');
    li.className = 'item' + (w === cur ? ' now' : '');
    const mins = Math.max(1, Math.round((w.end - w.start) / 60000));
    li.innerHTML = `
      <div class="time">${hm(w.start)}<small>do ${hm(w.end)} · ${mins} min</small></div>
      <div class="trains"></div>
      <div class="in">${w === cur ? 'teraz' : inText((w.start - now) / 1000)}</div>`;
    const tr = li.querySelector('.trains');
    for (const e of w.trains) {
      const a = document.createElement('span');
      a.textContent = trainLabel(e.p);
      const b = document.createElement('span');
      b.className = 'dim';
      b.textContent = `${e.p.w ? '←' : '→'} ${e.p.to} · ${hm(e.at)}`;
      tr.append(a, b);
    }
    frag.appendChild(li);
  }
  list.replaceChildren(frag);
  $('more').hidden = upcoming.length <= shown;
}

async function load() {
  try {
    const res = await fetch('data/schedule.json', { cache: 'no-cache' });
    data = await res.json();
  } catch (e) {
    $('when').textContent = 'nie udało się wczytać rozkładu';
    return;
  }
  const last = data.days[data.days.length - 1];
  $('source').textContent = `Rozkład ważny do ${last.slice(6)}.${last.slice(4, 6)}.${last.slice(0, 4)} · źródło: ${data.source}`;
  setupPicker();
}

const LINES = { 3: 'Linia 3 · Poznań – Zbąszynek', 357: 'Linia 357 · Luboń – Wolsztyn' };

function showCrossing() {
  const c = data.crossings[ci];
  $('place').textContent = c.place;
  $('sub').textContent = `${c.street} · linia ${c.line} · km ${c.km}`;
  document.title = `Przejazd ${c.place}, ${c.street}`;
  store.set(STORE + '.place', c.place);
  store.set(STORE + '.sub', $('sub').textContent);
}

function setupPicker() {
  const sel = $('crossing');
  const groups = {};
  data.crossings.forEach((c, i) => {
    if (!groups[c.line]) {
      groups[c.line] = document.createElement('optgroup');
      groups[c.line].label = LINES[c.line] || `Linia ${c.line}`;
      sel.appendChild(groups[c.line]);
    }
    groups[c.line].appendChild(new Option(`${c.place} — ${c.street}`, c.id));
  });
  const saved = data.crossings.findIndex((c) => c.id === store.get(STORE));
  ci = saved >= 0 ? saved : 0;
  sel.value = data.crossings[ci].id;
  sel.addEventListener('change', () => {
    ci = Math.max(0, data.crossings.findIndex((c) => c.id === sel.value));
    store.set(STORE, data.crossings[ci].id);
    shown = PAGE;
    showCrossing();
    build();
    render();
    sel.blur();
  });
  showCrossing();
  build();
  render();
}

// Bez mignięcia domyślną nazwą, zanim wczyta się rozkład
if (store.get(STORE + '.place')) {
  $('place').textContent = store.get(STORE + '.place');
  $('sub').textContent = store.get(STORE + '.sub') || '';
}

$('more').addEventListener('click', () => { shown += PAGE; render(); });
setInterval(() => {
  // po północy przebuduj (wyrzuć wczorajsze okna), co sekundę odśwież widok
  if (data && dayKey(Date.now()) !== builtDay) build();
  render();
}, 1000);
document.addEventListener('visibilitychange', () => { if (!document.hidden) render(); });

load();

if ('serviceWorker' in navigator && location.protocol !== 'file:') {
  navigator.serviceWorker.register('sw.js').catch(() => {});
}

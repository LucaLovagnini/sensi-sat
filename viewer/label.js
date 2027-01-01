/**
 * The interpreter's tool for the accuracy assessment (M3). The interpreter is the person who
 * looks at the photographs. How to start it: docs/validation.md, section 12.
 *
 * The whole point of this exercise is that the judgement is INDEPENDENT of the map, so nothing
 * here reveals what the map claims. The sample file carries only a location; the map's own
 * answer sits in a separate file the scorer reads later. The points arrive shuffled, so the
 * strata are not labelled in blocks either: seeing thirty "new built" points in a row would
 * tell you what they were. Nor does it show what another reader answered: `reader` below.
 *
 * Two rules keep an answer with the square it is about (issue #7):
 *   - it counts only while both photographs of that square are on screen. Until then the last
 *     square's photographs are gone and the buttons do nothing;
 *   - whatever happens later (the step to the next square, the date of a photograph) belongs to
 *     one visit to one square, and does nothing once another visit has begun.
 *
 * The photographs come from IGN, the national mapping agency: its PNOA flights, one picture per
 * date, over WMS, a web service that draws the piece of map it is asked for.
 */

const WMS_HISTORIC = 'https://www.ign.es/wms/pnoa-historico';
const WMS_CURRENT = 'https://www.ign.es/wms-inspire/pnoa-ma';
const CHIP_M = 150;          // metres across the picture (the 30 m square is 20 % of it)
const CHIP_PX = 640;
/** How long both photographs must have been on screen before an answer counts. Nobody can look at
 *  two in less: a key pressed sooner was meant for the square before. */
const LOOK_MS = 500;
/** From the second answer to the next square, so that the answer is seen. */
const ADVANCE_MS = 180;

/**
 * The two dates judged, and where each one's imagery comes from.
 *
 * PNOA flies the Canaries about every three years — 2005, 2009, 2012, 2015, 2018,
 * 2021, 2024 — and any other year returns a blank white frame.
 *
 * The recent date deliberately does NOT use the historical service's `PNOA2024`
 * layer. Measured against the current national mosaic, every historical year lines
 * up to within a metre except that one, which sits **20 m east and 10 m north**,
 * detected at thirteen times the confidence of any other comparison. A systematic
 * shift of two whole cells would mean judging different ground in each image, so
 * the recent date is taken from the current mosaic, which agrees with all the
 * historical years.
 *
 * `info` is the layer that says when the picture at a place was taken. The mosaic is replaced
 * when new flights arrive, so "2024" is the name of the answer and not a fact about the
 * photograph: the date is asked for at each square and recorded beside the answer.
 */
const DATES = [
  {label: '2015', url: WMS_HISTORIC, layer: 'PNOA2015', info: 'PNOA2015'},
  {label: '2024', url: WMS_CURRENT, layer: 'OI.OrthoimageCoverage', info: 'OI.MosaicElement'},
];
const UNKNOWN = 'unknown';   // asked for the date, and got none. A record without any is older than the question

const state = {points: [], i: 0, labels: {}, island: '', store: '', reader: null, sample: null};
/** The visit to the square on screen: {id, lon, lat, shown, ready, taken, judged}. */
let visit = null;

const el = (id) => document.getElementById(id);

/* ------------------------------------------------------------------ the answers */

/**
 * Labels are stored per sample, not globally.
 *
 * 650 points is several sittings, so the work has to survive closing the tab — but
 * it must not survive the SAMPLE changing. Keying the store by a fingerprint of the
 * point ids means a redrawn sample starts clean instead of silently counting
 * answers that belong to points which no longer exist, which is exactly what
 * happened when the sampler was fixed mid-session: the progress bar read 5/12
 * while every point on screen was unanswered.
 *
 * And per reader, when the page is opened with one: a second person on the same computer
 * starts empty and never sees what the first answered.
 *
 * A file made for a second reader has a name for its sample, because its ids are only
 * numbers, the same ones in every such file.
 */
function storeName({points, reader, sample}) {
  if (sample) return `sensisat-m3-${sample}-${reader}`;
  const joined = points.map((p) => p.id).join(',');
  let h = 0;
  for (let i = 0; i < joined.length; i++) h = (Math.imul(31, h) + joined.charCodeAt(i)) | 0;
  return `sensisat-m3-${points.length}-${(h >>> 0).toString(36)}${reader ? `-${reader}` : ''}`;
}

const isComplete = (label) => Boolean(label && label['2015'] && label['2024']);
const isDone = (id) => isComplete(state.labels[id]);
const labelOf = (id) => state.labels[id] || (state.labels[id] = {});

/** The first point still needing an answer — where a returning interpreter belongs. */
function firstUnanswered() {
  const i = state.points.findIndex((p) => !isDone(p.id));
  return i === -1 ? state.points.length - 1 : i;
}

const notKept = () => {
  el('lost').textContent = 'This browser does not keep your answers. Download them before you close the page.';
};

function save() {
  try {
    localStorage.setItem(state.store, JSON.stringify(state.labels));
    el('lost').textContent = '';
  } catch { notKept(); }
}

/** What is kept under a name. A browser can refuse to keep anything: the page then starts empty
 *  and says so. Answers that are there and cannot be read stop it, or the next one writes over them. */
function keptAnswers(store) {
  let text = null;
  try { text = localStorage.getItem(store); } catch { notKept(); }
  return JSON.parse(text) ?? {};
}

/* --------------------------------------------------------------- the photographs */

function wms(place, date, request) {
  const lat = CHIP_M / 2 / 111_132, lon = CHIP_M / 2 / (111_320 * Math.cos(place.lat * Math.PI / 180));
  // WMS 1.3.0 with EPSG:4326 takes the bbox as lat,lon — getting this the usual
  // way round silently returns imagery of somewhere else entirely.
  const bbox = [place.lat - lat, place.lon - lon, place.lat + lat, place.lon + lon].join(',');
  return `${date.url}?service=WMS&version=1.3.0&${request}&styles=&crs=EPSG:4326&bbox=${bbox}`
       + `&width=${CHIP_PX}&height=${CHIP_PX}&format=image/jpeg`;
}
const photoUrl = (place, date) => wms(place, date, `request=GetMap&layers=${date.layer}`);
const dateUrl = (place, date) => wms(place, date, `request=GetFeatureInfo&layers=${date.info}&query_layers=${date.info}`
  + `&i=${CHIP_PX / 2}&j=${CHIP_PX / 2}&info_format=text/plain`);

/** Two frames: the browser has then drawn what was put on the page. None comes in a hidden tab. */
const drawn = () => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done)));
const pause = (ms) => new Promise((done) => setTimeout(done, ms));

async function showPhoto(mine, date) {
  const place = el(`photo${date.label}`);
  place.textContent = 'Loading…';
  const img = new Image();
  img.alt = `aerial photograph, ${date.label === '2015' ? '2015' : 'recent'}`;
  img.src = photoUrl(mine, date);
  try {
    await img.decode();
  } catch {
    if (mine !== visit) return;
    const again = document.createElement('button');
    again.textContent = 'Try again';
    again.onclick = () => showPhoto(mine, date);
    place.replaceChildren('This photograph did not load.', again);
    return;
  }
  if (mine !== visit) return;
  place.replaceChildren(img);
  await drawn();
  mine.shown.add(date.label);
  if (mine.shown.size < DATES.length) return;
  await pause(LOOK_MS);
  if (mine !== visit) return;
  mine.ready = true;
  refresh();
  // The next square's photographs, so that they are there when it comes.
  const next = state.points[state.i + 1];
  if (next) for (const d of DATES) new Image().src = photoUrl(next, d);
}

/**
 * When the photograph was taken, as IGN gives it for the middle of the square: a month for the
 * recent mosaic ("2024-03") and the year for 2015. No answer, or two different ones: unknown.
 */
async function askDate(mine, date) {
  let taken = UNKNOWN;
  try {
    const answer = await fetch(dateUrl(mine, date), {signal: AbortSignal.timeout(20_000)});
    const found = new Set([...(await answer.text()).matchAll(/^\s*fecha = '(\d{4}(?:-\d{2})?)'/gim)].map((m) => m[1]));
    if (answer.ok && found.size === 1) [taken] = found;
  } catch { /* unknown */ }
  mine.taken[date.label] = taken;
  // An answer given while the question was open. By its id: another square may be on screen now.
  // Only into an open place: a later visit may have answered again, and know the date.
  const imagery = state.labels[mine.id]?.imagery;
  if (mine.judged.has(date.label) && imagery[date.label] === UNKNOWN) {
    imagery[date.label] = taken;
    save();
  }
  if (mine === visit) refresh();
}

/* -------------------------------------------------------------- one square at a time */

let advance = 0;             // the timer of the step to the next square

function goTo(i) {
  clearTimeout(advance);
  state.i = Math.max(0, Math.min(i, state.points.length - 1));
  const p = state.points[state.i];
  visit = {...p, shown: new Set(), ready: false, taken: {}, judged: new Set()};
  el('note').value = state.labels[p.id]?.note || '';
  el('sub').textContent = `${state.island} · ${p.lat.toFixed(5)}, ${p.lon.toFixed(5)}${state.reader ? ` · reader ${state.reader}` : ''}`;
  refresh();
  for (const date of DATES) { showPhoto(visit, date); askDate(visit, date); }
}

/** Everything on the page but the photographs and the note. */
function refresh() {
  const label = state.labels[visit.id] || {};
  document.querySelectorAll('.answer').forEach((row) => {
    row.querySelectorAll('button').forEach((b) => {
      const on = label[row.dataset.year] === b.dataset.v;
      b.classList.toggle('on', on);
      b.setAttribute('aria-pressed', on);
      b.disabled = !visit.ready;
    });
  });
  for (const {label: year} of DATES) {
    const taken = visit.taken[year];
    el(`taken${year}`).textContent = !taken ? '' : taken === UNKNOWN ? 'date not known' : `photographed ${taken}`;
  }
  el('flag').innerHTML = flagFor(label);
  const done = state.points.filter((p) => isDone(p.id)).length, all = state.points.length;
  el('state').textContent = !visit.ready ? 'You can answer once both photographs are on screen.'
    : done === all ? `All ${all} squares have both answers. Download the answers.`
    : isComplete(label) ? 'You have answered this square. You can still change it.' : '';
  el('count').textContent = `${done} of ${all} done · square ${state.i + 1}`;
  el('fill').style.width = `${100 * done / all}%`;
}

/**
 * Some answers deserve a second look before moving on.
 *
 * "Built in 2015, not built in 2024" means a demolition, and that is rare: real
 * loss runs at 0.017-0.052 % a year, and the cadastre this is measuring is
 * growth-only by construction, so it can never report one. A genuine demolition is
 * therefore a real finding; an accidental one is a keystroke away, since `1` and
 * `W` sit next to each other.
 *
 * This shows a banner rather than a confirmation dialog, and the difference
 * matters. A dialog on one specific answer makes that answer more costly to give,
 * which would quietly push an interpreter away from recording demolitions — the
 * exact events we most want to hear about. The banner informs without charging a
 * price. Auto-advance is suspended for this pair alone, so the note is seen rather
 * than flashing past.
 */
function flagFor(label) {
  if (label['2015'] === 'built' && label['2024'] === 'not') {
    return 'You have answered that a building was there in 2015 and is <strong>gone now</strong>. '
         + 'That happens, but it is rare. If it is what you see, write a note and press Next. '
         + 'If it was a slip, answer again.';
  }
  return '';
}

function setAnswer(year, value) {
  if (!visit?.ready) return;
  clearTimeout(advance);
  const label = labelOf(visit.id);
  // Whether this point was already finished BEFORE this click. Correcting a past
  // answer must not move the page: going back to fix two dates on one point, only
  // to be thrown forward after the first click, loses the second correction.
  const wasComplete = isComplete(label);
  label[year] = value;
  // The date of the photograph that was judged. An answer from before this was recorded keeps none.
  visit.judged.add(year);
  label.imagery = {...label.imagery, [year]: visit.taken[year] ?? UNKNOWN};
  // When this point was first judged. Recorded so the published effort figure is a
  // measurement rather than the plan's estimate; the scorer ignores it entirely.
  label.t = label.t || Date.now();
  save();
  refresh();
  // Advance only when both dates are answered, so an accidental click does not
  // skip past a point that is still half judged — and never advance automatically
  // out of a flagged pair, so its banner is actually read.
  if (wasComplete || !isComplete(label) || flagFor(label)) return;
  const mine = visit;
  advance = setTimeout(() => { if (mine === visit) next(); }, ADVANCE_MS);
}

/**
 * Next moves by exactly one, in both directions, always.
 *
 * It used to skip forward over anything already judged, which is right while
 * labelling and wrong while reviewing: stepping back three points to fix them meant
 * the first correction catapulted you to the far end of the sample. Resuming a
 * sitting is a different intention from stepping, so it gets its own control —
 * `resume`, which is also what the tool does on load.
 */
const next = () => { if (state.i < state.points.length - 1) goTo(state.i + 1); };
const back = () => { if (state.i > 0) goTo(state.i - 1); };
const resume = () => goTo(firstUnanswered());

const KEY = {'1': ['2015', 'built'], '2': ['2015', 'not'], '3': ['2015', 'unsure'],
             'q': ['2024', 'built'], 'w': ['2024', 'not'], 'e': ['2024', 'unsure']};

function download() {
  const rows = state.points.map((p) => {
    const label = state.labels[p.id];
    return {
      id: p.id, lon: p.lon, lat: p.lat,
      label_2015: label?.['2015'] ?? null,
      label_2024: label?.['2024'] ?? null,
      // When each photograph was taken; "unknown" when IGN did not say, null when nobody asked.
      imagery_2015: label?.imagery?.['2015'] ?? null,
      imagery_2024: label?.imagery?.['2024'] ?? null,
      note: label?.note ?? null,
      t: label?.t ?? null,
    };
  });
  const blob = new Blob([JSON.stringify({island: state.island, labelled: new Date().toISOString(),
                                         interpreter: state.reader, sample: state.sample,
                                         interpreter_saw_the_map: false, labels: rows}, null, 1)],
                        {type: 'application/json'});
  const a = document.createElement('a');
  a.href = URL.createObjectURL(blob);
  a.download = state.reader ? `m3-labels-${state.reader}.json` : 'm3-labels.json';
  a.click();
}

/* ------------------------------------------------------------------------ the start */

/** The squares and the reader. A page made by `m3_recheck.py --reader` holds both (window.M3);
 *  otherwise they are in the address: ?sample=m3_demo loads the twelve-point trial. */
async function readSample() {
  const asked = new URLSearchParams(location.search);
  const reader = window.M3?.reader ?? asked.get('reader');
  if (reader !== null && !/^[\w-]{1,20}$/.test(reader)) throw new Error('the reader must be 1 to 20 letters, digits, - or _');
  if (window.M3) return {...window.M3, reader};
  const path = `../data/processed/${asked.get('sample') || 'm3'}/points.json`;
  const answer = await fetch(path);
  if (!answer.ok) throw new Error(`${path} was not found (${answer.status})`);
  return {...await answer.json(), reader, sample: null};
}

async function begin() {
  el('problem').hidden = true;
  try {
    const sample = await readSample();
    if (!sample.points?.length) throw new Error('the file holds no squares');
    const store = storeName(sample), labels = keptAnswers(store);
    Object.assign(state, {points: sample.points, island: sample.island, reader: sample.reader, sample: sample.sample, store, labels});
  } catch (error) {
    el('sub').textContent = '';
    el('problem-text').textContent = `The squares could not be loaded: ${error.message}. Your earlier answers are not touched.`;
    el('problem').hidden = false;
    return;
  }
  el('work').hidden = false;
  resume();                  // where the last sitting stopped
}

document.querySelectorAll('.answer button').forEach((b) => {
  b.onclick = () => setAnswer(b.closest('.answer').dataset.year, b.dataset.v);
});
el('again').onclick = begin;
el('back').onclick = back;
el('next').onclick = next;
el('resume').onclick = resume;
el('save').onclick = download;
// Each letter is kept as it is typed, for the square on screen, which then stays.
el('note').oninput = () => { clearTimeout(advance); labelOf(visit.id).note = el('note').value || undefined; save(); };
el('note').onfocus = () => clearTimeout(advance);

addEventListener('keydown', (e) => {
  // A key that is held down repeats itself, into the next square. Ctrl and Cmd are the browser's.
  if (!visit || e.repeat || e.ctrlKey || e.metaKey || e.altKey || e.target.tagName === 'INPUT') return;
  const k = KEY[e.key.toLowerCase()];
  if (k) { e.preventDefault(); setAnswer(k[0], k[1]); }
  else if (e.key === 'ArrowRight') next();
  else if (e.key === 'ArrowLeft') back();
  else if (e.key.toLowerCase() === 'r') resume();
});

begin();

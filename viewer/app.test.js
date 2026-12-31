/**
 * Source-level invariants of app.js.
 *
 * These read the file rather than run it, because app.js needs a browser: it builds
 * an OpenLayers map against a DOM and a WebGL context. That rules out asserting its
 * behaviour here — but several of its defects are visible in the text, and each one
 * below is a defect that actually happened.
 */
import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {textsOf} from './text.js';

const SRC = readFileSync(new URL('./app.js', import.meta.url), 'utf8');
/** The file with comments and template/quoted strings removed. */
const code = (source) => source
  .replace(/\/\*[\s\S]*?\*\//g, '')
  .replace(/^\s*\/\/.*$/gm, '');
const CODE = code(SRC);
/** The texts: as a visitor gets them, and as they are written. */
const T = textsOf('en');
const TEXTS = code(readFileSync(new URL('./text.en.js', import.meta.url), 'utf8'));

test('no import shadows a JavaScript built-in', () => {
  // This one cost real time. `import Map from 'ol/Map.js'` shadows the built-in Map
  // for the whole module, so `new Map()` silently constructs an OpenLayers map —
  // which then fails at the first `.has()` with "yE.has is not a function", in
  // minified code, nowhere near the import that caused it. The readout's file cache
  // was the first `new Map()` this file ever had, so the trap lay unsprung for
  // months.
  // Node's own globals, plus the browser constructors Node does not have. A
  // hand-written list alone would miss the next one nobody thought of.
  const builtins = [...Object.getOwnPropertyNames(globalThis),
                    'Image', 'Text', 'Range', 'Node', 'Element', 'Document', 'Window',
                    'Option', 'Audio', 'Selection', 'Location', 'History', 'Screen'];
  // Every name the import clause binds: `import X`, `import {A, B as C}` and
  // `import X, {A}` alike.
  for (const [, clause] of CODE.matchAll(/^import\s+([^'"]+?)\s+from\s/gm)) {
    for (const name of clause.replace(/[{}]/g, '').replace(/^\*\s+as\s+/, '').split(',')) {
      const local = name.includes(' as ') ? name.split(' as ')[1] : name;
      assert.ok(!builtins.includes(local.trim()),
                `app.js imports something as "${local.trim()}", shadowing the built-in`);
    }
  }
});

test('the encoding constants are imported, not restated', () => {
  // sensisat/encoding.py is the definition and count.js is its one JavaScript
  // mirror. A third copy here would drift in silence: the map keeps drawing and
  // every year is simply wrong.
  assert.ok(/import\s*\{[^}]*\bYEAR_OFFSET\b[^}]*\}\s*from\s*'\.\/count\.js'/s.test(CODE),
            'app.js must import YEAR_OFFSET from count.js');
  assert.ok(!/^const\s+(YEAR_OFFSET|UNDATED)\s*=/m.test(CODE),
            'app.js redefines an encoding constant that count.js already owns');
});

test('moving the slider does not re-read the raster', () => {
  // The viewer's central design property: the year is a threshold in a GPU style
  // expression over pixels already in memory, and the readout is a lookup in a
  // histogram already computed. The slider handler may restyle and re-render; it
  // must never call the things that fetch.
  const handler = CODE.slice(CODE.indexOf("el('year').oninput"));
  const body = handler.slice(0, handler.indexOf('\n  };'));
  for (const forbidden of ['updateScope', 'scheduleScope', 'showLayer', 'fetch']) {
    assert.ok(!body.includes(forbidden),
              `the slider handler calls ${forbidden}, which can issue a request`);
  }
});

test('the readout is recomputed when the map settles, not on every frame of a pan', () => {
  // `change:center` fires hundreds of times during a drag and would start a decode
  // for each. Only the view the user stops on is worth measuring.
  assert.ok(/map\.on\('moveend'/.test(CODE), 'nothing recomputes the readout on moveend');
  assert.ok(!/map\.on\('change:center'/.test(CODE));
  assert.ok(/setTimeout\(updateScope/.test(CODE), 'moveend is not debounced');
});

test('the dead statistics/layers.json fetch is gone', () => {
  // C2 moved those figures into index.json. It stayed on the critical path for a
  // while afterwards, ~10 KiB fetched on every cold load for no consumer at all.
  assert.ok(!CODE.includes('statistics/layers.json'));
  assert.ok(!/\bstate\.stats\b/.test(CODE));
});

test('the readout counts full resolution, never an overview', () => {
  // getImage(0) is the full-resolution image; 1..n are the pre-made coarse copies.
  // Counting an overview reads 104.3 km² as 3,463.3 (see count.js).
  assert.ok(/getImage\(0\)/.test(CODE),
            'the counting path must open image 0, the full-resolution one');
});

test('the published data root carries no branch-only prefix', () => {
  // A constant marked BRANCH ONLY is a note, not a defence. This one pointed at a
  // `v2/` prefix while the archipelago viewer ran beside production, and merging it
  // would have pointed the live site at a path only the preview had. publish.py now
  // emits both index shapes into the one file at the root, so there is nothing to
  // remember on merge day — and nothing here to get wrong.
  const m = CODE.match(/const R2_DATA = '([^']+)'/);
  assert.ok(m, 'R2_DATA is not declared');
  const url = new URL(m[1]);
  assert.equal(url.pathname.replace(/\/$/, ''), '',
               `R2_DATA points at "${url.pathname}", not the bucket root`);
  assert.ok(!/BRANCH ONLY/i.test(SRC), 'app.js still carries a BRANCH ONLY marker');
});

test('the decode runs off the main thread', () => {
  // A 25 km view inflates tens of millions of pixels out of the COG's compressed
  // blocks. On the main thread that is a visibly frozen page: 616, 878 and 1,013 ms
  // measured without the worker pool against 533 and 601 with it.
  //
  // Nothing else in the suite would notice if `pool: pool()` were dropped. Every
  // number stays correct — the page merely stops responding for a second — and node
  // cannot observe a freeze at all. So the wiring is asserted in the source, which
  // is the only place it is visible outside a browser.
  assert.ok(/import\s*\{[^}]*\bPool\b[^}]*\}\s*from\s*'geotiff'/.test(CODE),
            "app.js must import geotiff's Pool");
  assert.equal(CODE.split('.readRasters(').length - 1, 1,
               'a second decode call has appeared; this test checks only the first');
  const call = CODE.slice(CODE.indexOf('.readRasters('));
  assert.ok(/\bpool:\s*pool\(\)/.test(call.slice(0, call.indexOf('})'))),
            'readRasters decodes on the main thread, freezing the page for ~1 s');
});

test('the decode pool is built lazily and survives failing to be built', () => {
  // Two separate ways this goes wrong, neither of them a wrong number.
  //
  // At module scope, `new Pool()` spawns workers on every page load — including the
  // far-only layers, and including a reader who never zooms in far enough to count
  // anything.
  //
  // Unguarded, it takes the readout down with it. Worker construction is exactly
  // what a bundler or a strict CSP breaks, and the R2 migration has already shown
  // how a CSP failure looks from the outside: nothing, until the number is missing.
  // A readout that is merely slower is better than no readout.
  assert.ok(!/^\s*(const|let|var)\s+\w+\s*=\s*new Pool\(/m.test(CODE),
            'the pool is constructed at module scope, so every page load spawns workers');
  const fn = CODE.slice(CODE.indexOf('function pool()'));
  const body = fn.slice(0, fn.indexOf('\n}'));
  assert.ok(/try\s*\{[\s\S]*new Pool\(\)[\s\S]*\}\s*catch/.test(body),
            'new Pool() is unguarded; if it throws the reader gets no number at all');
});

test('era-b cannot be asked for growth from before its July-2016 baseline', () => {
  // WSF Tracker's epoch 1 is July 2016 — the settlement ALREADY STANDING when the
  // series opens, not growth. "Added since" subtracts the running total at an
  // epoch, so asking from epoch 1 answers with epochs 2..n, which is the intent.
  // Asking from epoch 0 would answer with the whole stock and label it new
  // construction. On Gran Canaria that is the difference between a few km² and
  // essentially the entire built island.
  //
  // The only thing between the two is the Math.max(1, ...) in toEpoch, and this is
  // the one rule in app.js that is pure arithmetic — so it is extracted from the
  // file this test already reads and run, rather than pattern-matched. If it stops
  // being a one-line expression, this fails and says so.
  const m = CODE.match(/const toEpoch = (\(\w+\) => [^;]+);/);
  assert.ok(m, 'toEpoch is no longer the one-line rule this test knows how to read');
  const toEpoch = new Function('lastEpoch', 'return ' + m[1])(21);

  assert.equal(toEpoch(1900), 1, 'a year before the series clamps to the baseline');
  assert.equal(toEpoch(2016), 1, 'the baseline itself is epoch 1');
  assert.equal(toEpoch(2016.5), 1);
  assert.equal(toEpoch(2017), 2, 'the first epoch that can hold growth');
  assert.equal(toEpoch(2026), 20);
  assert.equal(toEpoch(2026.5), 21, 'the last published epoch');
  assert.equal(toEpoch(2100), 21, 'and it does not run off the end either');
  // The step is half a year, the layer's own cadence: epoch 6 is 2019.0 and epoch 7
  // is 2019.5. It ROUNDS rather than truncating, so a slider sitting between two
  // epochs picks the nearer one instead of always the older.
  assert.equal(toEpoch(2019), 6);
  assert.equal(toEpoch(2019.4), 7);
});

/** The layer's end and the frame it opens on, for one published index. */
function openTracker(entry) {
  const LAYERS = {'settlement-era-b': {kind: 'epoch', min: 2016.5}};
  const state = {catalog: {'settlement-era-b': entry}};
  const source = CODE.match(/const toEpoch = [^;]+;/)[0];
  const nothing = () => {}, node = {querySelectorAll: () => []};
  const run = new Function('LAYERS', 'state', 'el', 'scopeToken', 'moveTimer', 'buildPeriodControl', 'syncTimeControls',
    'showLayer', 'setPlaying', 'syncBasemapNote', 'scheduleScope', `let lastEpoch = 1; ${source} ${functionSource('followTracker')}; ${functionSource('setLayer')};
    followTracker(state.catalog); setLayer('settlement-era-b');
    return {max: LAYERS['settlement-era-b'].max, opens: toEpoch(state.year), since: toEpoch(state.sinceYear)};`);
  return run(LAYERS, state, () => node, 0, 0, ...Array(6).fill(nothing));
}

test('the settlement layer from 2016 opens on its newest map, whichever release is published', () => {
  const upTo = (n) => ({extent_by_epoch: Object.fromEntries(Array.from({length: n}, (_, i) => [i + 1, i]))});
  // A year rounded down would open the layer up to July 2026 on January 2026.
  assert.deepEqual(openTracker({stats: upTo(21)}), {max: 2026.5, opens: 21, since: 10});
  // The index.json of the release before, kept by the browser: the slider ends where its data does.
  assert.deepEqual(openTracker({stats: upTo(20)}), {max: 2026, opens: 20, since: 10});
  // Without index.json the statistics are only on the islands.
  assert.equal(openTracker({stats: {}, islands: {a: {stats: upTo(21)}, b: {stats: upTo(21)}}}).opens, 21);
  assert.ok(!/Math\.min\(2\d\b|hi: 2\d\b/.test(CODE), 'the number of the last map is typed again');
});

test('the first paint sums the islands the same way the far regime does', () => {
  // It used to show index.json's archipelago figures, summed separately by
  // publish.py — and wrongly for nested statistics, so the change layer opened on El
  // Hierro's gains and losses under "all eight islands" (issue #29).
  const fn = CODE.slice(CODE.indexOf('function scope()'));
  const body = fn.slice(0, fn.indexOf('\n}'));
  assert.ok(/islandSum\(layer, names\)/.test(body), 'the first paint does not sum the islands');
  assert.ok(!/layer\?\.stats/.test(body), 'the first paint reads the published total again');
});

/** The source of one layer's entry in text.en.js, from its key to the next entry. */
function layerTexts(id) {
  const start = TEXTS.indexOf(`    '${id}': {`);
  assert.ok(start >= 0, `text.en.js has no entry for ${id}`);
  const next = TEXTS.slice(start + 1).search(/\n    '[a-z-]+': \{|\n  \},/);
  return TEXTS.slice(start, start + 1 + next);
}

test('the "Added since" growth figure is shown only on the layer it was measured on', () => {
  // Issue #30. facts.growth_pct measures settlement-era-a (about 5 % on Gran
  // Canaria, 1995 to 2015), and the sentence's point — two maps that look the same —
  // holds there only. Printed on every timed layer, it sat beside the cadastre's own
  // +44 % for the same island and years.
  assert.equal((CODE + TEXTS).split('gc_growth_1995_2015_pct').length - 1, 1,
               'the growth figure is used in more than one place');
  assert.ok(layerTexts('settlement-era-a').includes('gc_growth_1995_2015_pct'),
            'the growth figure has left the layer it was measured on');
  assert.ok(/maps look identical/.test(T.layers['settlement-era-a'].sinceNote));
  const note = CODE.slice(CODE.indexOf('function modeNote()'));
  assert.ok(/sinceNote\} = T\.layers\[state\.layer\]/.test(note.slice(0, note.indexOf('\n}'))),
            'modeNote no longer takes its layer-specific sentence from the layer');
});

test('every layer links to a section that the page has', () => {
  const page = readFileSync(new URL('./about-the-data.html', import.meta.url), 'utf8');
  const layers = CODE.slice(CODE.indexOf('const LAYERS = {'), CODE.indexOf('const el = '));
  const about = [...layers.matchAll(/^  '([a-z-]+)': \{\s*about: '([\w-]+)'/gm)];
  assert.deepEqual(about.map(([, id]) => id), Object.keys(T.layers), 'a layer has no section');
  for (const [, id, section] of about) {
    assert.ok(page.includes(`<section id="${section}"`), `${id} links to #${section}, which the page does not have`);
  }
});

/** The source of one function of app.js, as it is written. */
function functionSource(name) {
  const start = CODE.indexOf(`function ${name}(`);
  assert.ok(start >= 0, `app.js has no function ${name}`);
  return CODE.slice(start, start + CODE.slice(start).indexOf('\n}') + 2);
}

/** Elements that remember what was set on them, made when they are asked for. */
function fakeElements() {
  const made = {};
  return (id) => (made[id] ??= {style: {}, dataset: {}, getBoundingClientRect() {}, setAttribute(name, value) { this[name] = value; }, classList: {add() {}, remove() {}, toggle() {}}, parentElement: {style: {}},
                                dispatchEvent() { this.oninput?.({target: this}); }});
}

test('the map is zoomed out when one screen pixel is as wide as four of the layer\'s, or more', () => {
  const [, rule] = CODE.match(/const zoomedOut = ([^;]+);/);
  const at = (resolution, layer) => new Function('map', 'state', `return (${rule})();`)(
    {getView: () => ({getResolution: () => resolution})},
    {layer, catalog: {coarse: {pixelDeg: 2}, fine: {pixelDeg: 1}, unopened: {}}});
  assert.equal(at(2, 'coarse'), false);
  assert.equal(at(7.9, 'coarse'), false);
  assert.equal(at(8, 'coarse'), true);
  assert.equal(at(64, 'coarse'), true);
  // The same view of a layer with pixels half as wide is already zoomed out at half that.
  assert.equal(at(3.9, 'fine'), false);
  assert.equal(at(4, 'fine'), true);
  // Not opened yet: nothing is drawn, so nothing can mislead.
  assert.equal(at(64, 'unopened'), false);
});

test('the size of a layer\'s pixels is read from its file, and nowhere assumed', () => {
  const show = functionSource('showLayer');
  const read = show.indexOf('entry.pixelDeg = lastOf(source.getTileGrid().getResolutions());');
  assert.ok(read > show.indexOf('await source.getView()'), 'read before the file is open');
  assert.ok(show.indexOf("el('caption').textContent = caption();") > read, 'the warning is not written again');
  assert.ok(!/8\.983/.test(CODE.replace(/\/\*[\s\S]*?\*\/|\/\/.*$/gm, '')), 'app.js holds a pixel size');
});

test('the caption is written with the legend and again after every move of the map', () => {
  assert.ok(/el\('caption'\)\.textContent = caption\(\);/.test(functionSource('renderLegend')));
  assert.ok(/map\.on\('moveend', \(\) => \{[^}]*el\('caption'\)\.textContent = caption\(\);/.test(CODE));
});

test('changing the layer changes its link, and leaves no warning of the one before', () => {
  const LAYERS = {binary: {kind: 'binary', about: 'greenhouses'},
                  trend: {kind: 'trend', about: 'appendix-ghsl', epochs: [1975, 2020]}};
  const state = {layer: 'trend', year: 2020}, el = fakeElements();
  const sync = new Function('LAYERS', 'T', 'state', 'el', 'renderLegend', 'modeNote', 'precisionNote', 'sliderYear', 'lastOf',
    `${functionSource('showPrecision')}; ${functionSource('syncTimeControls')}; return syncTimeControls;`)(
    LAYERS, {layers: {binary: {note: 'a'}, trend: {note: 'b'}}}, state, el, () => {}, () => '',
    () => (state.layer === 'trend' ? 'a warning' : ''), () => state.year, (list) => list[list.length - 1]);
  sync();
  assert.equal(el('layer-about').hash, 'appendix-ghsl');
  assert.equal(el('precision-note').textContent, 'a warning');
  state.layer = 'binary'; sync();
  assert.equal(el('layer-about').hash, 'greenhouses');
  assert.equal(el('precision-note').textContent, '', 'a layer without a slider keeps the old warning');
});

test('Play goes on to the end and round again, and rests on the years the register rounds to', () => {
  const start = CODE.indexOf("  el('play').onclick = () => {");
  const source = CODE.slice(start, start + CODE.slice(start).indexOf('\n  };\n') + 5);
  const timers = [], el = fakeElements(), state = {layer: 'buildings-dated', playing: false};
  el('precision-note').scrollIntoView = () => {};
  const play = new Function('el', 'state', 'T', 'playName', 'CADASTRE_MAJOR_BUCKETS', 'setTimeout', 'clearTimeout', 'Event',
    `let playTimer = null, press = null; const showPrecision = () => {}; const document = {querySelector: () => ({scrollIntoView() {}})};
     ${['setPlaying', 'playOn', 'slideTo'].map(functionSource).join('\n')}\n${source}
     return {playOn, hold: (on) => { press = on; playOn(); }};`)(
    el, state, T, 'Play', new Set([1950]), (run, wait) => timers.push({run, wait}), (id) => { if (id) timers[id - 1].run = () => {}; },
    class { constructor(type) { this.type = type; } });
  const slider = Object.assign(el('year'), {value: 1948, min: 1948, max: 1951, step: 1});
  const seen = [];
  // As the slider's own handler does.
  slider.oninput = () => { seen.push(+slider.value); if (state.playing) play.playOn(); };
  el('play').onclick();
  assert.equal(el('play').title, T.controls.stop, 'while it plays, the button is not called Stop');
  assert.equal(el('year-out')['aria-live'], 'off', 'a screen reader is given every year that goes by');
  for (let i = 0; i < 6; i++) timers.at(-1).run();
  assert.deepEqual(seen, [1949, 1950, 1951, 1948, 1949, 1950]);
  const waits = timers.map(({wait}) => wait);
  assert.deepEqual([waits[2], waits[6]].map((w) => w >= 1000), [true, true], 'it does not rest on 1950');
  assert.ok([waits[0], waits[1], waits[3], waits[4], waits[5]].every((w) => w < 300), 'it rests on another year');
  // Held by the chart it stands still, and goes on when it is let go, with the whole wait.
  play.hold(true);
  timers.at(-1).run();
  assert.equal(seen.length, 6, 'it plays on under the finger');
  play.hold(null);
  assert.ok(timers.at(-1).wait >= 1000);
  const next = timers.length - 1;
  el('play').onclick();
  assert.equal(el('year-out')['aria-live'], 'polite');
  assert.equal(state.playing, false, 'a second click stops it');
  assert.equal(el('play').title, 'Play', 'after it stops, the button is still called Stop');
  timers[next].run();
  assert.equal(seen.length, 6, 'it went on after it was stopped');
});

test('the GHSL warning starts where the build says, not at a year typed here', () => {
  assert.ok(/const GHSL_UNRELIABLE_FROM = Number\(FACTS\.ghsl_unreliable_from\);/.test(CODE));
  assert.ok(/state\.year > GHSL_UNRELIABLE_FROM \?/.test(functionSource('precisionNote')));
});

test('every layer opens in "State at year", and the trend layer does not offer the mode', () => {
  // The trend layer's shader ignores the mode, so "Added since" there printed a note
  // about a view that was not drawn; and a mode carried across layers showed a
  // "since" year nobody chose, because that year is re-derived per layer.
  const setLayer = CODE.slice(CODE.indexOf('function setLayer('));
  const body = setLayer.slice(0, setLayer.indexOf('\n}'));
  assert.ok(/state\.mode = 'state'/.test(body), 'setLayer no longer resets the mode');
  const sync = CODE.slice(CODE.indexOf('function syncTimeControls()'));
  assert.ok(/el\('viewmodes'\)[^;]*display = def\.kind === 'trend' \? 'none'/
              .test(sync.slice(0, sync.indexOf('\n}'))),
            'the view-mode control is shown on the trend layer again');
});

test('the trend readout names the islands its number covers', () => {
  // A far-only layer: the number is whole islands at every zoom, so a city view
  // showed all of Gran Canaria with no word saying so (issue #30).
  const branch = CODE.slice(CODE.indexOf("if (def.kind === 'trend' && s.surface_km2)"));
  assert.ok(/words\.areaBy\(\{\s*year: state\.year, where,/.test(
    branch.slice(0, branch.indexOf('return;'))), 'the trend caption is not given its scope');
  assert.equal(T.layers['density-trend'].areaBy({
    year: 1990, where: 'Gran Canaria', growth: '+7', since: 1975, observed: 'observed',
  }), 'built surface in 1990, Gran Canaria · +7 % since 1975 · observed');
});

test('the cadastre layer says its year means "built or comprehensively rebuilt"', () => {
  // Issue #31. The Catastro resets a building's year when it is comprehensively
  // rebuilt, and the page measured what that does to "new construction". The map
  // still said "the year it was built" / "Built by" / "appearing after".
  const words = T.layers['buildings-dated'];
  const said = {
    note: words.note, legendBy: words.legendBy(1999), legendAfter: words.legendAfter(1999),
    onlyAfter: words.onlyAfter(1999), areaBy: words.areaBy({year: 1999, where: 'in view'}),
    areaAfter: words.areaAfter({year: 1999, where: 'in view'}),
  };
  for (const [name, text] of Object.entries(said)) {
    assert.ok(/built or comprehensively rebuilt/i.test(text), `${name} lost it: ${text}`);
  }
  assert.ok(!/the year it was built\./.test(TEXTS), 'the retracted wording is back');
  // The settlement layers' year does mean "first built", so they must not say it.
  for (const id of ['settlement-era-a', 'settlement-era-b']) {
    assert.ok(!/rebuilt/.test(layerTexts(id)), id);
    assert.equal(T.layers[id].legendBy(1999), 'First detected by 1999');
  }
  // ...and the legend, both readout captions and the "Added since" sentence take
  // their words from the layer on the map, not from this file.
  for (const use of ['words.legendBy(', 'words.legendAfter(', 'words.areaBy(', 'words.areaAfter(',
                     '<span>${onlyAfter(sinceLabel())}</span>']) {
    assert.ok(CODE.includes(use), `app.js no longer calls ${use}`);
  }
});

test('the chart is drawn with every readout, and only for the building layer', () => {
  assert.match(functionSource('renderReadout'), /^function renderReadout\(entry\) \{\s*renderGrowth\(entry\);/);
  // The two settlement layers must never be joined into one curve, and have none.
  assert.equal(CODE.split('growth: true').length - 1, 1);
  assert.ok(/'buildings-dated': \{[^}]*growth: true/.test(CODE));
});

test('the cadastre\'s end year comes from the build, not from this file', () => {
  // The note said "1900 to 2020" and the map opened on 2020 for a layer whose
  // series runs to 2026. Both now come from facts.last_year, via the generated module.
  const texts = layerTexts('buildings-dated');
  assert.ok(!/20[12]\d/.test(texts), 'a 21st-century year is typed into the cadastre\'s texts');
  assert.ok(/note: `[^`]*FACTS\.cadastre_last_year/.test(texts), 'the note does not name the build\'s year');
  assert.ok(/'buildings-dated': \{\s*about: '[\w-]+',\s*kind: 'year', min: 1900, max: CADASTRE_LAST_YEAR, start: CADASTRE_LAST_YEAR,/
              .test(CODE), 'the slider does not end, or open, on the build\'s year');
  assert.ok(/const CADASTRE_LAST_YEAR = Number\(FACTS\.cadastre_last_year\)/.test(CODE));
});

test('the island sum is taken from one layer, never across the two eras', () => {
  // Decision 13: era-a (WSF Evolution, 1985-2015) and era-b (WSF Tracker, 2016-2026)
  // SHARE the 2016 baseline, so their extents must never be added — era-b's epoch 1
  // is era-a's 2015 total over again, and a sum counts most of the archipelago twice.
  //
  // No path can do it today, and that is the point of pinning it: sumStats is called
  // once, over the islands of ONE catalogue entry, and the eras are separate entries.
  // This is a regression guard, not a defect to go and find.
  assert.equal(CODE.split('sumStats(').length - 1, 1,
               'sumStats now has more than one call site; each needs checking');
  const line = CODE.slice(CODE.indexOf('sumStats('));
  assert.ok(/^sumStats\(\w+\.map\(\(\w+\) => entry\.islands\[\w+\]\.stats\)\)/.test(line),
            'the sum no longer draws its islands from a single catalogue entry');
  assert.ok(/const entry = state\.catalog\?\.\[state\.layer\]/.test(CODE),
            '`entry` is no longer one layer, so "one entry" no longer means one era');
});

test('no request goes around the browser\'s cache, and each for a layer can be stopped', () => {
  // The trend's slider asks for the same file at every step, and the cache answers. A request
  // that is never answered is stopped instead (beginReading), which frees its place there.
  assert.ok(!/\bcache:\s*['"]/.test(CODE), 'a request has its own cache mode');
  const requests = CODE.match(/\bfetch\([^)]*\)/g);
  assert.equal(requests.length, 3);
  for (const request of requests) assert.ok(/signal/.test(request), `${request} cannot be stopped`);
});

/**
 * The change layer's periods: each one draws its own band, and the words follow.
 *
 * The defect these guard against (issue #64): the map always drew the first band,
 * so the loss of Todoque, which is in the second, could not be seen at all.
 */
import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {CHANGE_CLASSES, periodsOf, bandOf, periodLabel, changeColour, signedChange}
  from './change.js';
import {textsOf} from './text.js';

const T = textsOf('en');

const CODE = readFileSync(new URL('./app.js', import.meta.url), 'utf8')
  .replace(/\/\*[\s\S]*?\*\//g, '')
  .replace(/^\s*\/\/.*$/gm, '');
/** The body of one top-level function of app.js. */
const body = (name) => {
  const start = CODE.search(new RegExp(`function ${name}\\(`));
  assert.ok(start >= 0, `app.js has no function ${name}`);
  return CODE.slice(start, start + CODE.slice(start).indexOf('\n}'));
};

/**
 * What a colour expression gives for one pixel — the four operators used, as
 * OpenLayers defines them. The graphics card runs the real thing; this runs the same
 * expression, so a wrong band or a swapped class fails here.
 */
function evaluate(e, bands, vars) {
  if (!Array.isArray(e) || typeof e[0] === 'number') return e;
  const [op, ...args] = e;
  const run = (x) => evaluate(x, bands, vars);
  if (op === 'band') return bands[args[0] - 1];
  if (op === 'var') { assert.ok(args[0] in vars, `no style variable ${args[0]}`); return vars[args[0]]; }
  if (op === '==') return run(args[0]) === run(args[1]);
  if (op === 'case') {
    for (let i = 0; i + 1 < args.length; i += 2) if (run(args[i])) return run(args[i + 1]);
    return run(args.at(-1));
  }
  throw new Error(`operator ${op} is not known to this test`);
}

const PERIODS = ['2018-2021', '2021-2024'];
const colourOf = (code) => CHANGE_CLASSES.find((c) => c.code === code).colour;
const drawn = (period, pixel) =>
  evaluate(changeColour(PERIODS.length), pixel, {band: bandOf(PERIODS, period)});

test('each period draws its own band', () => {
  // A pixel of Todoque: unchanged built-up in the first period, lost in the second.
  assert.deepEqual(drawn('2018-2021', [10, 2]), colourOf(10));
  assert.deepEqual(drawn('2021-2024', [10, 2]), colourOf(2));
  // Every class, in each band, with something else in the other one.
  for (const {code, colour} of CHANGE_CLASSES) {
    assert.deepEqual(drawn('2018-2021', [code, 0]), colour);
    assert.deepEqual(drawn('2021-2024', [0, code]), colour);
    assert.deepEqual(drawn('2018-2021', [0, code]), [0, 0, 0, 0], 'the other period shows through');
    assert.deepEqual(drawn('2021-2024', [code, 0]), [0, 0, 0, 0], 'the other period shows through');
  }
});

test('the band is the period\'s place in the published list', () => {
  assert.equal(bandOf(PERIODS, '2018-2021'), 1);
  assert.equal(bandOf(PERIODS, '2021-2024'), 2);
  assert.deepEqual(periodsOf({stats: {periods: PERIODS}}), PERIODS);
  // The STAC walk gives a layer no statistics of its own, only its islands'.
  assert.deepEqual(periodsOf({stats: {}, islands: {a: {stats: {periods: PERIODS}}}}), PERIODS);
  assert.deepEqual(periodsOf(undefined), []);
  // ...and never typed into the viewer, where a third period would be missed.
  for (const p of PERIODS) assert.ok(!CODE.includes(p), `${p} is typed into app.js`);
});

test('every class of the producer is drawn and named, except 0', () => {
  // Classes 11 and 12 were on the map and absent from the legend.
  const py = readFileSync(new URL('../sensisat/datasets/copernicus.py', import.meta.url), 'utf8');
  const table = py.slice(py.indexOf('CHANGE_CLASSES = {'));
  const codes = [...table.slice(0, table.indexOf('}')).matchAll(/^\s+(\d+):/gm)].map((m) => +m[1]);
  assert.deepEqual(CHANGE_CLASSES.map((c) => c.code).sort((a, b) => a - b),
                   codes.filter((c) => c !== 0));
  // The words are in text.en.js, by code: none missing, none left over, no two alike.
  assert.deepEqual(Object.keys(T.changeClasses).map(Number).sort((a, b) => a - b),
                   CHANGE_CLASSES.map((c) => c.code).sort((a, b) => a - b));
  assert.equal(new Set(Object.values(T.changeClasses)).size, CHANGE_CLASSES.length);
  // Words and colours are in two files, so nothing but this keeps "new" off the red.
  const says = {1: /^New\b/, 2: /^Lost\b/, 11: /, denser$/, 12: /, less dense$/, 10: /, unchanged$/};
  assert.deepEqual(Object.keys(says), Object.keys(T.changeClasses));
  for (const [code, words] of Object.entries(says)) assert.match(T.changeClasses[code], words);
  assert.ok(/T\.changeClasses\[c\.code\]/.test(body('renderLegend')), 'the legend does not name them');
});

test('no two classes are drawn in nearly the same colour', () => {
  // "New" and "denser" were 34 apart on this scale (0 to 441), and looked alike.
  const seen = CHANGE_CLASSES.map((c) => (c.swatch ?? c.colour).slice(0, 3));
  seen.forEach((a, i) => seen.slice(i + 1).forEach((b) =>
    assert.ok(Math.hypot(...a.map((v, k) => v - b[k])) > 100, `${a} and ${b} look alike`)));
});

test('a period is shown with a dash that reads as "to"', () => {
  assert.equal(periodLabel('2021-2024'), '2021–2024');
  assert.equal(periodLabel(null), '');
});

test('a change too small to print is not reported as nothing', () => {
  const format = (n) => (n == null ? '—' : String(Math.round(n * 100) / 100));
  const print = (sign, km2) => signedChange(sign, km2, format, T.under);
  assert.equal(print('+', 0.0494), '+0.05');
  assert.equal(print('−', 0.0687), '−0.07');
  assert.equal(print('+', 0.0049), 'under 0.01');
  assert.equal(print('−', 0), '0');
  assert.equal(print('−', undefined), '—');
});

test('switching period changes the picture, the readout, the legend and the status line together', () => {
  // A number for one period beside the picture of the other is the worst outcome, so
  // all of them change in one synchronous step: no read, no wait.
  const set = body('setPeriod');
  assert.ok(/state\.period = period/.test(set));
  for (const step of ['markPeriod()', 'restyle()', 'renderLegend()', 'status(readyText())']) {
    assert.ok(set.includes(step), `setPeriod no longer calls ${step}`);
  }
  for (const slow of ['await', 'showLayer', 'fetch', 'setTimeout']) {
    assert.ok(!set.includes(slow), `setPeriod uses ${slow}, so the words can get ahead of the map`);
  }
  // Each reads the one chosen period at the moment it draws.
  assert.ok(/band: bandOf\(changePeriods\(\), state\.period\)/.test(body('variables')), 'the band');
  assert.ok(/periodLabel\(state\.period\)/.test(body('renderLegend')), 'the legend');
  assert.ok(/periodLabel\(state\.period\)/.test(body('readyText')), 'the status line');
  const readout = body('renderReadout');
  const branch = readout.slice(readout.indexOf("def.kind === 'change'"));
  const change = branch.slice(0, branch.indexOf('return;'));
  assert.ok(/s\.change_km2\[state\.period\]/.test(change), 'the readout\'s number');
  assert.ok(/periodLabel\(state\.period\)/.test(change), 'the readout\'s caption');
  assert.ok(!/Object\.entries/.test(change), 'the readout lists the other period too');
});

test('the period control belongs to the change layer, and opens on the newest period', () => {
  const build = body('buildPeriodControl');
  assert.ok(/kind === 'change' \? changePeriods\(\) : \[\]/.test(build),
            'another layer can get period buttons');
  assert.ok(/state\.period = periods\.at\(-1\)/.test(build), 'it no longer opens on the newest');
  assert.ok(/hidden = periods\.length < 2/.test(build), 'it is not hidden where there is no choice');
  assert.ok(/buildPeriodControl\(\)/.test(body('setLayer')), 'a layer switch leaves it as it was');
  assert.ok(/aria-pressed/.test(body('markPeriod')), 'a screen reader cannot tell which one is on');
});

test('other layers still read the one band they always did', () => {
  // Only the change layer reads several bands; the trend reads its epoch's, and
  // every other layer the first.
  const show = body('showLayer');
  assert.ok(/def\.kind === 'change' \? changePeriods\(\)\.map\(\(_, i\) => i \+ 1\)\s*: \[def\.kind === 'trend' \? def\.epochs\.indexOf\(state\.year\) \+ 1 : 1\]/
              .test(show), 'the choice of bands has changed; check every layer');
  // A file that opens late must not name its layer over the one chosen since.
  assert.ok(/getView\(\);\s*if \(dataLayer !== layer\) return;/.test(show));
});

/**
 * Functions of app.js, run for real with everything around them replaced by `deps`.
 * app.js as a whole needs a browser; these few need only their neighbours.
 */
function runnable(names, deps) {
  const source = names.map((n) => `${body(n)}\n}`).join('\n');
  return new Function(...Object.keys(deps), `${source}\nreturn {${names.join(', ')}};`)(...Object.values(deps));
}

const LAYERS = {'loss-events': {kind: 'change'}, 'buildings-dated': {kind: 'year', min: 1900, max: 2026}};

test('the map is told the new band, and before the readout prints the new number', () => {
  // Without that call every word on the page changes and the picture does not.
  const calls = [];
  const state = {layer: 'loss-events', period: '2021-2024'};
  const {setPeriod} = runnable(['setPeriod', 'restyle', 'variables'], {
    state, LAYERS, bandOf, changePeriods: () => PERIODS,
    dataLayer: {updateStyleVariables: (v) => calls.push(['map', v.band]), get: () => true},
    renderReadout: () => calls.push(['readout', state.period]),
    renderLegend: () => {}, markPeriod: () => {}, scope: () => ({}),
    status: () => {}, readyText: () => '',
  });
  setPeriod('2018-2021');
  setPeriod('2021-2024');
  assert.deepEqual(calls, [['map', 1], ['readout', '2018-2021'], ['map', 2], ['readout', '2021-2024']]);
});

test('a layer has its period before anything draws or describes it', () => {
  // showLayer hands the period to the map and the words to the panel at once, so a
  // period chosen after it would open the layer on the first band, with no name.
  const seen = [];
  const state = {layer: 'buildings-dated', period: null};
  const {setLayer} = runnable(['setLayer'], {
    state, LAYERS, scopeToken: 0, moveTimer: null,
    el: () => ({querySelectorAll: () => []}),
    buildPeriodControl: () => { state.period = state.layer === 'loss-events' ? '2021-2024' : null; },
    syncTimeControls: () => seen.push(['panel', state.period]),
    showLayer: () => seen.push(['map', state.period]),
  });
  setLayer('loss-events');
  setLayer('buildings-dated');
  assert.deepEqual(seen, [['panel', '2021-2024'], ['map', '2021-2024'], ['panel', null], ['map', null]]);
});

test('the map\'s colours cover every published period, however many there are', () => {
  // A colour expression built for fewer bands than the file has draws the missing
  // periods as nothing at all.
  for (const periods of [PERIODS, [...PERIODS, 'a third']]) {
    const {colourFor} = runnable(['colourFor'], {
      LAYERS, C: {}, NONE: [0, 0, 0, 0], UNDATED: 255, changeColour, changePeriods: () => periods,
    });
    const colour = colourFor('loss-events');
    periods.forEach((p, i) => {
      const pixel = periods.map((_, k) => (k === i ? 2 : 0));
      assert.deepEqual(evaluate(colour, pixel, {band: bandOf(periods, p)}), colourOf(2), p);
    });
  }
});

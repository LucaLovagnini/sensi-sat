/**
 * The map's texts: one language is chosen, nothing it needs is missing, and numbers are
 * written the way that language writes them.
 */
import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {languageOf, textsOf} from './text.js';
import {numberFormat} from './number.js';
import {signedChange, CHANGE_CLASSES, periodLabel} from './change.js';
import {addedSince} from './count.js';

const T = textsOf('en');
const CODE = readFileSync(new URL('./app.js', import.meta.url), 'utf8')
  .replace(/\/\*[\s\S]*?\*\//g, '')
  .replace(/^\s*\/\/.*$/gm, '');

/** A top-level `const name = {…}` of app.js, as a value. */
function table(name) {
  const m = CODE.match(new RegExp(`^const ${name} = (\\{[\\s\\S]*?\\n\\});`, 'm'));
  assert.ok(m, `app.js has no table ${name}`);
  return new Function('CADASTRE_LAST_YEAR', `return ${m[1]}`)(2026);
}
const LAYERS = table('LAYERS');

/* ------------------------------------------------------- choosing a language */

test('the page\'s own language is used, and English when we do not have it', () => {
  assert.equal(languageOf('en'), 'en');
  assert.equal(languageOf('en-GB'), 'en');
  assert.equal(languageOf('EN'), 'en');
  for (const unknown of ['fr', '', undefined, null, 'constructor', '__proto__']) {
    assert.equal(languageOf(unknown), 'en', String(unknown));
  }
  // The words and the numbers both follow the page, never the browser's settings.
  assert.ok(/const LANGUAGE = languageOf\(document\.documentElement\.lang\)/.test(CODE));
  assert.ok(/const T = textsOf\(LANGUAGE\)/.test(CODE));
  assert.ok(/const number = numberFormat\(LANGUAGE\)/.test(CODE));
  assert.ok(!/navigator\.|toLocale|Intl\./.test(CODE), 'app.js formats something by itself');
});

/* ---------------------------------------------------------------- numbers */

test('English numbers', () => {
  const number = numberFormat('en');
  assert.equal(number(2.343), '2.34');
  assert.equal(number(7344.65), '7,344.65');
  assert.equal(number(1234567.891), '1,234,567.89');
  assert.equal(number(0), '0');
  assert.equal(number(-5), '-5');
});

test('Spanish numbers: a decimal comma, a narrow space for thousands, never a point', () => {
  const number = numberFormat('es');
  assert.equal(number(2.343), '2,34');
  assert.equal(number(32.6), '32,6');
  assert.equal(number(12345.6), '12\u202f345,6');
  assert.equal(number(1234567.891), '1\u202f234\u202f567,89');
  assert.equal(number(7344.65), '7344,65', 'four digits take no separator in Spanish');
  assert.equal(number(-12345), '-12\u202f345');
  for (const n of [0.5, 1000, 9999.99, 10000, 1e9]) assert.ok(!number(n).includes('.'), number(n));
});

test('a number we do not have is a dash in every language', () => {
  for (const language of ['en', 'es']) {
    for (const none of [null, undefined, NaN, Infinity]) assert.equal(numberFormat(language)(none), '—');
  }
});

/* ------------------------------------------------------ nothing is missing */

test('every layer of the map has the words its kind needs', () => {
  assert.deepEqual(Object.keys(T.layers).sort(), Object.keys(LAYERS).sort());
  const dated = ['legendBy', 'legendAfter', 'onlyAfter', 'areaBy', 'areaAfter'];
  const needs = {year: dated, epoch: dated, trend: ['areaBy'], change: ['changeIn', 'amounts'],
                 binary: [], percent: []};
  for (const [id, {kind}] of Object.entries(LAYERS)) {
    for (const name of ['title', 'note']) assert.equal(typeof T.layers[id][name], 'string', `${id}.${name}`);
    for (const name of ['area', ...needs[kind]]) {
      assert.equal(typeof T.layers[id][name], 'function', `${id}.${name}`);
    }
  }
});

test('the readout calls a layer what the menu calls it', () => {
  // The titles are written out again inside the captions, so one could change alone.
  for (const [id, {title, area}] of Object.entries(T.layers)) {
    assert.equal(area({where: 'in view'}), `${title.toLowerCase()}, in view`, id);
  }
  for (const id of ['settlement-era-a', 'settlement-era-b']) {
    const {title, areaBy, areaAfter} = T.layers[id];
    assert.equal(areaBy({year: 2016, where: 'in view'}), `${title.toLowerCase()} by 2016, in view`);
    assert.ok(areaAfter({year: 2016, where: 'in view'})
      .startsWith(`${title.toLowerCase()} appearing after 2016, in view`));
  }
});

test('every basemap has a name on its button', () => {
  assert.deepEqual(Object.keys(T.basemaps), Object.keys(table('BASEMAPS')));
});

test('every text app.js asks for exists', () => {
  // A missing one is not an error in JavaScript: the visitor reads "undefined".
  const asked = [...CODE.matchAll(/\bT\.([a-zA-Z]+(?:\.[a-zA-Z]+)*)/g)].map((m) => m[1]);
  assert.ok(asked.length > 20);
  for (const path of asked) {
    // The layer texts are asked for by name through `T.layers[…]`, checked above.
    const found = path.split('.').reduce((at, key) => at?.[key], T);
    assert.notEqual(found, undefined, `T.${path}`);
  }
});

test('every word the build publishes for a GHSL epoch has its translation', () => {
  const published = JSON.parse(readFileSync(
    new URL('../data/processed/statistics/layers.json', import.meta.url), 'utf8'));
  const words = new Set();
  JSON.stringify(published, (key, value) => {
    if (key === 'observed') Object.values(value).forEach((w) => words.add(w));
    return value;
  });
  assert.ok(words.size > 0, 'the statistics no longer say how an epoch is known');
  assert.deepEqual([...words].sort(), Object.keys(T.observed).sort());
});

/* ----------------------------------------------------------- the sentences */

test('a list of basemaps reads as a list, whatever its length', () => {
  const say = (deeper) => T.basemapNotes.stretched({title: 'Map', deeper});
  const first = 'The Map basemap has no more detail at this zoom and is being stretched.';
  assert.equal(say([]), first);
  assert.equal(say(['Aerial']), `${first} Aerial go deeper.`);
  assert.equal(say(['A', 'B', 'C']), `${first} A, B and C go deeper.`);
});

/** `renderReadout` and `renderLegend` of app.js, run for real on one state. */
function render(state, scope) {
  const source = ['renderReadout', 'renderLegend'].map((name) => {
    const start = CODE.indexOf(`function ${name}(`);
    return CODE.slice(start, start + CODE.slice(start).indexOf('\n}') + 2);
  }).join('\n');
  const seen = {readout: {}, legend: {}};
  const deps = {
    LAYERS, T, state, number: numberFormat('en'), el: (id) => seen[id], signedChange, addedSince,
    CHANGE_CLASSES, periodLabel, C: {built: [], added: [], undated: [], green: []},
    toEpoch: (y) => y - 2015, epochLabel: (e) => `epoch ${e}`, sinceLabel: () => state.sinceYear, scope,
  };
  new Function(...Object.keys(deps), `${source}\nrenderReadout(scope); renderLegend();`)(
    ...Object.values(deps));
  const plain = (html) => html.replace(/<\/div>/g, '\n').replace(/<[^>]+>/g, '').trim();
  return {readout: plain(seen.readout.innerHTML), legend: plain(seen.legend.innerHTML)};
}

test('the readout says the whole sentence, on every kind of layer', () => {
  const on = (layer, mode, stats, more = {}) =>
    render({layer, mode, year: 2020, sinceYear: 2000, period: '2018-2021', ...more},
           {label: 'La Palma', stats}).readout;
  const series = {1990: 4, 2000: 1000, 2020: 2500.5};

  assert.equal(on('buildings-dated', 'state', {extent_by_year: series, undated_km2: 1.25}),
    '2,500.5 km²\nbuildings built or comprehensively rebuilt by 2020, La Palma · plus 1.25 km² built but undated');
  assert.equal(on('buildings-dated', 'state', {extent_by_year: series, undated_km2: 0.004}),
    '2,500.5 km²\nbuildings built or comprehensively rebuilt by 2020, La Palma');
  assert.equal(on('settlement-era-a', 'since', {extent_by_year: series}),
    '1,500.5 km²\nsettlement extent to 2015 appearing after 2000, La Palma'
    + ' · undated ground is excluded, it cannot be placed in a period');
  assert.equal(on('settlement-era-b', 'state', {extent_by_epoch: {5: 7}, greenhouse_removed_km2: 3}),
    '7 km²\nsettlement extent 2016 → by epoch 5, La Palma · 3 km² of greenhouses removed');
  assert.equal(on('settlement-era-b', 'state', {extent_by_epoch: {5: 7}, greenhouse_removed_km2: 0}),
    '7 km²\nsettlement extent 2016 → by epoch 5, La Palma');
  assert.equal(on('density-trend', 'state', {surface_km2: {1975: 2, 2020: 1}, observed: {2020: 'interpolated'}}),
    '1 km²\nbuilt surface in 2020, La Palma · -50 % since 1975 · interpolated');
  assert.equal(on('density-trend', 'state', {surface_km2: {1975: 0, 2020: 0}}),
    '0 km²\nbuilt surface in 2020, La Palma');
  assert.equal(on('covered-agriculture', 'state', {area_km2: 6, survey_year: '2021–2025'}),
    '6 km²\ncovered agriculture (greenhouses), La Palma · surveyed 2021–2025');
  assert.equal(on('density-current', 'state', {}), '', 'no figure is no line, not a dash');
  assert.equal(on('loss-events', 'state', {change_km2: {'2018-2021': {new_cover_km2: 1.5, loss_of_cover_km2: 0.001}}}),
    'Built-up change 2018–2021, La Palma\n+1.5 km² new, under 0.01 km² lost');
});

test('no legend has a hole in it', () => {
  for (const layer of Object.keys(LAYERS)) {
    for (const mode of ['state', 'since']) {
      const {legend} = render({layer, mode, year: 2020, sinceYear: 2000, period: '2018-2021'}, {stats: {}});
      assert.ok(legend.length > 5 && !/undefined|null|\[object|=>/.test(legend), `${layer}: ${legend}`);
    }
  }
});

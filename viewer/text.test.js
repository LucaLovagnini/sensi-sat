/**
 * The map's texts: one language is chosen, nothing it needs is missing in any of them, and
 * numbers are written the way that language writes them.
 *
 * English is checked against what app.js asks for, and every other language against
 * English: a language added to LANGUAGES is checked with nothing to change here.
 */
import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync, readdirSync} from 'node:fs';
import {LANGUAGES, languageOf, textsOf} from './text.js';
import {numberFormat, rangeFormat} from './number.js';
import {signedChange, CHANGE_CLASSES} from './change.js';
import {addedSince, totalAt} from './count.js';
import {growthOf, curveSvg, decimalsFor} from './growth.js';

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

test('no text says where another one stands', () => {
  // The panel has one order on a small screen and another on a large one. "The number below"
  // was above the sentence on a phone.
  const position = {
    en: /.*\b(below|above|beside|on the (left|right))\b.*/gi,
    // "Hacia abajo", "la nota de arriba", "a la derecha", "al lado", "encima del control"...
    es: /.*(?<!\p{L})(abajo|arriba|debajo|encima|al lado|a la (derecha|izquierda)|a continuación|más adelante)(?!\p{L}).*/giu,
  };
  const without = (text) => text.replace(/\/\*[\s\S]*?\*\/|<!--[\s\S]*?-->/g, '').replace(/^\s*\/\/.*$/gm, '');
  for (const language of Object.keys(LANGUAGES)) {
    assert.ok(position[language], `no list of words for ${language}`);
    const texts = without(readFileSync(new URL(`./text.${language}.js`, import.meta.url), 'utf8'));
    assert.deepEqual(texts.match(position[language]), null, language);
  }
  // The Spanish page too. The English one says "linked below" of the end of the panel.
  assert.deepEqual(without(readFileSync(new URL('./es/index.html', import.meta.url), 'utf8')).match(position.es), null);
  for (const wrong of ['La nota de abajo.', 'Vea ARRIBA', 'el control que está debajo', 'a la izquierda']) {
    assert.ok(wrong.match(position.es), wrong);
  }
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

test('a period has a dash in English and a hyphen in Spanish', () => {
  const [en, es] = ['en', 'es'].map(rangeFormat);
  assert.equal(en('2021-2024'), '2021–2024');
  assert.equal(es('2021-2024'), '2021-2024');
  assert.equal(es('2021–2025'), '2021-2025', 'as the statistics write the years of a survey');
  for (const range of [en, es]) assert.deepEqual([range(null), range(2022)], ['', '2022']);
});

test('with a fixed number of decimals, every number has them', () => {
  const [two, three] = [2, 3].map((decimals) => numberFormat('en', decimals));
  assert.deepEqual([1.8, 3, 15.4, 15.806, 0].map(two), ['1.80', '3.00', '15.40', '15.81', '0.00']);
  assert.deepEqual([0.0676, 0.0004, -0.0004, 1000].map(three), ['0.068', '0.000', '0.000', '1,000.000']);
  assert.equal(three(0.001), '0.001', 'the smallest amount that is not nothing');
  assert.equal(numberFormat('es', 2)(12345.6), '12\u202f345,60');
  assert.equal(two(null), '—');
});

test('a number that rounds to nothing is 0, without a sign', () => {
  for (const language of ['en', 'es']) {
    const number = numberFormat(language);
    for (const nothing of [0, -0, -0.001, 0.001, -0.0049]) assert.equal(number(nothing), '0', `${nothing}`);
    assert.notEqual(number(-0.005), '0', 'the smallest loss that prints is still printed');
  }
  assert.equal(numberFormat('en')(-0.005), '-0.01');
  // An amount the map draws still does not read as nothing (change.js).
  assert.equal(signedChange('−', 0.001, numberFormat('en'), T.under), 'under 0.01');
  assert.equal(signedChange('+', 0, numberFormat('en'), T.under), '0');
});

test('a number we do not have is a dash in every language', () => {
  for (const language of ['en', 'es']) {
    for (const none of [null, undefined, NaN, Infinity]) assert.equal(numberFormat(language)(none), '—');
  }
});

/* ------------------------------------------------------ nothing is missing */

test('every layer of the map has the words its kind needs', () => {
  const dated = ['legendBy', 'legendAfter', 'onlyAfter', 'areaBy', 'areaAfter'];
  const needs = {year: dated, epoch: dated, trend: ['areaBy'], change: ['changeIn', 'amounts'],
                 binary: [], percent: []};
  for (const [language, {layers}] of Object.entries(LANGUAGES)) {
    assert.deepEqual(Object.keys(layers).sort(), Object.keys(LAYERS).sort(), language);
    for (const [id, {kind}] of Object.entries(LAYERS)) {
      for (const name of ['title', 'note']) {
        assert.equal(typeof layers[id][name], 'string', `${language}: ${id}.${name}`);
      }
      for (const name of ['area', ...needs[kind]]) {
        assert.equal(typeof layers[id][name], 'function', `${language}: ${id}.${name}`);
      }
    }
  }
});

test('the readout calls a layer what the menu calls it', () => {
  // The titles are written out again inside the captions, so one could change alone.
  for (const [language, {layers}] of Object.entries(LANGUAGES)) {
    for (const [id, {title, area}] of Object.entries(layers)) {
      assert.equal(area({where: 'here'}).toLowerCase(), `${title.toLowerCase()}, here`, `${language}: ${id}`);
    }
  }
});

test('the number and the legend of a settlement layer say the same thing', () => {
  // The readout said "settlement extent to 2015 by 2015": two years, and neither explained.
  for (const id of ['settlement-era-a', 'settlement-era-b']) {
    const {legendBy, legendAfter, areaBy, areaAfter} = T.layers[id];
    const at = {year: 2016, where: 'in view'};
    assert.equal(areaBy(at), `settled land ${legendBy(2016).toLowerCase()}, in view`, id);
    assert.ok(areaAfter(at).startsWith(`settled land ${legendAfter(2016).toLowerCase()}, in view`), id);
  }
});

test('every basemap has a name on its button', () => {
  for (const [language, {basemaps}] of Object.entries(LANGUAGES)) {
    assert.deepEqual(Object.keys(basemaps).sort(), Object.keys(table('BASEMAPS')).sort(), language);
  }
});

test('every text app.js asks for exists', () => {
  // A missing one is not an error in JavaScript: the visitor reads "undefined".
  const asked = [...CODE.matchAll(/\bT\.([a-zA-Z]+(?:\.[a-zA-Z]+)*)/g)].map((m) => m[1]);
  assert.ok(asked.length > 20);
  for (const [language, texts] of Object.entries(LANGUAGES)) {
    for (const path of asked) {
      // The layer texts are asked for by name through `T.layers[…]`, checked above.
      const found = path.split('.').reduce((at, key) => at?.[key], texts);
      assert.notEqual(found, undefined, `${language}: T.${path}`);
    }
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
  for (const [language, {observed}] of Object.entries(LANGUAGES)) {
    assert.deepEqual(Object.keys(observed).sort(), [...words].sort(), language);
  }
});

test('OpenLayers\' own English words never reach the page', () => {
  // Its buttons have tooltips it writes itself, in English, unless it is given others.
  const controls = CODE.slice(CODE.indexOf('defaultControls({'));
  const given = controls.slice(0, controls.indexOf('}),'));
  for (const [option, text] of Object.entries({
    zoomInTipLabel: 'zoomIn', zoomOutTipLabel: 'zoomOut',
    'rotateOptions: {tipLabel': 'resetRotation', 'collapsible: false, tipLabel': 'attributions',
  })) {
    assert.ok(given.includes(`${option}: T.controls.${text}`), option);
  }
});

test('every language that has a file is in the list', () => {
  // Written and imported but not listed, it would leave its page in English, silently.
  const files = readdirSync(new URL('.', import.meta.url))
    .map((name) => /^text\.(\w+)\.js$/.exec(name)?.[1]).filter((code) => code && code !== 'test');
  assert.deepEqual(files.sort(), Object.keys(LANGUAGES).sort());
});

/** The names a function takes its values by, `({year, where}) => …`; null if it has none. */
function namesOf(f) {
  if (!/^\(\{/.test(f.toString())) return null;
  const names = new Set();
  try { f(new Proxy({}, {get: (_, name) => { names.add(name); }})); } catch { /* it had no values */ }
  return [...names].sort().join(', ');
}

/**
 * How a language's texts differ in shape from English's: an entry missing or left over, a
 * sentence where English has a function, values taken under other names, an empty text.
 *
 * Needed because a missing entry can be silent. A layer without a `seam` shows no note,
 * which is right for five layers and hides a lost warning on the other two (2). A clause
 * that waits for a value under the wrong name is never said, with nothing to show for it.
 */
function differences(texts, english, path = '') {
  const kind = (v) => (Array.isArray(v) ? 'array' : typeof v);
  if (kind(texts) !== kind(english)) return [`${path}: ${kind(texts)}, not ${kind(english)}`];
  if (kind(english) === 'function') {
    if (texts.length !== english.length) return [`${path}: takes ${texts.length} values, not ${english.length}`];
    const [has, wants] = [namesOf(texts), namesOf(english)];
    return has === wants ? [] : [`${path}: takes (${has}), not (${wants})`];
  }
  if (kind(english) !== 'object') return texts === '' ? [`${path}: empty`] : [];
  const keys = [...new Set([...Object.keys(english), ...Object.keys(texts)])];
  return keys.flatMap((key) => {
    const at = path ? `${path}.${key}` : key;
    if (!Object.hasOwn(texts, key)) return [`${at}: missing`];
    if (!Object.hasOwn(english, key)) return [`${at}: not in English`];
    return differences(texts[key], english[key], at);
  });
}

test('every language has the same entries as English', () => {
  for (const [language, texts] of Object.entries(LANGUAGES)) {
    assert.deepEqual(differences(texts, T), [], language);
  }
});

/* ----------------------------------------------------------- the sentences */

test('a list of basemaps reads as a list, whatever its length', () => {
  const say = (deeper) => T.basemapNotes.stretched({title: 'Map', deeper});
  const first = 'The Map basemap has no more detail at this zoom and is being stretched.';
  assert.equal(say([]), first);
  assert.equal(say(['Aerial']), `${first} Aerial go deeper.`);
  assert.equal(say(['A', 'B', 'C']), `${first} A, B and C go deeper.`);
});

/**
 * What the panel says in one state: functions of app.js, run for real with everything
 * around them replaced.
 */
function render(state, scope, texts = T, language = 'en', resolution = 0) {
  const names = ['renderGrowth', 'renderReadout', 'renderLegend', 'modeNote', 'readyText', 'precisionNote', 'caption'];
  const source = names.map((name) => {
    const start = CODE.indexOf(`function ${name}(`);
    return CODE.slice(start, start + CODE.slice(start).indexOf('\n}') + 2);
  }).join('\n');
  const seen = {};
  const el = (id) => (seen[id] ??= {innerHTML: '', setAttribute(name, value) { this[name] = value; }});
  const deps = {
    LAYERS, T: texts, state, number: numberFormat(language), el, signedChange,
    addedSince, totalAt, growthOf, curveSvg, decimalsFor, decadesShown: null,
    numberFormat, LANGUAGE: language, CHANGE_CLASSES, periodLabel: rangeFormat(language), C: {built: [], added: [], undated: [], green: []},
    toEpoch: (y) => y - 2015, epochLabel: (e) => `epoch ${e}`, sinceLabel: () => state.sinceYear,
    sliderYear: () => (state.mode === 'since' ? state.sinceYear : state.year), CADASTRE_BUCKETED_UNTIL: 1980, GHSL_UNRELIABLE_FROM: 2010, zoomedOut: () => resolution > 0,
    CADASTRE_MAJOR_BUCKETS: new Set([1900, 1960, 1980]), scope,
  };
  const notes = new Function(...Object.keys(deps), `${source}\nrenderReadout(scope); renderLegend();
    return [modeNote(), readyText(), precisionNote(), caption()];`)(...Object.values(deps));
  const plain = (html) => html.replace(/<\/div>|<\/tr>/g, '\n').replace(/<[^>]+>/g, '').trim();
  const chart = seen.growth.hidden ? null : [seen['growth-curve']['aria-label'],
    ...['title', 'half', 'decades', 'rounded', 'undated'].map((part) => plain(seen[`growth-${part}`].innerHTML))];
  return {readout: plain(seen.readout.innerHTML), legend: plain(seen.legend.innerHTML), notes, chart};
}

test('the GHSL layer warns in the years when it and the cadastre disagree, and only then', () => {
  const warning = (layer, year) => render({layer, year, mode: 'state', period: '2018-2021'},
                                          {label: '', stats: {surface_km2: {1975: 1, [year]: 2}}}).notes[2];
  assert.match(warning('density-trend', 2020), /not read this as a building boom/);
  assert.match(warning('density-trend', 2015), /2010 to 2020 this layer grows by \d+ km², while the cadastre records \d+ km²/);
  assert.equal(warning('density-trend', 2010), '');
  assert.equal(warning('density-current', 2020), '');
});

test('the caption says what the picture on screen can make a reader believe', () => {
  const caption = (state, resolution) => render({mode: 'state', year: 2015, period: '2018-2021', ...state},
    {label: '', stats: {extent_by_year: {2010: 1, 2015: 1}, surface_km2: {1975: 1, 2015: 1}}}, T, 'en', resolution).notes[3];
  // Zoomed out, a coarse square is coloured if anything in it is (issue #66).
  for (const layer of ['buildings-dated', 'settlement-era-a', 'settlement-era-b', 'covered-agriculture']) {
    assert.match(caption({layer}, 1), /look much fuller than they are.*covers \d+\.\d % of the land/, layer);
    assert.equal(caption({layer}, 0), '', layer);
  }
  // These two are averaged, not "coloured if anything is".
  for (const layer of ['density-current', 'density-trend']) assert.equal(caption({layer}, 1), '', layer);
  assert.match(caption({layer: 'loss-events'}, 1), /much more change than there is/);
  assert.equal(caption({layer: 'loss-events'}, 0), '');
  const since = (sinceYear) => caption({layer: 'buildings-dated', mode: 'since', sinceYear}, 0);
  assert.match(since(2015), /already had a building in 2015/);
  assert.equal(since(2000), '', 'the check against photographs was of 2015 to 2024');
  assert.equal(since(2024), '', 'nothing on screen is from the years that were checked');
});

test('a half-yearly date is named in the legend, not written as 2016.5', () => {
  const {legend} = render({layer: 'settlement-era-b', mode: 'state', year: 2016.5}, {label: '', stats: {extent_by_epoch: {1: 1}}});
  assert.match(legend, /First detected by epoch/);
  assert.doesNotMatch(legend, /2016\.5/);
});

test('the building layer does not call its undated outlines built', () => {
  // Three in ten (30 %) of those checked against photographs held no building (issue #71).
  const legend = (layer) => render({layer, mode: 'state', year: 2015}, {label: '', stats: {extent_by_year: {2015: 1}}}).legend;
  assert.match(legend('buildings-dated'), /without a year\. Some may not be buildings/);
  assert.doesNotMatch(legend('buildings-dated'), /Built, year unknown/);
  assert.match(legend('settlement-era-a'), /Built, year unknown/);
});

test('the readout says the whole sentence, on every kind of layer', () => {
  const on = (layer, mode, stats, more = {}) =>
    render({layer, mode, year: 2020, sinceYear: 2000, period: '2018-2021', ...more},
           {label: 'La Palma', stats}).readout;
  const series = {1990: 4, 2000: 1000, 2020: 2500.5};

  assert.equal(on('buildings-dated', 'state', {extent_by_year: series, undated_km2: 1.25}),
    '2,500.5 km²\nbuildings built or comprehensively rebuilt by 2020, La Palma · plus 1.25 km² of outlines without a year');
  assert.equal(on('buildings-dated', 'state', {extent_by_year: series, undated_km2: 0.004}),
    '2,500.5 km²\nbuildings built or comprehensively rebuilt by 2020, La Palma');
  assert.equal(on('settlement-era-a', 'since', {extent_by_year: series}),
    '1,500.5 km²\nsettled land first detected after 2000, La Palma'
    + ' · undated ground is excluded, it cannot be placed in a period');
  assert.equal(on('settlement-era-b', 'state', {extent_by_epoch: {5: 7}, greenhouse_removed_km2: 3}),
    '7 km²\nsettled land first detected by epoch 5, La Palma · 3 km² of greenhouses removed');
  assert.equal(on('settlement-era-b', 'state', {extent_by_epoch: {5: 7}, greenhouse_removed_km2: 0}),
    '7 km²\nsettled land first detected by epoch 5, La Palma');
  assert.equal(on('density-trend', 'state', {surface_km2: {1975: 2, 2020: 1}, observed: {2020: 'interpolated'}}),
    '1 km²\nbuilt surface in 2020, La Palma · -50 % since 1975 · estimated from images of other years');
  assert.equal(on('density-trend', 'state', {surface_km2: {1975: 1000, 2020: 999}}),
    '999 km²\nbuilt surface in 2020, La Palma · +0 % since 1975', 'a fall that rounds to zero');
  // 2020 is not an observation: the page says only 1975, 1990 and 2000 are.
  assert.match(on('density-trend', 'state', {surface_km2: {1975: 1, 2020: 2}, observed: {2020: 'near-observed'}}),
    /\+100 % since 1975 · estimated: the closest images are from 2014 and 2018$/);
  assert.equal(on('density-trend', 'state', {surface_km2: {1975: 76}, observed: {1975: 'observed'}}, {year: 1975}),
    '76 km²\nbuilt surface in 1975, La Palma · from images of that year', 'no growth since itself');
  assert.equal(on('density-trend', 'state', {surface_km2: {1975: 0, 2020: 0}}),
    '0 km²\nbuilt surface in 2020, La Palma');
  assert.equal(on('covered-agriculture', 'state', {area_km2: 6, survey_year: '2021–2025'}),
    '6 km²\ncovered agriculture (greenhouses), La Palma · surveyed 2021–2025');
  assert.equal(on('density-current', 'state', {}), '', 'no figure is no line, not a dash');
  assert.equal(on('loss-events', 'state', {change_km2: {'2018-2021': {new_cover_km2: 1.5, loss_of_cover_km2: 0.001}}}),
    'Built-up change 2018–2021, La Palma\n+1.5 km² new, under 0.01 km² lost');
});

test('the chart says what it shows, of the same area as the number, on the building layer only', () => {
  const stats = {extent_by_year: {1900: 4, 1950: 10, 1990: 1000, 2005: 2000, 2020: 2500.5, 2024: 2500.503}, undated_km2: 1.25};
  const on = (layer, more = {}) => render({layer, mode: 'state', year: 1990, sinceYear: 1950},
                                          {label: 'La Palma', stats: {...stats, ...more}}).chart;
  const [curve, title, half, decades, rounded, undated] = on('buildings-dated');
  assert.equal(curve, 'Curve of the area of the buildings with a year: 4 km² up to 1900, 1,000 km² up to 1990, 2,500.5 km² up to 2026.');
  assert.equal(title, 'Growth, La Palma');
  assert.equal(half, 'Of the building area with a year, 80 % was built or comprehensively rebuilt by 2005.');
  const rows = decades.split(/\n(?=\d{4}–)/).map((row) => row.replace('\n', ' | '));
  assert.deepEqual([rows[0], rows[1], rows[5]], ['Up to 19004.00', '1901–19100.00 | 4.00', '1941–19506.00 | 10.00']);
  assert.deepEqual(rows.slice(-2), ['2011–2020500.50 | 2,500.50', '2021–2026,unfinishedunder 0.01 | 2,500.50']);
  assert.match(rounded, /^The register rounded many of the years up to 1980\./);
  assert.equal(undated, 'Not in the chart: 1.25 km² of outlines without a year.');
  assert.equal(on('buildings-dated', {undated_km2: 0.001})[5], '', 'an amount that would print as 0');

  // Every row of the table has the same decimals, and a small area has one more.
  const amounts = (extent_by_year) => on('buildings-dated', {extent_by_year})[3]
    .replace(/^Up to \d{4}|^\d{4}–\d{4}(,unfinished)?/gm, '').match(/[\d.,]+/g);
  for (const [series, decimals] of [[{1900: 1, 1930: 1.8, 1960: 4.8, 2020: 103.114}, 2],
                                    [{1900: 0.01, 1930: 0.02, 1960: 0.0202, 2020: 0.3}, 3]]) {
    const all = amounts(series);
    assert.equal(all.length, 27);
    for (const text of all) assert.match(text, new RegExp(`^\\d+\\.\\d{${decimals}}$`), `of ${all}`);
  }
  assert.match(on('buildings-dated', {extent_by_year: {1900: 0.01, 1960: 0.0104, 2020: 0.3}})[3], /under 0\.001/);

  // A total too small to print says so, like an amount: "0.00" beside "under 0.01" is a riddle.
  const tiny = on('buildings-dated', {extent_by_year: {1900: 0, 1910: 0.002, 2020: 2}})[3];
  assert.match(tiny, /^Up to 19000\.00\n1901–1910under 0\.01\nunder 0\.01\n/);

  // Half of the area is said to have no year, and the sentence is only about the rest.
  const [, , ofDated, , , left] = on('buildings-dated', {extent_by_year: {1900: 0, 1999: 0.027, 2020: 0.05}, undated_km2: 0.05});
  assert.equal(ofDated, 'Of the building area with a year, half (46 %) was built or comprehensively rebuilt after 1999.');
  assert.equal(left, 'Not in the chart: 0.05 km² of outlines without a year.');

  // For a screen reader, "Added since" also says the number that the red part is.
  const since = render({layer: 'buildings-dated', mode: 'since', year: 1990, sinceYear: 1990}, {label: 'La Palma', stats});
  assert.match(since.chart[0], / 2,500\.5 km² up to 2026\. Added after 1990: 1,500\.5 km²\.$/);
  assert.match(since.readout, /^1,500\.5 km²/);

  const halves = (extent_by_year) => on('buildings-dated', {extent_by_year})[2];
  assert.equal(halves({1900: 1, 1987: 51, 2020: 100}), 'Of the building area with a year, half (49 %) was built or comprehensively rebuilt after 1987.');
  assert.equal(halves({1900: 1, 1975: 52, 2020: 100}), 'Of the building area with a year, half (48 %) was built or comprehensively rebuilt after about 1975.');
  assert.equal(halves({1900: 30, 1960: 70, 2020: 100}), 'Of the building area with a year, 70 % was built or comprehensively rebuilt by about 1960.');

  assert.equal(on('buildings-dated', {extent_by_year: {1900: 0, 2026: 0}}), null, 'no building in view');
  for (const layer of Object.keys(LAYERS).filter((id) => id !== 'buildings-dated')) assert.equal(on(layer), null, layer);
});

/**
 * Every sentence of a language, said once with all its values, that has a hole in it.
 * The entries can all be there and still be wrong: a function that reads `period` under
 * another name has the right shape and says "undefined".
 */
function holes(language, original) {
  // Each function is watched while it is used, because an empty or missing sentence
  // leaves no trace in the text around it.
  const silent = new Set();
  const watch = (v, path) => {
    if (typeof v === 'function') {
      return (...args) => {
        const sentence = v(...args);
        if (typeof sentence !== 'string' || !sentence.trim()) silent.add(`${path}: says nothing`);
        return sentence;
      };
    }
    return typeof v === 'object'
      ? Object.fromEntries(Object.entries(v).map(([k, x]) => [k, watch(x, path ? `${path}.${k}` : k)])) : v;
  };
  const texts = watch(original, '');
  const series = {1990: 4, 2000: 1000, 2020: 2500.5};
  const stats = {
    year: {extent_by_year: series, undated_km2: 1.25},
    epoch: {extent_by_epoch: {5: 7}, greenhouse_removed_km2: 3},
    trend: {surface_km2: {1975: 2, 2020: 3}, observed: {2020: 'interpolated'}},
    change: {change_km2: {'2018-2021': {new_cover_km2: 1.5, loss_of_cover_km2: 0.001}}},
  };
  const said = {};
  for (const [layer, {kind}] of Object.entries(LAYERS)) {
    for (const mode of ['state', 'since']) {
      if (mode === 'since' && !['year', 'epoch'].includes(kind)) continue;
      for (const year of [1900, 1950, 2020]) {
        const state = {layer, mode, year, sinceYear: 2000, period: '2018-2021'};
        // `area` is the caption of a layer without a series, with each of its extras.
        for (const s of [stats[kind] ?? {}, {area_km2: 6, survey_year: 2022},
                         {area_km2: 6, greenhouse_removed_km2: 3},
                         {area_km2: 6, 'pre-2016, undated': 1, dated_share_pct: 24.5}]) {
          const {readout, legend, notes, chart} = render(state, {label: 'La Palma', stats: s}, texts, language);
          said[`${layer}, ${mode}, ${year}, ${Object.keys(s)}`] = [readout, legend, ...notes, ...(chart ?? [])].join('\n');
        }
      }
    }
  }
  const {where, basemapNotes: b, status} = texts;
  Object.assign(said, {
    where: [where.inView, where.nowhere, where.all(8), where.all(12), where.count(5),
            ...[1, 2, 3].map((n) => where.these(['A', 'B', 'C'].slice(0, n)))].join('\n'),
    basemaps: [b.unavailable, b.failed({title: 'Map'}), b.photograph(2015), b.nearestPhotograph({year: 2015, flights: [2015, 2018]}),
               ...[0, 1, 3].map((n) => b.stretched({title: 'Map', deeper: ['A', 'B', 'C'].slice(0, n)}))].join('\n'),
    status: [status.loading, status.catalogueNotFound(['here', 'there']),
             ...['notPublished', 'rasterUnreadable', 'catalogueUnreadable']
               .map((name) => status[name]('a reason'))].join('\n'),
  });
  return [...silent, ...Object.entries(said)
    .filter(([, text]) => /undefined|null|NaN|\[object|=>/.test(text)).map(([name]) => name)];
}

test('no sentence has a hole in it, in any language', () => {
  for (const [language, texts] of Object.entries(LANGUAGES)) {
    assert.deepEqual(holes(language, texts), [], language);
  }
});

test('a language with something missing is caught', () => {
  // A made-up second language: English with one thing wrong at a time.
  const copy = (v) => (typeof v === 'object'
    ? Object.fromEntries(Object.entries(v).map(([k, x]) => [k, copy(x)])) : v);
  const with_ = (change) => { const texts = copy(T); change(texts); return texts; };
  assert.deepEqual(differences(copy(T), T), []);
  assert.deepEqual(holes('xx', copy(T)), []);

  const shape = (change) => differences(with_(change), T);
  assert.deepEqual(shape((t) => { delete t.layers['settlement-era-a'].seam; }),
                   ['layers.settlement-era-a.seam: missing']);
  assert.deepEqual(shape((t) => { delete t.layers['buildings-dated'].sinceNote; }),
                   ['layers.buildings-dated.sinceNote: missing']);
  for (const group of ['legend', 'precision', 'where', 'controls', 'problems']) {
    assert.deepEqual(shape((t) => { t[group] = {}; }).sort(),
                     Object.keys(T[group]).map((k) => `${group}.${k}: missing`).sort());
  }
  assert.deepEqual(shape((t) => { t.legend.extra = 'x'; }), ['legend.extra: not in English']);
  assert.deepEqual(shape((t) => { t.legend.sealed = ''; }), ['legend.sealed: empty']);
  assert.deepEqual(shape((t) => { t.under = 'under'; }), ['under: string, not function']);
  assert.deepEqual(shape((t) => { t.legend.surface = () => 'x'; }),
                   ['legend.surface: takes 0 values, not 1']);

  // A value taken under a name app.js does not use: said as "undefined", or not at all.
  assert.deepEqual(shape((t) => { t.layers['loss-events'].changeIn = ({periodo, where}) => `${periodo} ${where}`; }),
                   ['layers.loss-events.changeIn: takes (periodo, where), not (period, where)']);
  assert.deepEqual(shape((t) => {
    t.layers['density-current'].area = ({where, invernaderos}) => where + (invernaderos ? ` ${invernaderos}` : '');
  }), ['layers.density-current.area: takes (invernaderos, where), not (datedShare, greenhouses, survey, where)']);
  // The right shape, and a sentence that is never said.
  for (const nothing of [undefined, null, '', ' ']) {
    assert.deepEqual(holes('xx', with_((t) => { t.status.rasterUnreadable = (reason) => nothing; })),
                     ['status.rasterUnreadable: says nothing']);
    assert.ok(holes('xx', with_((t) => { t.where.all = (total) => nothing; }))
      .includes('where.all: says nothing'));
    assert.ok(holes('xx', with_((t) => { t.precision.decade = (until) => nothing; }))
      .includes('precision.decade: says nothing'));
  }
  // The right shape, and a sentence that still comes out wrong.
  const wrong = with_((t) => { t.legend.surface = (year) => `m² ${year.anyo}`; });
  assert.deepEqual(differences(wrong, T), []);
  assert.ok(holes('xx', wrong).some((name) => name.startsWith('density-trend')));
});

test('the sentences the map builds are right in Spanish', () => {
  const es = textsOf('es');
  const on = (layer, mode, stats, more = {}) => render({layer, mode, year: 2020, sinceYear: 2000, period: '2018-2021', ...more},
    {label: more.where ?? 'La Palma', stats}, es, 'es');
  const series = {1900: 4, 1990: 1000, 2000: 12345, 2020: 23456.5};

  assert.equal(on('buildings-dated', 'state', {extent_by_year: series, undated_km2: 1.25}).readout,
    '23\u202f456,5 km²\nedificios construidos o rehabilitados integralmente hasta 2020, La Palma · más 1,25 km² de contornos sin año');
  assert.equal(on('settlement-era-b', 'state', {extent_by_epoch: {5: 7}, greenhouse_removed_km2: 3}).readout,
    '7 km²\nterreno en zonas construidas detectado por primera vez en epoch 5 o antes, La Palma · se han quitado 3 km² de invernaderos');
  assert.equal(on('density-trend', 'state', {surface_km2: {1975: 2, 2020: 1}, observed: {2020: 'interpolated'}}).readout,
    '1 km²\nsuperficie cubierta por edificios en 2020, La Palma · -50 % desde 1975 · estimación a partir de imágenes de otros años');
  assert.equal(on('covered-agriculture', 'state', {area_km2: 6, survey_year: '2021–2025'}).readout,
    '6 km²\ninvernaderos, La Palma · datos de 2021-2025');
  assert.equal(on('loss-events', 'state', {change_km2: {'2018-2021': {new_cover_km2: 1.5, loss_of_cover_km2: 0.001}}}).readout,
    'Cambio del suelo construido, 2018-2021, La Palma\n+1,5 km² nuevos, menos de 0,01 km² perdidos');

  const chart = (extent_by_year) => on('buildings-dated', 'state', {extent_by_year}).chart;
  assert.equal(chart({1900: 1, 1987: 51, 2020: 100})[2],
    'Del área de los edificios con año, la mitad (49 %) se construyó o se rehabilitó integralmente después de 1987.');
  assert.equal(chart({1900: 1, 1975: 52, 2020: 100})[2],
    'Del área de los edificios con año, la mitad (48 %) se construyó o se rehabilitó integralmente después de 1975, aproximadamente.');
  assert.equal(chart({1900: 30, 1960: 70, 2020: 100})[2],
    'Del área de los edificios con año, el 70 % se construyó o se rehabilitó integralmente hacia 1960 o antes.');
  assert.equal(chart({1900: 1, 2005: 80, 2020: 100})[2],
    'Del área de los edificios con año, el 80 % se construyó o se rehabilitó integralmente en 2005 o antes.');
  const rows = chart(series)[3];
  assert.match(rows, /^Hasta 1900/);
  assert.match(rows, /1901-1910/);
  assert.match(rows, /2021-2026,década incompleta/);
  const since = on('buildings-dated', 'since', {extent_by_year: series}).chart[0];
  assert.match(since, /Añadido después de 2000: 11\u202f111,5 km²\.$/);

  const {where} = es;
  assert.deepEqual([where.all(8), where.count(5), where.these(['La Gomera', 'El Hierro']), where.these(['A', 'B', 'C']), where.these(['A'])],
    ['las ocho islas', '5 islas', 'La Gomera y El Hierro', 'A, B y C', 'A']);
  assert.equal(es.basemapNotes.stretched({title: 'Mapa', deeper: ['Foto aérea']}),
    'El mapa de fondo «Mapa» no tiene más detalle a esta escala, y se está ampliando. Con más detalle: Foto aérea.');
});

test('an area too small to print is not said to be nothing, in any language, and nothing is 0', () => {
  // La Graciosa in 1900: "0 km²" over a table that said 0.004.
  const least = {en: 'under 0.01 km²', es: 'menos de 0,01 km²'};
  for (const [language, texts] of Object.entries(LANGUAGES)) {
    const say = (layer, mode, stats) => render({layer, mode, year: 1900, sinceYear: 2015, period: '2018-2021'},
                                               {label: 'La Graciosa', stats}, texts, language);
    const first = (...args) => say(...args).readout.split('\n')[0];
    const village = {extent_by_year: {1900: 0.004, 2015: 0.2, 2020: 0.2003}};
    for (const layer of ['buildings-dated', 'settlement-era-a']) {
      assert.equal(first(layer, 'state', village), least[language], `${language}, ${layer}`);
      assert.equal(first(layer, 'since', village), least[language], `${language}, ${layer}, since`);
      assert.equal(first(layer, 'state', {extent_by_year: {1900: 0, 2020: 1}}), '0 km²');
      assert.equal(first(layer, 'since', {extent_by_year: {1900: 0.004, 2015: 0.2}}), '0 km²');
      assert.equal(first(layer, 'state', {extent_by_year: {1900: 0.005}}), language === 'es' ? '0,01 km²' : '0.01 km²');
    }
    assert.equal(first('covered-agriculture', 'state', {area_km2: 0.001}), least[language]);
    assert.equal(first('covered-agriculture', 'state', {area_km2: 0}), '0 km²');
    // A screen reader hears the same of the curve.
    assert.ok(say('buildings-dated', 'state', village).chart[0].includes(least[language]), language);
  }
});

test('no file of the map uses a function that iPhones before iOS 15.4 do not have', () => {
  // The browser test takes them away and starts the map. This reads the sentences it never says,
  // such as those of an error.
  const files = readdirSync(new URL('.', import.meta.url))
    .filter((name) => /^(app|count|change|growth|number|text(\.\w+)?)\.js$/.test(name) && !name.includes('test'));
  assert.ok(files.length >= 8, files.join());
  for (const file of files) {
    const code = readFileSync(new URL(file, import.meta.url), 'utf8').replace(/\/\*[\s\S]*?\*\//g, '').replace(/^\s*\/\/.*$/gm, '');
    assert.deepEqual(code.match(/\.at\(|\bhasOwn\(|\.(findLast|toSorted|toReversed|replaceAll)\(|\bstructuredClone\(/g), null, file);
  }
});

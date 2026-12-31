/** The link to a view (link.js): what it says, what it opens, and what it does with nonsense. */
import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {getForViewAndSize} from 'ol/extent.js';
import {placeText, writeLink, readLink, pageAddress, copyText} from './link.js';

const CODE = readFileSync(new URL('./app.js', import.meta.url), 'utf8')
  .replace(/\/\*[\s\S]*?\*\//g, '')
  .replace(/^\s*\/\/.*$/gm, '');
const table = (name) => new Function('CADASTRE_LAST_YEAR',
  `return ${CODE.match(new RegExp(`^const ${name} = (\\{[\\s\\S]*?\\n\\});`, 'm'))[1]}`)(2026);
const layers = table('LAYERS'), basemaps = table('BASEMAPS');
// The map reads this layer's newest date from the published statistics (followTracker in app.js).
layers['settlement-era-b'].max = layers['settlement-era-b'].start = 2026.5;
const periodsOf = (id) => (id === 'loss-events' ? ['2018-2021', '2021-2024'] : []);
const read = (hash) => readLink(hash, {layers, basemaps, periodsOf, maxZoom: 19});

const OPENING = {layer: 'buildings-dated', basemap: 'light', readable: true};
const LAS_PALMAS = {lat: 28.1235, lon: -15.4363, zoom: 13.5};

test('links that somebody has kept open the same view, for ever', () => {
  // NEVER change or take out a link. These are in papers and in messages. To change the form of
  // new links, add the new ones, and go on reading these. Only the background that one opens may
  // change, to the closest one, when that background goes.
  const kept = {
    '#layer=buildings-dated&year=2026&basemap=light': {year: 2026},
    '#layer=buildings-dated&year=1990&lat=28.1235&lon=-15.4363&zoom=13.5&basemap=pnoa':
      {year: 1990, place: LAS_PALMAS, basemap: 'pnoa'},
    '#layer=buildings-dated&since=1990&lat=28.1235&lon=-15.4363&zoom=13.5&basemap=pnoaYear':
      {since: 1990, place: LAS_PALMAS, basemap: 'pnoaYear'},
    '#layer=settlement-era-a&since=2000&basemap=satellite': {layer: 'settlement-era-a', since: 2000, basemap: 'pnoa'},
    '#layer=settlement-era-b&year=2016-07&basemap=light': {layer: 'settlement-era-b', year: 2016.5},
    '#layer=settlement-era-b&since=2019-01&basemap=light': {layer: 'settlement-era-b', since: 2019},
    // Copied when January 2026 was the newest map, and it must not move to July with the data.
    '#layer=settlement-era-b&year=2026-01&basemap=light': {layer: 'settlement-era-b', year: 2026},
    '#layer=settlement-era-b&year=2026-07&basemap=light': {layer: 'settlement-era-b', year: 2026.5},
    '#layer=covered-agriculture&basemap=light': {layer: 'covered-agriculture'},
    '#layer=density-current&lat=28.1235&lon=-15.4363&zoom=13.5&basemap=light': {layer: 'density-current', place: LAS_PALMAS},
    '#layer=density-trend&year=1975&basemap=light': {layer: 'density-trend', year: 1975},
    '#layer=loss-events&period=2018-2021&basemap=light': {layer: 'loss-events', period: '2018-2021'},
  };
  assert.ok(!('satellite' in basemaps), 'the background is back, and the link of it opens another');
  for (const [link, view] of Object.entries(kept)) assert.deepEqual(read(link), {...OPENING, ...view}, link);
});

test('every view the map can show is written in a link that opens it', () => {
  let views = 0;
  for (const [layer, def] of Object.entries(layers)) {
    const step = def.kind === 'epoch' ? 0.5 : 1, years = [...(def.epochs ?? [])];
    if (!def.epochs) for (let y = def.min; y <= def.max; y += step) years.push(y);
    for (const mode of def.epochs || !years.length ? ['state'] : ['state', 'since']) {
      for (const year of years.length ? years : [undefined]) {
        for (const period of def.kind === 'change' ? periodsOf(layer) : [undefined]) {
          for (const place of [undefined, LAS_PALMAS]) {
            for (const basemap of Object.keys(basemaps)) {
              const link = writeLink({layer, kind: def.kind, mode, year, period, basemap, place: place ? placeText(place) : null});
              const chosen = {[mode === 'since' ? 'since' : 'year']: year, period, place};
              for (const name of Object.keys(chosen)) if (chosen[name] === undefined) delete chosen[name];
              assert.deepEqual(read(`#${link}`), {layer, basemap, readable: true, ...chosen}, link);
              assert.match(link, /^[\w=&.-]+$/, 'a character that some program would change');
              views += 1;
            }
          }
        }
      }
    }
  }
  assert.ok(views > 2000, `only ${views} views`);
});

test('the year is always in the link, because the one the map opens on moves with the data', () => {
  const view = {layer: 'buildings-dated', kind: 'year', mode: 'state', year: 2026, place: null, basemap: 'light'};
  assert.equal(writeLink(view), 'layer=buildings-dated&year=2026&basemap=light');
});

test('a place is as exact as a pixel of the screen, and no more', () => {
  const at = (zoom) => placeText({lat: 28.123456789, lon: -15.987654321, zoom});
  assert.equal(at(8.2137), 'lat=28.123&lon=-15.988&zoom=8.21');
  assert.equal(at(13), 'lat=28.1235&lon=-15.9877&zoom=13');
  assert.equal(at(19), 'lat=28.123457&lon=-15.987654&zoom=19');
  for (let zoom = 0; zoom <= 19; zoom += 0.37) {
    const pixel = 360 / 256 / 2 ** zoom, {place} = read(`#${at(zoom)}`);
    assert.ok(Math.abs(place.lat - 28.123456789) <= 0.51 * pixel, `zoom ${zoom}: ${place.lat}`);
    assert.ok(Math.abs(place.lon + 15.987654321) <= 0.51 * pixel, `zoom ${zoom}: ${place.lon}`);
    // Opened, and written again: the same words, or the address would change by itself.
    assert.equal(placeText(place), at(zoom));
    assert.equal(placeText({...place, zoom: place.zoom - 1e-12}), at(zoom), 'the map gives back a hair less');
  }
});

test('a link without some part opens the rest, and is not called wrong', () => {
  assert.deepEqual(read(''), OPENING);
  assert.deepEqual(read('#'), OPENING);
  assert.deepEqual(read('#layer=loss-events'), {...OPENING, layer: 'loss-events'});
  assert.deepEqual(read('#year=1950'), {...OPENING, year: 1950});
  assert.deepEqual(read('#lat=28.1235&lon=-15.4363&zoom=13.5'), {...OPENING, place: LAS_PALMAS});
  // Something a later version of the site may add, or another program.
  assert.deepEqual(read('#layer=buildings-dated&year=1950&colour=blue&r=0.5'), {...OPENING, year: 1950});
  assert.deepEqual(read('#about'), OPENING);
});

test('a link that another program has written its own way opens the same view', () => {
  const link = '#layer=settlement-era-b&since=2019-07&lat=28.1235&lon=-15.4363&zoom=13.5&basemap=pnoa';
  const view = {layer: 'settlement-era-b', since: 2019.5, place: LAS_PALMAS, basemap: 'pnoa', readable: true};
  assert.deepEqual(read(link), view);
  for (const written of [link.replaceAll('&', '&amp;'), link.replaceAll('&', '%26'), link.replaceAll('=', '%3D'),
                         link.replaceAll('&', '%26').replaceAll('=', '%3d'), link.replaceAll('&', '%26amp%3B'),
                         `#${encodeURIComponent(link.slice(1))}`]) {
    assert.deepEqual(read(written), view, written);
  }
});

test('what is wrong in a link is left out or put at the nearest, and said', () => {
  const wrong = {
    // A layer we no longer have: its year must not choose a year on another layer.
    '#layer=gone&year=1950&since=1950&period=2018-2021&lat=28.1235&lon=-15.4363&zoom=13.5&basemap=pnoa': {place: LAS_PALMAS, basemap: 'pnoa'},
    '#layer=': {}, '#layer=Buildings-dated': {}, '#layer=constructor': {}, '#layer=__proto__&basemap=toString': {},
    '#basemap=light.': {}, '#basemap=pnoayear': {},
    '#year=1850': {year: 1900}, '#year=9999': {year: 2026}, '#year=1990-07': {year: 1990},
    '#layer=settlement-era-a&year=2026': {layer: 'settlement-era-a', year: 2015},
    '#layer=settlement-era-b&year=2016': {layer: 'settlement-era-b', year: 2016.5},
    '#layer=density-trend&year=1998': {layer: 'density-trend', year: 2000},
    '#layer=density-trend&since=1990': {layer: 'density-trend'},
    '#layer=density-current&year=1990': {layer: 'density-current'},
    '#layer=loss-events&period=2018': {layer: 'loss-events'}, '#period=2018-2021': {},
    '#year=1990&since=1980': {year: 1990}, '#year=0000': {},
    '#lat=28&lon=-15': {}, '#zoom=12': {}, '#lat=28&lon=-15&zoom=': {},
    '#lat=91&lon=-15&zoom=9': {}, '#lat=28&lon=-181&zoom=9': {}, '#lat=28&lon=-15&zoom=-1': {},
    '#lat=28.1235&lon=-15.4363&zoom=25': {place: {...LAS_PALMAS, zoom: 19}},
  };
  for (const bad of ['NaN', 'Infinity', '1e3', '0x10', ' ', '1990;', '19.90', '-1990', '١٩٩٠', '%', '%00', '<b>1990</b>', '9'.repeat(5000)]) {
    wrong[`#year=${bad}`] = {};
    wrong[`#lat=${bad.replace('19.90', '1.2.3')}&lon=-15&zoom=9`] = {};
  }
  for (const [link, view] of Object.entries(wrong)) {
    assert.deepEqual(read(link), {...OPENING, readable: false, ...view}, link.slice(0, 80));
  }
});

test('a link that programs encoded once, twice or three times is read as it was', () => {
  const link = 'layer=settlement-era-b&since=2019-07&lat=28.1235&lon=-15.4363&zoom=13.5&basemap=pnoa', seen = read(`#${link}`);
  assert.equal(seen.layer, 'settlement-era-b');
  let again = link;
  for (let times = 1; times <= 3; times++) {
    again = encodeURIComponent(again);
    assert.deepEqual(read(`#${again}`), seen, again);
  }
  assert.equal(read('#layer%253Dgone').readable, false, 'a part that cannot be read is not said');
});

test('a link is read whole however its "&" was written for a web page, once or twice', () => {
  const link = '#layer=settlement-era-b&since=2019-07&lat=28.1235&lon=-15.4363&zoom=13.5&basemap=pnoa', seen = read(link);
  for (const and of ['&amp;', '&AMP;', '&amp;amp;', '&#38;', '&#038;', '&#x26;', '&#x0026;', '&amp;#38;', '&#38;amp;', '%26amp%3B', '%26%2338%3B', '%2526amp%253B']) {
    assert.deepEqual(read(link.replaceAll('&', and)), seen, and);
  }
});

test('nothing from a link comes out as it went in, but for a word of ours or a number', () => {
  const poison = '"><img src=x onerror=alert(1)>', names = ['layer', 'year', 'since', 'period', 'lat', 'lon', 'zoom', 'basemap', 'x'];
  const view = read(`#${new URLSearchParams(names.map((name) => [name, poison]))}`);
  assert.deepEqual(view, {...OPENING, readable: false});
});

test('the link that is given away has the one address of the page', () => {
  const canonical = 'https://sensisat.org/es/';
  const at = (href) => pageAddress(new URL(href), canonical);
  assert.equal(at('https://sensisat.org/es/?utm_source=x#year=1990'), canonical);
  assert.equal(at('https://www.sensisat.org/es/index.html'), canonical);
  assert.equal(at('http://127.0.0.1:8777/viewer/es/?a=b#c'), 'http://127.0.0.1:8777/viewer/es/');
  assert.equal(at('https://sensisat.org.example.com/es/'), 'https://sensisat.org.example.com/es/');
  assert.equal(pageAddress(new URL('https://sensisat.org/'), undefined), 'https://sensisat.org/');
});

test('a browser without a clipboard is one that refuses, not an error', async () => {
  await assert.rejects(copyText('a link'));
});

test('everything a visitor can do to the view reaches the address', () => {
  const after = (start, end) => { const at = CODE.indexOf(start); assert.ok(at >= 0, start); return CODE.slice(at, CODE.indexOf(end, at)); };
  for (const [start, end] of [["map.on('moveend', () => { scheduleScope();", '\n'], ['b.onclick = () => { setBasemap', '\n'], ['layerSel.onchange', '\n'],
                              ['state.mode = b.dataset.mode;', '\n    };'], ["el('year').oninput", '\n  };'], ['b.onclick = () => { setPeriod', '\n']]) {
    assert.ok(after(start, end).includes('noteView()'), `${start} does not`);
  }
  assert.ok(!/pushState|location\.hash\s*=|location\.(assign|replace)/.test(CODE), 'the Back button would walk through every move');
});

test('the number is counted over the ground that the link gives, so the link opens on the same number', () => {
  assert.ok(/const extent = extentOnScreen\(\);/.test(CODE), 'the count no longer uses it');
  const source = ['const here = ', 'const placeNow = ', 'function extentOnScreen() {'].map((start) => {
    const at = CODE.indexOf(start), end = start.startsWith('function') ? '\n}' : ';\n';
    assert.ok(at >= 0, start);
    // `here` is an arrow with a body.
    return CODE.slice(at, CODE.indexOf(start === 'const here = ' ? '\n};' : end, at) + 3);
  }).join('\n');
  const extentOf = ({lat, lon, zoom}) => new Function('map', 'placeText', 'getForViewAndSize', `${source}\nreturn extentOnScreen();`)({
    getSize: () => [940, 800],
    getView: () => ({getCenter: () => [lon, lat], getZoom: () => zoom,
                     getResolutionForZoom: (z) => 360 / 256 / 2 ** z}),
  }, placeText, getForViewAndSize);
  for (const seen of [{lat: 28.12345678, lon: -15.43210987, zoom: 13.4567}, {lat: 27.9999999, lon: -16.0000001, zoom: 9.005},
                      {lat: 28.5, lon: -17.123456789, zoom: 18.999}]) {
    const {place} = read(`#${placeText(seen)}`), real = extentOf(seen);
    assert.deepEqual(extentOf(place), real);
    const pixel = 360 / 256 / 2 ** seen.zoom;
    assert.ok(Math.abs((real[0] + real[2]) / 2 - seen.lon) < 0.51 * pixel, 'it is not the place on screen');
  }
});

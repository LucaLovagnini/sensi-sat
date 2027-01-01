/**
 * What the map says when a file does not come, or when the browser cannot draw (issue #65).
 *
 * Each test blocks a file or holds its answer back, reads the message, and lets the file
 * through. Fifteen seconds of waiting are a jump of the page's own clock.
 */
import test, {after, before} from 'node:test';
import assert from 'node:assert/strict';
import {CANVASES, ENGINE, drawn, open, publishedTotal, start, stop, wire} from './site.mjs';
import {numberFormat} from '../number.js';
import {textsOf} from '../text.js';

const PHONE = {width: 390, height: 844, touch: true}, DESKTOP = {width: 1280, height: 800};
const SCREENS = {
  'a phone': PHONE, 'a phone with wide letters': {...PHONE, wide: true},
  'a small phone': {width: 360, height: 640, touch: true},
  'a small phone with wide letters': {width: 360, height: 640, touch: true, wide: true},
  'a very small phone': {width: 320, height: 568, touch: true},
  'a very small phone with wide letters': {width: 320, height: 568, touch: true, wide: true},       // as on Linux
  'a phone on its side': {width: 844, height: 390, touch: true},
  'an enlarged page': {width: 195, height: 422, touch: true},
  'an enlarged page on its side': {width: 422, height: 195, touch: true},
  'an enlarged desktop': {width: 640, height: 400}, 'a narrow desktop': {width: 800, height: 700},
  'a low laptop': {width: 1280, height: 720}, 'a desktop': DESKTOP, 'a desktop with wide letters': {...DESKTOP, wide: true},
};
const both = (screens) => Object.entries(screens).flatMap(([name, screen]) =>
  [[name, {...screen, language: 'en'}], [`${name}, in Spanish`, {...screen, language: 'es'}]]);
const TENERIFE = [-16.5, 28.3];
const RASTER = /\/data\/[^/]+\.tif$/, INDEX = /\/index\.json$/, LIST = /\/(index|catalog)\.json$/;
const only = (id) => new RegExp(`/data/${id}\\.tif$`);

/** What a browser, OpenLayers and the page then write in the console: right, and no surprise. */
const FAILED = [
  /^console: Failed to load resource: [^]*\((http:\/\/127\.0\.0\.1:\d+\/data\/|https:\/\/data\.sensisat\.org\/)[^)]*\)$/,
  /^console: [^]*(Request failed|no catalogue found in|no se encontró ningún catálogo)[^]*\(http:\/\/127\.0\.0\.1:\d+\/app\.bundle\.js\)$/,
  /^a request to another machine: https:\/\/data\.sensisat\.org\/versions\/[\d-]+\/(index|catalog)\.json$/,
  // Of an error Firefox prints no more than this, and the refusal as one of the other machine.
  /^console: (Aggregate)?Error \(http:\/\/127\.0\.0\.1:\d+\/app\.bundle\.js\)$/,
  /^console: \[JavaScript Error: "Cross-Origin Request Blocked: [^"]*(\/data\/|data\.sensisat\.org)[^]*$/,
];

before(start);
after(stop);

/**
 * Open the map with the files that match `wanted` in the hands of the test. `files.now` is what
 * happens to each request for one: 'fail', 'hold' until release(), or 'pass'. With `opens` the
 * start of a file always passes: the map can open it, and not read the rest. `hash` is the link
 * to a view that the address holds.
 */
function visit({language = 'en', opens = false, hash = '', also = [], ...screen}, wanted, now, use) {
  const held = [];
  const files = {now, opens, asked: 0, release: () => Promise.all(held.splice(0).map((route) => route.continue()))};
  return open((language === 'en' ? '/' : `/${language}/`) + hash, {...screen, expected: [...FAILED, ...also], prepare: async (page) => {
    await page.clock.install();
    await page.route(wanted, (route) => {
      if (files.opens && route.request().headers().range === 'bytes=0-65535') return route.continue();
      files.asked += 1;
      if (files.now === 'hold') { held.push(route); return undefined; }
      return files.now === 'fail' ? route.abort() : route.continue();
    });
  }}, (page) => use(page, files, textsOf(language)));
}
const message = (page) => page.locator('#map-message');
const retry = (page) => message(page).getByRole('button');
const press = (page, {touch}) => (touch ? retry(page).tap() : retry(page).click());
/** Wait until the message is this one, or with null until there is none. */
const says = (page, words) => page.waitForFunction((wanted) => {
  const box = document.querySelector('#map-message');
  return box.querySelector('[role=status]').textContent === (wanted ?? '') && (box.getBoundingClientRect().height > 0) === Boolean(wanted);
}, words).catch(async (error) => {
  throw new Error(`the message is "${await message(page).textContent()}" and not "${words}"`, {cause: error});
});
const number = (page) => page.locator('#readout .big').innerText();
const buildings = (language, year) => `${numberFormat(language)(publishedTotal('buildings-dated', 'extent_by_year', year))} km²`;
const moveTo = (page, center, width) => page.evaluate(([to, degrees]) => {
  const {map, state} = window.sensisat;
  state.scope = null;
  map.getView().setCenter(to);
  map.getView().setResolution(degrees / map.getSize()[0]);
}, [center, width]);
const regime = (page, wanted) => page.waitForFunction((r) => window.sensisat.state.scope?.regime === r, wanted);

/** That the message can be read whole and pressed, and lies over nothing that is pressed too. */
async function readable(page, {width, height, touch}) {
  const problems = await page.evaluate((screen) => {
    const box = document.querySelector('#map-message'), out = [];
    const inside = (r) => r.left >= 0 && r.right <= screen.width && r.top >= 0 && r.bottom <= screen.height;
    // On the lowest screens the panel has less room than the message, and is scrolled to its button.
    for (const e of box.children) {
      if (!e.getClientRects().length) continue;
      e.scrollIntoView({block: 'nearest'});
      const r = e.getBoundingClientRect();
      if (!inside(r)) out.push(`${e.textContent}: outside the screen`);
      if (!box.contains(document.elementFromPoint((r.left + r.right) / 2, (r.top + r.bottom) / 2))) out.push(`${e.textContent}: covered`);
      if (e.scrollWidth > e.clientWidth + 1) out.push(`${e.textContent}: cut`);
    }
    const mine = box.getBoundingClientRect();
    for (const other of document.querySelectorAll('.ol-zoom button, .language a, .ol-attribution, #layer, #basemaps button')) {
      const r = other.getBoundingClientRect();
      if (r.width && r.left < mine.right && mine.left < r.right && r.top < mine.bottom && mine.top < r.bottom) out.push(`it lies over ${other.className || other.id || other.textContent}`);
    }
    if (document.documentElement.scrollWidth > screen.width) out.push('the page scrolls sideways');
    const panel = document.querySelector('#panel');
    if (panel.scrollWidth > panel.clientWidth) out.push('the panel scrolls sideways');
    return out;
  }, {width, height});
  assert.deepEqual(problems, []);
  if (!touch || !await retry(page).count()) return;
  const {height: tall} = await retry(page).boundingBox();
  // Firefox measures 43.999999 of a button of 44.
  assert.ok(Math.round(100 * tall) >= 4400, `the button is too low for a finger: ${tall} px`);
}

/**
 * That the year and the number are still in sight, although on a phone the message comes first:
 * under every message, because the longest is not the same in each language.
 */
async function numberInSight(page, {retry: button, ...messages}) {
  const below = await page.evaluate((all) => {
    const [region, press] = document.querySelector('#map-message').children, said = region.textContent;
    const out = Object.entries(all).filter(([name, words]) => {
      region.textContent = words;
      press.hidden = name === 'noWebGL';
      const [edge, last] = ['#panel', '#readout .big'].map((q) => document.querySelector(q).getBoundingClientRect().bottom);
      return last > edge;
    }).map(([name]) => name);
    region.textContent = said;
    press.hidden = false;
    return out;
  }, messages);
  assert.deepEqual(below, [], 'under these messages the number is out of sight');
}

for (const [name, screen] of both(SCREENS)) {
  test(`${name}: a layer that cannot be loaded says so, and trying again brings it back`, () =>
    visit(screen, RASTER, 'fail', async (page, files, {problems, where}) => {
      await says(page, problems.layer);
      await readable(page, screen);
      if (screen.width >= 320 && screen.height >= 390) await numberInSight(page, problems);
      assert.equal(await page.locator('#status.error').count(), 1);
      assert.match(await number(page), /^[\d., ]+ km²$/);
      assert.equal(await page.locator('#caption').innerText(), '', 'a warning about a picture that is not there');

      await press(page, screen);           // still blocked: it says so once more
      await says(page, problems.layer);
      await page.waitForFunction((all) => window.sensisat.state.scope?.label === all, where.all(8));
      assert.equal(await number(page), buildings(screen.language, 2026));
      files.now = 'pass';
      // The count reads the same file on its own. The read that failed must not be kept.
      await moveTo(page, TENERIFE, 0.05);
      await regime(page, 'near');
      const counted = await number(page);
      await press(page, screen);
      await drawn(page, 'buildings-dated');
      await says(page, null);
      assert.equal(await page.locator('#status.error').count(), 0);
      // The visitor has gone to a town meanwhile, and stays there, with its number.
      // While it is counted again, a slow machine shows the sum of the island for a moment.
      await page.waitForTimeout(500);
      await page.waitForFunction((wanted) => window.sensisat.state.scope?.regime === 'near'
        && document.querySelector('#readout .big').innerText === wanted, counted);
    }));

  test(`${name}: without WebGL one sentence says so, and the numbers, the years and the links work`, () =>
    open(screen.language === 'en' ? '/' : '/es/', {...screen, without: 'WebGL'}, async (page) => {
      const {problems, layers, status, where} = textsOf(screen.language);
      await says(page, problems.noWebGL);
      await readable(page, screen);
      assert.equal(await retry(page).count(), 0, 'there is nothing to try again');
      await page.waitForFunction((all) => window.sensisat.state.scope?.label === all, where.all(8));
      assert.equal(await number(page), buildings(screen.language, 2026));
      const set = (value) => page.locator('#year').evaluate((slider, to) => {
        slider.value = to; slider.dispatchEvent(new Event('input'));
      }, value);
      await set(1980);
      assert.equal(await number(page), buildings(screen.language, 1980));
      await moveTo(page, TENERIFE, 0.05);
      await regime(page, 'near');
      // Written once: a screen reader reads out every change, and this one never changes.
      await page.evaluate(() => {
        window.written = 0;
        new MutationObserver(() => { window.written += 1; })
          .observe(document.querySelector('#map-message [role=status]'), {childList: true, characterData: true, subtree: true});
      });
      await page.selectOption('#layer', 'density-trend');
      await set(3);
      await page.waitForTimeout(100);
      assert.equal(await page.evaluate(() => window.written), 0);
      for (const id of Object.keys(layers)) {
        await page.selectOption('#layer', id);
        await says(page, problems.noWebGL);
        assert.match(await page.locator('#readout').innerText(), /\d.* km²/, id);
      }
      // The change layer is the last: another period, in the number and in the status line.
      await page.locator('#periods button').first().click();
      const {title} = layers['loss-events'], period = await page.locator('#periods .on').innerText();
      assert.equal(await page.locator('#status').textContent(), status.ready({title, period}));
      await page.locator('#layer-about, footer a').last().scrollIntoViewIfNeeded();
      await page.locator('footer a[href="about-the-data.html"]').click();
      await page.waitForURL('**/about-the-data.html');
    }));
}

for (const [name, screen] of both({'a phone': PHONE, 'a desktop': DESKTOP})) {
  test(`${name}: a slow file is called slow, not broken, and the message goes when it arrives`, () =>
    visit(screen, RASTER, 'hold', async (page, files, {problems}) => {
      await page.waitForFunction(() => window.sensisat);
      // Far from the limit: a busy machine adds seconds of its own. watch.test.js has the exact time.
      await page.clock.fastForward(8000);
      await says(page, null);
      await page.clock.fastForward(8000);
      await says(page, problems.slow);
      await readable(page, screen);
      assert.equal(await page.locator('#status.error').count(), 0);
      files.now = 'pass';
      await files.release();
      await drawn(page, 'buildings-dated');
      await says(page, null);
      await page.clock.fastForward(60_000);
      await says(page, null);
    }));

  test(`${name}: trying again does not wait for the answer that never comes, nor listen to it later`, () =>
    visit(screen, RASTER, 'hold', async (page, files, {problems}) => {
      await page.waitForFunction(() => window.sensisat);
      // The count opens the file too, and waits as well: two requests, the picture's and its own. It
      // can have asked before the map is moved.
      await moveTo(page, TENERIFE, 0.05);
      for (let k = 0; files.asked < 2 && k < 100; k++) await page.waitForTimeout(50);
      assert.ok(files.asked >= 2, 'the count did not ask for the file, so this test sees nothing');
      await page.clock.fastForward(16_000);
      await says(page, problems.slow);
      await press(page, screen);
      await says(page, problems.again);
      await page.clock.fastForward(16_000);
      await says(page, problems.slow);
      files.now = 'pass';
      await press(page, screen);
      await drawn(page, 'buildings-dated');
      await says(page, null);
      // The number of a town is counted, and not that of its whole island.
      // Not the same place as before: back on it in the frame that ends the opening move, the map
      // has not moved for OpenLayers, and nothing would be counted.
      await moveTo(page, [-15.6, 28], 0.05);
      await regime(page, 'near');
      await files.release();
      await page.waitForTimeout(300);
      await says(page, null);
      assert.match(await page.locator('#status').textContent(), /Canar/);
    }));

  test(`${name}: a piece that fails later says so, and trying again leaves the map where it is`, () =>
    visit({...screen, opens: true}, RASTER, 'fail', async (page, files, {problems}) => {
      await drawn(page, 'buildings-dated');
      await says(page, problems.part);
      await moveTo(page, TENERIFE, 0.05);
      await readable(page, screen);
      files.now = 'pass';
      await press(page, screen);
      await drawn(page, 'buildings-dated');
      await says(page, null);
      await page.waitForFunction(() => !window.sensisat.map.getLoadingOrNotReady());
      const view = await page.evaluate(() => {
        const {map} = window.sensisat;
        return [...map.getView().getCenter(), map.getView().getResolution() * map.getSize()[0]];
      });
      for (const [i, wanted] of [...TENERIFE, 0.05].entries()) assert.ok(Math.abs(view[i] - wanted) < 1e-6, `the map moved: ${view}`);
      await says(page, null);
    }));

  test(`${name}: a piece that stays away is called slow, and the message goes when it arrives`, () =>
    visit({...screen, opens: true}, RASTER, 'hold', async (page, files, {problems}) => {
      await drawn(page, 'buildings-dated');
      for (let i = 0; !files.asked && i < 100; i++) await page.waitForTimeout(50);
      assert.ok(files.asked, 'the map asked for no piece, so this test holds nothing back');
      await page.clock.fastForward(16_000);
      await says(page, problems.slow);
      files.now = 'pass';
      await files.release();
      await says(page, null);
    }));

  test(`${name}: the message belongs to one layer, and is not there on the next`, () =>
    visit(screen, only('buildings-dated'), 'fail', async (page, files, {problems, layers}) => {
      await says(page, problems.layer);
      await page.selectOption('#layer', 'covered-agriculture');
      await says(page, null);
      await drawn(page, 'covered-agriculture');
      assert.ok((await page.locator('#status').textContent()).startsWith(layers['covered-agriculture'].title));

      // Left while it is still on its way: neither its time nor its failure is of this layer.
      files.now = 'hold';
      await page.selectOption('#layer', 'buildings-dated');
      await page.clock.fastForward(8000);
      await page.selectOption('#layer', 'covered-agriculture');
      await drawn(page, 'covered-agriculture');
      await page.clock.fastForward(12_000);
      await says(page, null);
      files.now = 'fail';
      await page.selectOption('#layer', 'buildings-dated');
      await says(page, problems.layer);
    }));

  test(`${name}: without the list of the data the map says so, and trying again starts it`, () =>
    visit(screen, LIST, 'fail', async (page, files, {problems}) => {
      await says(page, problems.data);
      await readable(page, screen);
      files.now = 'pass';
      await press(page, screen);
      await drawn(page, 'buildings-dated');
      await says(page, null);
      assert.equal(await page.locator('#status.error').count(), 0);
    }));

  test(`${name}: a link opens on its view, also when the files come only at the third try`, () => {
    const hash = '#layer=settlement-era-b&since=2019-07&lat=28.3&lon=-16.5&zoom=13&basemap=pnoa';
    return visit({...screen, hash}, /\.json$|\.tif$/, 'fail', async (page, files, {problems}) => {
      const view = () => page.evaluate(() => {
        const {map, state} = window.sensisat, {layer, mode, sinceYear, basemap} = state;
        return {layer, mode, sinceYear, basemap, place: [...map.getView().getCenter(), map.getView().getZoom()].map((v) => v.toFixed(3))};
      });
      const wanted = {layer: 'settlement-era-b', mode: 'since', sinceYear: 2019.5, basemap: 'pnoa', place: ['-16.500', '28.300', '13.000']};
      const address = async () => { await page.waitForTimeout(700); return new URL(page.url()).hash; };
      await says(page, problems.data);
      assert.equal(await address(), hash);
      // The list comes, and the raster does not.
      await page.unroute(/\.json$|\.tif$/);
      await page.route(RASTER, (route) => (files.now === 'fail' ? route.abort() : route.continue()));
      await press(page, screen);
      await says(page, problems.layer);
      assert.deepEqual(await view(), wanted, 'before the raster');
      assert.equal(await address(), hash);
      files.now = 'pass';
      await press(page, screen);
      await drawn(page, 'settlement-era-b');
      await says(page, null);
      assert.deepEqual(await view(), wanted, 'with the raster');
      await regime(page, 'near');
      assert.equal(await address(), hash);
      assert.equal(await page.locator('#link-warning').innerText(), '');
      // And where a visitor has gone since, a retry stays too.
      files.now = 'fail';
      await page.selectOption('#layer', 'buildings-dated');
      await says(page, problems.layer);
      await moveTo(page, [-15.6, 28], 0.05);
      const gone = (await view()).place;
      files.now = 'pass';
      await press(page, screen);
      await drawn(page, 'buildings-dated');
      assert.deepEqual((await view()).place, gone);
    });
  });

  test(`${name}: a link to the layer on the map keeps the picture that is drawn, also without a connection`, () =>
    visit(screen, RASTER, 'pass', async (page, files, {layers}) => {
      const go = (link) => page.evaluate((to) => { location.hash = to; }, link);
      const year = (wanted) => page.waitForFunction((text) => document.querySelector('#year-out').innerText === text, wanted);
      await drawn(page, 'buildings-dated');
      for (const [id, first, second, shows] of [
        ['buildings-dated', 'year=2000', 'since=1987&basemap=pnoa', () => year('1987')],
        ['loss-events', 'period=2021-2024', 'period=2018-2021', () => page.waitForFunction(() => /^2018/.test(document.querySelector('#periods .on').innerText))],
        // A year of its slider is another part of the file, and another place is not.
        ['density-trend', 'year=1990', 'year=1990&basemap=pnoa', () => page.waitForFunction(() => document.querySelector('#basemaps .on').dataset.base === 'pnoa')],
      ]) {
        files.now = 'pass';
        await go(`#layer=${id}&${first}`);
        await drawn(page, id);
        await page.waitForFunction(() => window.sensisat.state.scope);
        await paintedAgain(page);
        for (let last = -1; last !== files.asked;) { last = files.asked; await page.waitForTimeout(400); }
        await page.evaluate(() => { window.picture = window.sensisat.layer; });
        files.now = 'fail';
        const {asked} = files;
        await go(`#layer=${id}&${second}`);
        await shows();
        await page.waitForTimeout(700);
        assert.equal(files.asked, asked, `${id}: something was read again`);
        assert.ok(await page.evaluate(() => window.sensisat.layer === window.picture), `${id}: the picture was thrown away`);
        await says(page, null);
        assert.equal(await page.locator('#status.error').count(), 0, id);
        assert.ok((await page.locator('#status').textContent()).startsWith(layers[id].title), id);
      }
    }));

  test(`${name}: a link to the layer on the map reads it again if anything is wrong with it`, () =>
    visit({...screen, opens: true, also: [WEBGL_FRAME, /shader compilation failed/i]}, RASTER, 'pass', async (page, files, {problems}) => {
      const TOWN = 'lat=28.3&lon=-16.5', ANOTHER = 'lat=28&lon=-15.6';
      const complete = async () => {
        await drawn(page, 'buildings-dated');
        await says(page, null);
        await paintedAgain(page);
      };
      /** Open a link to a place, and find there a picture that was read again. */
      const go = async (place, found = complete) => {
        await page.evaluate((to) => { window.picture = window.sensisat.layer; location.hash = to; },
                            `#layer=buildings-dated&year=1987&${place}&zoom=13`);
        await page.waitForFunction(() => window.sensisat.layer !== window.picture).catch(() => assert.fail(`${place}: it was not read again`));
        await found();
      };
      // The invented file is one piece, so that a piece of another town is missing has to be said for it.
      const lacks = () => page.evaluate(() => window.sensisat.layer.getSource()
        .dispatchEvent({type: 'tileloaderror', tile: {getError: () => null}}));
      await complete();
      await lacks();
      await says(page, problems.part);
      await go(TOWN);

      // Tried again, and not even the start of the file comes: the old picture is back on the map,
      // and can never load another piece.
      await lacks();
      await says(page, problems.part);
      files.opens = false; files.now = 'fail';
      await press(page, screen);
      await says(page, problems.part);
      await page.waitForFunction(() => window.sensisat.layer?.get('ready'));
      files.opens = true; files.now = 'pass';
      await go(ANOTHER);

      // The picture hangs.
      files.now = 'hold';
      await page.selectOption('#layer', 'covered-agriculture');
      await page.selectOption('#layer', 'buildings-dated');
      await page.waitForFunction(() => window.sensisat.layer?.get('ready'));
      await page.waitForTimeout(500);         // a frame, in which the map asks for its pieces
      await page.clock.fastForward(16_000);
      await says(page, problems.slow);
      files.now = 'pass';
      await go(TOWN);

      // The browser takes WebGL away: said already, and in the seconds before that. One time in ten
      // Safari's engine, as Playwright has it, gives no working one again. Then the map says that.
      for (const [place, wait] of [[ANOTHER, 4000], [TOWN, 0]]) {
        await lose(page);
        if (wait) { await page.clock.fastForward(wait); await says(page, problems.lost); }
        await go(place, async () => {
          await page.waitForTimeout(1000);
          await page.clock.fastForward(4000);
          if (ENGINE === 'webkit' && !await painted(page)) { await says(page, problems.lost); return true; }
          return complete();
        });
        if (!await painted(page)) return;
      }
    }));

  test(`${name}: a link to another year, when nothing can be read, never leaves the year before under its name`, () =>
    visit(screen, RASTER, 'pass', async (page, files, {problems}) => {
      const lacks = async () => {
        await page.evaluate(() => window.sensisat.layer.getSource().dispatchEvent({type: 'tileloaderror', tile: {getError: () => null}}));
        await says(page, problems.part);
      };
      const open = (view) => page.evaluate((to) => { location.hash = to; }, `#layer=${view}`);
      await drawn(page, 'buildings-dated');
      await paintedAgain(page);
      await lacks();
      files.now = 'fail';
      // Everything in the invented file is of 1900: after it, nothing is added.
      await open('buildings-dated&since=1950');
      await paintedAgain(page, false);
      await says(page, problems.part);
      assert.equal(await painted(page), 0);
      await open('buildings-dated&year=1950');
      await paintedAgain(page);

      // Each year of the trend is a part of the file of its own.
      files.now = 'pass';
      await open('density-trend&year=1990');
      await drawn(page, 'density-trend');
      await paintedAgain(page);
      await lacks();
      files.now = 'fail';
      // The same view in other words: with the same ones the browser would say nothing of it.
      const {asked} = files;
      await open('density-trend&year=1990&basemap=light');
      await page.waitForFunction(() => document.querySelector('#status').textContent);
      for (let i = 0; i < 40 && files.asked === asked; i++) await page.waitForTimeout(50);
      assert.ok(files.asked > asked, 'the link did not read the layer again');
      await says(page, problems.part);
      await paintedAgain(page);
      await open('density-trend&year=2000');
      await says(page, problems.layer);
      await paintedAgain(page, false);
      files.now = 'pass';
      await press(page, screen);
      await drawn(page, 'density-trend');
      await says(page, null);
      await paintedAgain(page);
    }));

  test(`${name}: a browser that has WebGL and cannot draw with it says so, and trying again draws`, () =>
    visit({...screen, also: [/shader compilation failed/i, /^console: Error \(/]}, RASTER, 'pass', async (page, files, {problems}) => {
      await drawn(page, 'buildings-dated');
      await paintedAgain(page);
      await page.evaluate(() => {
        const {getShaderParameter} = WebGLRenderingContext.prototype;
        window.broken = true;
        WebGLRenderingContext.prototype.getShaderParameter = function (...asked) {
          return window.broken ? false : getShaderParameter.apply(this, asked);
        };
      });
      await page.selectOption('#layer', 'covered-agriculture');
      await drawn(page, 'covered-agriculture');
      await page.waitForTimeout(300);
      await page.clock.fastForward(4000);
      await says(page, problems.lost);
      assert.equal(await painted(page), 0);
      // It says that the numbers are still right: they, and the address, follow the map.
      const [figure, address] = [await number(page), page.url()];
      await moveTo(page, [-15.6, 28], 0.2);
      await page.waitForFunction((old) => document.querySelector('#readout .big').innerText !== old, figure);
      await page.clock.fastForward(1000);
      await page.waitForFunction((old) => location.href !== old, address);
      await says(page, problems.lost);
      // A year of the trend after the message, and a layer opened over the sea, are no exception.
      const follows = async (to) => {
        await page.waitForTimeout(300);
        await page.clock.fastForward(4000);
        await says(page, problems.lost);
        const before = await number(page);
        await moveTo(page, to, 0.2);
        await page.waitForFunction((old) => document.querySelector('#readout .big').innerText !== old, before);
      };
      await page.selectOption('#layer', 'density-trend');
      await drawn(page, 'density-trend');
      await follows(TENERIFE);
      await setYear(page, 5);
      await drawn(page, 'density-trend');
      await follows([-15.6, 28]);
      await moveTo(page, [-14.8, 29.2], 0.05);
      await page.selectOption('#layer', 'covered-agriculture');
      await drawn(page, 'covered-agriculture');
      // Not where the map was before the sea: on a slow machine it has not drawn the sea by now, and
      // then going back is no move.
      await follows(TENERIFE);
      await page.evaluate(() => { window.broken = false; });
      await press(page, screen);
      await drawn(page, 'covered-agriculture');
      await says(page, null);
      await paintedAgain(page);
      await page.clock.fastForward(16_000);
      await says(page, null);
    }));

  test(`${name}: a year left before it came, and chosen again, is not an empty map without a word`, () =>
    visit({...screen, opens: true}, only('density-trend'), 'hold', async (page, files, {problems}) => {
      const asks = async (what) => {
        const {asked} = files;
        await what();
        for (let k = 0; files.asked === asked && k < 20; k++) await page.waitForTimeout(50);
        return files.asked > asked;
      };
      await drawn(page, 'buildings-dated');
      assert.ok(await asks(() => page.selectOption('#layer', 'density-trend')), 'nothing is held back, so this test sees nothing');
      files.now = 'pass';
      await setYear(page, 5);
      await drawn(page, 'density-trend');
      await paintedAgain(page);
      files.now = 'hold';
      assert.ok(await asks(() => setYear(page, 9)), 'the first year is not asked for again');
      await paintedAgain(page, false);
      await says(page, null);
      await page.clock.fastForward(16_000);
      await says(page, problems.slow);
      files.now = 'pass';
      await press(page, screen);
      await drawn(page, 'density-trend');
      await says(page, null);
      await paintedAgain(page);
    }));

  test(`${name}: pieces that never come and leave no place for others are said, and stopped by trying again`, () =>
    visit({...screen, opens: true, also: CANVASES}, only('density-trend'), 'hold', async (page, files, {problems}) => {
      await drawn(page, 'buildings-dated');
      await page.selectOption('#layer', 'density-trend');
      // Our limit is far more pieces than the years of this layer have, so the test sets OpenLayers' own.
      assert.equal(await page.evaluate(() => {
        const {map} = window.sensisat, ours = map.maxTilesLoading_;
        map.maxTilesLoading_ = 16;
        return ours;
      }), 1024);
      let quiet = 0;
      for (let step = 0; quiet < 3 && step < 40; step++) {
        const {asked} = files;
        await setYear(page, step % 9);
        await drawn(page, 'density-trend');
        await page.waitForTimeout(150);
        quiet = files.asked === asked ? quiet + 1 : 0;
      }
      assert.equal(quiet, 3, 'there is still a place, so this test sees nothing');
      files.now = 'pass';
      const {asked} = files;
      await setYear(page, 9);
      await drawn(page, 'density-trend');
      await page.waitForTimeout(500);
      assert.equal(files.asked, asked, 'there was a place for the last year');
      assert.equal(await painted(page), 0);
      await page.clock.fastForward(16_000);
      await says(page, problems.slow);
      await press(page, screen);
      await drawn(page, 'density-trend');
      await says(page, null);
      await paintedAgain(page);
    }));

  test(`${name}: years whose pieces never come leave the year on the map its place`, () =>
    visit({...screen, opens: true, also: CANVASES}, only('density-trend'), 'hold', async (page, files) => {
      await drawn(page, 'buildings-dated');
      await page.selectOption('#layer', 'density-trend');
      for (let step = 0; step < 18; step++) {
        await setYear(page, step % 9);
        await drawn(page, 'density-trend');
        await page.waitForTimeout(150);
      }
      assert.ok(files.asked > 16, `only ${files.asked} pieces are held, and OpenLayers' own limit is 16`);
      files.now = 'pass';
      await setYear(page, 9);
      await paintedAgain(page);
    }));

  test(`${name}: a link to the layer that is still on its way does not say that it tries again`, () =>
    visit(screen, only('covered-agriculture'), 'hold', async (page, files, {problems}) => {
      await drawn(page, 'buildings-dated');
      const open = (basemap) => page.evaluate((to) => { location.hash = to; }, `#layer=covered-agriculture&basemap=${basemap}`);
      await open('light');
      await page.waitForFunction(() => window.sensisat.state.layer === 'covered-agriculture');
      const {asked} = files;
      await listen(page);
      await open('pnoa');
      await until(page, 'the link did not read the layer again', () => files.asked > asked);
      assert.deepEqual(await heard(page), []);
      // Once something is said, it is a new try.
      await page.clock.fastForward(16_000);
      await says(page, problems.slow);
      await open('light');
      await says(page, problems.again);
      files.now = 'pass';
      await files.release();
      await drawn(page, 'covered-agriculture');
      await says(page, null);
    }));

  test(`${name}: a link to a layer that never came reads it from the start`, () =>
    visit(screen, RASTER, 'hold', async (page, files, {problems}) => {
      await page.waitForFunction(() => window.sensisat);
      await page.clock.fastForward(16_000);
      await says(page, problems.slow);
      await page.evaluate(() => { location.hash = '#layer=buildings-dated&year=1950'; });
      await says(page, problems.again);
      await page.clock.fastForward(16_000);
      await says(page, problems.slow);
      files.now = 'pass';
      await page.evaluate(() => { location.hash = '#layer=buildings-dated&year=1960'; });
      await drawn(page, 'buildings-dated');
      await says(page, null);
      assert.equal(await page.locator('#year-out').innerText(), '1960');
    }));

  test(`${name}: while another layer is on its way, the number is that of the place on screen`, () =>
    visit(screen, only('covered-agriculture'), 'hold', async (page, files) => {
      await drawn(page, 'buildings-dated');
      await moveTo(page, TENERIFE, 0.05);
      await regime(page, 'near');
      await page.selectOption('#layer', 'covered-agriculture');
      // It cannot be counted yet, so it is that of the island, and not of all the islands.
      await page.waitForFunction(() => window.sensisat.state.scope?.label === 'Tenerife');
      files.now = 'pass';
      await files.release();
      await drawn(page, 'covered-agriculture');
      await regime(page, 'near');
    }));

  test(`${name}: a slow list is called slow, and starts the map once, whichever try arrives first`, () =>
    visit(screen, INDEX, 'hold', async (page, files, {problems}) => {
      await page.locator('#map-message').waitFor({state: 'attached'});
      await page.clock.fastForward(16_000);
      await says(page, problems.slow);
      files.now = 'pass';
      await press(page, screen);
      await drawn(page, 'buildings-dated');
      await says(page, null);
      const first = await page.evaluateHandle(() => window.sensisat);
      await files.release();
      await page.waitForTimeout(500);
      assert.ok(await page.evaluate((map) => window.sensisat === map, first), 'the map started twice');
    }));
}

test('the message is a live region from the start, so a screen reader reads it out', () =>
  visit(PHONE, RASTER, 'hold', async (page, files, {problems}) => {
    const region = page.locator('#map-message [role=status]');
    await region.waitFor({state: 'attached'});
    // The same element, there before the message: a region added with its words is not read.
    const empty = await region.elementHandle();
    assert.equal(await empty.textContent(), '');
    assert.equal(await empty.evaluate((e) => getComputedStyle(e).display !== 'none' && getComputedStyle(e).visibility), 'visible');
    await page.waitForFunction(() => window.sensisat);
    await page.clock.fastForward(16_000);
    await says(page, problems.slow);
    assert.equal(await empty.textContent(), problems.slow);
    // By keyboard: the focus stays on the button while it tries again.
    await retry(page).focus();
    await page.keyboard.press('Enter');
    await says(page, problems.again);
    assert.equal(await page.evaluate(() => document.activeElement.textContent), problems.retry);
    files.now = 'pass';
    await files.release();
  }));

/** How many points of the map have a layer on them. */
const painted = (page) => page.evaluate(() => {
  return [...document.querySelectorAll('#map canvas')].reduce((sum, canvas) => {
    const gl = canvas.getContext('webgl');
    if (!gl) return sum;                              // the basemap's
    const pixels = new Uint8Array(4 * canvas.width * canvas.height);
    gl.readPixels(0, 0, canvas.width, canvas.height, gl.RGBA, gl.UNSIGNED_BYTE, pixels);
    return sum + pixels.filter((value, i) => i % 4 === 3 && value).length;
  }, 0);
});
const paintedAgain = async (page, wanted = true) => {
  for (let i = 0; i < 100; i++) {
    if (Boolean(await painted(page)) === wanted) return;
    await page.waitForTimeout(50);
  }
  assert.fail(wanted ? 'the map is empty' : 'the map is still drawn');
};
const setYear = (page, value) => page.locator('#year').evaluate((slider, to) => {
  slider.value = to; slider.dispatchEvent(new Event('input'));
}, value);
/** From now on, every message the live region gets, an empty one too. */
const listen = (page) => page.evaluate(() => {
  const region = document.querySelector('#map-message [role=status]');
  window.said = [];
  new MutationObserver(() => window.said.push(region.textContent)).observe(region, {childList: true, characterData: true, subtree: true});
});
const heard = (page) => page.evaluate(() => window.said);

/** The canvas in use. A layer can be open one frame before it has one. */
const onCanvas = (page) => page.waitForFunction(() => {
  window.gl = [...document.querySelectorAll('#map canvas')].map((canvas) => canvas.getContext('webgl')).find((c) => c && !c.isContextLost());
  return Boolean(window.gl);
});
/** Take WebGL away from the map, as the browser can. */
const lose = async (page) => {
  await onCanvas(page);
  await page.evaluate(() => {
    window.taken = window.gl.getExtension('WEBGL_lose_context');
    window.taken.loseContext();
  });
  await page.waitForTimeout(200);
};
/** In the page: a browser that gives no new WebGL while `refused` is true. */
const refusable = (refused) => {
  const {getContext} = HTMLCanvasElement.prototype, had = new WeakSet(document.querySelectorAll('canvas'));
  window.refused = refused;
  HTMLCanvasElement.prototype.getContext = function (kind, ...options) {
    if (window.refused && /webgl|3d/.test(kind) && !had.has(this)) return null;
    had.add(this);                      // a canvas keeps the one it has, lost or not
    return getContext.call(this, kind, ...options);
  };
};
/** What Safari's engine writes of the one frame between a loss and the return. */
const WEBGL_FRAME = /^console: WebGL: INVALID_OPERATION: glDrawElements: Insufficient buffer size/;
/** A tab out of sight gets no frames: they come when it is shown again. */
const outOfSight = (page) => page.evaluate(() => {
  const {requestAnimationFrame: frames} = window, waiting = [];
  window.requestAnimationFrame = (draw) => waiting.push(draw);
  window.show = () => { window.requestAnimationFrame = frames; for (const draw of waiting) frames(draw); };
});
const inSight = (page) => page.evaluate(() => window.show());

/** With the browser's own cache, and a server that leaves requests without an answer. */
function visitCached(use) {
  Object.assign(wire, {asked: [], rule: () => 'pass'});
  return open('/', {...DESKTOP, cached: true, expected: [/Content[- ]Security[- ]Policy|violates|Refused to/i],
    prepare: (page) => page.clock.install()}, async (page) => {
    try { await use(page); } finally { wire.rule = () => 'pass'; }
  });
}
/** A piece of the picture. By where it starts: of the start of the file Chrome can ask for a part
 *  of its own choice, the one missing in its cache. */
const piece = ({range}) => Number(/^bytes=(\d+)/.exec(range)?.[1] ?? 0) >= 65536;
const openRequests = () => wire.asked.filter(({open: still}) => still).length;

test('pieces that are never answered: trying again draws the map, and leaves no request behind', () => visitCached(async (page) => {
  const {problems} = textsOf('en');
  wire.rule = (request) => (piece(request) ? 'hold' : 'pass');
  await drawn(page, 'buildings-dated');
  const asked = () => wire.asked.filter(piece).length;
  let before = 0;
  for (let i = 0; i < 4; i++) {
    await says(page, null);                             // the file is open...
    for (let k = 0; asked() === before && k < 100; k++) await page.waitForTimeout(50);
    assert.ok(asked() > before, 'nothing is held back, so this test sees nothing');      // ...and a piece asked for
    await page.clock.fastForward(16_000);
    await says(page, problems.slow);
    before = asked();
    if (i < 3) await retry(page).click();
  }
  assert.ok(openRequests() <= 3, `${openRequests()} requests are open, and only the last try is of use`);
  wire.rule = () => 'pass';
  await retry(page).click();
  await paintedAgain(page);
  await says(page, null);
  assert.equal(openRequests(), 0);
}));

test('trying again stops what is being read without an error, and a real one is still reported', async () => {
  // What the page reads is stopped at the two moments in which geotiff.js does not listen yet: while an
  // older request of the same read has not ended, and before the turn of the other reads.
  const read = (page, moment) => page.evaluate(async (when) => {
    const {source} = window.sensisat.layer.getSource().sourceImagery_[0][0], real = window.fetch;
    const pause = (ms) => new Promise((go) => { setTimeout(go, ms); });
    const blocks = (...all) => source.fetch(all.map((n) => ({offset: n * source.blockSize, length: 10}))).then(() => 'read', () => 'failed');
    const press = () => document.querySelector('#map-message button').click();
    source.blockCache.clear();
    let pressed = false;
    window.fetch = (...request) => {
      // By its place in the file: the count of the view can read too, at any moment.
      const block = Number(/^bytes=(\d+)/.exec(request[1]?.headers?.Range)?.[1]) / source.blockSize;
      if (when === 'before their turn') {
        if (block === 0 && !pressed) { pressed = true; press(); }
        return real(...request);
      }
      if (block === 2 && when === 'a real error') return Promise.reject(new TypeError('made up'));
      return block === 0 ? real(...request).catch(async (error) => { await pause(100); throw error; }) : real(...request);
    };
    const reads = when === 'before their turn' ? [blocks(0), blocks(2), blocks(4)] : [blocks(0)];
    if (when !== 'before their turn') { await pause(50); reads.push(blocks(0, 2)); await pause(50); press(); }
    const ends = await Promise.all(reads);
    window.fetch = real;
    await pause(200);
    return ends;
  }, moment);
  const visitAt = (moment) => visit(DESKTOP, RASTER, 'pass', async (page, files, {problems}) => {
    await drawn(page, 'buildings-dated');
    await says(page, null);
    await page.waitForFunction(() => !window.sensisat.map.getLoadingOrNotReady());
    await page.waitForTimeout(500);
    await page.evaluate(() => window.sensisat.layer.getSource().dispatchEvent({type: 'tileloaderror', tile: {getError: () => null}}));
    await says(page, problems.part);
    files.now = 'hold';
    assert.ok((await read(page, moment)).every((end) => end === 'failed'), 'nothing was stopped, so this test sees nothing');
    // Pressed while all is still held: on a slow computer the file that the page has asked for again can
    // arrive here only now. Let through, it takes the message away, with its button.
    await press(page, DESKTOP);
    files.now = 'pass';
    await files.release();
    await drawn(page, 'buildings-dated');
    await says(page, null);
  });
  await visitAt('an older one goes on');
  await visitAt('before their turn');
  await assert.rejects(visitAt('a real error'), /uncaught: made up/);
});

test('a count that is no longer needed is stopped, even if the layer changes at that very moment', () => visitCached(async (page) => {
  await drawn(page, 'buildings-dated');
  const greenhouses = ({path}) => path === '/data/covered-agriculture.tif';
  wire.rule = (request) => (greenhouses(request) ? 'hold' : 'pass');
  await page.evaluate(() => {
    const menu = document.querySelector('#layer');
    const choose = (id) => { menu.value = id; menu.dispatchEvent(new Event('change')); };
    choose('covered-agriculture');
    window.sensisat.updateScope();                   // the count of this layer begins...
    choose('buildings-dated');                       // ...and is over
  });
  await drawn(page, 'buildings-dated');
  await page.waitForTimeout(500);
  assert.equal(wire.asked.filter((request) => greenhouses(request) && request.open).length, 0, 'a request goes on for nothing');
}));

test('an address that is never answered does not hold back the next try', () => visitCached(async (page) => {
  const {problems} = textsOf('en');
  await drawn(page, 'buildings-dated');
  wire.rule = () => 'hold';
  await page.selectOption('#layer', 'covered-agriculture');
  await page.waitForTimeout(500);                       // the request is there, and fills the cache
  await page.clock.fastForward(16_000);
  await says(page, problems.slow);
  wire.rule = () => 'pass';
  await retry(page).click();
  await drawn(page, 'covered-agriculture');             // within 10 s: Chrome's own limit is 20
  await paintedAgain(page);
}));

test('a layer that opened before and now does not: no warning about a picture that is not there', () =>
  visit(DESKTOP, only('buildings-dated'), 'pass', async (page, files, {problems, caption, layers}) => {
    await drawn(page, 'buildings-dated');
    const warning = (words) => page.waitForFunction((wanted) => document.querySelector('#caption').textContent === wanted, words);
    await warning(caption.zoomedOut(layers['buildings-dated'].landShare));
    await page.selectOption('#layer', 'covered-agriculture');
    await drawn(page, 'covered-agriculture');
    files.now = 'fail';
    await page.selectOption('#layer', 'buildings-dated');
    await says(page, problems.layer);
    await warning('');
  }));

for (const [name, screen] of both({'a phone': PHONE, 'a desktop': DESKTOP})) {
  test(`${name}: Play on a layer that does not come says so once, and the panel stays still`, () =>
    visit(screen, only('density-trend'), 'fail', async (page, files, {problems}) => {
      await drawn(page, 'buildings-dated');
      await page.selectOption('#layer', 'density-trend');
      await says(page, problems.layer);
      await listen(page);
      const top = () => page.locator('#layer').evaluate((menu) => menu.getBoundingClientRect().top);
      const first = await top();
      for (const step of [0, 1, 2, 3, 4]) {
        await setYear(page, step);
        assert.equal(await top(), first);
        await page.waitForTimeout(100);
      }
      assert.deepEqual(await heard(page), []);
      // Nothing arrives, and a step every 5 s: the time goes on from one step to the next.
      files.now = 'hold';
      await page.selectOption('#layer', 'covered-agriculture');
      await page.selectOption('#layer', 'density-trend');
      await says(page, null);
      for (const step of [1, 2, 3, 4]) {
        await page.clock.fastForward(5000);
        await setYear(page, step);
      }
      await says(page, problems.slow);
      files.now = 'pass';
      await setYear(page, 5);
      await drawn(page, 'density-trend');
      await says(page, null);
    }));

  test(`${name}: a year that is drawn is not called slow for a piece of the year before`, () =>
    visit({...screen, opens: true}, only('density-trend'), 'pass', async (page, files) => {
      await drawn(page, 'buildings-dated');
      files.now = 'hold';
      await page.selectOption('#layer', 'density-trend');
      await drawn(page, 'density-trend');
      for (let k = 0; !files.asked && k < 100; k++) await page.waitForTimeout(50);
      assert.ok(files.asked, 'the map asked for no piece, so this test holds nothing back');
      files.now = 'pass';
      await setYear(page, 3);
      await drawn(page, 'density-trend');
      await paintedAgain(page);
      await page.clock.fastForward(16_000);
      await page.waitForTimeout(200);
      await says(page, null);
      await paintedAgain(page);
    }));

  test(`${name}: when the browser takes WebGL away the map says so, unless it comes back`, () =>
    visit({...screen, also: [WEBGL_FRAME]}, RASTER, 'pass', async (page, files, {problems}) => {
      await drawn(page, 'buildings-dated');
      await paintedAgain(page);
      await listen(page);
      await lose(page);
      await page.waitForTimeout(200);
      await page.evaluate(() => window.taken.restoreContext());
      await page.waitForTimeout(200);
      await page.clock.fastForward(10_000);
      await paintedAgain(page);
      assert.deepEqual(await heard(page), [], 'it was back at once');

      // Taken away just before another layer is chosen: the message would be of the one before.
      await lose(page);
      await page.waitForTimeout(200);
      await page.selectOption('#layer', 'covered-agriculture');
      await drawn(page, 'covered-agriculture');
      await page.clock.fastForward(4000);
      await page.selectOption('#layer', 'buildings-dated');
      await drawn(page, 'buildings-dated');
      await paintedAgain(page);
      assert.deepEqual(await heard(page), [], 'the new layer has a canvas of its own');
      // Back on the same canvas: a page out of sight does not draw, so its canvas is not replaced.
      await page.evaluate(() => [...document.querySelectorAll('#map canvas')].find((canvas) => canvas.getContext('webgl'))
        .dispatchEvent(new Event('webglcontextlost')));
      await page.clock.fastForward(4000);
      assert.deepEqual(await heard(page), [], 'the canvas works');

      await lose(page);
      await page.waitForTimeout(200);
      await page.clock.fastForward(4000);
      await says(page, problems.lost);
      await readable(page, screen);
      await page.evaluate(() => window.taken.restoreContext());
      await says(page, null);
      await paintedAgain(page);

      await lose(page);
      await page.waitForTimeout(200);
      await page.clock.fastForward(4000);
      await says(page, problems.lost);
      await press(page, screen);
      await says(page, null);
      await paintedAgain(page);
      // A layer that is replaced loses its canvas too, and that is no news.
      await page.selectOption('#layer', 'covered-agriculture');
      await drawn(page, 'covered-agriculture');
      await page.waitForTimeout(200);
      await page.clock.fastForward(4000);
      await says(page, null);
    }));

  test(`${name}: a loss is over when the map is drawn again, and a layer that is replaced is none`, () =>
    visit({...screen, also: [WEBGL_FRAME]}, RASTER, 'pass', async (page, files, {problems, caption, layers}) => {
      await drawn(page, 'buildings-dated');
      await listen(page);
      // Another layer, and then the tab out of sight: the old canvas stays in the page.
      await outOfSight(page);
      await page.selectOption('#layer', 'density-trend');
      await page.waitForFunction(() => window.sensisat.layer.get('ready'));
      await page.clock.fastForward(4000);
      await inSight(page);
      await drawn(page, 'density-trend');
      await paintedAgain(page);
      // Or a step of the slider, as Play does.
      await outOfSight(page);
      await setYear(page, 3);
      await page.waitForFunction(() => window.sensisat.layer.get('ready'));
      await page.clock.fastForward(4000);
      await inSight(page);
      await drawn(page, 'density-trend');
      await paintedAgain(page);
      assert.deepEqual(await heard(page), [], 'nothing was lost');

      // A real loss, and then a step: it draws on a new canvas.
      await lose(page);
      await page.clock.fastForward(4000);
      await says(page, problems.lost);
      await setYear(page, 5);
      await drawn(page, 'density-trend');
      await says(page, null);
      await paintedAgain(page);

      // While there is no picture there is no warning about it, and then there is again.
      const warning = (words) => page.waitForFunction((wanted) => document.querySelector('#caption').textContent === wanted, words);
      const full = caption.zoomedOut(layers['buildings-dated'].landShare);
      await page.selectOption('#layer', 'buildings-dated');
      await drawn(page, 'buildings-dated');
      await warning(full);
      await paintedAgain(page);
      await lose(page);
      await page.clock.fastForward(4000);
      await says(page, problems.lost);
      await warning('');
      await page.evaluate(() => window.taken.restoreContext());
      await says(page, null);
      await warning(full);

      // While it tries again, the layer before is still drawn, and can be lost.
      await page.evaluate(() => window.sensisat.layer.getSource()
        .dispatchEvent({type: 'tileloaderror', tile: {getError: () => null}}));
      await says(page, problems.part);
      files.now = 'hold';
      await press(page, screen);
      await says(page, problems.again);
      await paintedAgain(page);
      await lose(page);
      await page.clock.fastForward(4000);
      await says(page, problems.lost);
    }));

  test(`${name}: a loss is still one when the islands go out of view and come back`, () =>
    visit({...screen, also: [WEBGL_FRAME]}, RASTER, 'pass', async (page, files, {problems}) => {
      await drawn(page, 'buildings-dated');
      await paintedAgain(page);
      const layerCanvases = (some) => page.waitForFunction((wanted) =>
        [...document.querySelectorAll('#map canvas')].some((canvas) => canvas.getContext('webgl')) === wanted, some);
      const away = async () => { await moveTo(page, [-10, 20], 0.05); await layerCanvases(false); };
      const back = async () => { await moveTo(page, TENERIFE, 1); await layerCanvases(true); };
      await lose(page);
      await page.clock.fastForward(4000);
      await says(page, problems.lost);
      await listen(page);
      await away();
      await back();
      await page.clock.fastForward(4000);
      await page.waitForTimeout(200);
      assert.deepEqual(await heard(page), [], 'the map is still empty');
      await page.evaluate(() => window.taken.restoreContext());
      await says(page, null);
      await paintedAgain(page);

      // Lost while it is out of view.
      await page.evaluate(() => {
        const gl = [...document.querySelectorAll('#map canvas')].map((canvas) => canvas.getContext('webgl')).find(Boolean);
        window.taken = gl.getExtension('WEBGL_lose_context');
      });
      await away();
      await page.evaluate(() => window.taken.loseContext());
      await page.waitForTimeout(200);
      await page.clock.fastForward(4000);
      await back();
      await page.waitForTimeout(200);
      await page.clock.fastForward(4000);
      await says(page, problems.lost);
      await press(page, screen);
      await says(page, null);
      await paintedAgain(page);
    }));

  test(`${name}: WebGL refused when it is tried again: the button stays, and the map comes back with WebGL`, () =>
    visit({...screen, also: [WEBGL_FRAME]}, RASTER, 'pass', async (page, files, {problems}) => {
      await drawn(page, 'buildings-dated');
      await onCanvas(page);
      await page.evaluate(refusable, false);
      const refuse = (now) => page.evaluate((value) => { window.refused = value; }, now);
      const without = async () => {
        await says(page, problems.lost);
        assert.equal(await retry(page).count(), 1, 'the button is gone');
        await paintedAgain(page, false);
        assert.equal(await page.locator('#caption').textContent(), '', 'a warning about a picture that is not there');
      };
      await refuse(true);
      await lose(page);
      await page.clock.fastForward(4000);
      await without();
      await press(page, screen);
      await without();
      await page.selectOption('#layer', 'density-trend');
      await without();
      const before = await number(page);
      await setYear(page, 1);
      await without();
      assert.notEqual(await number(page), before, 'the number does not follow the slider');

      await refuse(false);                    // by another layer...
      await page.selectOption('#layer', 'covered-agriculture');
      await drawn(page, 'covered-agriculture');
      await says(page, null);
      await paintedAgain(page);
      await lose(page);
      await refuse(true);
      await page.clock.fastForward(4000);
      await without();
      await press(page, screen);
      await without();
      await refuse(false);                    // ...or by the button
      await press(page, screen);
      await drawn(page, 'covered-agriculture');
      await says(page, null);
      await paintedAgain(page);
      // A step of the slider right after the loss, before anything was said of it.
      await page.selectOption('#layer', 'density-trend');
      await drawn(page, 'density-trend');
      await paintedAgain(page);
      await refuse(true);
      await lose(page);
      await setYear(page, 2);
      await without();
      // And after it was said: it stays.
      await refuse(false);
      await press(page, screen);
      await drawn(page, 'density-trend');
      await paintedAgain(page);
      await refuse(true);
      await lose(page);
      await page.clock.fastForward(4000);
      await without();
      await setYear(page, 3);
      await page.waitForTimeout(300);
      await without();
    }));

  test(`${name}: trying again without a connection keeps what is drawn, and it follows the slider`, () =>
    visit(screen, RASTER, 'pass', async (page, files, {problems}) => {
      await drawn(page, 'buildings-dated');
      await paintedAgain(page);
      // A piece of it is lost later, as after a move. The invented files are read whole at once.
      await page.evaluate(() => {
        const source = window.sensisat.layer.getSource();
        source.dispatchEvent({type: 'tileloaderror', tile: {getError: () => null}});
      });
      await says(page, problems.part);
      files.now = 'fail';
      await press(page, screen);
      await says(page, problems.part);
      await paintedAgain(page);
      assert.equal(await page.locator('#status.error').count(), 0);
      // Everything in the invented file is of 1900: after it, nothing is added.
      await page.click('#viewmodes [data-mode=since]');
      await paintedAgain(page, false);
      await page.click('#viewmodes [data-mode=state]');
      await paintedAgain(page);
      // While it tries again, too.
      files.now = 'hold';
      await press(page, screen);
      await says(page, problems.again);
      await paintedAgain(page);
      await page.click('#viewmodes [data-mode=since]');
      await paintedAgain(page, false);
      await page.click('#viewmodes [data-mode=state]');
      files.now = 'fail';
      // The start of the file can be in the browser's cache: it opens, and no piece comes. Twice,
      // because the second time the layer before it is one with nothing drawn.
      files.opens = true;
      for (let i = 0; i < 2; i++) {
        const before = files.asked;
        await press(page, screen);
        await page.waitForFunction(() => window.sensisat.layer.get('ready'));
        for (let k = 0; files.asked === before && k < 100; k++) await page.waitForTimeout(50);
        await says(page, problems.part);
        await paintedAgain(page);
      }
      files.now = 'pass';
      await press(page, screen);
      await says(page, null);
      await page.waitForFunction(() => window.sensisat.map.getLayers().getLength() === 2);      // the basemap and one
      await paintedAgain(page);
    }));
}

test('WebGL that comes only later counts from then on: once it is lost, there is a button', () => {
  const {problems} = textsOf('en');
  return open('/', {...DESKTOP, expected: [WEBGL_FRAME], prepare: async (page) => {
    await page.clock.install();
    await page.addInitScript(refusable, true);
  }}, async (page) => {
    await says(page, problems.noWebGL);
    assert.equal(await retry(page).count(), 0);
    await page.evaluate(() => { window.refused = false; });
    await page.selectOption('#layer', 'covered-agriculture');
    await drawn(page, 'covered-agriculture');
    await says(page, null);
    await paintedAgain(page);
    await page.evaluate(() => { window.refused = true; });
    await lose(page);
    await page.selectOption('#layer', 'density-trend');
    await says(page, problems.lost);
    assert.equal(await retry(page).count(), 1);
  });
});

test('the year and the message are each said when they change, and never because of the other', () =>
  visit(DESKTOP, only('density-trend'), 'fail', async (page, files, {problems}) => {
    await drawn(page, 'buildings-dated');
    await page.selectOption('#layer', 'density-trend');
    await says(page, problems.layer);
    // What a screen reader would say: every change of a region that is not switched off.
    await page.evaluate(() => {
      window.voice = [];
      const regions = {year: document.querySelector('#year-out'), message: document.querySelector('#map-message [role=status]')};
      for (const [name, region] of Object.entries(regions)) {
        new MutationObserver(() => { if (region.getAttribute('aria-live') !== 'off') window.voice.push(name); })
          .observe(region, {childList: true, characterData: true, subtree: true});
      }
    });
    const voice = () => page.evaluate(() => window.voice.splice(0));
    await setYear(page, 3);
    await page.waitForTimeout(300);
    assert.deepEqual(await voice(), ['year'], 'a step of the slider');
    await page.click('#play');
    await page.waitForTimeout(1000);
    assert.deepEqual(await voice(), [], 'while the years play');
    await page.click('#play');
    await page.waitForTimeout(500);
    assert.deepEqual(await voice(), ['year'], 'where they stopped');
    await retry(page).click();
    await says(page, problems.layer);
    assert.deepEqual(new Set(await voice()), new Set(['message']), 'trying again');
  }));

test('by keyboard: when the button goes, the focus is on the menu of the layers', () =>
  visit(DESKTOP, RASTER, 'fail', async (page, files, {problems}) => {
    await says(page, problems.layer);
    await retry(page).focus();
    files.now = 'pass';
    await page.keyboard.press('Enter');
    await drawn(page, 'buildings-dated');
    await says(page, null);
    assert.equal(await page.evaluate(() => document.activeElement.id), 'layer');
  }));


/* ------------------------------------------------------------------ the background */

/** The map with IGN in the hands of the test: `lost(url)` says which squares do not come, or with which error. */
function visitWithout({language = 'en', ...screen}, lost, use, also = []) {
  const ign = {lost, asked: []};
  // Each browser says in its own way that a square did not come.
  const expected = [/^console: [^]*(Failed to load resource|Cross-Origin Request Blocked)[^]*www\.ign\.es[^]*$/, ...FAILED, ...also];
  return open(language === 'en' ? '/' : `/${language}/`, {...screen, expected, prepare: (page) =>
    page.route(/^https:\/\/www\.ign\.es\//, (route) => {
      const url = new URL(route.request().url());
      ign.asked.push(url);
      const how = ign.lost(url);
      if (typeof how === 'number') return route.fulfill({status: how});
      return how ? route.abort() : route.fallback();
    })}, (page) => use(page, ign, textsOf(language)));
}
/** The colour of the map's corner, where there is sea and no layer. */
const cornerOf = async (page) => {
  const png = (await page.locator('#map').screenshot()).toString('base64');
  return page.evaluate(async (data) => {
    const image = await createImageBitmap(await (await fetch(`data:image/png;base64,${data}`)).blob());
    const context = new OffscreenCanvas(1, 1).getContext('2d');
    context.drawImage(image, 0, 0);
    return [...context.getImageData(0, 0, 1, 1).data].slice(0, 3);
  }, png);
};
const chooseBackground = (page, id) => page.locator(`#basemaps [data-base=${id}]`).click();

for (const [name, screen] of both(SCREENS)) {
  test(`${name}: without the background the layer is over white, and the map says so where it is seen`, () =>
    visitWithout(screen, () => true, async (page, ign, {problems}) => {
      await drawn(page, 'buildings-dated');
      await says(page, problems.background);
      await readable(page, screen);
      assert.deepEqual(await cornerOf(page), [255, 255, 255], 'the map is not white where the background is missing');
      ign.lost = () => false;
      await press(page, screen);
      await says(page, null);
    }));
}

test('what is asked of IGN, and how it is drawn', () => visitWithout(DESKTOP, () => false, async (page, ign) => {
  await drawn(page, 'buildings-dated');
  const asks = async (wanted) => {
    for (let i = 0; i < 100 && !ign.asked.some(wanted); i++) await page.waitForTimeout(50);
    assert.ok(ign.asked.some(wanted), `not asked: ${ign.asked.slice(-3).join('  ')}`);
  };
  // The test's squares are (200, 200, 205). The map is at 65 % over white, a photograph is as it is.
  await turns(page, [219, 219, 222]);
  await chooseBackground(page, 'pnoa');
  await asks((url) => url.pathname === '/wms-inspire/pnoa-ma' && url.searchParams.get('LAYERS') === 'fondo,OI.OrthoimageCoverage');
  await turns(page, PHOTOGRAPH);
  await chooseBackground(page, 'light');
  await page.evaluate(() => {
    const view = window.sensisat.map.getView();
    view.setCenter([-15.42, 28.14]);
    view.setResolution(180 / 256 / 2 ** 14);
  });
  // A square of IGN's grid in degrees, the port of Las Palmas: opened by hand on 2026-12-26.
  await asks((url) => url.href === 'https://www.ign.es/wmts/ign-base?SERVICE=WMTS&REQUEST=GetTile&VERSION=1.0.0&LAYER=IGNBase-gris'
    + '&STYLE=default&FORMAT=image/jpeg&TILEMATRIXSET=EPSG:4258&TILEMATRIX=14&TILEROW=5630&TILECOL=14980');
}));

test('photographs that do not come are said like the map, and only while they are on it', () =>
  visitWithout(DESKTOP, (url) => !url.pathname.startsWith('/wmts/'), async (page, ign, {problems}) => {
    await drawn(page, 'buildings-dated');
    for (const id of ['pnoa', 'pnoaYear']) {
      await chooseBackground(page, id);
      await says(page, problems.background);
      await chooseBackground(page, 'light');
      await says(page, null);
    }
    // The photograph of another year is another photograph.
    await chooseBackground(page, 'pnoaYear');
    await says(page, problems.background);
    ign.lost = () => false;
    await setYear(page, 2009);
    await says(page, null);
  }));

/** The photograph asked for: the year in the name of its layer. */
const photographOf = (url) => url.searchParams.get('LAYERS');
const NEAR_BLACK = [11, 15, 20], PHOTOGRAPH = [200, 200, 205];
/** Wait until the sea on the map has this colour. */
const turns = async (page, wanted) => {
  let colour;
  for (let i = 0; i < 40; i++) {
    colour = await cornerOf(page);
    if (colour.every((v, k) => Math.abs(v - wanted[k]) <= 2)) return;
    await page.waitForTimeout(100);
  }
  assert.fail(`the sea is ${colour}, not ${wanted}`);
};
/** From now on, squares of the photograph `hold.year` wait in `hold.routes`. */
const holdYear = async (page, year) => {
  const hold = {year, routes: []};
  await page.route(/^https:\/\/www\.ign\.es\/wms\/pnoa-historico/, (route) => {
    if (photographOf(new URL(route.request().url())) !== hold.year) return route.fallback();
    hold.routes.push(route);
    return undefined;
  });
  hold.some = async () => {
    for (let i = 0; i < 100 && hold.routes.length < 4; i++) await page.waitForTimeout(50);
    assert.ok(hold.routes.length >= 4, 'the squares are not held, so this test sees nothing');
  };
  return hold;
};
/** Count the squares that come or fail of the source now on the map. */
const countAnswers = (page) => page.evaluate(() => {
  window.answered = 0;
  window.sensisat.map.getLayers().item(0).getSource().on(['tileloadend', 'tileloaderror'], () => { window.answered += 1; });
});
const answered = (page, number) => page.waitForFunction((n) => window.answered >= n, number);

test('late squares of the year before say nothing about the year on the map', () => {
  let gone = () => false;
  return visitWithout(DESKTOP, (url) => gone(url), async (page, ign, {problems}) => {
    const hold = await holdYear(page, 'PNOA2015');
    await drawn(page, 'buildings-dated');
    await setYear(page, 2015);
    await chooseBackground(page, 'pnoaYear');
    await hold.some();
    await countAnswers(page);
    await setYear(page, 2012);
    await turns(page, PHOTOGRAPH);
    // Those of 2015 fail now, and 2012 is complete.
    await listen(page);
    let late = hold.routes.splice(0);
    await Promise.all(late.map((route) => route.abort()));
    await answered(page, late.length);
    await says(page, null);
    assert.deepEqual(await heard(page), []);
    await turns(page, PHOTOGRAPH);
    assert.equal(hold.routes.length, 0, 'squares that nobody waits for any more are asked for again');

    // The other way round: those of 2009 arrive, and squares of 2018 are missing.
    hold.year = 'PNOA2009';
    await setYear(page, 2009);
    await hold.some();
    await countAnswers(page);
    gone = (url) => photographOf(url) === 'PNOA2018';
    await setYear(page, 2018);
    await says(page, problems.background);
    late = hold.routes.splice(0);
    await Promise.all(late.map((route) => route.fallback()));
    await answered(page, late.length);
    await says(page, problems.background);
    await turns(page, NEAR_BLACK);
  });
});

test('a year whose photograph fails is dark and says so, also after going to another year and back', () => {
  let gone = (url) => photographOf(url) === 'PNOA2015';
  return visitWithout(DESKTOP, (url) => gone(url), async (page, ign, {problems}) => {
    await drawn(page, 'buildings-dated');
    await setYear(page, 2015);
    await chooseBackground(page, 'pnoaYear');
    await says(page, problems.background);
    await turns(page, NEAR_BLACK);
    for (let i = 0; i < 2; i++) {
      await setYear(page, 2012);
      await turns(page, PHOTOGRAPH);
      await says(page, null);
      await setYear(page, 2015);
      await says(page, problems.background);
      await turns(page, NEAR_BLACK);                     // and not the photograph of 2012
    }
    await setYear(page, 2012);
    await turns(page, PHOTOGRAPH);
    gone = () => false;
    await setYear(page, 2015);                           // asked for again, and there
    await turns(page, PHOTOGRAPH);
    await says(page, null);
  });
});

test('while the years go by and no photograph comes, it is said once, and the button keeps the focus', () =>
  visitWithout(DESKTOP, (url) => !url.pathname.startsWith('/wmts/'), async (page, ign, {problems}) => {
    await drawn(page, 'buildings-dated');
    await setYear(page, 2004);
    await listen(page);
    await chooseBackground(page, 'pnoaYear');
    await says(page, problems.background);
    await retry(page).focus();
    const focused = () => retry(page).evaluate((button) => button === document.activeElement);
    for (let year = 2005; year <= 2026; year++) {
      await setYear(page, year);
      await page.waitForTimeout(130);
      assert.ok(await focused(), `the focus is lost at ${year}`);
    }
    assert.ok(new Set(ign.asked.map(photographOf)).size >= 6, 'the photographs did not change, so this test sees nothing');
    assert.deepEqual(await heard(page), [problems.background]);
    // Trying again says that, and then how it went. With the key, because Safari never leaves the
    // focus on a button that is clicked.
    await retry(page).press('Enter');
    await says(page, problems.background);
    assert.ok(await focused());
    assert.deepEqual(await heard(page), [problems.background, problems.again, problems.background]);
    ign.lost = () => false;
    await retry(page).click();
    await says(page, null);
    await turns(page, PHOTOGRAPH);
  }));

test('moving the map while no background comes repeats nothing, and the button keeps the focus', () =>
  visitWithout(DESKTOP, () => true, async (page, ign, {problems}) => {
    // Each square takes its time to fail, as with a server in trouble.
    await page.route(/^https:\/\/www\.ign\.es\//, async (route) => {
      await new Promise((done) => setTimeout(done, 150));
      return route.fallback();
    });
    await drawn(page, 'buildings-dated');
    for (const id of ['light', 'pnoa']) {
      await chooseBackground(page, id);
      await says(page, problems.background);
      await page.waitForTimeout(500);
      await retry(page).focus();
      await listen(page);
      const asked = ign.asked.length;
      for (const [lon, zoom] of [[-15.6, 12], [-16.6, 12], [-16.6, 13], [-14, 13], [-14, 9]]) {
        await page.evaluate(([to, level]) => {
          const view = window.sensisat.map.getView();
          view.setCenter([to, 28.2]);
          view.setZoom(level);
        }, [lon, zoom]);
        await page.waitForTimeout(400);
        assert.ok(await retry(page).evaluate((button) => button === document.activeElement), `${id}: the focus is lost at ${lon}, ${zoom}`);
      }
      assert.ok(ign.asked.length > asked, 'nothing new was asked for, so this test sees nothing');
      assert.deepEqual(await heard(page), [], id);
    }
    ign.lost = () => false;
    await retry(page).click();
    await says(page, null);
  }));

test('a square of the place before that fails after a jump, and before the map is drawn, does not take the message away', () => {
  const here = [-15.6, 28.2], there = [-16.6, 28.2], last = squareAt(here, 14);
  return visitWithout(DESKTOP, () => true, async (page, ign, {problems}) => {
    const held = [];
    await page.route(/^https:\/\/www\.ign\.es\//, (route) => {
      const url = new URL(route.request().url());
      if (inGrid(url) !== last || !url.searchParams.has('again')) return route.fallback();
      held.push(route);
      return undefined;
    });
    await drawn(page, 'buildings-dated');
    await says(page, problems.background);
    await settled(page);
    await countAnswers(page);
    await over(page, here, 14);
    const number = await settled(page, 1, 2, 3);
    await answered(page, number - 1);                      // all of this place but one
    await until(page, 'the last square is not held, so this test sees nothing', () => held.length === 1);
    await retry(page).focus();
    await listen(page);
    const unchanged = async (when) => {
      assert.deepEqual(await heard(page), [], `the message changed ${when}`);
      assert.ok(await retry(page).evaluate((button) => button === document.activeElement), `the focus is lost ${when}`);
    };
    await outOfSight(page);                                // no frame, as in the moment after a jump
    await over(page, there, 14);
    await held[0].abort();
    await answered(page, number);
    await unchanged('before the map was drawn');
    await inSight(page);
    await settled(page);
    await unchanged('at the new place');
  });
});

test('a square that fails just after a jump is not said at the new place, and is said if the map comes back', () => {
  const here = [-15.6, 28.2], there = [-16.6, 28.2], last = squareAt(here, 14);
  return visitWithout(DESKTOP, (url) => inGrid(url) === last && !url.searchParams.has('again'), async (page, ign, {problems}) => {
    const held = [];
    let all = false;
    await page.route(/^https:\/\/www\.ign\.es\//, (route) => {
      if (!all && inGrid(new URL(route.request().url())) !== last) return route.fallback();
      if (!new URL(route.request().url()).searchParams.has('again') && !all) return route.fallback();
      held.push(route);
      return undefined;
    });
    /** At the first place, with one square on its way; then the view jumps and no frame is drawn. */
    const jump = async (to) => {
      await countAnswers(page);
      await over(page, here, 14);
      const number = await settled(page, 1, 2, 3);
      await answered(page, number - 1);
      await until(page, 'the last square is not held, so this test sees nothing', () => held.length === 1);
      await listen(page);
      await outOfSight(page);
      await over(page, to, 14);
      const [route] = held.splice(0);
      all = true;                                          // the new place has no answers yet
      await route.abort();
      await answered(page, number);
    };
    await drawn(page, 'buildings-dated');
    await settled(page);
    await jump(there);
    assert.deepEqual(await heard(page), [], 'said before the map was drawn');
    await inSight(page);
    await until(page, 'the new place asks for nothing, so this test sees nothing', () => held.length > 4);
    await settled(page, 1);
    assert.deepEqual(await heard(page), [], 'said at a place where nothing is missing');
    all = false;
    await Promise.all(held.splice(0).map((route) => route.fallback()));
    await settled(page);
    await says(page, null);
    await over(page, here, 14);
    await says(page, problems.background);

    // There and back before a frame: the map has not moved, so nothing but the frame can say it.
    await over(page, there, 14);
    await chooseBackground(page, 'light');                 // a new source, which has asked for nothing at the first place
    await settled(page);
    await says(page, null);
    await jump(there);
    await over(page, here, 14);
    await inSight(page);
    await says(page, problems.background);
  });
});

test('a photograph that never comes does not leave that of another year in its place', () =>
  visitWithout(DESKTOP, () => false, async (page) => {
    const hold = await holdYear(page, 'PNOA2015');
    await drawn(page, 'buildings-dated');
    await setYear(page, 2012);
    await chooseBackground(page, 'pnoaYear');
    await turns(page, PHOTOGRAPH);
    await setYear(page, 2015);
    await hold.some();
    await turns(page, NEAR_BLACK);
  }));

/**
 * From now on, count the frames, and those in which no background is drawn in the map's corner.
 *
 * The photograph before leaves after 1 s even if the new one is not there (LEAVES_WITHIN in app.js),
 * and then the map is rightly dark. A slow computer needs longer than that, because OpenLayers asks
 * for no square in a drag while a frame takes more than 8 ms. So here that second never ends; what
 * happens when it does is tested in 'a photograph that never comes…'.
 */
const countFrames = (page) => page.evaluate(() => {
  const {setTimeout: later} = window;
  window.frames = {all: 0, dark: 0, limits: 0};
  window.setTimeout = (what, wait, ...rest) => {
    if (wait !== 1000) return later(what, wait, ...rest);
    window.frames.limits += 1;
    return later(what, 600_000, ...rest);
  };
  window.sensisat.map.on('postrender', () => {
    const drawnThere = [...document.querySelectorAll('#map canvas')].some((canvas) =>
      canvas.getContext('2d')?.getImageData(5, 5, 1, 1).data[3] === 255);
    window.frames.all += 1;
    if (!drawnThere) window.frames.dark += 1;
  });
});

test('another year while the map is dragged: the photograph before stays until all the new one is there', () =>
  visitWithout(DESKTOP, () => false, async (page) => {
    let quick = 2;                                       // OpenLayers asks for two at a time in a drag
    await page.route(/^https:\/\/www\.ign\.es\/wms\/pnoa-historico/, async (route) => {
      if (photographOf(new URL(route.request().url())) === 'PNOA2015' && (quick -= 1) < 0) {
        await new Promise((done) => setTimeout(done, 150));
      }
      return route.fallback();
    });
    await drawn(page, 'buildings-dated');
    await setYear(page, 2012);
    await chooseBackground(page, 'pnoaYear');
    await turns(page, PHOTOGRAPH);
    // Up and to the left, so that what comes into view is not in the corner that is looked at.
    await page.mouse.move(700, 600);
    await page.mouse.down();
    await page.mouse.move(690, 590, {steps: 3});
    await countFrames(page);
    await setYear(page, 2015);
    for (let i = 1; i <= 30; i++) {
      await page.mouse.move(690 - 3 * i, 590 - 3 * i);
      await page.waitForTimeout(20);
    }
    await page.mouse.up();
    await settled(page);
    await turns(page, PHOTOGRAPH);
    const frames = await page.evaluate(() => window.frames);
    assert.ok(quick < -2, 'the photograph did not change, so this test sees nothing');
    assert.ok(frames.limits > 0, 'the photograph before has another limit than 1 s');
    assert.ok(frames.all > 15 && frames.dark === 0, `${frames.dark} dark frames of ${frames.all}`);
  }));

test('while the years go by, one photograph takes the place of another without a dark moment', () =>
  visitWithout(DESKTOP, () => false, async (page, ign) => {
    await page.route(/^https:\/\/www\.ign\.es\/wms/, async (route) => {
      await new Promise((done) => setTimeout(done, 60));
      return route.fallback();
    });
    await drawn(page, 'buildings-dated');
    await setYear(page, 2004);
    await chooseBackground(page, 'pnoaYear');
    await turns(page, PHOTOGRAPH);
    await countFrames(page);
    for (let year = 2005; year <= 2026; year++) {
      await setYear(page, year);
      await page.waitForTimeout(130);
    }
    await settled(page);
    await turns(page, PHOTOGRAPH);
    const frames = await page.evaluate(() => window.frames);
    assert.ok(new Set(ign.asked.map(photographOf)).size >= 6, 'the photographs did not change, so this test sees nothing');
    assert.ok(frames.limits > 0, 'the photograph before has another limit than 1 s');
    assert.ok(frames.all > 20 && frames.dark === 0, `${frames.dark} dark frames of ${frames.all}`);
  }));

/** Which square an address asks for, whatever else is in it. */
const squareOf = ({pathname, searchParams: s}) =>
  [pathname, ...['LAYERS', 'BBOX', 'TILEMATRIX', 'TILEROW', 'TILECOL'].map((name) => s.get(name))].join(' ');
/** The addresses that were asked for, by their square. */
const bySquare = (asked) => {
  const squares = new Map();
  for (const url of asked) squares.set(squareOf(url), [...squares.get(squareOf(url)) ?? [], url.href]);
  return squares;
};
/** Wait until this is so. */
const until = async (page, what, holds) => {
  for (let i = 0; i < 100 && !holds(); i++) await page.waitForTimeout(50);
  assert.ok(holds(), what);
};
/**
 * Wait until every square of the background that the map needs, where it is now, has come or has
 * failed, or is in another of OpenLayers' states: 1 is on its way. Returns how many they are.
 */
const settled = async (page, ...states) => (await page.waitForFunction((ends) => {
  const {map} = window.sensisat, layer = map.getLayers().item(0), now = new Map();
  let wanted = {};
  map.once('postrender', ({frameState}) => { wanted = frameState?.wantedTiles[layer.getSource().ol_uid] ?? {}; });
  map.renderSync();
  layer.getRenderer().getTileCache().forEach((tile) => now.set(tile.getKey(), tile.getState()));
  const names = Object.keys(wanted);
  return names.every((name) => ends.includes(now.get(name))) && names.length;
}, states.length ? states : [2, 3])).jsonValue();

test('a server that refuses the first address of every square: each comes under a second one, and nothing is said', () => {
  // As IGN's did: 520, for one exact address, every time.
  const refused = new Map();
  return visitWithout(DESKTOP, (url) => {
    if (!refused.has(squareOf(url))) refused.set(squareOf(url), url.href);
    return refused.get(squareOf(url)) === url.href && 520;
  }, async (page, ign) => {
    await listen(page);
    await drawn(page, 'buildings-dated');
    for (const [id, colour] of [['light', [219, 219, 222]], ['pnoa', PHOTOGRAPH], ['pnoaYear', PHOTOGRAPH]]) {
      if (id === 'pnoaYear') await setYear(page, 2015);     // the last year has the picture of 'pnoa'
      if (id !== 'light') await chooseBackground(page, id);
      await turns(page, colour);
      await settled(page);
    }
    assert.deepEqual(await heard(page), []);
    const asked = bySquare(ign.asked);
    assert.deepEqual(new Set(ign.asked.map((url) => url.pathname)),
                     new Set(['/wmts/ign-base', '/wms-inspire/pnoa-ma', '/wms/pnoa-historico']));
    for (const [first, second, ...more] of asked.values()) {
      assert.ok(second?.startsWith(`${first}&again=`), `${first}, and then ${second}`);
      assert.deepEqual(more, []);
    }

    // The background again: the address that failed is not asked for a second time.
    const before = ign.asked.length;
    await chooseBackground(page, 'light');
    await settled(page);
    // Safari and Firefox take the squares that came from their own memory. One that failed is in no
    // memory, so in every browser it would be seen here if it were asked for.
    if (ENGINE === 'chromium') assert.ok(ign.asked.length > before, 'the grey map is not asked for again');
    assert.ok(ign.asked.slice(before).every((url) => refused.get(squareOf(url)) !== url.href), 'an address that failed is asked for again');
    assert.deepEqual(await heard(page), []);
  });
});

test('a server that is down is asked twice for each square, and once more at each press, never at the same address', () =>
  visitWithout(DESKTOP, () => 520, async (page, ign, {problems}) => {
    await drawn(page, 'buildings-dated');
    await says(page, problems.background);
    await settled(page);
    await page.waitForTimeout(700);                        // time for what must not come
    for (const all of bySquare(ign.asked).values()) assert.equal(all.length, 2, `asked ${all.length} times: ${all[0]}`);
    // Every square of the level on the map that the screen touches, worked out here and not asked of the map.
    const level = Number(inGrid(ign.asked.at(-1)).split(',')[0]);
    const onScreen = await page.evaluate(([z, wide]) => {
      const {map} = window.sensisat, [west, south, east, north] = map.getView().calculateExtent(map.getSize()), names = [];
      for (let row = Math.floor((90 - north) / wide); row < (90 - south) / wide; row++) {
        for (let column = Math.floor((west + 180) / wide); column < (east + 180) / wide; column++) names.push([z, row, column].join());
      }
      return names.sort();
    }, [level, 180 / 2 ** level]);
    assert.ok(onScreen.length > 10, `only ${onScreen.length} squares on the screen`);
    await listen(page);
    for (let press = 1; press <= 3; press++) {
      const before = ign.asked.length;
      await page.evaluate(() => { window.said = []; });
      await retry(page).click();
      await page.waitForFunction((words) => window.said.at(-1) === words, problems.background);
      await settled(page);
      await page.waitForTimeout(700);
      assert.deepEqual(await heard(page), [problems.again, problems.background]);
      const now = bySquare(ign.asked.slice(before));
      assert.equal(now.size, ign.asked.length - before, 'a square is asked for more than once at one press');
      assert.deepEqual([...new Set(ign.asked.slice(before).map(inGrid))].sort(), onScreen, 'not the squares that are missing on the screen');
    }
    assert.equal(new Set(ign.asked.map(String)).size, ign.asked.length, 'an address that failed is asked for again');
  }));

/** Straight over the squares of one level of IGN's grid, where the map asks for that level. */
const over = (page, center, level) => page.evaluate(([to, resolution]) => {
  const view = window.sensisat.map.getView();
  view.setCenter(to);
  view.setResolution(resolution);
}, [center, 180 / 256 / 2 ** level]);
/** The square of that level under a place, as TILEMATRIX, TILEROW and TILECOL. */
const squareAt = ([lon, lat], level) => {
  const wide = 180 / 2 ** level;
  return [level, Math.floor((90 - lat) / wide), Math.floor((lon + 180) / wide)].join();
};
const inGrid = ({searchParams: s}) => ['TILEMATRIX', 'TILEROW', 'TILECOL'].map((name) => s.get(name)).join();

test('trying again asks only for the squares that failed, elsewhere when the map comes back to them', () => {
  const here = [-15.42, 28.14], there = [-16.6, 28.3], gone = [squareAt(here, 14), squareAt(there, 14)];
  return visitWithout(DESKTOP, (url) => gone.includes(inGrid(url)), async (page, ign, {problems}) => {
    await drawn(page, 'buildings-dated');
    for (const place of [here, there]) {
      await over(page, place, 14);
      await says(page, problems.background);
      await settled(page);
    }
    const lost = [...gone], before = ign.asked.length;
    gone.length = 0;
    await retry(page).click();
    await says(page, null);
    await settled(page);
    assert.deepEqual(ign.asked.slice(before).map(inGrid), [lost[1]]);
    // The other one failed before the button was pressed: asked for when it is seen, without a press.
    await over(page, here, 14);
    await until(page, 'the square of the first place is not asked for', () => ign.asked.length > before + 1);
    await settled(page);
    await says(page, null);
    assert.deepEqual(ign.asked.slice(before).map(inGrid), [lost[1], lost[0]]);
  });
});

test('back at a place whose squares were thrown away, the message waits for their answers', () => {
  const here = [-15.42, 28.14], there = [-16.6, 28.3], gone = squareAt(there, 14);
  return visitWithout(DESKTOP, (url) => inGrid(url) === gone, async (page, ign, {problems}) => {
    await drawn(page, 'buildings-dated');
    await over(page, here, 14);
    await settled(page);
    await over(page, there, 14);
    await says(page, problems.background);
    await settled(page);
    // OpenLayers keeps some hundred squares. Here it throws all of them away, as after a long tour,
    // and the map moves at once: the squares of the place that it leaves are not asked for again.
    await listen(page);
    await page.evaluate(([to]) => {
      // Held in the page, where each picture is decoded, and not on its way: Safari and Firefox have
      // these squares in their own memory, and send no request.
      const {decode} = HTMLImageElement.prototype;
      window.held = [];
      HTMLImageElement.prototype.decode = async function () {
        await new Promise((go) => { window.held.push(go); });
        return decode.call(this);
      };
      const {map} = window.sensisat;
      map.getLayers().item(0).getRenderer().getTileCache().clear();
      map.getView().setCenter(to);
    }, [here]);
    const number = await settled(page, 1);
    await page.waitForFunction((all) => window.held.length === all, number);
    await page.evaluate(() => { while (window.held.length > 1) window.held.pop()(); });
    await page.waitForTimeout(500);
    assert.deepEqual(await heard(page), [], 'the message changed before all the squares had answered');
    await page.evaluate(() => window.held.pop()());
    await says(page, null);
  });
});

test('one square that did not come is said where it is missing, and nowhere else', () => {
  const place = [-15.42, 28.14], gone = squareAt(place, 14);
  return visitWithout(DESKTOP, (url) => inGrid(url) === gone, async (page, ign, {problems, basemaps, basemapNotes}) => {
    await drawn(page, 'buildings-dated');
    await over(page, place, 14);
    await says(page, problems.background);
    await over(page, [-16.6, 28.3], 14);
    await says(page, null);
    await over(page, place, 14);                         // it is not asked for again
    await says(page, problems.background);
    // Closer, on other squares: nothing is missing, and the other note has its place.
    await over(page, place, 17);
    await says(page, null);
    const note = await page.locator('#basemap-note').textContent();
    assert.ok(note.startsWith(basemapNotes.stretched({title: basemaps.light, deeper: []})), note);
  });
});

test('a message about the layer comes before one about the background', () =>
  visitWithout(DESKTOP, () => true, async (page, ign, {problems}) => {
    await says(page, problems.background);
    await page.route(only('covered-agriculture'), (route) => route.abort());
    await page.selectOption('#layer', 'covered-agriculture');
    await says(page, problems.layer);
    await page.waitForTimeout(300);
    await says(page, problems.layer);
    await page.selectOption('#layer', 'buildings-dated');
    await says(page, problems.background);
  }));

test('a background server that never answers does not hold the layer back', () => {
  let held = 0;
  // For Firefox a page has not loaded while a picture it asked for is on its way, and these never come.
  return open('/', {...DESKTOP, until: 'domcontentloaded',
                    prepare: (page) => page.route(/^https:\/\/www\.ign\.es\//, () => { held += 1; })}, async (page) => {
    await drawn(page, 'buildings-dated');
    await paintedAgain(page);
    assert.ok(held > 16, `only ${held} squares are held, and OpenLayers' own limit is 16`);
  });
});

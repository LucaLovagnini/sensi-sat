/**
 * The pages in a real browser: the link to a view (issue #67).
 *
 * Run with `npm run test:browser`, not with `npm test`: it needs Playwright's browser, which
 * CONTRIBUTING.md says how to download. Without it these tests fail; they never skip.
 * site.mjs serves the pages and says what a page may not do: print an error in the console,
 * or ask another machine for anything.
 */
import test, {after, before} from 'node:test';
import assert from 'node:assert/strict';
import {CANVASES, drawn, open, openMap, publishedTotal, start, stop} from './site.mjs';
import {textsOf} from '../text.js';
import {DESKTOP, LARGE_DESKTOP, LAYERS, ON_ITS_SIDE, PHONE, TENERIFE, addressOf, both, chooseLayer,
        clipboard, hidden, moveTo, number, settled, shownNumber, slideTo, tooWide,
        viewOf} from './panel.mjs';

before(start);
after(stop);

for (const [name, screen] of both({'a phone': PHONE, 'a desktop': DESKTOP})) {
  test(`${name}: the address follows the view, and opens it again with the same number`, () => openMap(screen, async (page) => {
    assert.equal(await addressOf(page), '', 'the map as it opens has a clean address');
    const before = await page.evaluate(() => history.length);
    const views = [
      ['buildings-dated', 'near', '#viewmodes [data-mode=since]', 1987, '[data-base=pnoaYear]', /^#layer=buildings-dated&since=1987&lat=28\.\d+&lon=-16\.\d+&zoom=[\d.]+&basemap=pnoaYear$/],
      ['settlement-era-b', 'near', '#viewmodes [data-mode=state]', 2019.5, '[data-base=pnoa]', /^#layer=settlement-era-b&year=2019-07&lat=.*&basemap=pnoa$/],
      ['density-trend', 'far', null, 3, '[data-base=pnoa]', /^#layer=density-trend&year=1990&lat=.*&basemap=pnoa$/],
      ['loss-events', 'far', '#periods button:first-child', null, '[data-base=light]', /^#layer=loss-events&period=2018-2021&lat=.*&basemap=light$/],
    ];
    await moveTo(page, [-16.51234567, 28.31234567], 0.0512345, 'near');
    for (const [id, regime, control, year, basemap, address] of views) {
      await chooseLayer(page, id);
      if (control) await page.click(control);
      if (year != null) await slideTo(page, year);
      await page.click(`#basemaps ${basemap}`);
      await settled(page, id, regime);
      const seen = await viewOf(page), written = await addressOf(page);
      if (id === 'settlement-era-b') assert.ok(parseFloat(seen.readout) > 0, `nothing was counted: ${seen.readout}`);
      assert.match(written, address);
      await page.reload();
      await settled(page, id, regime);
      assert.deepEqual(await viewOf(page), seen, id);
      assert.equal(await page.locator('#link-warning').isVisible(), false);
      assert.equal(await addressOf(page), written, 'the address changed by itself');
    }
    assert.equal(await page.evaluate(() => history.length), before, 'the Back button walks through every move');
  }));

  test(`${name}: an old link to the "Satellite" background opens "Aerial", without a warning`, () => openMap(screen, async (page) => {
    const hash = '#layer=settlement-era-a&since=2000&basemap=satellite';
    // Typed into the address of an open map, and loaded.
    for (const open of [() => page.evaluate((to) => { location.hash = to; }, hash), () => page.reload()]) {
      await open();
      await settled(page, 'settlement-era-a', 'far');
      assert.equal(await page.locator('#basemaps .on').getAttribute('data-base'), 'pnoa');
      assert.equal(await page.locator('#link-warning').isVisible(), false);
      assert.equal(await page.locator('#map-message [role=status]').textContent(), '');
      assert.equal(await addressOf(page), hash, 'the address changed by itself');
    }
    await slideTo(page, 2001);
    assert.equal(await addressOf(page), '#layer=settlement-era-a&since=2001&basemap=pnoa');
  }));

  test(`${name}: the link to the other language keeps the view, and the number`, () => openMap(screen, async (page) => {
    await moveTo(page, TENERIFE, 0.05, 'near');
    await slideTo(page, 1960);
    const digits = async () => [await page.locator('#year-out').innerText(), (await shownNumber(page)).replace(/\D/g, ''),
                                (await viewOf(page)).centre, (await viewOf(page)).zoom];
    const seen = await digits(), written = await addressOf(page);
    await page.click('.language a');
    assert.equal(await page.locator('html').getAttribute('lang'), screen.language === 'es' ? 'en' : 'es');
    await settled(page, 'buildings-dated', 'near');
    assert.equal(new URL(page.url()).hash, written);
    assert.deepEqual(await digits(), seen);
  }));

  test(`${name}: the button copies the whole link, and says so`, () => openMap(screen, async (page) => {
    const {link} = textsOf(screen.language ?? 'en');
    const button = page.locator('#copy-link'), said = page.locator('#copy-note[role=status]');
    await clipboard(page, 'says yes');
    await button.focus();
    await page.keyboard.press('Enter');
    await page.waitForFunction(() => window.copied);
    // The address is clean here, and the link is not: another year is the newest one some day.
    const {origin, pathname} = new URL(page.url());
    assert.equal(await page.evaluate(() => window.copied), `${origin}${pathname}#layer=buildings-dated&year=2026&basemap=light`);
    assert.equal(await said.innerText(), link.copied);
    assert.equal(await page.locator('#copied-link').isVisible(), false);
    assert.deepEqual(await tooWide(page), []);
    // Of another view it is not true.
    await slideTo(page, 1950);
    assert.equal(await said.innerText(), '');

    for (const kind of ['refuses', 'missing']) {
      await clipboard(page, kind);
      await button.click();
      const field = page.locator('#copied-link');
      await field.waitFor({state: 'visible'});
      assert.equal(await said.innerText(), link.refused);
      assert.equal(await field.inputValue(), `${origin}${pathname}#layer=buildings-dated&year=1950&basemap=light`);
      const chosen = await field.evaluate((e) => [document.activeElement === e, e.value.slice(e.selectionStart, e.selectionEnd) === e.value]);
      assert.deepEqual(chosen, [true, true], 'the link is not selected');
      assert.deepEqual(await hidden(page, ['#copied-link']), []);
      assert.ok(!screen.touch || (await field.boundingBox()).height >= 44);
      assert.deepEqual(await tooWide(page), []);
      await slideTo(page, 1960);
      assert.equal(await field.isVisible(), false);
      await slideTo(page, 1950);
    }
    // While the years are playing, it stops them: the answer would be gone with the next one.
    await clipboard(page, 'says yes');
    await page.click('#play');
    await page.waitForFunction(() => Number(document.querySelector('#year-out').innerText) > 1953);
    await button.click();
    await page.waitForTimeout(600);
    const year = await page.locator('#year-out').innerText();
    assert.match(await page.evaluate(() => window.copied), new RegExp(`&year=${year}&`));
    assert.equal(await said.innerText(), link.copied);
  }));

  test(`${name}: a link that is wrong opens a map that works, and says that something is missing`, () => openMap(screen, async (page) => {
    const {link} = textsOf(screen.language ?? 'en');
    for (const [hash, layer, year] of [
      ['#layer=gone&year=1950&lat=28.3&lon=-16.5&zoom=12&basemap=pnoa', 'buildings-dated', '2026'],
      ['#layer=settlement-era-a&year=2040&basemap=nothing', 'settlement-era-a', '2015'],
      ['#layer=%3Cimg%20src=x%20onerror=alert(1)%3E&year=%00&since=NaN&lat=1e999&lon=0&zoom=9&period=', 'buildings-dated', '2026'],
    ]) {
      // Typed into the address of an open map, and loaded.
      for (const open of [() => page.evaluate((to) => { location.hash = to; }, hash), () => page.reload()]) {
        await open();
        await settled(page, layer, hash.includes('28.3') ? 'near' : 'far');
        assert.equal(await addressOf(page), hash, 'the address was changed by the page itself');
        assert.equal(await page.locator('#link-warning').innerText(), link.unreadable, hash);
        assert.deepEqual(await hidden(page, ['#link-warning', '#layer', '#readout .big']), [], hash);
        assert.deepEqual([await page.locator('#layer').inputValue(), await page.locator('#year-out').innerText()], [layer, year], hash);
      }
      await slideTo(page, 2000);
      assert.equal(await page.locator('#link-warning').isVisible(), false, 'said of a view the visitor made');
    }
    assert.doesNotMatch(await page.locator('#panel').innerHTML(), /onerror/);
  }));
}

test('an answer about the link that comes late says nothing about the view that is there by then', () => openMap(DESKTOP, async (page) => {
  const {link} = textsOf('en'), said = page.locator('#copy-note');
  for (const answer of ['yes', 'no']) {
    await page.evaluate(() => {
      Object.defineProperty(navigator, 'clipboard', {configurable: true, value: {writeText: () =>
        new Promise((yes, no) => { window.answer = {yes, no: () => no(new DOMException('no', 'NotAllowedError'))}; })}});
    });
    for (const moved of [false, true]) {
      await slideTo(page, 1950);
      await page.click('#copy-link');
      if (moved) await slideTo(page, 1960);
      await page.evaluate((how) => window.answer[how](), answer);
      await page.waitForTimeout(100);
      assert.equal(await said.innerText(), moved ? '' : answer === 'yes' ? link.copied : link.refused, `${answer}, ${moved}`);
      assert.equal(await page.locator('#copied-link').isVisible(), !moved && answer === 'no');
      await slideTo(page, 1970);
    }
  }
}));

test('a link copied just after a move has the number of the new place beside it', () => openMap(DESKTOP, async (page) => {
  const {where} = textsOf('en');
  await clipboard(page, 'says yes');
  await moveTo(page, TENERIFE, 0.05, 'near');
  const before = await page.locator('#readout').innerText();
  assert.ok(before.includes(where.inView));
  // At once: the count of the new place has not even begun.
  const beside = await page.evaluate(() => new Promise((done) => {
    const {map} = window.sensisat;
    map.once('moveend', () => { document.querySelector('#copy-link').click(); done(document.querySelector('#readout').innerText); });
    map.getView().setCenter([-15.6, 28]);
  }));
  assert.ok(beside.includes('Gran Canaria') && !beside.includes(where.inView), `beside the link stands "${beside}"`);
  assert.match(await page.evaluate(() => window.copied), /&lat=28\.0+&lon=-15\.60*&/);
  // And then the count, as after any move.
  await page.waitForFunction((words) => document.querySelector('#readout').innerText.includes(words), where.inView);
  // The same place in a larger window is more ground.
  await page.evaluate(() => new Promise((done) => { window.resized = new Promise((go) => {
    window.sensisat.map.once('change:size', () => { document.querySelector('#copy-link').click(); go(document.querySelector('#readout').innerText); });
  }); done(); }));
  await page.setViewportSize({width: 1500, height: 900});
  const larger = await page.evaluate(() => window.resized);
  assert.ok(larger.includes('Gran Canaria') && !larger.includes(where.inView), `beside the link stands "${larger}"`);
}));

for (const [name, move, wanted] of [
  // What OpenLayers does after a flick, and with its own button.
  ['gliding', () => window.sensisat.map.getView().animate({center: [-15.6, 28], duration: 600}), {lat: 28, lon: -15.6}],
  ['zooming in', () => document.querySelector('.ol-zoom-in').click(), {lat: 28.3, lon: -16.5}],
]) {
  test(`a link copied while the map is ${name} is of the place where it comes to rest, as are the map and the number`, () => openMap(DESKTOP, async (page) => {
    const {link, where} = textsOf('en');
    await clipboard(page, 'says yes');
    await moveTo(page, TENERIFE, 0.05, 'near');
    const zoom = await page.evaluate(() => window.sensisat.map.getView().getZoom());
    await page.evaluate(move);
    await page.waitForTimeout(100);
    const now = () => page.evaluate(() => {
      const view = window.sensisat.map.getView();
      return {animating: view.getAnimating(), centre: view.getCenter().map((v) => v.toFixed(5)), zoom: view.getZoom().toFixed(2), readout: document.querySelector('#readout').innerText};
    });
    assert.equal((await now()).animating, true, 'it has come to rest already, so this test sees nothing');
    const pressed = await page.evaluate(() => { document.querySelector('#copy-link').click(); return document.querySelector('#readout').innerText; });
    assert.ok(!pressed.includes(where.inView), `beside the link stands "${pressed}"`);
    const at = await now(), copied = new URLSearchParams(new URL(await page.evaluate(() => window.copied)).hash.slice(1));
    assert.equal(at.animating, false);
    for (const [part, value] of Object.entries(wanted)) assert.ok(Math.abs(copied.get(part) - value) < 1e-3, `${part} is ${copied.get(part)}, and not ${value}`);
    assert.ok(Math.abs(copied.get('zoom') - (name === 'gliding' ? zoom : zoom + 1)) < 0.02, `zoom ${copied.get('zoom')}, from ${zoom}`);
    // A second later the map is where it was, the answer still stands, and the address is the link.
    await page.waitForFunction((words) => document.querySelector('#readout').innerText.includes(words), where.inView);
    await page.waitForTimeout(1000);
    const later = await now();
    assert.deepEqual([later.centre, later.zoom], [at.centre, at.zoom]);
    assert.equal(await page.locator('#copy-note').innerText(), link.copied);
    assert.equal(await addressOf(page), new URL(await page.evaluate(() => window.copied)).hash);
  }));
}

for (const [name, turn] of [['the wheel', (page) => page.mouse.wheel(0, -240)], ['a double click', (page, at) => page.mouse.dblclick(...at)]]) {
  test(`a link copied while the map zooms around the pointer, with ${name}, is of the place where it would have ended`, () => openMap(DESKTOP, async (page) => {
    const {link} = textsOf('en');
    await clipboard(page, 'says yes');
    const box = await page.locator('#map').boundingBox(), at = [box.x + box.width * 0.85, box.y + box.height * 0.2];
    const place = () => page.evaluate(() => {
      const view = window.sensisat.map.getView();
      return [...view.getCenter(), view.getZoom()];
    });
    const start = async () => {
      await moveTo(page, TENERIFE, 0.05, 'near');
      const from = await place();
      await page.mouse.move(...at);
      await turn(page, at);
      return from;
    };
    // Left to itself.
    const from = await start();
    await page.waitForFunction((zoom) => window.sensisat.map.getView().getZoom() > zoom, from[2]);
    await page.waitForFunction(() => !window.sensisat.map.getView().getAnimating());
    await page.waitForTimeout(400);
    const end = await place();
    assert.ok(Math.abs(end[0] - from[0]) > 0.002 && Math.abs(end[1] - from[1]) > 0.002, 'it zoomed around the middle, so this test sees nothing');
    // And cut short, on the way, with nothing left of the first time.
    await page.reload();
    await settled(page, 'buildings-dated', 'near');
    await clipboard(page, 'says yes');
    const again = await start();
    await page.waitForFunction((zoom) => {
      const view = window.sensisat.map.getView();
      if (!view.getAnimating() || view.getZoom() < zoom + 0.05) return false;
      window.left = Math.abs(view.getState().nextResolution / view.getResolution() - 1);
      document.querySelector('#copy-link').click();
      return true;
    }, again[2]);
    assert.ok(await page.evaluate(() => window.left) > 0.01, 'it had ended already, so this test sees nothing');
    const now = await place(), copied = new URLSearchParams(new URL(await page.evaluate(() => window.copied)).hash.slice(1));
    // Less than a pixel of the screen apart, which has 0.00003 degrees.
    for (const [i, part] of ['lon', 'lat'].entries()) {
      assert.ok(Math.abs(now[i] - end[i]) < 3e-5, `${part}: the map is at ${now[i]}, and would have ended at ${end[i]}`);
      assert.ok(Math.abs(copied.get(part) - end[i]) < 3e-5, `${part}: the link is of ${copied.get(part)}, and the map would have ended at ${end[i]}`);
    }
    assert.ok(Math.abs(now[2] - end[2]) < 0.01 && Math.abs(copied.get('zoom') - end[2]) < 0.01, `zoom ${now[2]}, and not ${end[2]}`);
    await page.waitForTimeout(1000);
    assert.deepEqual(await place(), now, 'the map moved on');
    assert.equal(await page.locator('#copy-note').innerText(), link.copied);
  }));
}

test('a link copied in the very moment of a zoom has nothing of the zoom before it', () => openMap(DESKTOP, async (page) => {
  await clipboard(page, 'says yes');
  await moveTo(page, TENERIFE, 0.05, 'near');
  const box = await page.locator('#map').boundingBox();
  const place = () => page.evaluate(() => {
    const view = window.sensisat.map.getView();
    return [...view.getCenter(), view.getZoom()];
  });
  // At a corner, where the middle of the map moves.
  const [lon, , zoom] = await place();
  await page.mouse.move(box.x + box.width * 0.85, box.y + box.height * 0.2);
  // The button zooms around the middle, which stays. Both presses right after the last frame of the
  // first zoom: every frame at rest, such as that of a late square of the map, would help.
  await page.evaluate(() => {
    const {map} = window.sensisat, view = map.getView();
    window.pressed = new Promise((done) => {
      map.once('moveend', () => map.once('postrender', () => Promise.resolve().then(() => {
        const rest = [...view.getCenter(), view.getZoom()];
        document.querySelector('.ol-zoom-in').click();
        document.querySelector('#copy-link').click();
        done(rest);
      })));
    });
  });
  await page.mouse.wheel(0, -240);
  const rest = await page.evaluate(() => window.pressed);
  assert.ok(Math.abs(rest[0] - lon) > 0.002 && rest[2] > zoom, 'it zoomed around the middle, so this test sees nothing');
  const now = await place(), copied = new URLSearchParams(new URL(await page.evaluate(() => window.copied)).hash.slice(1));
  for (const [i, part] of ['lon', 'lat'].entries()) {
    assert.ok(Math.abs(now[i] - rest[i]) < 1e-9, `${part}: the map went from ${rest[i]} to ${now[i]}`);
    assert.ok(Math.abs(copied.get(part) - rest[i]) < 3e-5, `${part}: the link is of ${copied.get(part)}, and the map was at ${rest[i]}`);
  }
  assert.ok(Math.abs(now[2] - rest[2] - 1) < 0.01, `zoom ${now[2]}, from ${rest[2]}`);
}));

// The view moves on first, and the frame that shows it is drawn a moment later.
for (const moment of ['drawn', 'moved on, and not drawn yet']) test(`a link copied right after a press of the zoom button has nothing of a zoom around the pointer that was still going on, when the map has just ${moment}`, () => openMap(DESKTOP, async (page) => {
  await clipboard(page, 'says yes');
  await moveTo(page, TENERIFE, 0.05, 'near');
  const box = await page.locator('#map').boundingBox();
  const from = await page.evaluate(() => window.sensisat.map.getView().getCenter());
  await page.mouse.move(box.x + box.width * 0.85, box.y + box.height * 0.2);
  // Both presses on the way of the first zoom. The button zooms around the middle of that moment, which
  // then stays. OpenLayers reads the time of a zoom from Date.now(). Here each frame takes 50 ms of it,
  // however long it really takes: on a busy computer one frame can be longer than the whole zoom.
  await page.evaluate((drawn) => {
    const {now} = Date;
    let time = now();
    Date.now = () => time;
    const tick = () => { if (Date.now !== now) { time += 50; requestAnimationFrame(tick); } };
    tick();
    const {map} = window.sensisat, view = map.getView(), zoom = view.getZoom();
    const [source, event] = drawn ? [map, 'postrender'] : [view, 'change:resolution'];
    window.pressed = new Promise((done) => {
      const look = () => {
        if (!view.getAnimating() || view.getZoom() < zoom + 0.2) return;
        source.un(event, look);
        Promise.resolve().then(() => {
          const at = {animating: view.getAnimating(), centre: [...view.getCenter()]};
          document.querySelector('.ol-zoom-in').click();
          document.querySelector('#copy-link').click();
          Date.now = now;
          done({...at, now: [...view.getCenter()]});
        });
      };
      source.on(event, look);
      setTimeout(() => done({animating: false, centre: [0, 0], now: [0, 0]}), 9000);       // not for ever
    });
  }, moment === 'drawn');
  await page.mouse.wheel(0, -240);
  const {animating, centre, now} = await page.evaluate(() => window.pressed);
  assert.ok(animating && Math.abs(centre[0] - from[0]) > 0.001, 'no zoom around the pointer was going on, so this test sees nothing');
  const copied = new URLSearchParams(new URL(await page.evaluate(() => window.copied)).hash.slice(1));
  for (const [i, part] of ['lon', 'lat'].entries()) {
    assert.ok(Math.abs(now[i] - centre[i]) < 1e-9, `${part}: the map went from ${centre[i]} to ${now[i]}`);
    assert.ok(Math.abs(copied.get(part) - centre[i]) < 3e-5, `${part}: the link is of ${copied.get(part)}, and the map was at ${centre[i]}`);
  }
}));

test('a link copied just after a zoom on a trackpad is said to be copied, and goes on being so', () => openMap(DESKTOP, async (page) => {
  const {link} = textsOf('en');
  await clipboard(page, 'says yes');
  await moveTo(page, TENERIFE, 0.05, 'near');
  const box = await page.locator('#map').boundingBox();
  await page.mouse.move(box.x + box.width * 0.8, box.y + box.height * 0.3);
  // Small steps are a trackpad's. OpenLayers takes the map as held until 0.4 s after the last one.
  for (let i = 0; i < 8; i++) await page.mouse.wheel(0, -3);
  await page.waitForFunction(() => window.sensisat.map.getView().getInteracting());
  await page.evaluate(() => document.querySelector('#copy-link').click());
  assert.equal(await page.evaluate(() => window.sensisat.map.getView().getInteracting()), true, 'it is not held any more, so this test sees nothing');
  await page.waitForTimeout(1200);
  assert.equal(await page.locator('#copy-note').innerText(), link.copied);
  assert.equal(await addressOf(page), new URL(await page.evaluate(() => window.copied)).hash);
}));

test('the slider leaves the table of the decades alone, also just after a count', () => openMap(DESKTOP, async (page) => {
  await page.evaluate(() => {
    window.written = 0;
    new MutationObserver(() => { window.written += 1; }).observe(document.querySelector('#growth-decades'), {childList: true});
  });
  for (const place of [TENERIFE, [-15.6, 28]]) {
    await moveTo(page, place, 0.05, 'near');
    assert.ok(await page.evaluate(() => window.written) > 0, 'the count did not write it, so this test sees nothing');
    await page.evaluate(() => { window.written = 0; });
    for (const year of [1960, 1980]) await slideTo(page, year);
    assert.equal(await page.evaluate(() => window.written), 0);
  }
}));

test('a map dragged round the world is the same place on the first round, with its layer, its number and a link that opens', () => openMap(DESKTOP, async (page) => {
  await moveTo(page, [-15.6, 28], 0.2, 'near');
  const seen = await viewOf(page), written = await addressOf(page);
  // Every address on the way too: whoever takes it from the bar can take it at any moment.
  await page.evaluate(() => {
    const replace = history.replaceState;
    window.addresses = [];
    history.replaceState = function (...what) { window.addresses.push(what[2]); return replace.apply(this, what); };
  });
  for (const rounds of [-5, 1]) {
    await moveTo(page, [-15.7 + 360 * rounds, 28], 0.2, 'near');
    await moveTo(page, [-15.6 + 360 * rounds, 28], 0.2, 'near');
    assert.deepEqual(await viewOf(page), seen, `${rounds} times round`);
    assert.equal(await addressOf(page), written);
  }
  const addresses = await page.evaluate(() => window.addresses);
  assert.ok(addresses.length >= 2 && addresses.every((address) => /&lon=-15\.[67]/.test(address)), addresses.join('  '));
}));

test('another layer is shown where the map is, and a link without a place shows all the islands', () => openMap({...DESKTOP, expected: CANVASES}, async (page) => {
  const opened = await viewOf(page);
  await chooseLayer(page, 'density-current');
  assert.equal(await addressOf(page), '#layer=density-current&basemap=light');
  await moveTo(page, TENERIFE, 0.05, 'near');
  const {centre, zoom} = await viewOf(page);
  for (const id of LAYERS) {
    await chooseLayer(page, id);
    const now = await viewOf(page);
    assert.deepEqual([now.centre, now.zoom], [centre, zoom], id);
  }
  await page.evaluate(() => { location.hash = '#layer=buildings-dated&year=2026&basemap=light'; });
  await settled(page, 'buildings-dated', 'far');
  assert.deepEqual(await viewOf(page), opened);
}));

test('a window that changes its size goes on showing all the islands, or the same place', () => openMap(DESKTOP, async (page) => {
  const all = textsOf('en').where.all(8);
  for (const size of [PHONE, {width: 700, height: 500}, LARGE_DESKTOP, DESKTOP]) {
    await page.setViewportSize({width: size.width, height: size.height});
    await page.waitForTimeout(600);
    assert.ok((await page.locator('#readout').innerText()).includes(all), `${size.width} x ${size.height}`);
    assert.equal(await addressOf(page), '');
  }
  await moveTo(page, TENERIFE, 0.05, 'near');
  const {centre, zoom} = await viewOf(page);
  await page.setViewportSize(PHONE);
  await page.waitForTimeout(600);
  const now = await viewOf(page);
  assert.deepEqual([now.centre, now.zoom], [centre, zoom]);
}));

test('the address changes at most twice a second, and a browser that refuses does not stop the map', () => openMap(DESKTOP, async (page) => {
  const first = await page.evaluate(() => {
    const slider = document.querySelector('#year');
    slider.value = 1900; slider.dispatchEvent(new Event('input'));
    return location.hash;
  });
  assert.match(first, /year=1900&/, 'the first change waits');
  await page.waitForTimeout(700);
  const writes = await page.evaluate(async () => {
    const {replaceState} = history;
    let count = 0;
    history.replaceState = (...asked) => { count += 1; replaceState.apply(history, asked); };
    const slider = document.querySelector('#year'), from = performance.now();
    for (let year = 1900; year < 2020; year += 1) {
      slider.value = year; slider.dispatchEvent(new Event('input'));
      await new Promise((done) => setTimeout(done, 15));
    }
    return {count, allowed: 1 + Math.ceil((performance.now() - from) / 500)};
  });
  assert.ok(writes.count >= 2 && writes.count <= writes.allowed, JSON.stringify(writes));
  assert.match(await addressOf(page), /year=2019&/);
  // Safari's answer to too many.
  await page.evaluate(() => { history.replaceState = () => { throw new DOMException('too many', 'SecurityError'); }; });
  await slideTo(page, 1950);
  await page.waitForTimeout(700);
  assert.equal(await shownNumber(page), `${number(publishedTotal('buildings-dated', 'extent_by_year', 1950))} km²`);
}));

test('the photograph that follows the year is that of the layer and of the view', () => openMap(DESKTOP, async (page) => {
  await moveTo(page, TENERIFE, 0.05, 'near');
  await page.click('#basemaps [data-base=pnoaYear]');
  const flight = () => page.evaluate(() => window.sensisat.map.getLayers().item(0).getSource().getParams().LAYERS);
  assert.equal(await flight(), 'fondo,OI.OrthoimageCoverage');
  await page.selectOption('#layer', 'settlement-era-a');      // it opens on 2015
  assert.equal(await flight(), 'PNOA2015');
  await page.click('#viewmodes [data-mode=since]');           // and this on 2000
  assert.equal(await flight(), 'PNOA2005');
}));

test('the slider and Play leave the map where it is, on every layer that has them', () => openMap({...DESKTOP, expected: CANVASES}, async (page) => {
  await moveTo(page, TENERIFE, 0.05, 'near');
  const {centre, zoom} = await viewOf(page);
  // Each date of the GHSL layer is another part of its file, so it is opened again at every step.
  for (const id of ['density-trend', 'buildings-dated', 'settlement-era-a', 'settlement-era-b']) {
    await chooseLayer(page, id);
    const [low, high] = await page.locator('#year').evaluate((slider) => [Number(slider.min), Number(slider.max)]);
    for (const value of [low, low + 1, high]) {
      await slideTo(page, value);
      await drawn(page, id);
      await page.waitForTimeout(500);      // as long as a move of the map would take
      const now = await viewOf(page);
      assert.deepEqual([now.centre, now.zoom], [centre, zoom], `${id}, ${value}`);
    }
  }
  await chooseLayer(page, 'density-trend');
  const year = () => page.locator('#year-out').innerText(), first = await year();
  await page.click('#play');
  await page.waitForFunction((from) => document.querySelector('#year-out').innerText !== from, first);
  await page.waitForTimeout(1000);
  await page.click('#play');
  const now = await viewOf(page);
  assert.deepEqual([now.centre, now.zoom], [centre, zoom], 'Play');
}));

test('a link opened while the years are playing stays on its year', () => openMap(DESKTOP, async (page) => {
  await page.click('#play');
  await page.waitForFunction(() => Number(document.querySelector('#year-out').innerText) < 2026);
  const hash = '#layer=buildings-dated&year=1987&basemap=light';
  await page.evaluate((to) => { location.hash = to; }, hash);
  await settled(page, 'buildings-dated', 'far');
  await page.waitForTimeout(1000);
  assert.equal(await page.locator('#year-out').innerText(), '1987');
  assert.equal(await page.locator('#play.on').count(), 0, 'the button still says that it plays');
  assert.equal(await addressOf(page), hash);
}));

test('a phone turned while zoomed in: what was the whole archipelago is not called so on the new screen', () =>
  openMap(ON_ITS_SIDE, async (page) => {
    const all = textsOf('en').where.all(8), opened = (await viewOf(page)).zoom;
    const press = async (control) => {
      await page.locator(`.ol-zoom-${control}`).tap();
      await page.waitForTimeout(500);
      await page.waitForFunction(() => !window.sensisat.map.getView().getAnimating());
      await page.waitForTimeout(500);
    };
    await press('in');
    await page.setViewportSize({width: PHONE.width, height: PHONE.height});
    await page.waitForTimeout(600);
    await press('out');
    const seen = await viewOf(page);
    assert.equal(seen.zoom, opened, 'the place is not the one it opened on, so this test sees nothing');
    assert.ok(!seen.readout.includes(all), 'no island is cut off, so this test sees nothing');
    assert.match(await addressOf(page), /&lat=.*&lon=.*&zoom=/);
    await clipboard(page, 'says yes');
    await page.locator('#copy-link').tap();
    await page.waitForFunction(() => window.copied);
    assert.equal(new URL(await page.evaluate(() => window.copied)).hash, new URL(page.url()).hash);
    await page.reload();
    await settled(page, 'buildings-dated', 'far');
    // Zoomed out this far, a pixel of the screen is a hundredth of a degree.
    const {centre, ...now} = await viewOf(page), {centre: was, ...before} = seen;
    assert.deepEqual(now, before);
    assert.ok(centre.every((v, i) => Math.abs(v - was[i]) <= 0.0061), `${centre}, and it was ${was}`);
    // And the place that is the whole archipelago here is known as that, without having opened on it.
    await page.setViewportSize({width: ON_ITS_SIDE.width, height: ON_ITS_SIDE.height});
    await page.waitForTimeout(600);
    assert.ok((await page.locator('#readout').innerText()).includes(all));
    assert.equal(await addressOf(page), '');
  }));

test('a link opened just after a change of the view is not written over by that change', () => openMap({...DESKTOP,
  // A browser that is busy says late that the address has changed: here, always after the address
  // of the view before was due.
  prepare: (page) => page.addInitScript(() => {
    let late = false;
    addEventListener('hashchange', (event) => {
      if (late) { late = false; return; }
      event.stopImmediatePropagation();
      setTimeout(() => { late = true; dispatchEvent(new HashChangeEvent('hashchange')); }, 700);
    });
  })}, async (page) => {
  const hash = '#layer=buildings-dated&year=1950&basemap=light';
  await slideTo(page, 2001);
  await page.evaluate((to) => { location.hash = to; }, hash);
  await page.waitForFunction(() => document.querySelector('#year-out').innerText !== '2001');
  assert.equal(await page.locator('#year-out').innerText(), '1950');
  assert.equal(await addressOf(page), hash);
  // And the address goes on following the view.
  await slideTo(page, 1955);
  assert.match(await addressOf(page), /year=1955&/);
}));

for (const how of ['by a link', 'another way']) {
  test(`the last change is not lost when the page is left at once, ${how}`, () => openMap(DESKTOP, async (page) => {
    await page.waitForLoadState('networkidle');
    await Promise.all([page.waitForURL('**/about-the-data.html'), page.evaluate((go) => {
      const slider = document.querySelector('#year');
      for (const year of [1940, 1950]) { slider.value = year; slider.dispatchEvent(new Event('input')); }
      if (go === 'by a link') document.querySelector('footer a[href="about-the-data.html"]').click();
      else location.href = 'about-the-data.html';
    }, how).catch(() => {})]);
    await page.goBack();
    await drawn(page, 'buildings-dated');
    assert.equal(await page.locator('#year-out').innerText(), '1950');
    await page.waitForLoadState('networkidle');
  }));
}

for (const [name, screen] of both({'a desktop': DESKTOP, 'a low laptop': {width: 1366, height: 650}, 'a phone': PHONE})) {
  test(`${name}: with the warning about a wrong link, the number and its own warning stay in sight`, () => openMap(screen, async (page) => {
    // On a round year, which has the longest warning about the number. The legend has no room beside it on a low laptop.
    const seen = ['#link-warning', '#layer', '#year', '#readout', '#precision-note', ...(screen.height === 650 ? [] : ['#legend'])];
    for (const chosen of ['year', 'since']) {
      await page.evaluate((to) => { location.hash = to; }, `#layer=buildings-dated&${chosen}=1960&lat=99`);
      await page.waitForFunction(() => document.querySelector('#link-warning').textContent && document.querySelector('#year-out').innerText === '1960');
      await page.waitForTimeout(500);
      assert.deepEqual(await hidden(page, seen), [], chosen);
    }
  }));
}

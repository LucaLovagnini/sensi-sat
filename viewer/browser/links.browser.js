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

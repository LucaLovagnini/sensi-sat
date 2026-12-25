/**
 * The pages in a real browser, at the size of a phone and of a desktop (issue #84).
 *
 * Run with `npm run test:browser`, not with `npm test`: it needs Playwright's browser, which
 * CONTRIBUTING.md says how to download. Without it these tests fail; they never skip.
 * site.mjs serves the pages and says what a page may not do: print an error in the console,
 * or ask another machine for anything.
 */
import test, {after, before} from 'node:test';
import assert from 'node:assert/strict';
import {drawn, open, openMap, publishedTotal, start, stop} from './site.mjs';
import {numberFormat} from '../number.js';
import {textsOf} from '../text.js';

const PHONE = {width: 390, height: 844, touch: true};
const SMALL_PHONE = {width: 360, height: 640, touch: true};
const ON_ITS_SIDE = {width: 844, height: 390, touch: true};
const DESKTOP = {width: 1280, height: 800};
// On DESKTOP the number is just below the edge of the panel, as it was before issue #84.
const LARGE_DESKTOP = {width: 1920, height: 1080};
const PHONES = {'a phone': PHONE, 'a small phone': SMALL_PHONE, 'a phone on its side': ON_ITS_SIDE};
const SCREENS = {...PHONES, 'a desktop': DESKTOP, 'a large desktop': LARGE_DESKTOP};
const LAYERS = Object.keys(textsOf('en').layers);
const UNTIMED = ['covered-agriculture', 'density-current', 'loss-events'];
const number = numberFormat('en');

before(start);
after(stop);

// Both take the size of the screen from the test, never from the page's own innerWidth: on a
// phone that one grows with whatever is too wide, so nothing would ever stick out of it.

/** Which of these elements are not wholly on screen, as the page stands: nothing scrolls. */
const hidden = (page, selectors) => page.evaluate(([all, screen]) => all.filter((selector) => {
  const element = document.querySelector(selector), box = element.getBoundingClientRect();
  const panel = document.querySelector('#panel').getBoundingClientRect();
  const inside = box.width > 0 && box.height > 0
    && box.top >= Math.max(0, panel.top) && box.bottom <= Math.min(screen.height, panel.bottom)
    && box.left >= 0 && box.right <= screen.width;
  // ...and nothing lies over it.
  const top = inside && document.elementFromPoint((box.left + box.right) / 2, (box.top + box.bottom) / 2);
  return !(top && (element.contains(top) || top.contains(element)));
}), [selectors, page.viewportSize()]);

/** What is wider than the screen, or than the panel. */
const tooWide = (page) => page.evaluate(({width}) => {
  const out = [];
  if (document.documentElement.scrollWidth > width) out.push(`the page is ${document.documentElement.scrollWidth} px wide`);
  for (const element of document.querySelectorAll('#map, #panel, #panel *, article > *, section > *')) {
    const box = element.getBoundingClientRect();
    if (box.width && (box.right > width + 0.5 || box.left < -0.5)) out.push(element.id || element.className || element.tagName);
  }
  const panel = document.querySelector('#panel');
  if (panel && panel.scrollWidth > panel.clientWidth) out.push('the panel scrolls sideways');
  return out;
}, page.viewportSize());

const chooseLayer = async (page, id) => {
  await page.selectOption('#layer', id);
  await drawn(page, id);
};
const shownNumber = (page) => page.locator('#readout .big').innerText();

for (const [name, screen] of Object.entries(SCREENS)) {
  test(`${name}: the year and the number are in sight, on every layer, and nothing runs off the side`, () =>
    openMap(screen, async (page) => {
      const seen = screen === DESKTOP ? ['#layer', '#year', '#year-out', '#play']
        : ['#layer', '#year', '#year-out', '#play', '#readout'];
      assert.deepEqual(await hidden(page, seen), [], 'as the map opens');
      assert.deepEqual(await tooWide(page), []);
      if (screen === DESKTOP || screen === LARGE_DESKTOP) return;

      const {width, height} = await page.locator('#map').boundingBox();
      assert.ok(width * height >= 0.4 * screen.width * screen.height, `the map has ${width} x ${height} px`);
      for (const id of LAYERS) {
        await chooseLayer(page, id);
        const wanted = UNTIMED.includes(id) ? ['#layer', '#readout'] : seen;
        // The legend of the change layer ends in a long note, so it is not asked for whole.
        const legend = screen === PHONE && id !== 'loss-events' ? ['#legend'] : [];
        assert.deepEqual(await hidden(page, [...wanted, ...legend]), [], id);
        assert.deepEqual(await tooWide(page), [], id);
        if (UNTIMED.includes(id) || id === 'density-trend') continue;
        await page.click('#viewmodes [data-mode=since]');
        assert.deepEqual(await hidden(page, screen === PHONE ? [...wanted, '#legend'] : wanted), [], `${id}, Added since`);
      }
    }));

  test(`${name}: another year and another layer change the number`, () => openMap(screen, async (page) => {
    const yearAndNumber = async () => [Number(await page.locator('#year-out').innerText()), await shownNumber(page)];
    const buildings = (year) => `${number(publishedTotal('buildings-dated', 'extent_by_year', year))} km²`;
    const [last, opened] = await yearAndNumber();
    assert.equal(opened, buildings(last));

    // A press in the middle of the slider, with the finger or the mouse.
    const box = await page.locator('#year').boundingBox();
    const middle = [box.x + box.width / 2, box.y + box.height / 2];
    await (screen.touch ? page.touchscreen.tap(...middle) : page.mouse.click(...middle));
    const [year, then] = await yearAndNumber();
    assert.ok(year > 1950 && year < 1976, `the middle of the slider is ${year}`);
    assert.equal(then, buildings(year));
    assert.notEqual(then, opened);

    await page.click('#viewmodes [data-mode=since]');
    const [since, added] = await yearAndNumber();
    const difference = publishedTotal('buildings-dated', 'extent_by_year', last)
      - publishedTotal('buildings-dated', 'extent_by_year', since);
    assert.equal(added, `${number(difference)} km²`);

    await chooseLayer(page, 'density-trend');
    const [epoch, surface] = await yearAndNumber();
    assert.equal(surface, `${number(publishedTotal('density-trend', 'surface_km2', epoch))} km²`);
  }));

  test(`${name}: the Tab key goes through the controls in the order they are seen`, () =>
    openMap(screen, async (page) => {
      await page.click('#viewmodes [data-mode=since]');      // its note holds a link
      const order = await page.evaluate(() => [...document.querySelectorAll('#panel :is(a, button, select, input)')]
        .filter((e) => e.checkVisibility()).map((e) => {
          const box = e.getBoundingClientRect();
          return {name: e.id || e.textContent.trim(), top: box.top, bottom: box.bottom, left: box.left};
        }));
      assert.ok(order.length >= 11, `only ${order.length} controls`);
      for (const [i, next] of order.entries()) {
        const last = order[i - 1];
        if (!last) continue;
        const sameRow = next.top < last.bottom && last.top < next.bottom;
        assert.ok(sameRow ? next.left > last.left : next.top > last.top, `${next.name} comes after ${last.name}, and is drawn before it`);
      }
    }));
}

for (const [name, screen] of Object.entries(PHONES)) {
  test(`${name}: every control is large enough for a finger`, () => openMap(screen, async (page) => {
    await page.click('#viewmodes [data-mode=since]');
    await page.click('#notes-toggle');
    const small = await page.evaluate(() => [...document.querySelectorAll(
      '#panel :is(a, button, select, input), .ol-zoom button')].filter((e) => e.checkVisibility()).map((e) => {
      const {width, height} = e.getBoundingClientRect();
      return `${e.id || e.textContent.trim()}: ${width.toFixed()} x ${height.toFixed()}`;
    }).filter((line) => line.match(/(\d+) x (\d+)$/).slice(1).some((side) => side < 44)));
    assert.deepEqual(small, []);
  }));

  test(`${name}: the layer's note is one press away, and says that it holds limits`, () => openMap(screen, async (page) => {
    const button = page.getByRole('button', {name: 'its limits'}), note = page.locator('#layer-note');
    assert.deepEqual(await hidden(page, ['#notes-toggle']), []);
    assert.equal(await note.isVisible(), false);
    assert.equal(await button.getAttribute('aria-expanded'), 'false');

    await button.tap();
    assert.equal(await button.getAttribute('aria-expanded'), 'true');
    assert.match(await note.innerText(), /Do not use it to count houses/);
    await button.tap();
    assert.equal(await note.isVisible(), false);

    // By keyboard: from the menu to the button, open it, and on to the link inside.
    await page.focus('#layer');
    await page.keyboard.press('Tab');
    await page.keyboard.press('Enter');
    assert.equal(await note.isVisible(), true);
    await page.keyboard.press('Tab');
    assert.equal(await page.evaluate(() => document.activeElement.id), 'layer-about');
  }));
}

test('a desktop: the note is always there, with no button to fold it', () => openMap(DESKTOP, async (page) => {
  assert.equal(await page.locator('#layer-note').isVisible(), true);
  assert.equal(await page.locator('#notes-toggle').isVisible(), false);
}));

test('turning a tablet, or resizing a window, moves the controls both ways', () => openMap(PHONE, async (page) => {
  const firstControl = (id) => page.waitForFunction((wanted) =>
    document.querySelector('#panel :is(button, select)').closest('.field')?.id === wanted, id, {timeout: 5000});
  await firstControl('layer-field');
  await page.setViewportSize(DESKTOP);
  await firstControl('basemap-field');
  await page.setViewportSize(PHONE);
  await firstControl('layer-field');
}));

for (const [name, screen] of Object.entries({'a phone': PHONE, 'a desktop': DESKTOP})) {
  test(`${name}: a link in a note has the colour of the site`, () => openMap(screen, async (page) => {
    await page.click('#viewmodes [data-mode=since]');
    const [link, accent] = await page.evaluate(() => {
      const probe = document.body.appendChild(document.createElement('i'));
      probe.style.color = 'var(--accent)';
      return [document.querySelector('#mode-note a'), probe].map((e) => getComputedStyle(e).color);
    });
    assert.equal(link, accent);
  }));
}

for (const [name, screen] of Object.entries(SCREENS)) {
  for (const path of ['/about-the-data.html', '/how-it-works.html']) {
    test(`${name}: nothing runs off the side of ${path}`, () => open(path, screen, async (page) => {
      assert.deepEqual(await tooWide(page), []);
    }));
  }
}

for (const [name, screen] of Object.entries({'a phone': PHONE, 'a small phone': SMALL_PHONE, 'a desktop': DESKTOP})) {
  test(`${name}: Tables 1 and 2 can be read, and are tables for a screen reader`, () =>
    open('/about-the-data.html', screen, async (page) => {
      for (const [id, columns, rows] of [['table-1', 3, 8], ['table-2', 4, 7]]) {
        const table = page.getByRole('region', {name: /^Table/}).and(page.locator(`[aria-labelledby=${id}]`)).getByRole('table');
        assert.equal(await table.getByRole('columnheader').count(), columns, id);
        assert.equal(await table.getByRole('row').count(), rows + 1, id);
        assert.equal(await table.getByRole('cell').count(), rows * columns, id);
        const cells = await table.locator('tbody tr').nth(1).locator('td').evaluateAll((all) => all.map((cell) => {
          const {top, bottom, width} = cell.getBoundingClientRect();
          return {top, bottom, width};
        }));
        if (screen === DESKTOP) {
          assert.ok(cells.every(({top}) => top === cells[0].top), `${id}: the cells of a row are side by side`);
          continue;
        }
        for (const [i, cell] of cells.slice(0, 3).entries()) {
          assert.ok(i === 0 || cell.top >= cells[i - 1].bottom, `${id}: cell ${i + 1} is not under the one before`);
          assert.ok(cell.width >= 240, `${id}: cell ${i + 1} is ${cell.width} px wide`);
        }
      }
    }));
}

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
import {readFileSync} from 'node:fs';
import {CANVASES, ENGINE, drawn, open, openMap, publishedTotal, start, stop} from './site.mjs';
import {numberFormat} from '../number.js';
import {textsOf} from '../text.js';

const PHONE = {width: 390, height: 844, touch: true};
const SMALL_PHONE = {width: 360, height: 640, touch: true};
const ON_ITS_SIDE = {width: 844, height: 390, touch: true};
const DESKTOP = {width: 1280, height: 800};
const TOUCH_LAPTOP = {...DESKTOP, touch: true};
const LAPTOP = {width: 1536, height: 730};
const LOW_LAPTOP = {width: 1366, height: 650};          // what a browser leaves of a screen 768 px high
const TABLET = {upright: {width: 744, height: 1133}, across: {width: 1133, height: 744, touch: true}};
const LARGE_DESKTOP = {width: 1920, height: 1080};      // high enough for the layer's note too
// What is left of an upright phone when the page is enlarged to twice its size, and of a very
// small one between the bars of its browser. Upright, and lower than a phone on its side.
const ENLARGED = {width: 195, height: 422, touch: true};
const SHORT_PHONE = {width: 320, height: 454, touch: true};
const WIDE_PHONE = {...PHONE, wide: true}, WIDE_SMALL_PHONE = {...SMALL_PHONE, wide: true};
const PHONES = {'a phone': PHONE, 'a phone with wide letters': WIDE_PHONE, 'a small phone': SMALL_PHONE,
                'a small phone with wide letters': WIDE_SMALL_PHONE, 'a phone on its side': ON_ITS_SIDE};
const SCREENS = {...PHONES, 'a desktop': DESKTOP, 'a laptop': LAPTOP, 'a low laptop': LOW_LAPTOP,
                 'a laptop with a touch screen': TOUCH_LAPTOP, 'a large desktop': LARGE_DESKTOP};
/** The same screens, in every language: Spanish needs more room than English. */
const inSpanish = (screens) => Object.fromEntries(Object.entries(screens)
  .map(([name, screen]) => [`${name}, in Spanish`, {...screen, language: 'es'}]));
const both = (screens) => Object.entries({...screens, ...inSpanish(screens)});
const LAYERS = Object.keys(textsOf('en').layers);
const UNTIMED = ['covered-agriculture', 'density-current', 'loss-events'];
const number = numberFormat('en');
// Safari's Tab key goes only to fields and menus, unless its settings say otherwise. Option
// and Tab together go to every control.
const TAB = ENGINE === 'webkit' ? 'Alt+Tab' : 'Tab';

before(start);
after(stop);

// Both take the size of the screen from the test, never from the page's own innerWidth: on a
// phone that one grows with whatever is too wide, so nothing would ever stick out of it.

/** Which of these elements are not wholly on screen, as the page stands: nothing scrolls. */
const hidden = (page, selectors) => page.evaluate(([all, screen]) => all.filter((selector) => {
  const element = document.querySelector(selector), words = document.createRange();
  words.selectNodeContents(element);
  // A link in a sentence has empty room around its words, to be touched, and that can be cut.
  const box = (getComputedStyle(element).display === 'inline' ? words : element).getBoundingClientRect();
  const panel = document.querySelector('#panel').getBoundingClientRect();
  const inside = box.width > 0 && box.height > 0
    // Half a pixel, because a panel scrolls by whole ones.
    && box.top >= Math.max(0, panel.top) - 0.5 && box.bottom <= Math.min(screen.height, panel.bottom) + 0.5
    && box.left >= 0 && box.right <= screen.width;
  // ...and nothing lies over it.
  const top = inside && document.elementFromPoint((box.left + box.right) / 2, (box.top + box.bottom) / 2);
  return !(top && (element.contains(top) || top.contains(element)));
}), [selectors, page.viewportSize()]);

/** What is wider than the screen, or than the panel. */
const tooWide = (page) => page.evaluate(({width}) => {
  const out = [];
  if (document.documentElement.scrollWidth > width) out.push(`the page is ${document.documentElement.scrollWidth} px wide`);
  // A picture is measured whole: Firefox gives the lines inside one a box wider than it draws.
  for (const element of document.querySelectorAll('#map, #panel, #panel *:not(svg *), article > *, section > *')) {
    const box = element.getBoundingClientRect();
    if (box.width && (box.right > width + 0.5 || box.left < -0.5)) out.push(element.id || element.className || element.tagName);
  }
  const panel = document.querySelector('#panel');
  if (panel && panel.scrollWidth > panel.clientWidth) out.push('the panel scrolls sideways');
  return out;
}, page.viewportSize());

/** What an element looks like: the colours of its corner and its middle, and how many pixels differ from the corner. */
const picture = async (page, selector) => {
  // Once more if the element was written again in between, as the table of the chart is when the
  // view has been measured.
  const take = () => page.locator(selector).screenshot();
  const png = (await take().catch(take)).toString('base64');
  return page.evaluate(async (data) => {
    const image = await createImageBitmap(await (await fetch(`data:image/png;base64,${data}`)).blob());
    const context = new OffscreenCanvas(image.width, image.height).getContext('2d');
    context.drawImage(image, 0, 0);
    const {data: pixels} = context.getImageData(0, 0, image.width, image.height);
    const corner = [...pixels.slice(0, 3)];
    const centre = 4 * (Math.floor(image.height / 2) * image.width + Math.floor(image.width / 2));
    let others = 0;
    for (let i = 0; i < pixels.length; i += 4) if (corner.some((v, k) => Math.abs(v - pixels[i + k]) > 40)) others += 1;
    return {corner, middle: [...pixels.slice(centre, centre + 3)], others};
  }, png);
};

/** The blocks of the panel that are on show, in the order of the page, and where each is drawn. */
const blocks = (page) => page.evaluate(() => [...document.querySelectorAll('#panel :is(header, #layer-field, '
  + '#notes-toggle, #period-control, #view-field, .year-row, #readout, #precision-note, #legend, #growth, #mode-note, '
  + '#caption, #seam-note, #basemap-field, footer)')].map((e) => [e.id || e.className || e.tagName, e.getBoundingClientRect()])
  .filter(([, box]) => box.height).map(([block, box]) => ({block, top: box.top})));
const names = (read) => read.map(({block}) => block);

const chooseLayer = async (page, id) => {
  await page.selectOption('#layer', id);
  await drawn(page, id);
};
/**
 * Move the map to a place, `width` degrees wide, and wait until the number is `regime`: 'near',
 * counted in the view, or 'far', added up. On a slow machine a view that is counted shows the
 * sum of its islands first.
 */
const moveTo = async (page, center, width, regime) => {
  await page.evaluate(([to, degrees]) => {
    const {map, state} = window.sensisat;
    state.scope = null;
    map.getView().setCenter(to);
    map.getView().setResolution(degrees / map.getSize()[0]);
  }, [center, width]);
  await page.waitForFunction((wanted) => window.sensisat.state.scope?.regime === wanted, regime);
  await page.waitForTimeout(300);
};
const TENERIFE = [-16.5, 28.3], SEA = [-15.98, 27.6];
/** The height of the chart's dot, from 0 at the bottom to 1 at the end of the curve. */
const dot = async (page) => {
  const [, x, y] = (await page.locator('#growth .dot').getAttribute('d')).match(/^M([\d.]+),([\d.-]+)L/).map(Number);
  return {x: x / 100, y: 1 - y / 100};
};
const shownNumber = (page) => page.locator('#readout .big').innerText();

for (const [name, screen] of both(SCREENS)) {
  const number = numberFormat(screen.language ?? 'en');
  test(`${name}: the year and the number are in sight, on every layer, and nothing runs off the side`, () =>
    openMap(screen, async (page) => {
      const seen = ['#layer', '#year', '#year-out', '#play', '#readout'];
      assert.deepEqual(await hidden(page, seen), [], 'as the map opens');
      assert.deepEqual(await tooWide(page), []);
      const {width, height} = await page.locator('#map').boundingBox();
      assert.ok(width * height >= 0.4 * screen.width * screen.height, `the map has ${width} x ${height} px`);
      for (const id of LAYERS) {
        await chooseLayer(page, id);
        const wanted = UNTIMED.includes(id) ? ['#layer', '#readout'] : seen;
        // The legend of the change layer ends in a long note, so it is not asked for whole.
        const legend = screen.touch && screen.height > screen.width && id !== 'loss-events' ? ['#legend'] : [];
        assert.deepEqual(await hidden(page, [...wanted, ...legend]), [], id);
        assert.deepEqual(await tooWide(page), [], id);
        if (UNTIMED.includes(id) || id === 'density-trend') continue;
        await page.click('#viewmodes [data-mode=since]');
        assert.deepEqual(await hidden(page, screen.height === PHONE.height ? [...wanted, '#legend'] : wanted), [], `${id}, Added since`);
        // The longest warning about the number.
        if (id !== 'buildings-dated' || screen.touch) continue;
        await page.locator('#year').evaluate((slider) => { slider.value = 1950; slider.dispatchEvent(new Event('input')); });
        assert.deepEqual(await hidden(page, [...wanted, '#precision-note']), [], `${id}, Added since 1950`);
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
      const order = await page.evaluate(() => (window.controls = [...document.querySelectorAll('#panel :is(a, button, select, input, summary)')]
        .filter((e) => e.checkVisibility())).map((e) => {
          const box = e.getBoundingClientRect();
          return {name: e.id || e.textContent.trim(), top: box.top, bottom: box.bottom, left: box.left};
        }));
      assert.ok(order.length >= 12, `only ${order.length} controls`);
      for (const [i, next] of order.entries()) {
        const last = order[i - 1];
        if (!last) continue;
        const sameRow = next.top < last.bottom && last.top < next.bottom;
        assert.ok(sameRow ? next.left > last.left : next.top > last.top, `${next.name} comes after ${last.name}, and is drawn before it`);
      }
      // And the key itself: every control is reached, one press after the one before.
      await page.evaluate(() => window.controls[0].focus());
      const reached = [order[0].name];
      while (reached.length < order.length) {
        await page.keyboard.press(TAB);
        reached.push(await page.evaluate(() => {
          const e = document.activeElement;
          return window.controls.includes(e) ? e.id || e.textContent.trim() : `not a control of the panel: ${e.tagName}`;
        }));
      }
      assert.deepEqual(reached, order.map(({name: control}) => control));
      assert.ok(reached.includes('play'));
    }));
}

for (const [name, screen] of both({'a laptop': LAPTOP, 'a tablet on its side': TABLET.across})) {
  test(`${name}: on "Settlement extent to 2015" the note about the method does not push the legend out of sight`, () =>
    openMap(screen, async (page) => {
      await chooseLayer(page, 'settlement-era-a');
      for (const mode of ['state', 'since']) {
        await page.click(`#viewmodes [data-mode=${mode}]`);
        assert.equal(await page.locator('#seam-note').isVisible(), true);
        assert.deepEqual(await hidden(page, ['#year', '#readout', '#legend']), [], mode);
      }
    }));
}

// The second one with the bars of its browser on show.
for (const [name, screen] of both({'a phone on its side': ON_ITS_SIDE, 'a low phone on its side': {...ON_ITS_SIDE, height: 340},
                                    'a very small phone': {width: 320, height: 568, touch: true}})) {
  test(`${name}: the caption of the number leaves room for the colours of the legend`, () => openMap(screen, async (page) => {
    // The whole legend where there is room for it, and its first colour everywhere.
    const whole = (mode) => screen.height === ON_ITS_SIDE.height || (screen.width === 320 && mode === 'state');
    for (const id of ['settlement-era-a', 'settlement-era-b']) {
      await chooseLayer(page, id);
      for (const mode of ['state', 'since']) {
        await page.click(`#viewmodes [data-mode=${mode}]`);
        assert.deepEqual(await hidden(page, ['#year', '#readout', whole(mode) ? '#legend' : '#legend .key']), [], `${id}, ${mode}`);
      }
    }
    // Its caption is longer: no room on the lowest screen, nor in Spanish with wide letters on the smallest.
    await chooseLayer(page, 'density-trend');
    if (screen.height === ON_ITS_SIDE.height || (screen.width === 320 && !screen.language)) assert.deepEqual(await hidden(page, ['#year', '#readout', '#legend .key']), [], 'density-trend');
  }));
}

for (const [name, screen] of Object.entries(SCREENS)) {
  test(`${name}: a screen reader meets the blocks of the panel in the order they are drawn`, () =>
    openMap(screen, async (page) => {
      // Between them, these show every block there is.
      for (const [id, mode] of [['buildings-dated', 'since'], ['settlement-era-a', 'since'], ['loss-events', null]]) {
        await chooseLayer(page, id);
        if (mode) await page.click(`#viewmodes [data-mode=${mode}]`);
        const read = await blocks(page);
        assert.ok(read.some(({block}) => block === 'readout') && read.length >= 7, `${id}: only ${read.length} blocks`);
        assert.deepEqual(names(read), names(read.toSorted((a, b) => a.top - b.top)), id);
      }
    }));
}

for (const old of [['index.html', 'style.css'], ['index.html']]) {
  test(`during a release: the new script starts with the old ${old.join(' and ')}`, () =>
    openMap({...PHONE, old}, async (page) => {
      assert.equal(await page.locator('#notes-toggle').count(), 0, 'this is not the old page');
      assert.match(await page.locator('#status').textContent(), /Canary Islands$/);
      assert.match(await shownNumber(page), /^[\d.]+ km²$/);
      for (const screen of [DESKTOP, PHONE]) {
        await page.setViewportSize(screen);
        await page.evaluate(() => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done))));
        assert.doesNotMatch(await page.locator('#panel').innerText(), /null|undefined/);
      }
    }));
}

for (const [name, screen] of both(PHONES)) {
  test(`${name}: every control is large enough for a finger`, () => openMap(screen, async (page) => {
    await page.click('#viewmodes [data-mode=since]');
    await page.click('#notes-toggle');
    const small = await page.evaluate(() => [...document.querySelectorAll(
      '#panel :is(a, button, select, input, summary), .ol-zoom button')].filter((e) => e.checkVisibility()).map((e) => {
      const {width, height} = e.getBoundingClientRect();
      return `${e.id || e.textContent.trim()}: ${width.toFixed()} x ${height.toFixed()}`;
    }).filter((line) => line.match(/(\d+) x (\d+)$/).slice(1).some((side) => side < 44)));
    assert.deepEqual(small, []);
  }));

}

for (const [name, screen] of Object.entries({...PHONES, 'a desktop': DESKTOP})) {
  test(`${name}: the layer's note is one press away, and says that it holds limits`, () => openMap(screen, async (page) => {
    const note = page.locator('#layer-note');
    const button = (expanded) => page.getByRole('button', {name: 'its limits', expanded});
    assert.deepEqual(await hidden(page, ['#notes-toggle']), []);
    assert.equal(await note.isVisible(), false);

    await button(false).click({timeout: 5000});
    assert.equal(await note.isVisible(), true);
    assert.match(await note.innerText(), /Do not use it to count houses/);
    await button(true).click({timeout: 5000});
    assert.equal(await note.isVisible(), false);

    // By keyboard: from the menu to the button, open it, and on to the link inside.
    await page.focus('#layer');
    await page.keyboard.press(TAB);
    await page.keyboard.press('Enter');
    assert.equal(await note.isVisible(), true);
    await page.keyboard.press(TAB);
    assert.equal(await page.evaluate(() => document.activeElement.id), 'layer-about');
  }));
}

test('a large desktop: the note is always there, with no button to fold it', () => openMap(LARGE_DESKTOP, async (page) => {
  assert.equal(await page.locator('#layer-note').isVisible(), true);
  assert.equal(await page.locator('#notes-toggle').isVisible(), false);
}));

for (const [name, screen] of both({'an enlarged page': ENLARGED, 'a short phone': SHORT_PHONE})) {
  test(`${name}: the slider can be used, and there is still a map`, () => openMap(screen, async (page) => {
    if (screen.width === SHORT_PHONE.width) assert.deepEqual(await hidden(page, ['#layer', '#year', '#readout .big']), []);
    const map = await page.locator('#map').boundingBox();
    assert.ok(map.width === screen.width && map.height >= 100, `the map has ${map.width} x ${map.height} px`);
    await page.click('#growth summary');
    for (const id of LAYERS) {
      await chooseLayer(page, id);
      assert.deepEqual(await tooWide(page), [], id);
      if (UNTIMED.includes(id)) continue;
      const year = page.locator('#year');
      await year.scrollIntoViewIfNeeded();
      const box = await year.boundingBox(), before = await shownNumber(page);
      assert.ok(box.width >= 120, `${id}: the slider is ${box.width} px wide`);
      await page.touchscreen.tap(box.x + box.width / 2, box.y + box.height / 2);
      assert.notEqual(await shownNumber(page), before, id);
    }
  }));
}

test('a browser that does not know the unit dvh still shows the map and the number', () =>
  openMap({...PHONE, without: 'dvh'}, async (page) => {
    assert.ok((await page.locator('#map').boundingBox()).height >= 0.4 * PHONE.height);
    assert.deepEqual(await hidden(page, ['#year', '#readout', '#legend']), []);
  }));

for (const [name, screen] of both({'a phone of 2020': PHONE})) {
  test(`${name}: without Object.hasOwn and .at(), the map starts, and every layer and view works`, () =>
    openMap({...screen, without: 'browser of 2020'}, async (page) => {
      assert.deepEqual(await page.evaluate(() => [typeof Object.hasOwn, typeof [].at]), ['undefined', 'undefined']);
      await page.click('#growth summary');
      assert.equal(await page.locator('#growth-decades tr').count(), 14);
      for (const id of LAYERS) {
        await chooseLayer(page, id);
        if (!UNTIMED.includes(id) && id !== 'density-trend') await page.click('#viewmodes [data-mode=since]');
        assert.match(await page.locator('#readout').innerText(), /\d.* km²/, id);
      }
      assert.match(await page.locator('#periods .on').innerText(), /^2021.2024$/);
      // Three islands, and a basemap that is stretched: the texts that end in "and" the last one.
      await moveTo(page, [-14.2, 28.8], 1.2, 'far');
      await moveTo(page, TENERIFE, 0.0005, 'far');
      assert.ok(await page.locator('#basemap-note').innerText(), 'the stretched basemap is not said');
    }));
}

test('a browser that does not know :focus-visible still starts the map', () =>
  openMap({...PHONE, without: 'focus-visible'}, async (page) => {
    assert.deepEqual(await hidden(page, ['#year', '#readout', '#legend']), []);
  }));

for (const [colours, scheme] of [['none', 'light'], ['active', 'light'], ['active', 'dark']]) {
  test(`the slider and the basemap are drawn, with forced colours: ${colours}, ${scheme}`, () => openMap(PHONE, async (page) => {
    await page.emulateMedia({forcedColors: colours, colorScheme: scheme});
    await page.waitForTimeout(300);
    const {others} = await picture(page, '#year');
    assert.ok(others > 500, `only ${others} pixels of the slider differ from what is behind it`);
    const {corner} = await picture(page, '#map');
    // The grey of the test's squares (200, 200, 205), at 65 % over white.
    assert.ok(corner.every((v) => v > 210 && v < 230), `the map's corner is ${corner}, not the grey of the basemap`);
  }));
}

for (const [name, screen] of Object.entries({'a phone': PHONE, 'a desktop': DESKTOP})) {
  test(`${name}: without the script, the link in the note is there and no button is`, () =>
    open('/', {...screen, without: 'script'}, async (page) => {
      assert.equal(await page.locator('#notes-toggle').isVisible(), false);
      assert.equal(await page.locator('#layer-about').isVisible(), true);
    }));

  test(`${name}: without the data, the button still opens the note, and the view is not lost`, () =>
    open('/#layer=loss-events', {...screen, without: 'data'}, async (page) => {
      await page.locator('#status.error').waitFor({state: 'attached', timeout: 10000});
      assert.match(await page.locator('.language a').getAttribute('href'), /#layer=loss-events$/);
      assert.equal(await page.locator('#copy-link').isVisible(), false, 'there is no view to link to');
      assert.equal(await page.locator('#layer-about').isVisible(), false);
      await page.locator('#notes-toggle').click({timeout: 5000});
      assert.equal(await page.locator('#layer-about').isVisible(), true);
    }));
}

for (const [name, screen] of both({'a phone': PHONE, 'a desktop': DESKTOP})) {
  const words = textsOf(screen.language ?? 'en').where;
  // "1 234,5 km²" or "1,234.5 km²", as a number.
  const amount = (text) => Number(screen.language === 'es'
    ? text.replace(/ km²|\s/g, '').replace(',', '.') : text.replace(/ km²|,/g, ''));
  test(`${name}: the dot of the chart is the number`, () => openMap(screen, async (page) => {
    // On a phone the warning about the picture comes first, and takes the room.
    if (screen.width === DESKTOP.width) assert.deepEqual(await hidden(page, ['#growth-title', '#growth .plot']), []);
    const last = Number(await page.locator('#year-out').innerText());
    const total = publishedTotal('buildings-dated', 'extent_by_year', last);
    const set = (year) => page.locator('#year').evaluate((slider, value) => {
      slider.value = value; slider.dispatchEvent(new Event('input'));
    }, year);
    for (const mode of ['state', 'since']) {
      await page.click(`#viewmodes [data-mode=${mode}]`);
      for (const year of [1900, 1955, 1960, 1987, 2010, last]) {
        await set(year);
        const {x, y} = await dot(page);
        const drawn = total * (mode === 'state' ? y : 1 - y);
        assert.ok(Math.abs(x - (year - 1900) / (last - 1900)) < 1e-4, `${mode}, ${year}: at ${x}`);
        // The number is printed with two decimals.
        assert.ok(Math.abs(drawn - amount(await shownNumber(page))) < 0.007, `${mode}, ${year}: ${drawn}`);
      }
    }
  }));

  test(`${name}: nothing moves when the map does, or while it counts, and there is no empty chart`, () => openMap(screen, async (page) => {
    const places = () => page.evaluate(() => Object.fromEntries(['.year-row', '#readout', '#legend', '#growth', '#growth details']
      .map((s) => [s, document.querySelector(s).getBoundingClientRect().top])));
    // The chart comes after the warning about a zoomed-out picture, and moves when that goes.
    const opened = await places();
    await moveTo(page, TENERIFE, 0.05, 'near');
    assert.equal(await page.locator('#caption').isVisible(), false);
    const before = await places();
    for (const block of ['.year-row', '#readout', '#legend']) assert.equal(before[block], opened[block], block);
    // Every step of a move is looked at, not only the end: the number of the whole islands is
    // there first, if the count takes long.
    await page.evaluate(() => {
      window.moved = [];
      const top = () => document.querySelector('#growth details').getBoundingClientRect().top;
      const first = top();
      new MutationObserver(() => { if (Math.abs(top() - first) > 0.5) window.moved.push(document.querySelector('#readout').innerText); })
        .observe(document.querySelector('#readout'), {childList: true, subtree: true});
    });
    await moveTo(page, [-15.6, 28], 0.05, 'near');
    assert.ok((await page.locator('#growth-title').innerText()).endsWith(words.inView));
    assert.deepEqual(await places(), before, 'another town');
    // Everything in the invented rasters is of 1900, so here no decade has a bar.
    const bars = await page.evaluate(() => {
      const details = document.querySelector('#growth details');
      details.open = true;                        // not by a press, which would scroll the panel
      const widths = [...details.querySelectorAll('i')].map((bar) => bar.getBoundingClientRect().width);
      details.open = false;
      return widths;
    });
    assert.deepEqual(bars, Array(13).fill(0), 'a decade with nothing new has a bar');
    await moveTo(page, [-14.2, 28.8], 1.2, 'far');       // three islands with long names
    assert.match(await page.locator('#growth-title').innerText(), /Lanzarote/);
    assert.deepEqual(await places(), before, 'three islands');
    assert.deepEqual(await page.evaluate(() => window.moved), []);

    await moveTo(page, SEA, 0.05, 'near');
    assert.equal(await shownNumber(page), '0 km²');
    assert.equal(await page.locator('#growth').isVisible(), false);
    const {'#growth': _, '#growth details': __, ...others} = before;
    for (const [selector, top] of Object.entries(others)) assert.equal((await places())[selector], top, `${selector}, at sea`);
    for (const id of LAYERS.slice(1)) {
      await chooseLayer(page, id);
      assert.equal(await page.locator('#growth').isVisible(), false, id);
    }
  }));

  test(`${name}: the number, the legend and the note under it stay where they are on the layers without a chart too`, () => openMap(screen, async (page) => {
    const places = () => page.evaluate(() => Object.fromEntries(['.year-row', '#readout', '#legend', '#seam-note']
      .map((s) => [s, document.querySelector(s).getBoundingClientRect().top])));
    const lines = () => page.evaluate(() => [...document.querySelectorAll('#readout .cap')].reduce((sum, caption) => {
      const text = document.createRange();
      text.selectNodeContents(caption);
      return sum + text.getClientRects().length;
    }, 0));
    let grew = 0;
    for (const id of LAYERS.slice(1)) {
      await chooseLayer(page, id);
      // The numbers of these two are always of whole islands.
      const town = ['density-trend', 'loss-events'].includes(id) ? 'far' : 'near';
      for (const mode of UNTIMED.includes(id) || id === 'density-trend' ? [null] : ['state', 'since']) {
        if (mode) await page.click(`#viewmodes [data-mode=${mode}]`);
        await moveTo(page, TENERIFE, 0.05, town);
        const before = await places(), short = await lines();
        await moveTo(page, [-13.85, 29.0], 1.1, 'far');      // three islands with long names
        assert.match(await page.locator('#readout').innerText(), /La Graciosa/, id);
        assert.deepEqual(await places(), before, `${id}, ${mode}`);
        if (await lines() > short) grew += 1;
      }
    }
    assert.ok(grew >= 5, `the caption took more lines only ${grew} times, so this test sees little`);
  }));
}

for (const [name, screen] of Object.entries({'a phone': PHONE, 'a desktop': DESKTOP})) {
  test(`${name}: with an older index.html, without the chart, the map and the number still work`, () =>
    openMap({...screen, without: 'chart'}, async (page) => {
      assert.equal(await page.locator('#growth').count(), 0);
      const opened = await shownNumber(page);
      assert.equal(opened, `${number(publishedTotal('buildings-dated', 'extent_by_year', 2026))} km²`);
      await page.click('#viewmodes [data-mode=since]');
      assert.notEqual(await shownNumber(page), opened);
      assert.equal(await page.locator('#mode-note').isVisible(), true);
      assert.doesNotMatch(await page.locator('#panel').innerText(), /null|undefined/);
      await chooseLayer(page, 'density-trend');
    }));
}

for (const [name, screen] of both(SCREENS)) {
  const spanish = screen.language === 'es', hundredths = numberFormat(screen.language ?? 'en', 2);
  const [comma, dash] = spanish ? [',', '-'] : ['.', '–'];
  test(`${name}: the decades open by keyboard, are a table, and each bar is as long as its amount`, () => openMap(screen, async (page) => {
    await page.focus('#growth summary');
    await page.keyboard.press('Enter');
    const table = page.locator('#growth').getByRole('table');
    assert.equal(await table.getByRole('columnheader').count(), 3);
    assert.equal(await table.getByRole('rowheader').count(), 14);
    assert.deepEqual(await tooWide(page), []);

    const total = (year) => publishedTotal('buildings-dated', 'extent_by_year', year);
    const added = [2010, 2000, 1990, 1980, 1970, 1960, 1950].map((year) => [year, total(year) - total(year - 10)]);
    // All in one step: the table is written again when the first count arrives.
    const rows = await page.evaluate(() => Object.fromEntries([...document.querySelectorAll('#growth-decades tr')].map((row) =>
      [row.querySelector('th').innerText, {cells: [...row.querySelectorAll('td')].map((cell) => cell.innerText.trim()),
                                           bar: row.querySelector('i')?.getBoundingClientRect().width}])));
    // The decimal points of each column stand under each other.
    const points = await page.evaluate((mark) => [':nth-child(2)', ':last-child'].map((column) =>
      [...document.querySelectorAll(`#growth-decades td${column}`)].flatMap((cell) => {
        const text = document.createTreeWalker(cell, NodeFilter.SHOW_TEXT).nextNode();
        if (!text) return [];
        const range = document.createRange(), at = text.data.indexOf(mark);
        range.setStart(text, at); range.setEnd(text, at + 1);
        return [range.getBoundingClientRect().left];
      })), comma);
    assert.deepEqual(points.map((all) => all.length), [13, 14]);
    for (const all of points) assert.ok(Math.max(...all) - Math.min(...all) < 0.6, `the points are at ${all}`);

    const longest = rows[`2001${dash}2010`].bar;
    assert.ok(longest > 35, `the longest bar is ${longest} px`);
    for (const [year, km2] of added) {
      const {cells, bar} = rows[`${year - 9}${dash}${year}`];
      assert.deepEqual(cells, [hundredths(km2), hundredths(total(year))]);
      assert.ok(Math.abs(bar - longest * km2 / added[0][1]) < 1.1, `${year}: ${bar} px of ${longest}`);
    }
  }));
}

for (const colours of ['none', 'active']) {
  test(`the chart is drawn, with forced colours: ${colours}`, () => openMap(DESKTOP, async (page) => {
    await page.emulateMedia({forcedColors: colours});
    await page.click('#growth summary');
    const curve = await picture(page, '#growth-curve .plot');
    assert.ok(curve.others > 3000, `only ${curve.others} pixels of the curve differ from what is behind it`);
    const bar = await picture(page, '#growth tr:nth-child(12) .bar');
    assert.ok(bar.others > 500, `only ${bar.others} pixels of the bar and its number differ`);
  }));
}

for (const [name, screen] of both({'a phone': PHONE, 'a phone with wide letters': WIDE_PHONE,
                                             'a desktop': DESKTOP, 'a desktop with wide letters': {...DESKTOP, wide: true},
                                             'a large desktop': LARGE_DESKTOP})) {
  test(`${name}: the warning that the picture looks too full is in sight as the map opens`, () => openMap(screen, async (page) => {
    // The whole sentence, which holds the share of the land that the layer really covers.
    const {layers, caption} = textsOf(screen.language ?? 'en');
    assert.equal(await page.locator('#caption').innerText(), caption.zoomedOut(layers['buildings-dated'].landShare));
    assert.deepEqual(await hidden(page, ['#caption', '#year', '#readout', '#legend']), []);
    // With room to spare, because Spanish needs more lines: two under the warning on a phone,
    // and one under the curve on a desktop.
    const [block, lines] = screen.touch ? ['#caption', 2] : ['#growth-curve', 1];
    const [room, line] = await page.evaluate((last) => [
      document.querySelector('#panel').getBoundingClientRect().bottom - document.querySelector(last).getBoundingClientRect().bottom,
      parseFloat(getComputedStyle(document.querySelector('#caption')).lineHeight)], block);
    assert.ok(room >= lines * line, `only ${room} px are left under ${block}, and a line has ${line}`);
  }));
}

test('with only the text enlarged, the name of the site is whole', () => openMap(PHONE, async (page) => {
  // What such a browser does: every size of letters twice as large, and nothing else.
  await page.addStyleTag({content: 'header { font-size: 32px !important; } header h1 { font-size: 32px !important; }'});
  const [header, name] = await page.evaluate(() => ['header', 'header h1'].map((q) => document.querySelector(q).getBoundingClientRect().height));
  assert.ok(header >= name && name >= 40, `the name has ${name} px and the header ${header}`);
}));

test('the wide letters are wide', () => openMap(PHONE, async (page) => {
  // A machine without either font would test the usual letters twice.
  const [usual, wide] = await page.evaluate(() => {
    const pen = document.createElement('canvas').getContext('2d');
    return [getComputedStyle(document.body).fontFamily, 'Verdana, "DejaVu Sans"'].map((family) => {
      pen.font = `100px ${family}`;
      return pen.measureText('buildings built or comprehensively rebuilt').width;
    });
  });
  assert.ok(wide > 2000 && wide >= usual, `${wide} px, and the usual letters ${usual}`);
}));

// On a desktop with wide letters only the Spanish one has room: docs/viewer.md §10 says why.
for (const [name, screen] of [...both({'a very small phone': {width: 320, height: 568, touch: true},
                                      'a very small phone on its side': {width: 568, height: 320, touch: true},
                                      'a phone on its side with wide letters': {...ON_ITS_SIDE, wide: true}}),
                              ...Object.entries(inSpanish({'a desktop with wide letters': {...DESKTOP, wide: true}}))]) {
  test(`${name}: the longest caption has room, and the caption keeps its height`, () => openMap(screen, async (page) => {
    await page.click('#viewmodes [data-mode=since]');
    const measure = () => page.evaluate(() => {
      const caption = document.querySelector('#readout .cap'), half = document.querySelector('#growth-half');
      const text = document.createRange();
      return [caption, half].map((e) => {
        text.selectNodeContents(e);
        return {room: e.getBoundingClientRect().height, text: text.getBoundingClientRect().height};
      });
    });
    await moveTo(page, TENERIFE, 0.05, 'near');
    const short = await measure();
    await moveTo(page, [-13.85, 29.0], 1.1, 'far');
    const said = await page.locator('#readout').innerText();
    for (const island of ['Fuerteventura', 'Lanzarote', 'La Graciosa']) assert.ok(said.includes(island), said);
    const long = await measure();
    // The Spanish one can take as many lines with one name as with three.
    if (!screen.language) assert.ok(long[0].text > short[0].text, 'the longer caption has no more lines, so this test sees nothing');
    for (const {room, text} of [...short, ...long]) assert.ok(text <= room + 0.5, `${text} px of text in ${room}`);
    assert.deepEqual(long.map(({room}) => room), short.map(({room}) => room));
  }));
}

test('turning a tablet, or resizing a window, puts the blocks in order both ways', () => openMap(DESKTOP, async (page) => {
  await page.click('#viewmodes [data-mode=since]');
  const firstControl = (id) => page.waitForFunction((wanted) =>
    document.querySelector('#panel .field :is(button, select)').closest('.field').id === wanted, id, {timeout: 5000});
  // Every element of the panel, shown or not, and what it is inside.
  const all = () => page.evaluate(() => [...document.querySelectorAll('#panel [id]')].map((e) => `${e.parentElement.id} > ${e.id}`));
  const opened = await all();
  await page.setViewportSize(PHONE);
  await firstControl('layer-field');
  const read = await blocks(page);
  assert.deepEqual(names(read), names(read.toSorted((a, b) => a.top - b.top)));
  await page.setViewportSize(DESKTOP);
  await firstControl('basemap-field');
  assert.deepEqual(await all(), opened);
}));

for (const [name, control] of Object.entries({'a basemap button': '#basemaps [data-base=pnoa]',
                                             'the link in a note': '#mode-note a', 'the decades': '#growth summary'})) {
  test(`turning a tablet, or resizing a window, leaves the keyboard on ${name}, in sight`, () => openMap(TABLET.across, async (page) => {
    await page.click('#viewmodes [data-mode=since]');
    await page.keyboard.press('Tab');         // from here on a visitor with a keyboard
    await page.focus(control);
    for (const screen of [TABLET.upright, TABLET.across]) {
      // From the top, where some of these controls are out of sight.
      await page.locator('#panel').evaluate((panel) => { panel.scrollTop = 0; });
      await page.setViewportSize(screen);
      await page.waitForFunction((small) => (document.querySelector('#basemap-field').nextElementSibling?.tagName === 'FOOTER') === small,
                                 screen === TABLET.upright);
      assert.equal(await page.evaluate((wanted) => document.activeElement === document.querySelector(wanted), control), true,
                   `${screen.width} px wide: the focus is on ${await page.evaluate(() => document.activeElement.tagName)}`);
      assert.deepEqual(await hidden(page, [control]), [], `${screen.width} px wide`);
    }
  }));
}

test('turning a tablet after a tap on a basemap leaves the panel at its top', () => openMap(TABLET.across, async (page) => {
  await page.tap('#basemaps [data-base=pnoa]');
  // More than once: the focus given back by the script must not count as the keyboard's.
  for (const screen of [TABLET.upright, TABLET.across, TABLET.upright]) {
    await page.setViewportSize(screen);
    await page.waitForFunction((small) => (document.querySelector('#basemap-field').nextElementSibling?.tagName === 'FOOTER') === small,
                               screen === TABLET.upright);
    assert.equal(await page.locator('#panel').evaluate((panel) => panel.scrollTop), 0);
    // Safari does not give the focus to a button that is tapped.
    if (ENGINE !== 'webkit') assert.equal(await page.evaluate(() => document.activeElement.dataset.base), 'pnoa');
  }
}));

test('the slider changes the year in the note, and leaves the keyboard on its link', () => openMap(DESKTOP, async (page) => {
  await page.click('#viewmodes [data-mode=since]');
  await page.focus('#mode-note a');
  await page.evaluate(() => {
    const slider = document.querySelector('#year');
    slider.value = 1999; slider.dispatchEvent(new Event('input'));      // as Play does
  });
  assert.match(await page.locator('#mode-note').innerText(), /after 1999\. Red does not mean/);
  assert.equal(await page.evaluate(() => document.activeElement.closest('#mode-note')?.id), 'mode-note');
}));

test('what must fail does, on a page without the data too', async () => {
  const visit = (use) => open('/', {...PHONE, without: 'data'}, async (page) => {
    await page.locator('#status.error').waitFor({state: 'attached'});
    await use(page);
  });
  // The page's own policy allows this address, so only the test can notice the request.
  await assert.rejects(visit((page) => page.evaluate(() => fetch('https://data.sensisat.org/another.json').catch(() => {}))),
                       /another machine: https:\/\/data\.sensisat\.org\/another\.json/);
  await assert.rejects(visit(async (page) => {
    await page.evaluate(() => { setTimeout(() => { throw new Error('made up'); }); });
    await page.waitForTimeout(200);
  }), /uncaught: made up/);
  await assert.rejects(visit((page) => page.evaluate(() => console.error('index.json was read, and is wrong'))),
                       /console: index\.json was read, and is wrong/);
});

test('a laptop that can be touched has the large controls too, where there is room', () => {
  // A laptop with a mouse and a touch screen. No browser can be told to be one: with touch,
  // Playwright makes the finger the first pointer too. So the rule is read.
  const css = readFileSync(new URL('../style.css', import.meta.url), 'utf8');
  assert.match(css, /\(pointer: coarse\), \(any-pointer: coarse\) and \(min-height: 800px\) \{/);
});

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
  for (const path of ['/about-the-data.html', '/how-it-works.html', '/es/about-the-data.html']) {
    test(`${name}: nothing runs off the side of ${path}`, () => open(path, screen, async (page) => {
      assert.deepEqual(await tooWide(page), []);
    }));
  }
}

for (const [name, screen] of Object.entries({'a phone': PHONE, 'a small phone': SMALL_PHONE, 'a desktop': DESKTOP})) {
  for (const [path, caption, source] of [['/about-the-data.html', /^Table/, 'Cadastre. 1900 to 2026.'],
                                         ['/es/about-the-data.html', /^Tabla/, 'Catastro. De 1900 a 2026.']]) test(
    `${name}: Tables 1 and 2 of ${path} can be read, and are tables for a screen reader`, () =>
    open(path, screen, async (page) => {
      for (const [id, columns, rows] of [['table-1', 3, 8], ['table-2', 4, 7]]) {
        const table = page.getByRole('region', {name: caption}).and(page.locator(`[aria-labelledby=${id}]`)).getByRole('table');
        assert.equal(await table.getByRole('columnheader').count(), columns, id);
        assert.equal(await table.getByRole('row').count(), rows + 1, id);
        assert.equal(await table.getByRole('cell').count(), rows * columns, id);
        if (id === 'table-1') assert.equal(await table.getByRole('cell', {name: source, exact: true}).count(), 1, 'the source and its years');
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

for (const [name, screen] of Object.entries({'a phone': PHONE, 'a phone on its side': ON_ITS_SIDE, 'a desktop': DESKTOP})) {
  test(`${name}: each page links to itself in the other language, in sight, and back`, async () => {
    for (const [english, spanish] of [['/', '/es/'], ['/about-the-data.html', '/es/about-the-data.html']]) {
      await open(english, screen, async (page) => {
        const link = (words) => page.getByRole('link', {name: words, exact: true});
        // Leaving a map while its files are on their way is an error in the console of Safari
        // and Firefox, and none of the page's.
        const arrived = async () => {
          if (english === '/') await drawn(page, 'buildings-dated');
          await page.waitForLoadState('networkidle');
        };
        await arrived();
        const {x, y, width, height} = await link('Español').boundingBox();
        assert.ok(x >= 0 && y >= 0 && x + width <= screen.width && y + height <= screen.height, `${english}: not in sight`);
        await link('Español').click({timeout: 5000});
        assert.equal(new URL(page.url()).pathname, spanish);
        assert.equal(await page.locator('html').getAttribute('lang'), 'es');
        await arrived();
        await link('English').click({timeout: 5000});
        assert.equal(new URL(page.url()).pathname, english);
        await arrived();
      });
    }
  });
}

for (const [language, name] of [['en', 'Data version 2000-01-02.'], ['es', 'Versión de los datos: 2000-01-02.']]) {
  test(`the map says which version of the data it shows, from the file it read (${language})`, () =>
    openMap({...DESKTOP, language}, async (page) => {
      assert.ok((await page.locator('footer').innerText()).includes(name));
    }));
}

test('two fingers zoom the map, and nothing turns it', () => openMap(PHONE, async (page) => {
  const view = () => page.evaluate(() => {
    const now = window.sensisat.map.getView();
    return {resolution: now.getResolution(), rotation: now.getRotation()};
  });
  const before = await view();
  // Both fingers, a quarter of a turn, moving apart. Drawn as events, which every engine takes.
  await page.evaluate(() => {
    const {map} = window.sensisat, box = map.getViewport().getBoundingClientRect();
    const touch = (type, finger, angle, radius) => {
      const side = finger === 1 ? 1 : -1, at = {
        clientX: box.left + box.width / 2 + side * radius * Math.cos(angle),
        clientY: box.top + box.height / 2 + side * radius * Math.sin(angle)};
      map.getViewport().querySelector('canvas').dispatchEvent(new PointerEvent(type, {
        ...at, pointerId: finger + 10, pointerType: 'touch', isPrimary: finger === 1, bubbles: true, cancelable: true,
        button: type === 'pointermove' ? -1 : 0, buttons: type === 'pointerup' ? 0 : 1}));
    };
    for (const finger of [1, 2]) touch('pointerdown', finger, 0, 40);
    for (let step = 1; step <= 10; step += 1) for (const finger of [1, 2]) touch('pointermove', finger, step * Math.PI / 20, 40 + 6 * step);
    for (const finger of [1, 2]) touch('pointerup', finger, Math.PI / 2, 100);
  });
  await page.waitForFunction(() => !window.sensisat.map.getView().getAnimating());
  const after = await view();
  assert.ok(after.resolution < before.resolution, 'the two fingers did not reach the map');
  assert.equal(after.rotation, 0);
}));

test('the mouse with Alt and Shift does not turn the map, and no button is there to straighten it', () => openMap(DESKTOP, async (page) => {
  const box = await page.locator('#map').boundingBox();
  const [x, y] = [box.x + box.width / 2, box.y + box.height / 2];
  await page.keyboard.down('Alt');
  await page.keyboard.down('Shift');
  await page.mouse.move(x + 200, y);
  await page.mouse.down();
  await page.mouse.move(x, y + 200, {steps: 10});
  await page.mouse.up();
  await page.keyboard.up('Shift');
  await page.keyboard.up('Alt');
  assert.equal(await page.evaluate(() => window.sensisat.map.getView().getRotation()), 0);
  assert.equal(await page.locator('.ol-rotate').count(), 0);
}));

for (const [name, screen] of both({'a phone': PHONE, 'a desktop': DESKTOP})) {
  const [play, stopIt] = screen.language ? ['Reproducir los años', 'Detener'] : ['Play through the years', 'Stop'];
  test(`${name}: the round button is called "${stopIt}" while the years play`, () => openMap(screen, async (page) => {
    // By its role and name, as a screen reader finds it, and by its tooltip and its picture.
    const is = async (label, picture) => {
      const button = page.getByRole('button', {name: label, exact: true});
      assert.equal(await button.count(), 1, `no button is called "${label}"`);
      assert.deepEqual(await button.evaluate((b) => [b.id, b.title, b.textContent]), ['play', label, picture]);
    };
    const year = () => page.locator('#year-out').innerText();
    const moves = async () => { const now = await year(); await page.waitForFunction((was) => document.querySelector('#year-out').innerText !== was, now); };
    const rests = async () => { const now = await year(); await page.waitForTimeout(500); assert.equal(await year(), now, 'it plays on'); };
    await is(play, '►');

    // By keyboard. The focus stays, which is what makes a screen reader say the new name.
    await page.focus('#play');
    await page.keyboard.press('Enter');
    await is(stopIt, '❙❙');
    assert.equal(await page.evaluate(() => document.activeElement.id), 'play');
    await moves();
    // The visitor moves the slider: the years play on from there, and the button still stops them.
    await page.locator('#year').evaluate((slider) => { slider.value = 1990; slider.dispatchEvent(new Event('input')); });
    await moves();
    await is(stopIt, '❙❙');
    // Past the last year they begin again.
    await page.locator('#year').evaluate((slider) => { slider.value = slider.max; slider.dispatchEvent(new Event('input')); });
    await page.waitForFunction(() => Number(document.querySelector('#year').value) < 1950);
    await is(stopIt, '❙❙');
    // A screen reader is not given every year that goes by, and is given the last one, once.
    const live = () => page.locator('#year-out').getAttribute('aria-live');
    assert.equal(await live(), 'off');
    await page.evaluate(() => {
      const out = document.querySelector('#year-out');
      window.said = [];
      new MutationObserver(() => { if (out.getAttribute('aria-live') === 'polite') window.said.push(out.textContent); })
        .observe(out, {childList: true, characterData: true, subtree: true});
    });
    await page.keyboard.press('Enter');
    await is(play, '►');
    assert.equal(await live(), 'polite');
    await rests();
    assert.deepEqual(await page.evaluate(() => window.said), [await year()]);

    // Another layer opens on its own year, at rest, also when there was no button in between.
    for (const id of ['settlement-era-a', 'covered-agriculture']) {
      await page.click('#play');
      await is(stopIt, '❙❙');
      await chooseLayer(page, id);
      await chooseLayer(page, 'buildings-dated');
      await is(play, '►');
      await rests();
    }
  }));
}

test('the Spanish map says nothing in English, and calls each layer what its page calls it', () =>
  openMap({...LARGE_DESKTOP, language: 'es'}, async (page) => {
    const {layers} = textsOf('es');
    const english = /\b(the|of|and|by|in view|built|islands|year|undated|loading|layer)\b/i;
    assert.deepEqual(await page.locator('#layer option').allInnerTexts(), LAYERS.map((id) => layers[id].title));
    for (const id of LAYERS) {
      await chooseLayer(page, id);
      for (const mode of UNTIMED.includes(id) || id === 'density-trend' ? [null] : ['since', 'state']) {
        if (mode) await page.click(`#viewmodes [data-mode=${mode}]`);
        const said = (await page.locator('#panel').innerText()).replace('English', '');
        assert.equal(said.match(english), null, `${id}: ${said.match(english)}`);
      }
    }
    // The link of the note reaches the Spanish page, at a section that is there.
    const about = await page.locator('#layer-about').getAttribute('href');
    await page.click('#layer-about');
    assert.equal(new URL(page.url()).pathname, '/es/about-the-data.html');
    assert.equal(await page.locator(about.slice(about.indexOf('#'))).count(), 1);
  }));

/* ------------------------------------------------------------ the link to a view */

/** What a visitor sees of a view: the number with its words, the controls, and the place. */
const viewOf = (page) => page.evaluate(() => {
  const {map} = window.sensisat, view = map.getView(), text = (id) => document.getElementById(id).innerText;
  return {
    layer: document.querySelector('#layer').value, year: document.querySelector('.year-row').checkVisibility() && text('year-out'), readout: text('readout'), legend: text('legend'),
    lit: [...document.querySelectorAll('.modes button.on')].map((b) => b.innerText), photograph: text('basemap-note'),
    // A link rounds the place, by less than a pixel of the screen.
    centre: view.getCenter().map((v) => v.toFixed(3)), zoom: view.getZoom().toFixed(2),
  };
});
/** The address, once it has caught up with the map: it is written at most twice a second. */
const addressOf = async (page) => {
  await page.waitForTimeout(700);
  // A slow machine needs longer. The link to the other language has the new view at once. Of a
  // link that is wrong the two differ, because the address is left as it was given.
  await page.waitForFunction(() => document.querySelector('.language a').hash === location.hash, null, {timeout: 1500}).catch(() => {});
  return page.evaluate(() => location.hash);
};
/** Wait until the number is that of the view, after a page is loaded or a link is opened. */
const settled = async (page, id, regime) => {
  await drawn(page, id);
  await page.waitForFunction((wanted) => window.sensisat.state.scope?.regime === wanted, regime);
  await page.waitForTimeout(400);
};
const slideTo = (page, value) => page.locator('#year').evaluate((slider, to) => {
  slider.value = to; slider.dispatchEvent(new Event('input'));
}, value);
/** A clipboard that says yes, says no, or is not there. The real one asks the visitor, or the test. */
const clipboard = (page, kind) => page.evaluate((how) => {
  window.copied = null;
  const writeText = async (text) => { if (how === 'refuses') throw new DOMException('no', 'NotAllowedError'); window.copied = text; };
  Object.defineProperty(navigator, 'clipboard', {configurable: true, value: how === 'missing' ? undefined : {writeText}});
}, kind);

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
    // And cut short, on the way.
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

/* ------------------------------------------------------------ Play waits, and shows it */
/**
 * Look at every frame while the years play: the year, whether it is lit, where the blocks are, and
 * the contrast of the letters on what is behind them.
 */
const watchPlay = (page) => page.evaluate(() => {
  const all = (q) => document.querySelector(q);
  const parts = (colour) => { const [r, g, b, a = 1] = colour.match(/[\d.]+/g).map(Number); return {rgb: [r, g, b], a}; };
  const light = (rgb) => rgb.map((v) => v / 255).map((v) => (v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4))
    .reduce((sum, v, i) => sum + v * [0.2126, 0.7152, 0.0722][i], 0);
  const panel = parts(getComputedStyle(document.documentElement).getPropertyValue('--panel').trim()
    .replace(/^#(..)(..)(..)$/, (_, ...hex) => hex.map((h) => parseInt(h, 16)).join(' '))).rgb;
  window.frames_ = [];
  const look = () => {
    const lit = ['#year-out', '#precision-note'].map((q) => {
      const style = getComputedStyle(all(q)), {rgb, a} = parts(style.backgroundColor);
      const [low, high] = [light(parts(style.color).rgb), light(rgb.map((v, i) => a * v + (1 - a) * panel[i]))].sort((x, y) => x - y);
      return {frame: style.outlineStyle === 'solid' ? parts(style.outlineColor).a : 0, contrast: (high + 0.05) / (low + 0.05)};
    });
    window.frames_.push({year: Number(all('#year-out').textContent), waiting: all('#panel').classList.contains('waiting'), lit,
      tops: ['.year-row', '#readout', '#precision-note', '#legend', '#growth'].map((q) => Math.round(all(q).getBoundingClientRect().top)).join()});
    requestAnimationFrame(look);
  };
  look();
});
const playsTo = (page, low, high) => page.waitForFunction(([from, to]) => {
  const year = Number(document.querySelector('#year-out').textContent);
  return year >= from && year <= to;
}, [low, high]);
const waiting = (page) => page.locator('#panel.waiting').count();

for (const [name, screen] of both({'a phone': PHONE, 'a phone with wide letters': WIDE_PHONE, 'a small phone': SMALL_PHONE,
                                    'a small phone with wide letters': WIDE_SMALL_PHONE, 'a phone on its side': ON_ITS_SIDE,
                                    'a very small phone with wide letters': {width: 320, height: 568, touch: true, wide: true},
                                    'an enlarged page': ENLARGED, 'a desktop': DESKTOP, 'a low laptop': LOW_LAPTOP, 'a low laptop with wide letters': {...LOW_LAPTOP, wide: true}})) {
  test(`${name}: Play lights up the year and its warning at the round years only, in sight, and nothing jumps`, () => openMap(screen, async (page) => {
    const words = textsOf(screen.language ?? 'en').precision;
    await slideTo(page, 1948);
    await page.click('#play');
    await watchPlay(page);
    await playsTo(page, 1950, 1950);
    assert.equal(await waiting(page), 1);
    assert.equal(await page.locator('#precision-note').innerText(), words.roundYear(1950));
    // Enlarged to twice its size there is no room for all: the year and the button come first.
    const seen = ['#year-out', '#play', ...(screen.width === ENLARGED.width ? [] : ['#readout .big', '#precision-note'])];
    assert.deepEqual(await hidden(page, seen), []);
    assert.deepEqual(await tooWide(page), []);
    await playsTo(page, 1951, 1953);
    assert.deepEqual(await hidden(page, seen), []);
    // Over the end of the years with a warning, and round again to the first one.
    await slideTo(page, 1979);
    await playsTo(page, 1981, 1985);
    await slideTo(page, 2025);
    await playsTo(page, 1900, 1900);
    await playsTo(page, 1901, 1905);
    await page.click('#play');
    const frames = await page.evaluate(() => window.frames_);
    const lit = [...new Set(frames.filter((f) => f.waiting).map((f) => f.year))];
    assert.deepEqual(lit, [1950, 1980, 1900]);
    assert.ok(new Set(frames.filter((f) => !f.waiting).map((f) => f.year)).size >= 5, 'too few years were seen');
    for (const frame of frames.filter((f) => !f.waiting)) assert.deepEqual(frame.lit.map((l) => l.frame), [0, 0], `${frame.year} is lit`);
    for (const i of [0, 1]) assert.ok(Math.max(...frames.map((f) => f.lit[i].frame)) > 0.9, 'the frame is never seen');
    assert.ok(Math.min(...frames.flatMap((f) => f.lit.map((l) => l.contrast))) >= 7, 'the letters are hard to read for a moment');
    // The last frames are after the stop, when the warning may give its room back.
    const playing = frames.filter((f, i) => i < frames.findLastIndex((g) => g.waiting));
    assert.deepEqual([...new Set(playing.map((f) => f.tops))].length, 1, `${[...new Set(playing.map((f) => `${f.year}: ${f.tops}`))].slice(0, 9).join('; ')}`);
  }));
}

for (const [name, screen] of both({'a phone': PHONE, 'a desktop': DESKTOP})) {
  test(`${name}: the light ends when Play is stopped, and when the visitor moves on`, () => openMap(screen, async (page) => {
    const start = async (mode) => {
      await page.click(`#viewmodes [data-mode=${mode}]`);
      await slideTo(page, 1949);
      assert.equal(await waiting(page), 0);
      await page.click('#play');
      await page.waitForSelector('#panel.waiting');
      assert.equal(await page.locator('#year-out').innerText(), '1950');
    };
    for (const mode of ['state', 'since']) {
      await start(mode);
      await page.click('#play');
      assert.equal(await waiting(page), 0, 'after the stop');
      assert.equal(await page.locator('#year-out').innerText(), '1950');
      await slideTo(page, 1960);
      assert.equal(await waiting(page), 0, 'a round year is lit while nothing plays');
      await start(mode);
      await slideTo(page, 1987);
      assert.equal(await waiting(page), 0, 'after another year');
      await playsTo(page, 1988, 1999);
      await page.click('#play');
    }
    // The other view has a year of its own: the light and the wait are those of the year on screen.
    await page.click('#viewmodes [data-mode=since]');
    await slideTo(page, 1983);
    await page.click('#viewmodes [data-mode=state]');
    await slideTo(page, 1950);
    await page.click('#play');
    assert.equal(await waiting(page), 1);
    await page.click('#viewmodes [data-mode=since]');
    assert.equal(await waiting(page), 0, 'after the other view');
    await playsTo(page, 1984, 1999);
    await page.click('#viewmodes [data-mode=state]');
    assert.equal(await waiting(page), 1, 'the year of the other view is a round one');
    assert.equal(await page.locator('#year-out').innerText(), '1950');
    await page.click('#play');
    // Chosen while the years play, a round year is given the whole wait too.
    await slideTo(page, 1985);
    await page.click('#play');
    await slideTo(page, 1970);
    assert.equal(await waiting(page), 1);
    await page.waitForTimeout(900);
    assert.equal(await page.locator('#year-out').innerText(), '1970');
    await chooseLayer(page, 'settlement-era-a');
    assert.equal(await waiting(page), 0, 'after another layer');
    // Nothing of it is said by a screen reader: no part of it is in a place whose changes are read out.
    assert.equal(await page.evaluate(() => document.querySelector('#precision-note').closest('[aria-live], [role=status], [role=alert]')), null);
    // And the years of another layer that has them play without a wait.
    await slideTo(page, 1989);
    await page.click('#play');
    await playsTo(page, 1992, 2015);
    assert.equal(await waiting(page), 0);
    await page.click('#play');
  }));
}

for (const [name, screen] of both({'a phone': PHONE, 'a small phone with wide letters': WIDE_SMALL_PHONE, 'a phone on its side': ON_ITS_SIDE,
                                    'a desktop': DESKTOP, 'a low laptop': LOW_LAPTOP})) {
  test(`${name}: the room of the warning comes without moving the slider or Play from under the finger`, () => openMap(screen, async (page) => {
    const tops = () => page.evaluate(() => ['#year', '#play'].map((q) => document.querySelector(q).getBoundingClientRect().top));
    const room = () => page.locator('#precision-note').evaluate((e) => e.getBoundingClientRect().height);
    const middle = async (selector, part = 0.5) => { const {x, y, width, height} = await page.locator(selector).boundingBox(); return [x + width * part, y + height / 2]; };
    // Another layer and back: the room is gone, and comes again.
    const anew = async () => { await chooseLayer(page, 'settlement-era-a'); await chooseLayer(page, 'buildings-dated'); assert.equal(await room(), 0); };
    // The slider is held, and pulled to the years with a warning and back, with the panel at its top and scrolled.
    for (const scrolled of [false, true]) {
      await anew();
      await page.locator('#panel').evaluate((panel, to) => { panel.scrollTop = to ? panel.scrollTop + document.querySelector('.year-row').getBoundingClientRect().top - panel.getBoundingClientRect().top - 10 : 0; }, scrolled);
      const before = await tops();
      await page.mouse.move(...await middle('#year', 0.97));      // on its knob, or Safari does not pull it
      await page.mouse.down();
      for (const part of [0.7, 0.5, 0.3, 0.6, 0.9]) {
        await page.mouse.move(...await middle('#year', part));
        assert.deepEqual(await tops(), before, `${part} of the slider`);
      }
      await page.mouse.up();
      assert.ok(await room() > 0 && await chosen(page) > 1980, 'the room did not come, or went again');
    }
    // Play: nothing moves while the finger is down.
    await anew();
    await page.locator('#play').scrollIntoViewIfNeeded();
    const before = await tops();
    await page.mouse.move(...await middle('#play'));
    await page.mouse.down();
    assert.deepEqual(await tops(), before, 'as the finger comes down');
    await page.mouse.up();
    assert.ok(await room() > 0);
    // Then the warning is brought into sight, which moves them only where it was below the edge.
    if (screen.height >= LOW_LAPTOP.height) assert.deepEqual(await tops(), before, 'after the press');
    assert.deepEqual(await hidden(page, ['#play', '#year-out', '#precision-note']), []);
  }));
}

for (const [name, media, animation] of [['usually', {reducedMotion: 'no-preference'}, 'light-up'],
                                        ['for a visitor who wants less movement', {reducedMotion: 'reduce'}, 'none'],
                                        ['with forced colours', {reducedMotion: 'no-preference', forcedColors: 'active'}, 'light-up']]) {
  test(`the light has a frame, not only a colour, ${name}`, () => openMap(DESKTOP, async (page) => {
    await page.emulateMedia(media);
    await slideTo(page, 1950);
    const look = () => page.evaluate(() => ['#year-out', '#precision-note'].map((q) => {
      const {animationName, outlineStyle, outlineColor, color} = getComputedStyle(document.querySelector(q));
      return {animationName, outlineStyle, seen: !/^rgba\(.*, 0\)$/.test(outlineColor), color};
    }));
    const before = await look();
    assert.ok(before.every(({outlineStyle}) => outlineStyle === 'none'));
    await page.click('#play');
    await page.waitForTimeout(600);
    for (const [i, now] of (await look()).entries()) assert.deepEqual(now, {animationName: animation, outlineStyle: 'solid', seen: true, color: before[i].color});
    // From one round year straight to another: a new wait, and a light that begins with it.
    const age = await page.evaluate(() => {
      const slider = document.querySelector('#year'), light = () => document.querySelector('#year-out').getAnimations()[0]?.currentTime ?? 0;
      const old = light();
      slider.value = 1960; slider.dispatchEvent(new Event('input'));
      return [old, light()];
    });
    assert.equal(await waiting(page), 1);
    if (animation !== 'none') assert.ok(age[0] > 300 && age[1] < 100, `the light was ${age[0]} ms old, and at the next year ${age[1]}`);
  }));
}

/* ------------------------------------------------------------ the chart chooses the year */
/**
 * Where a year is on the chart, on the screen. The chart is scrolled into sight first.
 *
 * Without the scroll bar that Safari on a Mac lays over the edge of the panel after a scroll. It takes
 * the last 16 px from what is under it, and here a press follows a scroll at once.
 */
const onChart = async (page, year) => {
  if (ENGINE === 'webkit') await page.locator('#panel').evaluate((panel) => { panel.style.scrollbarWidth = 'none'; });
  await page.locator('#growth .plot').scrollIntoViewIfNeeded();
  const {x, y, width, height} = await page.locator('#growth .plot').boundingBox();
  return [x + width * (year - 1900) / (LAST - 1900), y + height / 2];
};
const LAST = 2026;
const chosen = async (page) => Number(await page.locator('#year-out').innerText());
const written = (page) => page.locator('#growth-pointed').innerText();
/** Tell the chart of a pointer that the browser does not have. */
const tellPointer = (page, pointerType, events) => page.evaluate(([kind, all]) => {
  const plot = document.querySelector('#growth .plot');
  plot.setPointerCapture = (id) => { window.captured = id; };       // the browser's own refuses it
  for (const [type, [x, y], buttons = type === 'pointerup' ? 0 : 1] of all) {
    plot.dispatchEvent(new PointerEvent(type, {clientX: x, clientY: y, pointerId: kind === 'mouse' ? 1 : 7, pointerType: kind, isPrimary: true,
                                               bubbles: true, cancelable: true, buttons, button: type === 'pointermove' ? -1 : 0}));
  }
  delete plot.setPointerCapture;
}, [pointerType, events]);
/**
 * A finger that goes through these points. In Chromium it is the browser's own, so it scrolls what
 * a finger scrolls. The other engines have none for a test: there it is what they would tell the
 * page, and `scrolls` says that they would take it for a scroll. Gives back how to lift it.
 */
const fingerDown = async (page, points, {scrolls = false} = {}) => {
  if (ENGINE === 'chromium') {
    const cdp = await page.context().newCDPSession(page);
    const send = (type, touchPoints) => cdp.send('Input.dispatchTouchEvent', {type, touchPoints});
    for (const [i, [x, y]] of points.entries()) {
      await send(i ? 'touchMove' : 'touchStart', [{x, y}]);
      await page.waitForTimeout(20);
    }
    return async () => { await send('touchEnd', []); await page.waitForTimeout(100); };
  }
  const tell = (events) => tellPointer(page, 'touch', events);
  await tell(points.map((point, i) => [i ? 'pointermove' : 'pointerdown', point]));
  return () => tell([[scrolls ? 'pointercancel' : 'pointerup', points[points.length - 1]]]);
};
const finger = async (...gesture) => (await fingerDown(...gesture))();
/** Points from one place to another, both included. */
const path = ([x1, y1], [x2, y2], steps = 12) => Array.from({length: steps + 1}, (_, i) => [x1 + (x2 - x1) * i / steps, y1 + (y2 - y1) * i / steps]);

for (const [name, screen] of both({'a phone': PHONE, 'a small phone with wide letters': WIDE_SMALL_PHONE, 'a phone on its side': ON_ITS_SIDE,
                                    'a desktop': DESKTOP, 'a low laptop with wide letters': {...LOW_LAPTOP, wide: true}})) {
  const press = (page, point) => (screen.touch ? page.touchscreen.tap(...point) : page.mouse.click(...point));

  test(`${name}: a press on the chart chooses that year, as the slider does`, () => openMap(screen, async (page) => {
    const {height} = await page.locator('#growth .plot').boundingBox();
    assert.ok(height >= 44, `there are ${height} px to touch`);
    // What the slider says of these years, and then the chart.
    const read = async () => [await chosen(page), await page.locator('#year').inputValue(), await page.locator('#readout').innerText(),
                              await page.locator('#legend').innerText(), await page.locator('#growth .dot').getAttribute('d')];
    for (const [place, width, regime] of [[null], [TENERIFE, 0.05, 'near']]) {
      if (place) await moveTo(page, place, width, regime);
      for (const mode of ['state', 'since']) {
        await page.click(`#viewmodes [data-mode=${mode}]`);
        for (const year of [1950, 1987, 2016]) {
          await slideTo(page, year);
          const wanted = await read();
          await slideTo(page, 1931);
          await press(page, await onChart(page, year));
          assert.deepEqual(await read(), wanted, `${mode}, ${year}`);
          assert.match(await addressOf(page), new RegExp(`${mode === 'state' ? 'year' : 'since'}=${year}&`));
          assert.equal(await written(page), String(year), 'the year is not written under the chart');
        }
        // A little beside its ends too, where a finger lands.
        const [left, y] = await onChart(page, 1900), [right] = await onChart(page, LAST);
        await press(page, [left - 8, y]);
        assert.equal(await chosen(page), 1900);
        await press(page, [right + 8, (await onChart(page, LAST))[1]]);
        assert.equal(await chosen(page), LAST);
      }
    }
    assert.deepEqual(await tooWide(page), []);
    // Firefox does not know it, and washes nothing.
    assert.match(await page.locator('#growth .plot').evaluate((e) => getComputedStyle(e).webkitTapHighlightColor ?? 'transparent'), /^(rgba\(0, 0, 0, 0\)|transparent)$/);
    if (screen.touch) {
      await slideTo(page, 1990);
      assert.equal(await page.locator('#growth-pointed').isVisible(), false, 'the year of the finger is still written');
    }
  }));

  test(`${name}: the chart stays under the finger or the mouse when a warning comes or goes above it`, () => openMap(screen, async (page) => {
    await moveTo(page, TENERIFE, 0.05, 'near');
    const top = () => page.locator('#growth .plot').evaluate((plot) => plot.getBoundingClientRect().top);
    const note = () => page.locator('#precision-note').evaluate((e) => e.getBoundingClientRect().height);
    const caption = page.locator('#caption');
    // As the map opens, the warning about rounded years has no room yet: that is the legend's.
    assert.equal(await note(), 0);
    let room;
    for (const mode of ['state', 'since']) {
      await page.click(`#viewmodes [data-mode=${mode}]`);
      const [, middle] = await onChart(page, 1950), was = await top();
      for (const year of [1950, 1955, 1990, 2016, 1960, 2016, 2026]) {
        await press(page, [(await onChart(page, year))[0], middle]);
        await page.waitForTimeout(100);
        assert.equal(await chosen(page), year);
        room ??= await note();
        assert.ok(room > 0 && await note() === room, `${mode}, ${year}: the warning has ${await note()} px, and had ${room}`);
        assert.equal(await caption.isVisible(), mode === 'since' && year === 2016);
        // Safari scrolls by whole pixels, twice each time the warning about recent buildings comes and goes.
        assert.ok(Math.abs(await top() - was) <= 2, `${mode}, ${year}: the chart is at ${await top()}, and it was at ${was}`);
      }
    }
    // Another layer needs none, and gives the room back.
    await chooseLayer(page, 'settlement-era-a');
    assert.equal(await note(), 0);
  }));
}

for (const [name, screen] of both({'a desktop': DESKTOP, 'a laptop with a touch screen': TOUCH_LAPTOP})) {
  test(`${name}: the mouse shows the year before the click, and drags it`, () => openMap(screen, async (page) => {
    const move = async (year, steps = 1) => page.mouse.move(...await onChart(page, year), {steps});
    const plot = page.locator('#growth .plot');
    assert.equal(await plot.evaluate((e) => getComputedStyle(e).cursor), 'pointer');
    assert.equal(await page.locator('#growth-pointed').count() && await page.locator('#growth-pointed').isVisible(), false);
    const height = await page.locator('#growth').evaluate((e) => e.getBoundingClientRect().height);
    for (const year of [1900, 1903, 1946, 1952, 1974, 1995, 2004, 2024, LAST]) {
      await move(year);
      assert.equal(await written(page), String(year));
      assert.equal(await chosen(page), LAST, 'the mouse alone chose a year');
      // No two years are written over each other, or over the edge. The letters, without the room beside them.
      const [boxes, edge] = await page.evaluate(() => [[...document.querySelectorAll('#growth-years span, #growth-pointed span')]
        .filter((e) => getComputedStyle(e).visibility === 'visible').map((e) => {
          const letters = document.createRange();
          letters.selectNodeContents(e);
          const {left, right} = letters.getBoundingClientRect();
          return [left, right];
        }).sort((a, b) => a[0] - b[0]), document.querySelector('#growth-curve').getBoundingClientRect()]);
      for (const [i, [left]] of boxes.entries()) assert.ok(i === 0 || left > boxes[i - 1][1], `at ${year}, years are written over each other`);
      assert.ok(boxes[0][0] >= edge.left - 0.5 && boxes[boxes.length - 1][1] <= edge.right + 0.5, `${year} is over the edge`);
    }
    assert.equal(await page.locator('#growth').evaluate((e) => e.getBoundingClientRect().height), height, 'the chart grew');

    await move(1990);
    await page.mouse.down();
    assert.equal(await chosen(page), 1990);
    await page.evaluate(() => { window.years = []; document.querySelector('#year').addEventListener('input', (e) => window.years.push(+e.target.value)); });
    await move(1970, 10);
    assert.equal(await chosen(page), 1970);
    const years = await page.evaluate(() => window.years);
    assert.ok(years.length >= 5 && years.every((year, i) => !i || year < years[i - 1]), `it went ${years}`);
    // Out of the chart, and past its end.
    const [left, y] = await onChart(page, 1900);
    await page.mouse.move(left - 200, y - 80, {steps: 4});
    assert.equal(await chosen(page), 1900);
    await page.mouse.up();
    await move(2000);
    assert.equal(await chosen(page), 1900, 'it goes on after the button is up');
    assert.equal(await page.evaluate(() => String(getSelection())), '', 'the drag marked some text');
    await page.mouse.move(100, 100);
    assert.equal(await page.locator('#growth-pointed').isVisible(), false);
    assert.equal(await page.locator('#growth-years span').evaluateAll((all) => all.every((e) => getComputedStyle(e).visibility === 'visible')), true);
    // The button can go up unseen, in a menu of the browser.
    await page.mouse.move(...await onChart(page, 1940));
    await page.locator('#growth .plot').evaluate((e) => {
      const {left, top, width} = e.getBoundingClientRect();
      const tell = (type, x, buttons) => e.dispatchEvent(new PointerEvent(type, {clientX: left + x * width, clientY: top + 20, pointerId: 1,
        pointerType: 'mouse', isPrimary: true, bubbles: true, buttons, button: type === 'pointermove' ? -1 : 0}));
      e.setPointerCapture = () => {};
      tell('pointerdown', 0.5, 1);
      tell('pointermove', 0.9, 0);
      delete e.setPointerCapture;
    });
    assert.equal(await chosen(page), 1963, 'the chart is still held');
    // Another button is not a press.
    await page.mouse.click(...await onChart(page, 1960), {button: 'right'});
    assert.equal(await chosen(page), 1963);
    await page.keyboard.down('Control');       // on a Mac this opens the menu too
    await page.mouse.click(...await onChart(page, 1950));
    await page.keyboard.up('Control');
    assert.equal(await chosen(page), 1963);
  }));
}

for (const [name, screen] of both({'a phone': PHONE, 'a small phone with wide letters': WIDE_SMALL_PHONE, 'a phone on its side': ON_ITS_SIDE})) {
  test(`${name}: a finger along the chart moves the year, and one up or down scrolls the panel`, () => openMap(screen, async (page) => {
    const scrolled = () => page.locator('#panel').evaluate((panel) => panel.scrollTop);
    for (const mode of ['state', 'since']) {
      await page.click(`#viewmodes [data-mode=${mode}]`);
      await slideTo(page, 2000);
      const from = await onChart(page, 1990), to = await onChart(page, 1950);
      // It drifts, as a finger does.
      await finger(page, path(from, [to[0], to[1] + 20]));
      assert.equal(await chosen(page), 1950, mode);
      assert.equal(await written(page), '1950');
      // The finger went down by 20 px, and the panel did not go with it.
      const {y: top, height} = await page.locator('#growth .plot').boundingBox();
      assert.ok(Math.abs(top + height / 2 - from[1]) <= 1.5, `the chart moved by ${top + height / 2 - from[1]}`);
      // A touch that only stops a panel that is still gliding: the browser sends no click.
      const still = await onChart(page, 1963);
      await tellPointer(page, 'touch', [['pointerdown', still], ['pointerup', still]]);
      assert.equal(await chosen(page), 1950, `${mode}: a touch that is no tap chose a year`);

      // Up, and down: the year stays, also when the finger is not quite straight.
      for (const distance of [-120, 120]) {
        const [x, y] = await onChart(page, 1975), rest = await scrolled();
        await finger(page, path([x, y], [x + 25, y + distance]), {scrolls: true});
        assert.equal(await chosen(page), 1950, `${mode}: a finger that scrolls chose a year`);
        if (ENGINE === 'chromium') assert.ok((await scrolled() - rest) * -Math.sign(distance) > 40, `the panel went from ${rest} to ${await scrolled()}`);
      }
    }
    assert.equal(await page.locator('#growth .plot').evaluate((e) => getComputedStyle(e).touchAction), 'pan-y pinch-zoom');
    // Nothing drawn in it is under the finger: it is drawn again at every year, and an element that goes takes the finger with it.
    await slideTo(page, 2000);
    await onChart(page, 1950);
    assert.deepEqual(await page.evaluate(() => {
      const plot = document.querySelector('#growth .plot'), {left, top, width, height} = plot.getBoundingClientRect(), under = new Set();
      for (let x = 1; x < width; x += 2) for (let y = 1; y < height - 1; y += 2) under.add(document.elementFromPoint(left + x, top + y) === plot);
      return [...under];
    }), [true]);
  }));
}

for (const [name, screen] of both({'a phone': PHONE, 'a desktop': DESKTOP})) {
  test(`${name}: while the chart is held the years wait, and then they play on from there`, () => openMap(screen, async (page) => {
    await slideTo(page, 1985);
    await page.click('#play');
    const at = await onChart(page, 1950), beside = await onChart(page, 1955);
    let letGo = () => page.mouse.up();
    if (screen.touch) letGo = await fingerDown(page, path(beside, at));
    else { await page.mouse.move(...at); await page.mouse.down(); }
    const held = await chosen(page);
    assert.equal(held, 1950);
    await page.waitForTimeout(1800);
    assert.equal(await chosen(page), 1950, 'the years play on under the finger');
    assert.equal(await waiting(page), 0, 'it is lit, and is not waiting for the warning to be read');
    assert.equal(await page.locator('#play.on').count(), 1);
    await letGo();
    assert.equal(await waiting(page), 1, 'let go on a round year, it waits as at any other');
    await playsTo(page, 1951, 1956);
    await page.click('#play');
    // The browser can take the pointer away, without a word on the button or the finger.
    await page.click('#play');
    await page.locator('#growth .plot').evaluate((plot) => plot.addEventListener('pointerdown', (e) => { window.held = e.pointerId; }));
    await page.mouse.move(...await onChart(page, 1985));
    await page.mouse.down();
    await page.mouse.move(...await onChart(page, 1984));      // the browser holds it from the next event
    await page.locator('#growth .plot').evaluate((plot) => plot.releasePointerCapture(window.held));
    await page.mouse.move(...await onChart(page, 1986));      // the page is told with the next event
    await playsTo(page, 1989, 2015);      // on from the year it was let go at
    await page.mouse.up();
    await page.click('#play');
    // Stopped while it is held, it stays stopped.
    await page.click('#play');
    await page.mouse.move(...await onChart(page, 1990));
    await page.mouse.down();
    await page.locator('#play').evaluate((button) => button.click());
    await page.mouse.up();
    const stopped = await chosen(page);
    assert.equal(stopped, 1990);
    await page.waitForTimeout(500);
    assert.equal(await chosen(page), 1990);
  }));
}

test('a mouse that moves over the chart does not take it from a finger', () => openMap(TOUCH_LAPTOP, async (page) => {
  const [from, to, end, over] = [await onChart(page, 1990), await onChart(page, 1970), await onChart(page, 1950), await onChart(page, 2010)];
  await tellPointer(page, 'touch', [['pointerdown', from], ['pointermove', to]]);
  assert.equal(await chosen(page), 1970);
  await tellPointer(page, 'mouse', [['pointermove', over, 0]]);
  assert.deepEqual([await chosen(page), await written(page)], [1970, '1970'], 'the mouse chose or pointed');
  await tellPointer(page, 'touch', [['pointermove', end], ['pointerup', end]]);
  assert.equal(await chosen(page), 1950, 'the finger was let go');
}));

test('a mouse button that goes up does not take the chart from the finger that came after it', () => openMap(TOUCH_LAPTOP, async (page) => {
  const [first, from, to, end] = [await onChart(page, 2010), await onChart(page, 1990), await onChart(page, 1970), await onChart(page, 1950)];
  for (const over of ['pointerup', 'pointercancel', 'lostpointercapture']) {
    await tellPointer(page, 'mouse', [['pointerdown', first]]);
    assert.equal(await chosen(page), 2010);
    await tellPointer(page, 'touch', [['pointerdown', from], ['pointermove', to]]);
    assert.equal(await chosen(page), 1970);
    await tellPointer(page, 'mouse', [[over, first, 0]]);
    await tellPointer(page, 'touch', [['pointermove', end]]);
    assert.equal(await chosen(page), 1950, `${over}: the finger was let go`);
    // And its own end is heard.
    await tellPointer(page, 'touch', [[over, end, 0], ['pointermove', first]]);
    assert.equal(await chosen(page), 1950, `${over}: the finger still holds it`);
  }
}));

test('a pen that goes up beside the chart does not leave it held', () => openMap(DESKTOP, async (page) => {
  const from = await onChart(page, 1990), to = await onChart(page, 1960), over = await onChart(page, 2010);
  if (ENGINE === 'chromium') {
    const cdp = await page.context().newCDPSession(page);
    const pen = (type, [x, y], buttons) => cdp.send('Input.dispatchMouseEvent', {type, x, y, buttons, pointerType: 'pen',
      button: type === 'mouseMoved' ? 'none' : 'left', clickCount: type === 'mouseMoved' ? 0 : 1});
    await pen('mousePressed', from, 1);
    for (const point of path(from, to)) await pen('mouseMoved', point, 1);
    assert.equal(await chosen(page), 1960);
    await pen('mouseMoved', [to[0], to[1] - 90], 1);
    await pen('mouseReleased', [to[0], to[1] - 90], 0);
    for (const point of path(to, over)) await pen('mouseMoved', point, 0);
    assert.equal(await chosen(page), 1960, 'the pen only hovers, and chose a year');
    // Off the chart by its lower edge before it has chosen anything. Play then waited for ever.
    await slideTo(page, 1985);
    await page.locator('#play').evaluate((button) => button.click());
    const {y, height} = await page.locator('#growth .plot').boundingBox();
    await pen('mousePressed', [from[0], y + height - 2], 1);
    await pen('mouseMoved', [from[0], y + height + 3], 1);
    await pen('mouseReleased', [from[0], y + height + 3], 0);
    await playsTo(page, 1988, 2020);
    await page.locator('#play').evaluate((button) => button.click());
    await slideTo(page, 1960);
  }
  // The same as the browser would tell it: the chart asks to hold the pen, and lets go if it hears nothing of the lift.
  await page.evaluate(() => { window.captured = null; });
  await tellPointer(page, 'pen', [['pointerdown', from]]);
  assert.equal(await page.evaluate(() => window.captured), 7);
  await tellPointer(page, 'pen', [['pointermove', to]]);
  await tellPointer(page, 'pen', [['pointermove', over, 0]]);
  assert.equal(await chosen(page), 1960);
  await slideTo(page, 1985);
  await page.locator('#play').evaluate((button) => button.click());
  await playsTo(page, 1987, 2020);
}));

for (const [name, screen] of both({'a phone': PHONE})) {
  test(`${name}: two fingers enlarge the page, and choose no year, also when only one is on the chart`, () => openMap(screen, async (page) => {
    await slideTo(page, 2000);
    const [x, y] = await onChart(page, 1980), {y: top} = await page.locator('#growth .plot').boundingBox();
    const beside = [x + 60, top - 40];
    // As the page is told: the second finger comes down on something else, and then the first one moves along the chart.
    await tellPointer(page, 'touch', [['pointerdown', [x, y]]]);
    await page.locator('#caption').evaluate((e) => e.dispatchEvent(Object.assign(new Event('touchstart', {bubbles: true}), {touches: [1, 2]})));
    await tellPointer(page, 'touch', [['pointermove', [x - 60, y]], ['pointerup', [x - 60, y]]]);
    assert.equal(await chosen(page), 2000);
    if (ENGINE !== 'chromium') return;
    const cdp = await page.context().newCDPSession(page);
    const send = (type, points) => cdp.send('Input.dispatchTouchEvent', {type, touchPoints: points.map(([px, py], id) => ({x: px, y: py, id}))});
    await send('touchStart', [[x, y]]);
    await send('touchStart', [[x, y], beside]);
    for (let i = 1; i <= 12; i += 1) { await send('touchMove', [[x - 8 * i, y], [beside[0] + 8 * i, beside[1]]]); await page.waitForTimeout(20); }
    await send('touchEnd', []);
    await page.waitForTimeout(300);
    assert.equal(await chosen(page), 2000, 'two fingers chose a year');
    assert.ok(await page.evaluate(() => visualViewport.scale) > 1.2, 'the page is not enlarged');
  }));
}

test('for the keyboard and a screen reader the chart is a picture, and the slider the only control of the year', () => openMap(DESKTOP, async (page) => {
  await page.mouse.move(...await onChart(page, 1960));       // with the year of the mouse written in it
  assert.deepEqual(await page.getByRole('slider').evaluateAll((all) => all.map(({id}) => id)), ['fade', 'year']);
  assert.equal(await page.locator('#growth-curve').getAttribute('role'), 'img');
  assert.equal(await page.locator('#growth-curve :is(a, button, input, [tabindex], [role], [aria-live])').count(), 0);
  assert.equal(await page.locator('#growth-pointed').evaluate((e) => Boolean(e.closest('[role=img]'))), true);
}));

/* ------------------------------------------------------- the slider that fades the squares */

const fadeTo = (page, value) => page.locator('#fade').evaluate((slider, to) => {
  slider.value = to; slider.dispatchEvent(new Event('input'));
}, value);
const strengthOf = (page) => page.evaluate(() => window.sensisat.layer.getOpacity());

for (const [name, screen] of both({'a phone': PHONE, 'a desktop': DESKTOP})) {
  test(`${name}: the coloured squares fade, never completely, and no number changes`, () => openMap(screen, async (page) => {
    await moveTo(page, TENERIFE, 0.05, 'near');
    const {min, max, step, value} = await page.locator('#fade').evaluate(({min, max, step, value}) => ({min: +min, max: +max, step: +step, value: +value}));
    assert.equal(value, max, 'the map opens with the colours of the legend');
    const seen = await viewOf(page), written = await addressOf(page), full = (await picture(page, '#map')).middle;
    // The same place without the layer: what is left when nothing of it is drawn.
    await page.evaluate(() => window.sensisat.layer.setVisible(false));
    const without = (await picture(page, '#map')).middle;
    await page.evaluate(() => window.sensisat.layer.setVisible(true));
    const drawnOver = (colour) => Math.max(...colour.map((v, i) => Math.abs(v - without[i])));

    let before = Infinity;
    for (let at = max; at >= min; at -= step) {
      await fadeTo(page, at);
      // Counted again, and not only left as it was.
      await page.evaluate(() => window.sensisat.updateScope());
      assert.deepEqual(await viewOf(page), seen, `at ${at}`);
      if (![100, 70, 40, min].includes(at)) continue;
      const now = drawnOver((await picture(page, '#map')).middle);
      assert.ok(now < before, `at ${at} the squares are as strong as before: ${now}, after ${before}`);
      before = now;
    }
    assert.ok(before >= 8 && before <= 0.2 * drawnOver(full), `at the lowest end the squares differ from the background by ${before}`);
    assert.equal(await addressOf(page), written, 'the link keeps the setting');
    await fadeTo(page, max);
    assert.deepEqual((await picture(page, '#map')).middle, full);
  }));

  test(`${name}: the slider that fades the squares works by keyboard and by touch`, () => openMap(screen, async (page) => {
    const slider = page.getByRole('slider', {name: screen.language ? 'Opacidad de la capa' : 'Layer opacity', exact: true});
    const strong = await strengthOf(page);
    await slider.focus();
    for (const [key, value] of [['Home', '15'], ['ArrowRight', '20'], ['End', '100'], ['ArrowLeft', '95']]) {
      await page.keyboard.press(key);
      assert.equal(await slider.inputValue(), value, key);
      // What a screen reader says: the number alone does not tell that it is a share.
      assert.equal(await slider.getAttribute('aria-valuetext'), `${value} %`);
    }
    assert.ok(await strengthOf(page) < strong);
    await slider.scrollIntoViewIfNeeded();
    assert.deepEqual(await hidden(page, ['#fade']), []);
    const {x, y, height} = await slider.boundingBox();
    await (screen.touch ? page.touchscreen.tap(x + 4, y + height / 2) : page.mouse.click(x + 4, y + height / 2));
    await page.waitForFunction(() => window.sensisat.layer.getOpacity() < 0.2);
  }));

  test(`${name}: "Added since" on the cadastre says that red is not always new ground`, () => openMap(screen, async (page) => {
    const sentence = screen.language
      ? 'El rojo no significa que antes el terreno estuviera vacío: algunos de estos edificios sustituyeron a otro más antiguo, y uno rehabilitado integralmente recibe otro año (Sobre los datos).'
      : 'Red does not mean the land was empty before: some of these buildings replaced an older one, and a rebuilt one takes a new year (About the data).';
    await page.click('#viewmodes [data-mode=since]');
    assert.ok((await page.locator('#mode-note').innerText()).endsWith(sentence));
  }));
}

for (const [name, screen] of both({'a phone': PHONE, 'a desktop': DESKTOP})) {
  const path = screen.language ? '/es/' : '/', {language, ...size} = screen;
  const isShown = (page) => page.locator('#fade').isVisible();

  test(`${name}: the slider that fades the squares comes with the data, together with the buttons over it`, async () => {
    let arrive;
    const data = new Promise((done) => { arrive = done; });
    const prepare = async (page) => {
      await page.route('**/index.json', async (route) => { await data; await route.continue(); });
      // What each frame shows: the buttons of the background, and the slider under them.
      await page.addInitScript(() => {
        window.framesSeen = [];
        const look = () => {
          const field = document.querySelector('#fade-field');
          if (field) window.framesSeen.push([Boolean(document.querySelector('#basemaps button')), field.checkVisibility()]);
          requestAnimationFrame(look);
        };
        look();
      });
    };
    await open(path, {...size, prepare}, async (page) => {
      await page.waitForTimeout(500);
      assert.equal(await isShown(page), false, 'it can be moved, and nothing answers');
      arrive();
      await drawn(page, 'buildings-dated');
      assert.equal(await isShown(page), true);
      const frames = await page.evaluate(() => window.framesSeen);
      assert.ok(frames.some(([buttons]) => !buttons) && frames.some(([buttons]) => buttons), 'the frames say nothing');
      assert.deepEqual(frames.filter(([buttons, slider]) => buttons !== slider), []);
    });
  });

  test(`${name}: no slider to fade the squares when the data never comes, nor without WebGL`, async () => {
    await open(path, {...size, without: 'data'}, async (page) => {
      await page.locator('#status.error').waitFor({state: 'attached'});
      assert.equal(await isShown(page), false, 'without the data');
    });
    await open(path, {...size, without: 'WebGL'}, async (page) => {
      await page.waitForFunction(() => window.sensisat?.state.scope);
      assert.equal(await page.locator('#basemaps button').count(), 3);
      assert.equal(await isShown(page), false, 'without WebGL');
    });
  });
}

test('during a release: with a script that does not know the slider that fades the squares, it is not there', () =>
  openMap({...PHONE, prepare: (page) => page.route('**/app.bundle.js', async (route) => {
    const response = await route.fetch(), script = await response.text();
    const before = script.replaceAll(/(["'`])fade(-field)?\1/g, '"not-yet"');
    assert.notEqual(before, script);
    await route.fulfill({response, body: before});
  })}, async (page) => {
    assert.equal(await page.locator('#fade').isVisible(), false);
  }));

// What the line of the slider and the longer note pushed below the edge, before they had room.
// Without a year, the one that the view opens on, which has the longest notes. With wide letters,
// because those of Linux and Windows are wider than a Mac's. The caption never had room for them in Spanish.
const FULL = {'a desktop': [DESKTOP, 'buildings-dated', 'since', null, 'light', '#caption'],
              'a large desktop': [LARGE_DESKTOP, 'buildings-dated', 'since', null, 'pnoaYear', '#legend'],
              'a tablet on its side': [TABLET.across, 'buildings-dated', 'state', 1960, 'light', '#legend'],
              'a low laptop': [LOW_LAPTOP, 'loss-events', null, null, 'light', '#legend']};
for (const [name, [size, id, mode, year, background, last]] of Object.entries(FULL)) for (const language of ['en', 'es']) {
  test(`${name}${language === 'es' ? ', in Spanish' : ''}: the slider that fades the squares pushes nothing out of sight`, () =>
    openMap({...size, language, wide: true}, async (page) => {
      await chooseLayer(page, id);
      await page.click(`#basemaps [data-base=${background}]`);
      if (mode) await page.click(`#viewmodes [data-mode=${mode}]`);
      if (year) await slideTo(page, year);
      assert.deepEqual(await hidden(page, ['#fade', '#readout', '#legend', language === 'es' ? '#legend' : last]), []);
      // It answers over more than its line, and never in the place of a control beside it.
      const covered = await page.evaluate(() => [...document.querySelectorAll('#basemaps button, #layer')].filter((control) => {
        const {left, right, top, bottom} = control.getBoundingClientRect();
        return [top + 1, bottom - 1].some((y) => [left + 9, right - 9].some((x) => !control.contains(document.elementFromPoint(x, y))));
      }).map((control) => control.textContent));
      assert.deepEqual(covered, []);
    }));
}

test('the squares stay faded on another layer, year and background, and a link shows them in full', () =>
  openMap({...DESKTOP, expected: CANVASES}, async (page) => {
    const strong = await strengthOf(page);
    await fadeTo(page, 15);
    const faint = await strengthOf(page);
    assert.ok(faint < strong / 5);
    for (const id of [...LAYERS.slice(1), LAYERS[0]]) {
      await chooseLayer(page, id);
      if (id === 'density-trend') { await slideTo(page, 2); await drawn(page, id); }     // another picture of the same layer
      assert.equal(await strengthOf(page), faint, id);
    }
    for (const background of ['pnoa', 'pnoaYear', 'light']) {
      await page.click(`#basemaps [data-base=${background}]`);
      assert.equal(await strengthOf(page), faint, background);
    }
    // Another year of the layer on the map keeps its picture; a page that is loaded has a new one.
    for (const open of [() => page.evaluate(() => { location.hash = '#layer=buildings-dated&year=1990'; }), () => page.reload()]) {
      await fadeTo(page, 15);
      await open();
      await page.waitForFunction(() => document.querySelector('#year-out')?.textContent === '1990');
      await drawn(page, 'buildings-dated');
      assert.equal(await page.locator('#fade').inputValue(), '100');
      assert.equal(await strengthOf(page), strong);
    }
  }));

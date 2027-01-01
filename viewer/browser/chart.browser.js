/**
 * The pages in a real browser: Play, the chart that chooses the year, and the slider that fades the
 * squares (issues #108, #105 and #113).
 *
 * Run with `npm run test:browser`, not with `npm test`: it needs Playwright's browser, which
 * CONTRIBUTING.md says how to download. Without it these tests fail; they never skip.
 * site.mjs serves the pages and says what a page may not do: print an error in the console,
 * or ask another machine for anything.
 */
import test, {after, before} from 'node:test';
import assert from 'node:assert/strict';
import {CANVASES, ENGINE, drawn, open, openMap, start, stop} from './site.mjs';
import {textsOf} from '../text.js';
import {DESKTOP, ENLARGED, LARGE_DESKTOP, LAYERS, LOW_LAPTOP, ON_ITS_SIDE, PHONE, SMALL_PHONE, TABLET,
        TENERIFE, TOUCH_LAPTOP, WIDE_PHONE, WIDE_SMALL_PHONE, addressOf, blocks, both, chooseLayer, hidden,
        moveTo, number, picture, slideTo, tooWide, viewOf} from './panel.mjs';

before(start);
after(stop);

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

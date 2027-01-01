/** What the browser tests of the map share: the screens, and how to read and move the panel. */
import {ENGINE, drawn} from './site.mjs';
import {numberFormat} from '../number.js';
import {textsOf} from '../text.js';

export const PHONE = {width: 390, height: 844, touch: true};
export const SMALL_PHONE = {width: 360, height: 640, touch: true};
export const ON_ITS_SIDE = {width: 844, height: 390, touch: true};
export const DESKTOP = {width: 1280, height: 800};
export const TOUCH_LAPTOP = {...DESKTOP, touch: true};
export const LAPTOP = {width: 1536, height: 730};
export const LOW_LAPTOP = {width: 1366, height: 650};          // what a browser leaves of a screen 768 px high
export const TABLET = {upright: {width: 744, height: 1133}, across: {width: 1133, height: 744, touch: true}};
export const LARGE_DESKTOP = {width: 1920, height: 1080};      // high enough for the layer's note too
// What is left of an upright phone when the page is enlarged to twice its size, and of a very
// small one between the bars of its browser. Upright, and lower than a phone on its side.
export const ENLARGED = {width: 195, height: 422, touch: true};
export const SHORT_PHONE = {width: 320, height: 454, touch: true};
export const WIDE_PHONE = {...PHONE, wide: true}, WIDE_SMALL_PHONE = {...SMALL_PHONE, wide: true};
export const PHONES = {'a phone': PHONE, 'a phone with wide letters': WIDE_PHONE, 'a small phone': SMALL_PHONE,
                'a small phone with wide letters': WIDE_SMALL_PHONE, 'a phone on its side': ON_ITS_SIDE};
export const SCREENS = {...PHONES, 'a desktop': DESKTOP, 'a laptop': LAPTOP, 'a low laptop': LOW_LAPTOP,
                 'a laptop with a touch screen': TOUCH_LAPTOP, 'a large desktop': LARGE_DESKTOP};
/** The same screens, in every language: Spanish needs more room than English. */
export const inSpanish = (screens) => Object.fromEntries(Object.entries(screens)
  .map(([name, screen]) => [`${name}, in Spanish`, {...screen, language: 'es'}]));
export const both = (screens) => Object.entries({...screens, ...inSpanish(screens)});
export const LAYERS = Object.keys(textsOf('en').layers);
export const UNTIMED = ['covered-agriculture', 'density-current', 'loss-events'];
export const number = numberFormat('en');
// Safari's Tab key goes only to fields and menus, unless its settings say otherwise. Option
// and Tab together go to every control.
export const TAB = ENGINE === 'webkit' ? 'Alt+Tab' : 'Tab';


// Both take the size of the screen from the test, never from the page's own innerWidth: on a
// phone that one grows with whatever is too wide, so nothing would ever stick out of it.

/** Which of these elements are not wholly on screen, as the page stands: nothing scrolls. */
export const hidden = (page, selectors) => page.evaluate(([all, screen]) => all.filter((selector) => {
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
export const tooWide = (page) => page.evaluate(({width}) => {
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
export const picture = async (page, selector) => {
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
export const blocks = (page) => page.evaluate(() => [...document.querySelectorAll('#panel :is(header, #layer-field, '
  + '#notes-toggle, #period-control, #view-field, .year-row, #readout, #precision-note, #legend, #growth, #mode-note, '
  + '#caption, #seam-note, #basemap-field, footer)')].map((e) => [e.id || e.className || e.tagName, e.getBoundingClientRect()])
  .filter(([, box]) => box.height).map(([block, box]) => ({block, top: box.top})));
export const names = (read) => read.map(({block}) => block);

export const chooseLayer = async (page, id) => {
  await page.selectOption('#layer', id);
  await drawn(page, id);
};
/**
 * Move the map to a place, `width` degrees wide, and wait until the number is `regime`: 'near',
 * counted in the view, or 'far', added up. On a slow machine a view that is counted shows the
 * sum of its islands first.
 */
export const moveTo = async (page, center, width, regime) => {
  await page.evaluate(([to, degrees]) => {
    const {map, state} = window.sensisat;
    state.scope = null;
    map.getView().setCenter(to);
    map.getView().setResolution(degrees / map.getSize()[0]);
  }, [center, width]);
  await page.waitForFunction((wanted) => window.sensisat.state.scope?.regime === wanted, regime);
  await page.waitForTimeout(300);
};
export const TENERIFE = [-16.5, 28.3], SEA = [-15.98, 27.6];
/** The height of the chart's dot, from 0 at the bottom to 1 at the end of the curve. */
export const dot = async (page) => {
  const [, x, y] = (await page.locator('#growth .dot').getAttribute('d')).match(/^M([\d.]+),([\d.-]+)L/).map(Number);
  return {x: x / 100, y: 1 - y / 100};
};
export const shownNumber = (page) => page.locator('#readout .big').innerText();

/** What a visitor sees of a view: the number with its words, the controls, and the place. */
export const viewOf = (page) => page.evaluate(() => {
  const {map} = window.sensisat, view = map.getView(), text = (id) => document.getElementById(id).innerText;
  return {
    layer: document.querySelector('#layer').value, year: document.querySelector('.year-row').checkVisibility() && text('year-out'), readout: text('readout'), legend: text('legend'),
    lit: [...document.querySelectorAll('.modes button.on')].map((b) => b.innerText), photograph: text('basemap-note'),
    // A link rounds the place, by less than a pixel of the screen.
    centre: view.getCenter().map((v) => v.toFixed(3)), zoom: view.getZoom().toFixed(2),
  };
});
/** The address, once it has caught up with the map: it is written at most twice a second. */
export const addressOf = async (page) => {
  await page.waitForTimeout(700);
  // A slow machine needs longer. The link to the other language has the new view at once. Of a
  // link that is wrong the two differ, because the address is left as it was given.
  await page.waitForFunction(() => document.querySelector('.language a').hash === location.hash, null, {timeout: 1500}).catch(() => {});
  return page.evaluate(() => location.hash);
};
/** Wait until the number is that of the view, after a page is loaded or a link is opened. */
export const settled = async (page, id, regime) => {
  await drawn(page, id);
  await page.waitForFunction((wanted) => window.sensisat.state.scope?.regime === wanted, regime);
  await page.waitForTimeout(400);
};
export const slideTo = (page, value) => page.locator('#year').evaluate((slider, to) => {
  slider.value = to; slider.dispatchEvent(new Event('input'));
}, value);
/** A clipboard that says yes, says no, or is not there. The real one asks the visitor, or the test. */
export const clipboard = (page, kind) => page.evaluate((how) => {
  window.copied = null;
  const writeText = async (text) => { if (how === 'refuses') throw new DOMException('no', 'NotAllowedError'); window.copied = text; };
  Object.defineProperty(navigator, 'clipboard', {configurable: true, value: how === 'missing' ? undefined : {writeText}});
}, kind);

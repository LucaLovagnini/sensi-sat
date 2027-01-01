/**
 * Try a published site in a real browser, with its real maps: the live one, or a test address.
 *
 *     npm run check:site -- https://sensisat.org
 *     npm run check:site -- https://sensisat.org --files ../dist/site    # and it serves exactly these files
 *
 * On a laptop and on a phone, in both languages, it opens the seven layers and compares the
 * number on screen with the statistics of this checkout; counts one island in its map file;
 * opens a link to a view, and the pages to read. An error in the console is a failure.
 *
 * It tries again until everything is right, for five minutes (`--minutes 2` for two). For some
 * minutes after a release one of Cloudflare's servers can still give the files of the release
 * before, and then the page is wrong for a visitor of that server only (docs/viewer.md §7).
 *
 * IGN, whose maps are the background, is not asked: this answers with a grey picture. Its bad
 * day must not stop a release of ours, and a test should not load its servers.
 */
import {existsSync, readFileSync, readdirSync, realpathSync} from 'node:fs';
import {pathToFileURL} from 'node:url';
import {parseArgs} from 'node:util';
import {chromium} from 'playwright-core';
import {signedChange} from '../change.js';
import {pageAddress} from '../link.js';
import {numberFormat} from '../number.js';
import {textsOf} from '../text.js';

export const BASEMAPS = ['www.ign.es'];
export const GREY = Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAIAAACQd1PeAAAADElEQVR42mM4ceIsAAS5Al5VkNNHAAAAAElFTkSuQmCC', 'base64');

const DATA = 'https://data.sensisat.org';
const SCREENS = {
  laptop: {viewport: {width: 1366, height: 768}},
  phone: {viewport: {width: 390, height: 844}, isMobile: true, hasTouch: true, deviceScaleFactor: 2},
};
/** How long one picture, and one try of the whole, may take. A try takes about half a minute at GitHub. */
const PICTURE = 30_000, TRY = 180_000;
const LANGUAGES = {en: '', es: 'es/'};
const SECURITY = ['content-security-policy', 'x-content-type-options', 'referrer-policy', 'permissions-policy'];
const PAGES = ['about-the-data.html', 'es/about-the-data.html', 'how-it-works.html'];
/** Two numbers for the ground of the same pixels, in km²: the statistics have three decimals. */
const CLOSE = 0.0006;
/** Bot protection answers 403 to a program that does not say what it is. */
const HEADERS = {'User-Agent': 'sensisat-check/1 (+https://sensisat.org)', 'Cache-Control': 'no-cache'};

/** One file, as the server has it now, and not for ever if it does not answer. */
async function ask(url, method = 'GET') {
  const answer = await fetch(url, {method, headers: HEADERS, signal: AbortSignal.timeout(30_000)});
  stayed(url, answer.url);
  return answer;
}
/** An address that only leads to another site would have that one checked in its place. */
function stayed(from, to) {
  must(new URL(to).origin === new URL(from).origin, `${from} leads to another site, ${to}`);
}
/** Is this number in the text, and not only a part of a longer one? */
const states = (text, number) => new RegExp(`(?<![\\d.,\u202f])${RegExp.escape(number)}(?![.,]?\\d)`).test(text);

const ours = (name) => JSON.parse(readFileSync(new URL(`../../data/processed/statistics/${name}`, import.meta.url), 'utf8'));
const must = (right, otherwise) => { if (!right) throw new Error(otherwise); };

/** What the readout must say for all the islands, added up here from the published statistics. */
function published(islands, {year, period}, language) {
  const each = Object.values(islands).map(({properties}) => properties);
  const sum = (of) => each.reduce((total, one) => total + (of(one) ?? 0), 0);
  // An island's series ends with its last building, and the buildings are still there after it.
  const upTo = (series, key) => sum((one) => {
    const reached = Object.keys(one[series]).map(Number).filter((k) => k <= key);
    return reached.length ? one[series][Math.max(...reached)] : 0;
  });
  const number = numberFormat(language), {under} = textsOf(language), [one] = each;
  if (one.change_km2) {
    return [['+', 'new_cover_km2'], ['−', 'loss_of_cover_km2']]
      .map(([sign, what]) => signedChange(sign, sum((island) => island.change_km2[period]?.[what]), number, under));
  }
  const km2 = one.extent_by_year ? upTo('extent_by_year', year)
    : one.extent_by_epoch ? upTo('extent_by_epoch', (year - 2016) / 0.5)
      : one.surface_km2 ? upTo('surface_km2', year)
        : sum((island) => island.footprint_km2 ?? island.area_km2 ?? island.sealed_km2);
  return [`${number(km2)} km²`];
}

/** The page that is being tried, and the layer, for the message when a try takes too long. */
let trying = '';

/** Open a page as a visitor, hand it to `use`, and then require that nothing went wrong on it. */
async function visit(browser, address, screen, use) {
  trying = `${address} on a ${screen}`;
  const context = await browser.newContext({...SCREENS[screen]});
  context.setDefaultTimeout(40_000);
  const problems = [];
  // On a developer's computer the map looks for the data beside itself first, for both its lists.
  const sought = /^http:\/\/(localhost|127\.0\.0\.1):\d+\/(\S*\/)?data\/(processed\/)?(index|catalog)\.json$/;
  const note = (what, url = '') => { if (!sought.test(url)) problems.push(what); };
  try {
    if (address.startsWith('https:')) await context.grantPermissions(['clipboard-read', 'clipboard-write']);
    await context.route((url) => BASEMAPS.includes(url.hostname), (route) =>
      route.fulfill({contentType: 'image/png', body: GREY, headers: {'Access-Control-Allow-Origin': '*'}}));
    const page = await context.newPage();
    page.on('console', (m) => m.type() === 'error' && note(`console: ${m.text()}`, m.location().url));
    page.on('pageerror', (error) => note(`uncaught: ${error.message}`));
    page.on('response', (answer) => answer.status() >= 400 && note(`${answer.status()} ${answer.url()}`, answer.url()));
    const answer = await page.goto(address, {waitUntil: 'load'});
    must(!answer || answer.ok(), `the page answers ${answer?.status()}`);
    stayed(address, page.url());
    await use(page);
    must(!problems.length, 'the page had problems');
  } catch (error) {
    throw new Error([`${address} on a ${screen}: ${error.message.split('\n')[0]}`, ...problems.slice(0, 5)].join('\n    '), {cause: error});
  } finally {
    await context.close();
  }
}

/** Wait for this layer, drawn, and for a number that describes what is on screen. */
const settled = (page, layer) => page.waitForFunction((wanted) => {
  const now = window.sensisat;
  return now?.state.layer === wanted && now.layer?.get('ready') && now.state.scope && !now.map.getLoadingOrNotReady();
}, layer);
const readout = (page) => page.locator('#readout').innerText();
/** Only on a developer's computer without data of its own, the map says that it shows the published layers. */
const PUBLISHED = Object.keys(LANGUAGES).map((language) => textsOf(language).problems.published);
const message = async (page) => {
  const said = (await page.locator('#map-message [role=status]').textContent()).trim();
  const here = /^http:\/\/(localhost|127\.0\.0\.1)[:/]/.test(page.url());
  must(!said || (here && PUBLISHED.includes(said)), `the map says "${said}"`);
};

/** Close enough, the map counts what is in view, and until then shows the number of the whole island. */
async function countedOnScreen(page, layer) {
  await settled(page, layer);
  await page.waitForFunction(() => window.sensisat.state.scope?.regime === 'near');
  await message(page);
}

/** The files that the address serves are the ones in this folder, to the byte, and sent as `_headers` says. */
async function sameFiles(base, folder) {
  const names = readdirSync(folder, {recursive: true, withFileTypes: true})
    .filter((entry) => entry.isFile() && entry.name !== '_headers')
    .map((entry) => `${entry.parentPath}/${entry.name}`.slice(folder.length + 1));
  must(names.includes('index.html'), `${folder} holds no site: run scripts/publish.py first`);
  // Nobody can ask for that file. A build that changed nothing else would look like the one before.
  if (existsSync(`${folder}/_headers`)) {
    const {headers} = await ask(base);
    // The rule for every page, "/*", ends where the next address starts.
    const [, rule = ''] = readFileSync(`${folder}/_headers`, 'utf8').split(/^\/\*[ \t]*$/m);
    const wanted = new Headers([...rule.split(/^[^\s#]/m)[0].matchAll(/^[ \t]+([\w-]+): (.+)$/gm)].map(([, name, value]) => [name, value]));
    // Also those that the file does not name: one that was taken out must be gone.
    for (const name of new Set([...wanted.keys(), ...SECURITY])) {
      must(headers.get(name) === wanted.get(name), `the ${name} of the page is not the one in ${folder}/_headers`);
    }
  }
  for (const name of names) {
    const answer = await ask(new URL(name, base));
    must(answer.ok, `${name} answers ${answer.status}`);
    must(Buffer.from(await answer.arrayBuffer()).equals(readFileSync(`${folder}/${name}`)), `${name} is not the file in ${folder}`);
  }
}

async function readingPage(page, name, {version, picture}) {
  must((await page.locator('h1').first().innerText()).trim(), 'the page has no title');
  const missing = await page.$$eval('img', (pictures, wait) => Promise.all(pictures.map(async (one) => {
    one.loading = 'eager';                      // those far down the page wait for the reader
    const late = new Promise((done) => { setTimeout(done, wait, one.src); });
    return Promise.race([one.decode().then(() => null, () => one.src), late]);
  })), picture);
  must(!missing.some(Boolean), `pictures that do not load: ${missing.filter(Boolean)}`);
  if (name.includes('about')) {
    must(await page.locator(`a[href="${DATA}/versions/${version}/catalog.json"]`).count(), `the page does not lead to data version ${version}`);
  }
}

async function sevenLayers(page, language, {statistics, version}) {
  const all = textsOf(language).where.all(Object.keys(Object.values(statistics)[0]).length);
  await page.waitForFunction(() => window.sensisat?.state.version);
  const shown = await page.evaluate(() => window.sensisat.state.version);
  must(shown === version, `the map shows data version ${shown}, and this checkout has ${version}`);
  const layers = await page.$$eval('#layer option', (options) => options.map(({value}) => value));
  must(layers.toSorted().join() === Object.keys(statistics).toSorted().join(), `the map offers the layers ${layers}`);
  const here = trying;
  for (const layer of layers) {
    trying = `${here}, layer ${layer}`;
    await page.selectOption('#layer', layer);
    await settled(page, layer);
    await page.waitForFunction((label) => window.sensisat.state.scope?.label === label, all);
    await message(page);
    const said = await readout(page);
    const state = await page.evaluate(() => ({year: window.sensisat.state.year, period: window.sensisat.state.period}));
    for (const wanted of published(statistics[layer], state, language)) {
      must(states(said, wanted), `${layer} says "${said.replaceAll('\n', ' ')}", and the statistics "${wanted}"`);
    }
  }
}

/** One island, near enough for the map to count it in the file: the file holds what the statistics say. */
async function countedIsland(page, {name, layer}, statistics) {
  await countedOnScreen(page, layer);
  const counted = await page.evaluate(() => window.sensisat.state.scope.stats.extent_by_year);
  const newest = (series) => series[Math.max(...Object.keys(series).map(Number))];
  const here = newest(counted), wanted = newest(statistics[layer][name].properties.extent_by_year);
  must(Math.abs(here - wanted) < CLOSE, `${name} has ${here} km² in the map file of ${layer}, and ${wanted} in the statistics`);
}

/** A link to a town and a year, copied and opened again in the other language. */
async function linkToAView(page, base, visitAgain) {
  await countedOnScreen(page, 'buildings-dated');
  must((await page.locator('#year-out').innerText()).trim() === '1990', 'the link does not open the year 1990');
  const km2 = (await page.locator('#readout .big').innerText()), hash = new URL(page.url()).hash;
  if (base.startsWith('https:')) {
    await page.locator('#copy-link').click();
    await page.waitForFunction((said) => document.querySelector('#copy-note').textContent === said, textsOf('en').link.copied);
    const copied = await page.evaluate(() => navigator.clipboard.readText());
    must(copied === `${pageAddress(new URL(base), 'https://sensisat.org/')}${hash}`, `the copied link is ${copied}`);
  }
  await visitAgain(`${base}es/${hash}`, async (spanish) => {
    await countedOnScreen(spanish, 'buildings-dated');
    const there = await spanish.locator('#readout .big').innerText();
    must(there.replace(',', '.') === km2, `the same link says ${km2} in English and ${there} in Spanish`);
  });
}

const TOWN = '#layer=buildings-dated&year=1990&lat=28.1235&lon=-15.4363&zoom=13.5&basemap=pnoa';
/** The smallest island, alone in view on the laptop: any other is too large for the map to count
 *  whole. The view ends in the sea just south of it, before the first houses of Lanzarote. */
const ISLAND = {name: 'La Graciosa', layer: 'buildings-dated', view: '&lat=29.29&lon=-13.51&zoom=13'};

async function once(browser, base, {files, statistics, version, island, picture}) {
  if (files !== undefined) await sameFiles(base, files);
  for (const name of PAGES) await visit(browser, base + name, 'laptop', (page) => readingPage(page, name, {version, picture}));
  if (base.startsWith('https:')) {
    const answer = await ask(`${DATA}/versions/${version}/catalog.json`, 'HEAD');
    must(answer.ok, `data version ${version} is not online: its catalogue answers ${answer.status}`);
  }
  for (const screen of Object.keys(SCREENS)) {
    for (const [language, folder] of Object.entries(LANGUAGES)) {
      await visit(browser, base + folder, screen, (page) => sevenLayers(page, language, {statistics, version}));
    }
    await visit(browser, base + TOWN, screen, (page) =>
      linkToAView(page, base, (address, use) => visit(browser, address, screen, use)));
  }
  if (island) {
    await visit(browser, `${base}#layer=${island.layer}${island.view}`, 'laptop', (page) => countedIsland(page, island, statistics));
  }
}

/** One try, in a browser of its own, which ends after `limit` whatever still has no answer. */
async function oneTry(base, what, limit) {
  // The map is drawn with WebGL, in software here: a CI machine has no graphics card.
  const browser = await chromium.launch({args: ['--use-angle=swiftshader', '--enable-unsafe-swiftshader']});
  let timer;
  trying = '';
  const late = new Promise((done, fail) => {
    timer = setTimeout(() => fail(new Error(`not ended after ${limit / 1000} seconds, at ${trying || 'the files'}`)), limit);
  });
  try {
    const all = once(browser, base, what);
    all.catch(() => {});                        // it fails when the browser closes, after `late` has spoken
    await Promise.race([all, late]);
  } finally {
    clearTimeout(timer);
    await browser.close();
  }
}

/**
 * Is everything right at this address? Tries again until it is, for so many `minutes`, and the last
 * try can end `limit` after that. The rest is for the tests of this file: other statistics, no island to count in the invented
 * map files, and what to do between two tries.
 */
export async function checkSite(address, {files, minutes = 5, statistics = ours('layers.json'), version = ours('version.json').version,
                                          island = ISLAND, say = console.log, picture = PICTURE, limit = TRY,
                                          pause = () => new Promise((done) => { setTimeout(done, 15_000); })} = {}) {
  const base = address.replace(/\/*$/, '/'), end = Date.now() + minutes * 60_000;
  for (;;) {
    try {
      await oneTry(base, {files: files?.replace(/\/*$/, ''), statistics, version, island, picture}, limit);
      say(`ALL RIGHT: ${base}, data version ${version}`);
      return true;
    } catch (error) {
      say(`${new Date().toISOString().slice(11, 19)} ${error.message}`);
      if (Date.now() >= end) { say(`WRONG: ${base}`); return false; }
      await pause();
    }
  }
}

// Started by itself, also through a link to it: a check that does nothing would read as one that passed.
if (process.argv[1] && import.meta.url === pathToFileURL(realpathSync(process.argv[1])).href) {
  const {values, positionals} = parseArgs({allowPositionals: true, options: {files: {type: 'string'}, minutes: {type: 'string', default: '5'}}});
  const [address] = positionals, minutes = Number(values.minutes || NaN);
  // Nothing is assumed: a script whose variable is empty must not try another site, or less of it.
  if (positionals.length !== 1 || !/^(https:\/\/\w|http:\/\/(localhost|127\.0\.0\.1)([:/]|$))/.test(address) || values.files === '' || !(minutes >= 0)) {
    console.error('npm run check:site -- <address> [--files <folder>] [--minutes <number>]');
    process.exit(2);
  }
  process.exit(await checkSite(address, {files: values.files, minutes}) ? 0 : 1);
}

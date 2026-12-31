/**
 * The site as a visitor gets it, on this machine only, for the browser tests.
 *
 * The pages, the styles and the bundle are the real ones, with the security headers of
 * `_headers`. The data is made here, because the rasters are not in git: the statistics
 * are the published ones, which are (data/processed/statistics/layers.json), so the
 * numbers on screen are as long as the real ones. The rasters are small invented files.
 *
 * Nothing leaves the machine. A request to IGN, whose maps are the background, is answered
 * here with a plain grey picture; any other request to another machine is refused, and
 * written down in `problems`, which every test must find empty.
 */
import http from 'node:http';
import {execFileSync} from 'node:child_process';
import {existsSync, readFileSync} from 'node:fs';
import {extname} from 'node:path';
import {fileURLToPath} from 'node:url';
import * as playwright from 'playwright-core';
import {writeArrayBuffer} from 'geotiff';
import {textsOf} from '../text.js';
import * as coverage from './coverage.mjs';
import {BASEMAPS, GREY} from './check-site.mjs';

const viewer = new URL('../', import.meta.url);
const read = (url) => readFileSync(fileURLToPath(url));
const statistics = JSON.parse(read(new URL('../../data/processed/statistics/layers.json', import.meta.url)));

/* ------------------------------------------------------------- the made-up data */

/** Roughly where each island is: [west, south, east, north]. */
const ISLANDS = {
  'El Hierro': [-18.2, 27.6, -17.85, 27.9], 'La Palma': [-18.05, 28.4, -17.7, 28.9],
  'La Gomera': [-17.4, 27.99, -17.05, 28.25], 'Tenerife': [-16.95, 27.95, -16.05, 28.65],
  'Gran Canaria': [-15.9, 27.68, -15.3, 28.25], 'Fuerteventura': [-14.6, 27.99, -13.75, 28.8],
  'Lanzarote': [-13.95, 28.8, -13.35, 29.3], 'La Graciosa': [-13.55, 29.2, -13.42, 29.32],
};
const WEST = -18.5, NORTH = 29.6, WIDTH_DEG = 5.3, HEIGHT_DEG = 2.1;

/** A GeoTIFF of the archipelago: `value` inside the boxes above and 0, the sea, outside. */
function raster({pixel, bands, value}) {
  const width = Math.round(WIDTH_DEG / pixel), height = Math.round(HEIGHT_DEG / pixel);
  const values = new Uint8Array(width * height * bands);
  for (const [west, south, east, north] of Object.values(ISLANDS)) {
    const left = Math.round((west - WEST) / pixel), right = Math.round((east - WEST) / pixel);
    for (let y = Math.round((NORTH - north) / pixel); y < Math.round((NORTH - south) / pixel); y++) {
      values.fill(value, (y * width + left) * bands, (y * width + right) * bands);
    }
  }
  return Buffer.from(writeArrayBuffer(values, {
    width, height, SamplesPerPixel: bands, BitsPerSample: Array(bands).fill(8), SampleFormat: Array(bands).fill(1),
    ModelPixelScale: [pixel, pixel, 0], ModelTiepoint: [0, 0, 0, WEST, NORTH, 0],
    GTModelTypeGeoKey: 2, GeographicTypeGeoKey: 4326, GeogCitationGeoKey: 'WGS 84',
  }));
}

const files = new Map();
const layers = {};
for (const [id, islands] of Object.entries(statistics)) {
  const one = islands['Gran Canaria'].properties;
  const bands = one.periods?.length ?? (id === 'density-trend' ? one.epochs.length : 1);
  // Fine enough for the "zoomed out" warning, which is long, to be on screen as it is on
  // the site, for the first layer on a large screen too, and not on a phone that shows three
  // islands; coarser for the layers with many bands, which would be large files. Not under 256
  // rows, though: such a file is read whole when it opens, and the real ones come in pieces.
  const pixel = bands > 1 ? 0.008 : id === 'buildings-dated' ? 0.00078 : 0.0015;
  files.set(`/data/${id}.tif`, raster({pixel, bands, value: 1}));
  layers[id] = {
    title: id, asset: `${id}.tif`, stats: one,
    islands: Object.fromEntries(Object.entries(ISLANDS)
      .map(([name, bbox]) => [name, {bbox, stats: islands[name].properties}])),
  };
}
// The ground a pixel covers. Its size also sets how wide a view is still counted (budgetBlock
// in count.js): with half a pixel of the site, a town is, and three islands together are not.
/** Give the data a version. It is not the one of this checkout unless a test says so, to see whose name the map shows. */
export const publishAs = (version) => files.set('/data/index.json', Buffer.from(JSON.stringify({
  version, layers, ground_area: {lat0: 27.5, step: 2.1, pixel_deg: 180 / 4007501.6686, values: [22.1, 21.7]},
})));
publishAs('2000-01-02');

/** The km² of one layer that the map must show: every island's last total up to `key`. */
export function publishedTotal(id, series, key) {
  return Object.values(statistics[id]).reduce((sum, {properties}) => {
    const reached = Object.keys(properties[series]).map(Number).filter((k) => k <= key);
    return sum + (reached.length ? properties[series][Math.max(...reached)] : 0);
  }, 0);
}

/* -------------------------------------------------------------------- the server */

const TYPES = {'.html': 'text/html; charset=utf-8', '.js': 'text/javascript', '.css': 'text/css',
               '.json': 'application/json', '.svg': 'image/svg+xml', '.png': 'image/png',
               '.jpg': 'image/jpeg', '.ico': 'image/x-icon', '.tif': 'image/tiff'};
const policy = read(new URL('_headers', viewer)).toString().match(/^\s+Content-Security-Policy: (.+)$/m)[1];
/** What every file is sent with, on the site and here, an older copy of it too. */
const headersFor = (path) => ({'Content-Type': TYPES[extname(path)], 'Content-Security-Policy': policy});

function find(path) {
  if (files.has(path)) return files.get(path);
  // OpenLayers' own stylesheet, copied beside the page by `npm run build`.
  const url = path === '/ol.css' ? new URL('node_modules/ol/ol.css', viewer) : new URL('.' + path, viewer);
  return url.href.startsWith(viewer.href) && existsSync(url) ? read(url) : null;
}

/**
 * For the pages opened with `cached`: what the server does with a request for the data, 'hold' to
 * leave it without an answer, and which it was asked for. A test sets `rule`.
 */
export const wire = {on: false, asked: [], rule: () => 'pass'};

const server = http.createServer((request, response) => {
  const {pathname} = new URL(request.url, 'http://127.0.0.1');
  const path = pathname.endsWith('/') ? `${pathname}index.html` : pathname;
  // Without interception this server plays IGN too, whose address is taken out of the script.
  if (wire.on && /^\/wmt?s/.test(path)) { response.writeHead(200, {'Content-Type': 'image/png'}).end(GREY); return; }
  const found = find(path);
  const body = wire.on && path === '/app.bundle.js' ? Buffer.from(String(found).replaceAll('https://www.ign.es/', '/')) : found;
  if (!body) { response.writeHead(404).end(); return; }
  const headers = {...headersFor(path), 'Accept-Ranges': 'bytes'};
  if (wire.on) {
    // Nothing is intercepted then, so the policy keeps the page on this machine.
    headers['Content-Security-Policy'] = policy.replaceAll(/ https:[^ ;]+/g, '');
    if (path.startsWith('/data/')) {
      Object.assign(headers, {'Cache-Control': 'public, max-age=3600', ETag: '"1"'});
      const one = {path, range: request.headers.range, open: true};
      wire.asked.push(one);
      response.on('close', () => { one.open = false; });
      if (wire.rule(one) === 'hold') return;
    }
  }
  // Rasters are read in pieces: the browser names the bytes it wants.
  const range = /^bytes=(\d+)-(\d*)$/.exec(request.headers.range ?? '');
  if (!range) { response.writeHead(200, {...headers, 'Content-Length': body.length}).end(body); return; }
  const from = Number(range[1]), to = Math.min(range[2] ? Number(range[2]) : Infinity, body.length - 1);
  response.writeHead(206, {...headers, 'Content-Range': `bytes ${from}-${to}/${body.length}`, 'Content-Length': to - from + 1})
    .end(body.subarray(from, to + 1));
});

/* ------------------------------------------------------------------- the browser */

/** CI runs Chromium. The others, for a check by hand: `SENSISAT_BROWSER=webkit npm run test:browser`. */
export const ENGINE = process.env.SENSISAT_BROWSER || 'chromium';

/** The last commit whose page had no fold and one order for every screen (before issue #84). */
const BEFORE = 'ea2f64a';

let browser, origin;
/** Where the site of this file is, for a test that opens it in another way. */
export const address = () => origin;

export async function start() {
  if (!existsSync(new URL('app.bundle.js', viewer))) {
    throw new Error('viewer/app.bundle.js is missing: run `npm run test:browser`, which builds it first');
  }
  await new Promise((done) => server.listen(0, '127.0.0.1', done));
  origin = `http://127.0.0.1:${server.address().port}`;
  if (ENGINE !== 'chromium') { browser = await playwright[ENGINE].launch(); return; }
  browser = await playwright.chromium.launch({args: [
    // The map is drawn with WebGL, in software here: a CI machine has no graphics card.
    '--use-angle=swiftshader', '--enable-unsafe-swiftshader',
    // Below the interception in open(): no name of another machine can be looked up at all.
    '--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1',
  ]});
}

export async function stop() {
  await browser?.close();
  server.closeAllConnections();
  await new Promise((done) => server.close(done));
}

/**
 * What a page without its data is right to do: ask for the two lists of the data, in the places
 * where they can be, and say in the console that there is none. Each message whole, as the
 * browsers write it: of the last one, Firefox says only "Error".
 */
const LIST = String.raw`(http://127\.0\.0\.1:\d+/data(/processed)?|https://data\.sensisat\.org/versions/[\d-]+)/(index|catalog)\.json`;
const NO_DATA = [
  String.raw`a request to another machine: ${LIST}`,
  String.raw`console: Failed to load resource: net::ERR_FAILED \(${LIST}\)`,
  String.raw`console: \[JavaScript Error: "Cross-Origin Request Blocked: [^"]* at ${LIST}\. \(Reason: [^"]*"\] \(\)`,
  String.raw`console: Error(: (no catalogue found in|no se encontró ningún catálogo en) [^]*)? \(http://127\.0\.0\.1:\d+/app\.bundle\.js\)`,
].map((message) => new RegExp(`^${message}$`));

/**
 * Open a page on a screen, hand it to `use`, and then require that nothing went wrong on it:
 * no error in the console, and no request to another machine.
 *
 * `without` takes something away from the visitor: 'script', the 'data', a CSS unit, 'dvh',
 * the selector 'focus-visible', 'WebGL', the functions that no 'browser of 2020' has, or
 * the 'chart' from index.html, as in a copy older than the script.
 * Without the data some problems must come, and only those are not counted: NO_DATA.
 * `wide` gives the page the widest letters a visitor can have. The font is the system's own, and
 * that of Linux and of many phones is wider than a Mac's: more lines, less room. DejaVu Sans is
 * Linux's; Verdana has the same widths, and every Mac has it.
 *
 * `prepare` is given the page before it loads, to block its files for example, and `expected`
 * the problems that then must not count: patterns for the whole message.
 *
 * With `cached` nothing is intercepted, because that switches the browser's cache off: `wire`
 * answers for the data, and there is no basemap.
 *
 * `until` is the event that ends the wait for the page, as in Playwright's `page.goto`.
 *
 * `old` names files to serve as they were at BEFORE, for a visitor who loads the page during
 * a release and gets a part of each.
 */
export async function open(path, {width, height, touch = false, wide = false, without, old = [], prepare, expected = [], cached = false,
                                  until = 'load'}, use) {
  const context = await browser.newContext({viewport: {width, height}, hasTouch: touch,
    ...(touch && ENGINE !== 'firefox' && {isMobile: true}), javaScriptEnabled: without !== 'script'});
  context.setDefaultTimeout(10_000);
  const problems = [];
  const known = without === 'data' ? NO_DATA : expected;
  const note = (problem) => { if (!known.some((pattern) => pattern.test(problem))) problems.push(problem); };
  const listed = () => problems.map((problem) => `\n  ${problem}`).join('');
  try {
    wire.on = cached;
    if (!cached) await context.route((url) => url.origin !== origin, (route) => {
      const url = new URL(route.request().url());
      if (['data:', 'blob:'].includes(url.protocol)) return route.continue();
      if (BASEMAPS.includes(url.hostname)) {
        return route.fulfill({contentType: 'image/png', body: GREY, headers: {'Access-Control-Allow-Origin': '*'}});
      }
      note(`a request to another machine: ${url}`);
      return route.abort();
    });
    if (without === 'data') await context.route(/\/data\//, (route) => route.abort());
    if (without === 'chart') {
      await context.route((url) => url.pathname === '/', async (route) => {
        const response = await route.fetch(), page = await response.text();
        const older = page.replace(/<section id="growth"[\s\S]*?<\/section>/, '');
        if (older === page) throw new Error('index.html has no chart to take away');
        await route.fulfill({response, body: older});
      });
    }
    if (without === 'browser of 2020') {
      // iPhones before iOS 15.4 have neither. One use of them, and the page says "Loading…" for ever.
      await context.addInitScript(() => {
        delete Object.hasOwn;
        for (const list of [Array, String, Object.getPrototypeOf(Int8Array)]) delete list.prototype.at;
      });
    }
    if (without === 'WebGL') {
      await context.addInitScript(() => {
        const {getContext} = HTMLCanvasElement.prototype;
        HTMLCanvasElement.prototype.getContext = function (kind, ...options) {
          // By every name it has: Safari's engine knows it as "webkit-3d" too.
          return /webgl|3d/.test(kind) ? null : getContext.call(this, kind, ...options);
        };
      });
    }
    if (without === 'focus-visible') {
      await context.addInitScript(() => {
        const {matches} = Element.prototype, {supports} = CSS;
        Element.prototype.matches = function (selector) {
          if (selector.includes(':focus-visible')) throw new SyntaxError(`${selector} is not a valid selector`);
          return matches.call(this, selector);
        };
        CSS.supports = (...asked) => !asked[0].includes(':focus-visible') && supports.call(CSS, ...asked);
      });
    }
    if (wide) {
      await context.route((url) => ['/style.css', '/about.css'].includes(url.pathname), async (route) => {
        const response = await route.fetch();
        await route.fulfill({response, body: `${await response.text()}\nbody { font-family: Verdana, "DejaVu Sans"; }`});
      });
    }
    if (without === 'dvh') {
      await context.route('**/style.css', async (route) => {
        const response = await route.fetch();
        await route.fulfill({response, body: (await response.text()).replaceAll('dvh', 'unknown')});
      });
    }
    for (const name of old) {
      const body = execFileSync('git', ['show', `${BEFORE}:viewer/${name}`], {cwd: fileURLToPath(viewer)});
      await context.route(name === 'index.html' ? `${origin}/` : `${origin}/${name}`,
                          (route) => route.fulfill({headers: headersFor(name), body}));
    }
    const page = await context.newPage();
    await coverage.start(page, path, {width, height, touch, wide, cached});
    page.on('console', (m) => { if (m.type() === 'error') note(`console: ${m.text()} (${m.location().url})`); });
    page.on('pageerror', (error) => note(`uncaught: ${error.message}`));
    await prepare?.(page);
    await page.goto(origin + path, {waitUntil: until});
    await use(page);
    await coverage.stop(page);
  } catch (error) {
    // What the page said is usually the cause, and the failure only what followed from it.
    if (!problems.length) throw error;
    throw new Error(`${error.message}\nThe page had problems:${listed()}`, {cause: error});
  } finally {
    await context.close();
  }
  if (problems.length) throw new Error(`the page had problems:${listed()}`);
}

/** The map page, once its first layer is drawn and its number has settled. In English, or in the
 *  `language` that the screen names. */
export const openMap = ({language = 'en', ...screen}, use) => open(language === 'en' ? '/' : `/${language}/`, screen, async (page) => {
  await drawn(page, 'buildings-dated');
  // The number first describes the view the map starts from, which holds only some of the
  // islands, and is measured again when the map has moved to show them all.
  await page.waitForFunction((all) => window.sensisat.state.scope?.label === all,
                             textsOf(language).where.all(Object.keys(ISLANDS).length));
  await use(page);
});

/** Wait until the map has drawn this layer. */
export const drawn = (page, id) => page.waitForFunction((wanted) => {
  const map = window.sensisat;
  return map?.state.layer === wanted && map.layer?.get('ready') && !map.map.getView().getAnimating();
}, id).catch(async (error) => {
  const said = await page.locator('#status').textContent({timeout: 1000}).catch(() => '(no status line)');
  throw new Error(`the map has not drawn ${id}, and its status line says "${said}"`, {cause: error});
});

// Each layer, and each step of the GHSL slider, draws on a new canvas and gives the one before back at
// once. Safari's engine goes on counting those for a while, and says so in the console from the
// sixteenth on.
export const CANVASES = [/^console: There are too many active WebGL contexts on this page, the oldest context will be lost\. \([^)]*\)$/,
                  /^console: WebGL: INVALID_OPERATION: loseContext: context already lost \([^)]*\)$/];

/**
 * Which code of the map the browser tests ran, for `npm run coverage`.
 *
 * Chromium keeps a record, for a page, of the parts of app.bundle.js that ran. start() asks
 * for it, stop() writes it to `coverage-browser/`, and pages() gives it to
 * monocart-coverage-reports (mcr.config.mjs), which turns places in the bundle into lines of
 * app.js and the other modules with the bundle's source map, and adds what `node --test` ran.
 *
 * The bundle is the one the site ships, byte for byte: `npm run build` writes the map to a file
 * of its own, and nothing in the bundle mentions it.
 */
import {existsSync, mkdirSync, readFileSync, readdirSync, rmSync, writeFileSync} from 'node:fs';
import {fileURLToPath} from 'node:url';

const viewer = new URL('../', import.meta.url), folder = 'coverage-browser/';
const read = (url) => readFileSync(fileURLToPath(url), 'utf8');
const BUILT = ['app.bundle.js', 'app.bundle.js.map'];

/**
 * Forget the last run and record this one. Returns how to say that it is whole: only then does it
 * count. Only Chromium has such a record: a run in WebKit or Firefox, by hand, leaves the last one.
 * So does one file of tests started on its own.
 */
export function newRun(home = viewer) {
  if ((process.env.SENSISAT_BROWSER || 'chromium') !== 'chromium') return () => {};
  process.env.SENSISAT_RECORDS = '1';       // for the tests, which run in processes of their own
  const built = BUILT.map((name) => [name, read(new URL(name, home))]);
  rmSync(new URL(folder, home), {recursive: true, force: true});
  mkdirSync(new URL(folder, home));
  return () => { for (const [name, text] of built) writeFileSync(new URL(folder + name, home), text); };
}

const records = process.env.SENSISAT_RECORDS === '1';

/**
 * Only the pages in English on the usual large screen are recorded, about one in five. Recording is
 * slow, and the same test on another screen or in Spanish runs the same code: with every page
 * recorded, the tests took half as long again and 8 lines more of 1,999 counted (issue #107). A line
 * that only a phone runs is therefore not counted, although it is tested.
 *
 * A `cached` page gets a bundle without IGN's address (site.mjs), where every place is another one.
 */
const counts = (path, {width, height, touch, wide, cached}) => width === 1280 && height === 800 && !touch && !wide && !cached
  && !path.startsWith('/es/');

/**
 * Asked of Chromium itself, and not with Playwright's `page.coverage`: that one counts how often
 * each part ran, which costs twice the time, and it cannot open a page without JavaScript.
 */
export async function start(page, path, screen) {
  if (!records || !counts(path, screen)) return;
  const profiler = await page.context().newCDPSession(page);
  await profiler.send('Profiler.enable');
  await profiler.send('Profiler.startPreciseCoverage', {callCount: false, detailed: true});
  profilers.set(page, profiler);
}
const profilers = new WeakMap();

let written = 0;
export async function stop(page) {
  if (!profilers.has(page)) return;
  const {result} = await profilers.get(page).send('Profiler.takePreciseCoverage');
  const ran = result.filter(({url}) => url.endsWith('/app.bundle.js'));
  written += 1;
  // Each file of tests is a process of its own, so its number is in the name.
  writeFileSync(new URL(`${folder}${process.pid}-${written}.json`, viewer), JSON.stringify(ran.map(({functions}) => functions)));
}

/** What every page of the last run ran, in the form monocart-coverage-reports reads. */
export function* pages(home = viewer) {
  const of = (name) => new URL(folder + name, home);
  const again = 'Run `npm run test:browser` first, whole and in Chromium.';
  if (!BUILT.every((name) => existsSync(of(name)))) {
    throw new Error(`there is no record of browser tests that all passed. ${again}`);
  }
  const [source, sourceMap] = [read(of(BUILT[0])), JSON.parse(read(of(BUILT[1])))];
  // The lines would be those of another file, and the tests of Node and of the browser would not add up.
  const changed = sourceMap.sources.filter((path, i) => !path.startsWith('node_modules/') && !path.startsWith('(')
    && (!existsSync(new URL(path, home)) || read(new URL(path, home)) !== sourceMap.sourcesContent[i]));
  if (changed.length) throw new Error(`changed since the browser tests ran: ${changed.join(', ')}. ${again}`);
  const url = new URL(BUILT[0], home).href;
  let any = false;
  for (const name of readdirSync(of('.'))) {
    if (!/^\d+-\d+\.json$/.test(name)) continue;
    for (const functions of JSON.parse(read(of(name)))) {
      // The first range is the whole script. When a page has gone on to another one, Chromium has
      // forgotten it and keeps a few functions at most: all the rest would pass for code that ran.
      const [{ranges: [{startOffset, endOffset}]}] = functions;
      if (startOffset !== 0) continue;
      any = true;
      // Another length is another script, with other places in it.
      if (endOffset !== source.length) throw new Error(`${name} is the record of another bundle, of ${endOffset} characters and not ${source.length}`);
      yield {url, source, sourceMap, functions};
    }
  }
  if (!any) throw new Error(`the browser tests left no record of what ran. ${again}`);
}

const DIGITS = 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/';

/**
 * A source map that says of every character that it is where it is.
 *
 * Node runs the modules as they are, so what it ran comes without a source map. The report then
 * believes a part that no page ran, and that the tests of Node did run, to be code that nobody ran:
 * of two records it takes "ran" from the second only for places which that one's map mentions.
 */
export function identity(name, text) {
  let back = 0;      // how far the last line went: each position is written as a step from the one before
  const mappings = text.split('\n').map((line, i) => {
    let step = '', rest = back ? back * 2 + 1 : 0;
    do { step += DIGITS[(rest & 31) | (rest > 31 ? 32 : 0)]; rest >>>= 5; } while (rest);
    back = Math.max(line.length - 1, 0);
    return `AA${i ? 'C' : 'A'}${step}${',CAAC'.repeat(back)}`;
  });
  return {version: 3, sources: [name], sourcesContent: [text], names: [], mappings: mappings.join(';')};
}

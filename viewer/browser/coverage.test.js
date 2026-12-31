/** The figure for the map adds what the browser ran to what Node ran, of the same code only. */
import test from 'node:test';
import assert from 'node:assert/strict';
import {mkdtempSync, rmSync, writeFileSync} from 'node:fs';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {pathToFileURL} from 'node:url';
import {MCR} from 'monocart-coverage-reports';
import {identity, newRun, pages} from './coverage.mjs';

const MODULE = `export function sign(n) {
  if (n < 0) return 'minus';
  if (n > 0) return 'plus';
  return 'zero';
}
`;

/** A folder with one module, its bundle, and the record of one page: `{home, page}`. */
function site(t) {
  const path = mkdtempSync(join(tmpdir(), 'coverage-'));
  t.after(() => rmSync(path, {recursive: true}));
  const write = (name, text) => writeFileSync(join(path, name), text);
  write('sign.js', MODULE);
  write('app.bundle.js', MODULE);         // a bundle that changes nothing, so that places are easy to name
  write('app.bundle.js.map', JSON.stringify(identity('sign.js', MODULE)));
  return {path, write, home: pathToFileURL(`${path}/`)};
}
/** V8's record of sign(): the function ran, and these pieces of its text did not. */
const ran = (...not) => [{functionName: '', isBlockCoverage: true, ranges: [{startOffset: 0, endOffset: MODULE.length, count: 1}]}, {functionName: 'sign', isBlockCoverage: true, ranges: [
  {startOffset: MODULE.indexOf('function'), endOffset: MODULE.lastIndexOf('}') + 1, count: 1},
  ...not.map((text) => ({startOffset: MODULE.indexOf(text), endOffset: MODULE.indexOf(text) + text.length, count: 0})),
]}];
const MINUS = "return 'minus';", PLUS = "return 'plus';";

async function linesNotRun({path, home}, inNode) {
  const report = MCR({outputDir: join(path, 'out'), logging: 'off', reports: ['v8-json'],
    onEntry: (entry) => { entry.sourceMap ??= identity('sign.js', entry.source); }});
  for (const page of pages(home)) await report.add([page]);
  if (inNode) await report.add([{url: new URL('sign.js', home).href, source: MODULE, functions: inNode}]);
  const {files} = await report.generate();
  assert.deepEqual(files.map(({sourcePath}) => sourcePath.split('/').pop()), ['sign.js']);
  return Object.entries(files[0].data.lines).filter(([, hits]) => typeof hits === 'string' || hits === 0).map(([line]) => Number(line));
}

test('a line counts when the browser or Node ran it, and only then', async (t) => {
  const here = site(t), whole = newRun(here.home);
  here.write('coverage-browser/1-1.json', JSON.stringify([ran(MINUS, PLUS)]));
  whole();
  assert.deepEqual(await linesNotRun(here), [2, 3]);
  assert.deepEqual(await linesNotRun(here, ran(MINUS)), [2]);
  assert.deepEqual(await linesNotRun(here, ran()), []);
});

test('what two pages ran is added up', async (t) => {
  const here = site(t), whole = newRun(here.home);
  here.write('coverage-browser/1-1.json', JSON.stringify([ran(MINUS)]));
  here.write('coverage-browser/2-1.json', JSON.stringify([ran(PLUS)]));
  whole();
  assert.deepEqual(await linesNotRun(here), []);
});

test('what is left of a page that went on to another one is not a record', (t) => {
  const here = site(t), whole = newRun(here.home), [, sign] = ran();
  here.write('coverage-browser/1-1.json', JSON.stringify([ran(MINUS)]));
  here.write('coverage-browser/2-1.json', JSON.stringify([[sign], ran(PLUS)]));
  whole();
  assert.deepEqual([...pages(here.home)].map(({functions}) => functions), [ran(MINUS), ran(PLUS)]);
});

test('no figure without a whole run of the browser tests on this very code', (t) => {
  const here = site(t), all = () => [...pages(here.home)];
  assert.throws(all, /no record of browser tests that all passed/);
  const whole = newRun(here.home);
  here.write('coverage-browser/1-1.json', JSON.stringify([ran()]));
  assert.throws(all, /no record of browser tests that all passed/, 'a run that did not finish, or failed');
  whole();
  assert.equal(all().length, 1);
  here.write('sign.js', `${MODULE}// changed\n`);
  assert.throws(all, /changed since the browser tests ran: sign\.js/);
  here.write('sign.js', MODULE);
  here.write('coverage-browser/1-2.json', JSON.stringify([[{ranges: [{startOffset: 0, endOffset: MODULE.length - 1, count: 1}]}]]));
  assert.throws(all, /1-2\.json is the record of another bundle/);
  newRun(here.home)();
  assert.throws(all, /left no record/, 'a new run forgets the one before');
});

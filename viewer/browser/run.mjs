/**
 * Run the browser tests: `npm run test:browser`, which builds the bundle first.
 *
 * `node --test` succeeds when a test is skipped, and when there is no test at all: it counts
 * the file itself as one that passed. Here both fail the run: a check that did not run is not
 * a check that passed (CLAUDE.md #11).
 */
import {run} from 'node:test';
import {spec} from 'node:test/reporters';
import {fileURLToPath} from 'node:url';
import {newRun} from './coverage.mjs';

/** How many tests there are. Raise it with every new one; lower it only on purpose. */
const AT_LEAST = 608;

const countsForCoverage = newRun();
const seen = {passed: 0, failed: 0, 'not run': []};
const files = ['layout', 'chart', 'failures', 'links', 'release', 'label'].map((name) => fileURLToPath(new URL(`${name}.browser.js`, import.meta.url)));
// Three files at a time, the longest first, each with a browser and a server of its own. The whole
// takes at least as long as its longest file, so split one that grows. Most of a test is waiting,
// and recording what the pages run (coverage.mjs) had made the whole a sixth (17 %) slower.
const tests = run({files, concurrency: 3});
tests.on('test:fail', () => { seen.failed += 1; });
tests.on('test:pass', ({name, skip, todo, details}) => {
  if (skip !== undefined || todo !== undefined) seen['not run'].push(name);
  else if (details.type !== 'suite') seen.passed += 1;
});
tests.on('end', () => {
  for (const name of seen['not run']) console.error(`skipped, which counts as a failure: ${name}`);
  const missing = seen.passed + seen.failed + seen['not run'].length < AT_LEAST;
  if (missing) console.error(`fewer than ${AT_LEAST} browser tests ran, which counts as a failure`);
  process.exitCode = seen.failed || seen['not run'].length || missing ? 1 : 0;
  if (process.exitCode === 0) countsForCoverage();
});
tests.compose(spec).pipe(process.stdout);

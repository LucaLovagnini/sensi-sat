/**
 * Run the browser tests: `npm run test:browser`, which builds the bundle first.
 *
 * `node --test` succeeds when a test is skipped, or when there is no test at all. Here both
 * fail the run: a check that did not run is not a check that passed (CLAUDE.md #11).
 */
import {run} from 'node:test';
import {spec} from 'node:test/reporters';
import {fileURLToPath} from 'node:url';

const seen = {passed: 0, failed: 0, 'not run': []};
const tests = run({files: [fileURLToPath(new URL('layout.browser.js', import.meta.url))]});
tests.on('test:fail', () => { seen.failed += 1; });
tests.on('test:pass', ({name, skip, todo, details}) => {
  if (skip !== undefined || todo !== undefined) seen['not run'].push(name);
  else if (details.type !== 'suite') seen.passed += 1;
});
tests.on('end', () => {
  for (const name of seen['not run']) console.error(`skipped, which counts as a failure: ${name}`);
  if (!seen.passed) console.error('no browser test ran, which counts as a failure');
  process.exitCode = seen.failed || seen['not run'].length || !seen.passed ? 1 : 0;
});
tests.compose(spec).pipe(process.stdout);

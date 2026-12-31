// Coverage for the viewer: `npm run coverage` runs the tests of `npm test` under
// monocart-coverage-reports (MCR), which reads V8's own record of the code that ran, and adds
// what the browser tests ran (browser/coverage.mjs). Run those first: `npm run test:browser`.
// Without a whole run of them on the same code, this fails: a figure without them says nothing
// about app.js, which only a browser can run.
//
// A "line" here is a line of code: blank lines and comment lines are not counted at
// all, and a line counts as covered only if every part of it ran, so
// `if (x) throw e` is not covered by a test that never throws. That is the unit the
// plan of issue #42 counts the viewer in (count.js: about 190 code lines of 504).
// c8 was tried first and counted every physical line, comments included.
//
// The figure must not fall below its floor: scripts/coverage_summary.py reads this report.

import {rmSync} from 'node:fs';
import {identity, pages} from './browser/coverage.mjs';

// The files that count: every module at the top of viewer/, so a module added later
// counts from the day it is added. Left out, each with its reason:
//   - the tests themselves (*.test.js);
//   - the bundle (app.bundle*.js), which is built from the modules counted here;
//   - label.js, the M3 interpreters' labelling tool: not part of the published map,
//     and it fetches aerial photographs from the national WMS server (decision D1);
//   - browser/, the tests in a real browser and the site they open. No decision names it:
//     it is left out like the other tests, by the first line of this list. What those tests
//     run of the map is counted.
// This file is .mjs so that the `*.js` rule below cannot count it.
const counted = (path) => /^[^/]+\.js$/.test(path)
    && !path.endsWith('.test.js')
    && !path.startsWith('app.bundle')
    && path !== 'label.js';

export default {
    name: 'SensiSat viewer',
    outputDir: './coverage',
    // The table for the CI log, and the JSON scripts/coverage_summary.py reads.
    reports: ['console-details', 'v8-json'],
    // What the tests loaded, minus the npm packages, which are not our code.
    entryFilter: { '**/node_modules/**': false, '**/*.js': true },
    // The bundle is made of our modules and the npm packages.
    sourceFilter: { '**/node_modules/**': false, '**/*.js': true },
    // Every module, loaded or not: a file no test loads counts at 0 % instead of being left
    // out of the total.
    all: { dir: ['.'], filter: { '**/node_modules/**': false, 'coverage/**': false, 'coverage-browser/**': false, '**/*.js': true } },
    // One rule decides what is reported, whichever way a file arrived.
    outputFilter: (file) => counted(file.sourcePath),
    // If this run fails, no older report is there to be read in its place.
    onStart: () => rmSync('coverage/coverage-report.json', { force: true }),
    // What Node ran comes without a source map, and is lost without one: see identity().
    onEntry: (entry) => { entry.sourceMap ??= identity(entry.url.split('/').pop(), entry.source); },
    onReady: async (report) => { for (const page of pages()) await report.add([page]); },
};

/**
 * The labelling tool of the accuracy assessment (issue #7), in a real browser: an answer counts
 * only with both photographs on screen, and belongs to the square that they show. IGN, which
 * sends the photographs and their dates, is played here.
 */
import test, {after, before} from 'node:test';
import assert from 'node:assert/strict';
import {execFileSync} from 'node:child_process';
import {mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync} from 'node:fs';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {fileURLToPath, pathToFileURL} from 'node:url';
import {GREY} from './check-site.mjs';
import {open, start, stop} from './site.mjs';

const DESKTOP = {width: 1280, height: 900}, PHONE = {width: 360, height: 740, touch: true};
before(start);
after(stop);

/** Squares half a degree apart, so that the corner asked for says which one a picture is of. */
const POINTS = ['a', 'b', 'c', 'd'].map((id, i) => ({id, lon: -15.5, lat: 27.5 + i / 2}));
const SAMPLE = JSON.stringify({island: 'Canary Islands', points: POINTS});
const YEAR = {'pnoa-historico': '2015', 'pnoa-ma': '2024'};
const textOfDate = (...dates) => `GetFeatureInfo results:\n\n${dates.map((d) => `    FECHA = '${d}'\n    RESOLUCION = '0.20'\n`).join('')}`;

/**
 * Open the tool on POINTS. `photo` and `date` answer for IGN: given {id, year}, a photograph is
 * sent unless `photo` returns false, and the dates `date` returns are, or the request is cut off if
 * it returns none; both may wait.
 */
function label(use, {screen = DESKTOP, query = '?sample=trial', photo = () => true, date = ({year}) => [year === '2015' ? '2015' : '2024-03'],
                     sample = () => SAMPLE, prepare, expected = [], path} = {}) {
  return open('/label.html' + query, {...screen, expected, prepare: async (page) => {
    // For every tab, and not only this one.
    const tabs = page.context();
    await tabs.route('**/data/processed/trial/points.json', async (route) => {
      const body = await sample();
      return body ? route.fulfill({contentType: 'application/json', body}) : route.fulfill({status: 404, body: ''});
    });
    await tabs.route(/^https:\/\/www\.ign\.es\//, async (route) => {
      const url = new URL(route.request().url()), south = Number(url.searchParams.get('bbox').split(',')[0]);
      const asked = {id: POINTS.find((p) => Math.abs(p.lat - south) < 0.01)?.id, year: YEAR[url.pathname.split('/').pop()]};
      const headers = {'Access-Control-Allow-Origin': '*'};
      if (url.searchParams.get('request') === 'GetFeatureInfo') {
        const dates = await date(asked);
        return dates ? route.fulfill({contentType: 'text/plain', headers, body: textOfDate(...dates)}) : route.abort();
      }
      return await photo(asked) ? route.fulfill({contentType: 'image/png', headers, body: GREY}) : route.abort();
    });
    await prepare?.(page);
    if (path) await tabs.route('file:///**', (route) => route.continue());
  }}, async (page) => {
    if (path) await page.goto(path);
    await use(page);
  });
}

/** Until the buttons of this square work. */
const ready = (page, number) => page.waitForFunction((n) => document.querySelector('#count').textContent.endsWith(`square ${n}`)
  && !document.querySelector('.answer button').disabled, number);
const square = async (page) => Number((await page.textContent('#count')).match(/square (\d+)/)[1]);
/** Every answer kept in the browser, by the name it is kept under. */
const kept = (page) => page.evaluate(() => Object.fromEntries(Object.entries({...localStorage}).map(([k, v]) => [k, JSON.parse(v)])));
const answers = async (page) => Object.values(await kept(page))[0] ?? {};
const pairs = (labels) => Object.fromEntries(Object.entries(labels).map(([id, l]) => [id, `${l['2015'] ?? '-'}/${l['2024'] ?? '-'}`]));
async function downloaded(page) {
  const [file] = await Promise.all([page.waitForEvent('download'), page.click('#save')]);
  return {name: file.suggestedFilename(), ...JSON.parse(readFileSync(await file.path(), 'utf8'))};
}
/** Give the tool a file of answers, as a person does, and wait for what it says. */
async function load(page, doc) {
  const [chooser] = await Promise.all([page.waitForEvent('filechooser'), page.click('#load')]);
  await page.evaluate(() => { document.querySelector('#loaded').textContent = ''; });
  await chooser.setFiles({name: 'answers.json', mimeType: 'application/json', buffer: Buffer.from(typeof doc === 'string' ? doc : JSON.stringify(doc))});
  await page.waitForFunction(() => document.querySelector('#loaded').textContent);
  return page.textContent('#loaded');
}
/** Several keys at once, with no time between them. */
const keysAtOnce = (page, ...keys) => page.evaluate((all) => {
  for (const key of all) dispatchEvent(new KeyboardEvent('keydown', {key}));
}, keys);
/** Something that is given later. */
function later() {
  let give;
  const given = new Promise((done) => { give = done; });
  return {given, give};
}

/* ------------------------------------------------- both photographs, and the right square */

test('no answer counts before both photographs are on screen', async () => {
  const recent = later();
  await label(async (page) => {
    await page.waitForSelector('#photo2015 img');
    await page.waitForTimeout(700);                              // longer than the wait after both are there
    for (const key of ['1', 'q', '2']) await page.keyboard.press(key);
    assert.ok(await page.locator('.answer button').evaluateAll((all) => all.every((b) => b.disabled)));
    assert.match(await page.textContent('#state'), /once both photographs are on screen/);
    assert.deepEqual(await kept(page), {});
    recent.give(true);
    await ready(page, 1);
    await page.keyboard.press('1');
    assert.deepEqual(pairs(await answers(page)), {a: 'built/-'});
  }, {photo: ({id, year}) => id === 'a' && year === '2024' ? recent.given : true});
});

test('while the next square loads, the photographs of the last one are gone and keys do nothing', async () => {
  const second = later();
  await label(async (page) => {
    await ready(page, 1);
    await page.keyboard.press('1');
    await page.keyboard.press('q');
    await page.waitForFunction(() => document.querySelector('#count').textContent.endsWith('square 2'));
    assert.equal(await page.locator('.photo img').count(), 0, 'a photograph of the square before is still there');
    await page.keyboard.press('2');
    await page.click('.answer[data-year="2024"] [data-v="not"]', {force: true});
    await page.waitForTimeout(700);
    assert.deepEqual(pairs(await answers(page)), {a: 'built/built'});
    second.give(true);
    await ready(page, 2);
    await page.keyboard.press('2');
    assert.deepEqual(pairs(await answers(page)), {a: 'built/built', b: 'not/-'});
  }, {photo: ({id}) => id === 'b' ? second.given : true});
});

test('keys pressed in a hurry do not answer the next square', async () => {
  await label(async (page) => {
    await ready(page, 1);
    // From here on the time of the page is the test's, so that a slow computer changes nothing.
    await page.clock.pauseAt(await page.evaluate(() => Date.now() + 1000));
    await page.keyboard.press('2');
    await page.keyboard.press('w');
    await page.clock.runFor(200);
    assert.equal(await square(page), 2);
    await page.waitForSelector('#photo2015 img');
    await page.waitForSelector('#photo2024 img');
    await page.clock.runFor(300);                                // too soon for anybody to have looked at them
    await page.keyboard.press('1');
    await page.keyboard.press('q');
    assert.deepEqual(pairs(await answers(page)), {a: 'not/not'});
    await page.clock.runFor(500);
    await page.keyboard.press('1');
    assert.deepEqual(pairs(await answers(page)), {a: 'not/not', b: 'built/-'});
    // The same where the page stays by itself, on a building that is gone.
    await page.keyboard.press('w');
    await page.clock.runFor(300);
    await page.keyboard.press('2');
    assert.equal(pairs(await answers(page)).b, 'built/not');
    await page.clock.runFor(300);
    await page.keyboard.press('q');
    assert.equal(pairs(await answers(page)).b, 'built/built');
  }, {prepare: (page) => page.clock.install()});
});

test('a key that is held down answers once, and Ctrl or Cmd with a letter is the browser\'s', async () => {
  await label(async (page) => {
    await ready(page, 1);
    for (const keys of ['Control+q', 'Meta+e', 'Alt+1']) {
      await page.evaluate((key) => dispatchEvent(new KeyboardEvent('keydown', {key: key.split('+')[1], bubbles: true,
        ctrlKey: key.startsWith('C'), metaKey: key.startsWith('M'), altKey: key.startsWith('A')})), keys);
    }
    assert.deepEqual(await kept(page), {});
    await page.keyboard.press('1');
    await page.keyboard.down('w');                               // "gone": the page stays on such a square
    await ready(page, 1);
    await page.keyboard.press('q');
    await page.keyboard.down('w');                               // still down, so the browser repeats it
    assert.deepEqual(pairs(await answers(page)), {a: 'built/built'});
  });
});

test('the step to the next square belongs to the square that was answered', async () => {
  await label(async (page) => {
    await ready(page, 1);
    // Answered, and Next pressed at once: one step, not two.
    await page.evaluate(() => {
      const press = (key) => dispatchEvent(new KeyboardEvent('keydown', {key}));
      for (const key of ['1', 'q', 'ArrowRight']) press(key);
    });
    await ready(page, 2);
    assert.equal(await square(page), 2);
    // Back to it, and corrected: the page stays.
    await page.keyboard.press('ArrowLeft');
    await ready(page, 1);
    await page.keyboard.press('2');
    await page.waitForTimeout(400);
    assert.equal(await square(page), 1);
    assert.deepEqual(pairs(await answers(page)), {a: 'not/built'});
    // And a note that is begun right after the answer keeps its square on screen.
    await page.keyboard.press('ArrowRight');
    await ready(page, 2);
    await page.evaluate(() => {
      for (const key of ['2', 'w']) dispatchEvent(new KeyboardEvent('keydown', {key}));
      document.querySelector('#note').focus();
    });
    await page.waitForTimeout(400);                              // the time to think of the first word
    await page.keyboard.type('shadow 1');
    assert.equal(await square(page), 2);
    assert.equal((await answers(page)).b.note, 'shadow 1');
    assert.equal((await answers(page)).b['2015'], 'not', 'a digit of the note was taken for an answer');
  });
});

test('a finished square is not changed by a key that comes late, and can still be corrected', async () => {
  await label(async (page) => {
    await ready(page, 1);
    await keysAtOnce(page, '2', 'w', '1', 'q');
    assert.deepEqual(pairs(await answers(page)), {a: 'not/not'});
    await ready(page, 2);
    // Where the page stays by itself too: a building that is gone, and the last square.
    await keysAtOnce(page, '1', 'w', '2');
    assert.deepEqual(pairs(await answers(page)), {a: 'not/not', b: 'built/not'});
    await ready(page, 2);
    await page.keyboard.press('q');
    assert.equal(pairs(await answers(page)).b, 'built/built');
    for (const n of [3, 4]) { await page.keyboard.press('ArrowRight'); await ready(page, n); }
    await keysAtOnce(page, '2', 'w', '1');
    assert.equal(pairs(await answers(page)).d, 'not/not');
    await ready(page, 4);
    // Back on purpose: both answers, one after the other.
    for (const n of [3, 2, 1]) { await page.keyboard.press('ArrowLeft'); await ready(page, n); }
    await keysAtOnce(page, '1', 'q');
    assert.equal(pairs(await answers(page)).a, 'built/built');
  });
});

test('"gone since 2015" is asked about, and stays on screen', async () => {
  await label(async (page) => {
    await ready(page, 1);
    await page.keyboard.press('1');
    await page.keyboard.press('w');
    await page.waitForTimeout(400);
    assert.equal(await square(page), 1);
    assert.match(await page.textContent('#flag'), /gone now/);
  });
});

/* ---------------------------------------------------------------------- what fails */

const NOT_LOADED = [/^console: Failed to load resource/, /^console: \[JavaScript Error: "Cross-Origin Request Blocked: .* did not succeed/];   // the second is Firefox's

test('a photograph that does not load says so, and can be asked for again', async () => {
  let there = false;
  await label(async (page) => {
    await page.waitForSelector('text=This photograph did not load.');
    await page.keyboard.press('1');
    assert.deepEqual(await kept(page), {});
    there = true;
    await page.click('#photo2015 button');
    await ready(page, 1);
    await page.keyboard.press('1');
    assert.deepEqual(pairs(await answers(page)), {a: 'built/-'});
  }, {photo: ({id, year}) => id !== 'a' || year !== '2015' || there, expected: NOT_LOADED});
});

test('a photograph that hangs can be asked for again after a while', async () => {
  const never = new Promise(() => {});
  let asked = 0;
  await label(async (page) => {
    await page.waitForSelector('#photo2015 img');
    await page.clock.runFor(14_000);
    assert.equal(await page.textContent('#photo2024'), 'Loading…');
    await page.clock.runFor(2_000);
    assert.match(await page.textContent('#photo2024'), /slow to come/);
    await page.click('#photo2024 button');
    await page.waitForSelector('#photo2024 img');
    await page.clock.runFor(1_000);
    await page.keyboard.press('1');
    assert.deepEqual(pairs(await answers(page)), {a: 'built/-'});
    assert.equal(asked, 2);
  }, {photo: ({id, year}) => id === 'a' && year === '2024' && ++asked === 1 ? never : true,
      prepare: async (page) => { await page.clock.install(); await page.clock.pauseAt(Date.now() + 1000); }});
});

test('a slow photograph that comes after "Try again" is shown, and a later failure does not take it away', async () => {
  const first = later(), second = later();
  let asked = 0;
  await label(async (page) => {
    await page.waitForSelector('#photo2015 img');
    await page.clock.runFor(16_000);
    await page.click('#photo2024 button');
    assert.equal(await page.textContent('#photo2024'), 'Loading…');
    first.give(true);                                            // the one that was only slow
    await page.waitForSelector('#photo2024 img');
    const cut = page.waitForEvent('requestfailed');
    second.give(false);
    await cut;
    await page.clock.runFor(20_000);
    assert.equal(await page.locator('#photo2024 img').count(), 1);
    await page.keyboard.press('1');
    assert.deepEqual(pairs(await answers(page)), {a: 'built/-'});
    assert.equal(asked, 2);
  }, {photo: ({id, year}) => id === 'a' && year === '2024' ? [first, second][asked++].given : true, expected: NOT_LOADED,
      prepare: async (page) => { await page.clock.install(); await page.clock.pauseAt(Date.now() + 1000); }});
});

test('squares that cannot be loaded give a message and a way to try again', async () => {
  for (const [broken, words] of [[null, /was not found \(404\)/], ['{"points": []}', /holds no squares/], ['<html>', /could not be loaded/]]) {
    let body = broken;
    await label(async (page) => {
      await page.waitForSelector('#problem:visible');
      assert.match(await page.textContent('#problem-text'), words);
      assert.ok(await page.isHidden('#work'));
      body = SAMPLE;
      await page.click('#again');
      await ready(page, 1);
      assert.ok(await page.isHidden('#problem'));
    }, {sample: () => body, expected: NOT_LOADED});
  }
});

test('answers in the browser that cannot be read are not written over', async () => {
  await label(async (page) => {
    await ready(page, 1);
    await page.keyboard.press('1');
    const name = Object.keys(await kept(page))[0];
    await page.evaluate((n) => localStorage.setItem(n, '{"a": {"2015"'), name);
    await page.reload();
    await page.waitForSelector('#problem:visible');
    assert.equal(await page.evaluate((n) => localStorage.getItem(n), name), '{"a": {"2015"');
  });
});

test('a browser that keeps no answers is said out loud', async () => {
  await label(async (page) => {
    await ready(page, 1);
    await page.keyboard.press('1');
    assert.match(await page.textContent('#lost'), /does not keep your answers/);
    const {labels} = await downloaded(page);
    assert.equal(labels[0].label_2015, 'built');
  }, {prepare: (page) => page.addInitScript(() => { Storage.prototype.setItem = () => { throw new Error('full'); }; })});
});

test('a browser that refuses to keep anything still opens the tool, and says so', async () => {
  await label(async (page) => {
    await ready(page, 1);
    assert.ok(await page.isHidden('#problem'));
    assert.match(await page.textContent('#lost'), /does not keep your answers/);      // before the first answer
    await page.keyboard.press('1');
    const {labels} = await downloaded(page);
    assert.equal(labels[0].label_2015, 'built');
  }, {prepare: (page) => page.addInitScript(() => {
    Object.defineProperty(window, 'localStorage', {get() { throw new DOMException('denied', 'SecurityError'); }});
  })});
});

/* ------------------------------------------------------- two tabs, and a file loaded again */

test('two tabs with the same squares lose no answer', async () => {
  await label(async (one) => {
    const two = await one.context().newPage();
    await two.goto(one.url());
    await Promise.all([ready(one, 1), ready(two, 1)]);
    for (const n of [1, 2]) { await ready(one, n); await keysAtOnce(one, '2', 'w'); }
    await ready(one, 3);
    await one.keyboard.press('1');
    // The older tab shows what was done, and adds to it.
    await two.waitForFunction(() => document.querySelector('#count').textContent === '2 of 4 done · square 1');
    await two.keyboard.press('3');
    for (const n of [2, 3]) { await two.keyboard.press('ArrowRight'); await ready(two, n); }
    await two.keyboard.press('q');
    const all = {a: 'unsure/not', b: 'not/not', c: 'built/built'};
    assert.deepEqual(pairs(await answers(two)), all);
    // And back: the first tab writes too.
    await one.keyboard.press('ArrowRight');
    await ready(one, 4);
    await one.keyboard.press('2');
    assert.deepEqual(pairs(await answers(one)), {...all, d: 'not/-'});
    const {labels} = await downloaded(two);
    assert.equal(labels[3].label_2015, 'not');
  });
});

test('a tab that has heard nothing of the other still loses none of its answers', async () => {
  await label(async (page) => {
    await ready(page, 1);
    // As if another tab had kept these a moment ago, and the browser had not said so yet.
    await page.evaluate(([name, old]) => localStorage.setItem(name, old), [STORE, JSON.stringify(OLD)]);
    await page.keyboard.press('3');
    assert.deepEqual(pairs(await answers(page)), {a: 'unsure/built', b: 'not/not'});
  });
});

test('the name of a download says how far it is and when it was made', async () => {
  await label(async (page) => {
    await ready(page, 1);
    await page.clock.pauseAt(new Date(2027, 1, 3, 14, 5, 6));
    assert.equal((await downloaded(page)).name, 'm3-labels-B-0of4-2027-02-03-14h05m06.json');
    await keysAtOnce(page, '2', 'w');
    await page.clock.runFor(61_000);
    assert.equal((await downloaded(page)).name, 'm3-labels-B-1of4-2027-02-03-14h06m07.json');
  }, {query: '?sample=trial&reader=B', prepare: (page) => page.clock.install({time: new Date(2027, 1, 3, 4, 5, 6)})});
});

test('a downloaded file brings the answers back to a browser that lost them, and erases nothing', async () => {
  await label(async (page) => {
    for (const n of [1, 2]) { await ready(page, n); await keysAtOnce(page, '2', 'w'); }
    await ready(page, 3);
    await page.fill('#note', 'shadow');
    const file = await downloaded(page);
    await page.evaluate(() => localStorage.clear());
    await page.reload();
    await ready(page, 1);
    assert.match(await page.textContent('#count'), /^0 of 4/);
    // Something new before the file: half an answer on a square that the file has whole, and one it has not.
    await page.keyboard.press('3');
    for (const n of [2, 3, 4]) { await page.keyboard.press('ArrowRight'); await ready(page, n); }
    await page.keyboard.press('1');
    assert.match(await load(page, file), /is loaded\. Squares with both answers: 2, before it 0/);
    const now = await answers(page);
    assert.deepEqual(pairs(now), {a: 'unsure/not', b: 'not/not', c: '-/-', d: 'built/-'});
    assert.equal(now.c.note, 'shadow');
    assert.deepEqual(now.b.imagery, {2015: '2015', 2024: '2024-03'});
    assert.equal(now.a.t, file.labels[0].t, 'the time of the first judgement is kept');
  });
});

test('each answer and the note are as new as when they were given, and not as the last of them', async () => {
  const date = later();
  await label(async (page) => {
    await ready(page, 1);
    // The file: 2015 corrected to "not", 2024 "built", and no note.
    await page.keyboard.press('1');
    await page.keyboard.press('q');
    await ready(page, 2);
    await page.keyboard.press('ArrowLeft');
    await ready(page, 1);
    const early = await downloaded(page);                        // before the correction
    await page.keyboard.press('2');
    const late = await downloaded(page);
    assert.deepEqual([early, late].map((f) => f.labels[0].label_2015), ['built', 'not']);
    // In a browser with the early answers: a note, the other answer again, and a date that comes.
    await page.evaluate(() => localStorage.clear());
    await page.reload();
    await ready(page, 1);
    await load(page, early);
    await ready(page, 2);
    await page.keyboard.press('ArrowLeft');
    await ready(page, 1);
    await page.fill('#note', 'shadow');
    await page.keyboard.press('Tab');
    await page.keyboard.press('e');
    date.give();
    await page.waitForFunction(() => JSON.parse(Object.values({...localStorage})[0]).a.imagery['2024'] === '2024-03');
    assert.doesNotMatch(await load(page, late), /differs/);
    const {a} = await answers(page);
    assert.deepEqual([a['2015'], a['2024'], a.note], ['not', 'unsure', 'shadow']);
    // The same the other way round: the older file does not bring the older answer back.
    await load(page, early);
    assert.deepEqual(pairs(await answers(page)), {a: 'not/unsure'});
  }, {date: async ({id, year}) => {
    if (id === 'a' && year === '2024') await date.given;
    return [year === '2015' ? '2015' : '2024-03'];
  }});
});

test('a note that was wiped does not come back from an older file', async () => {
  await label(async (page) => {
    await ready(page, 1);
    await page.fill('#note', 'shadow');
    const file = await downloaded(page);
    await page.fill('#note', '');
    const wiped = await downloaded(page);
    await load(page, file);
    assert.equal((await answers(page)).a.note, '');
    assert.equal(wiped.labels[0].note, null);
    // And a file in which it was wiped later wipes it.
    await page.evaluate(() => localStorage.clear());
    await page.reload();
    await ready(page, 1);
    await load(page, file);
    assert.equal(await page.inputValue('#note'), 'shadow');
    await load(page, wiped);
    assert.equal(await page.inputValue('#note'), '');
  });
});

test('answers without a time give way to any that has one, and among themselves the browser stays', async () => {
  const file = {labels: POINTS.map((p, i) => ({...p, label_2015: ['unsure', 'not', null, 'built'][i], label_2024: ['built', 'not', null, 'built'][i], note: null, t: 1_999_999_999_999}))};
  await label(async (page) => {
    await ready(page, 3);
    const said = await load(page, file);
    // Square 1 differs, 2 is the same, 3 is in neither, and 4 only in the file.
    assert.match(said, /On 1 the file differs from this browser, and nothing says which is newer.*square 1\.$/);
    assert.deepEqual(pairs(await answers(page)), {a: 'built/built', b: 'not/not', d: 'built/built'});
    assert.deepEqual((await answers(page)).a.t, OLD.a.t);
    // One with a time wins, also in a file.
    file.labels[0].changed_2015 = 5;
    assert.doesNotMatch(await load(page, file), /differs/);
    assert.equal(pairs(await answers(page)).a, 'unsure/built');
  }, {prepare: withOld});
});

test('a file of other squares, of another reader, or of something else is not loaded', async () => {
  const row = (p, more) => ({...p, label_2015: 'built', label_2024: 'built', t: 1, ...more});
  const good = {interpreter: 'B', sample: null, labels: POINTS.map((p) => row(p))};
  await label(async (page) => {
    await ready(page, 1);
    await page.keyboard.press('2');
    const before = await kept(page);
    for (const wrong of ['<html>', 'null', '{}', {...good, interpreter: 'A'}, {...good, interpreter: null}, {...good, sample: 'ffff'},
      {...good, labels: good.labels.slice(1)}, {...good, labels: POINTS.map((p) => row(p, {lat: p.lat + 1}))},
      {...good, labels: POINTS.map((p) => row(p, {label_2024: 'yes'}))}]) {
      assert.match(await load(page, wrong), /was not loaded: .*Nothing has changed/, JSON.stringify(wrong));
      assert.deepEqual(await kept(page), before);
    }
    await load(page, good);                                      // and this one is, with its older answers
    assert.deepEqual(pairs(await answers(page)), {a: 'not/built', b: 'built/built', c: 'built/built', d: 'built/built'});
  }, {query: '?sample=trial&reader=B'});
});

/* ------------------------------------------------------------ when it was photographed */

test('the date of each photograph is recorded as IGN gives it, and is "unknown" if it gives none', async () => {
  const given = {a: ['2024-03'], b: [], c: ['2021-06', '2024-05'], d: ['2024-07', '2024-07']};
  await label(async (page) => {
    for (const n of [1, 2, 3, 4]) {
      await ready(page, n);
      await page.waitForFunction(() => document.querySelector('#taken2024').textContent);
      if (n === 1) assert.equal(await page.textContent('#taken2024'), 'photographed 2024-03');
      if (n === 2) assert.equal(await page.textContent('#taken2024'), 'date not known');
      await page.keyboard.press('2');
      await page.keyboard.press('w');
    }
    assert.match(await page.textContent('#state'), /All 4 squares have both answers/);
    const {labels, interpreter, name} = await downloaded(page);
    assert.deepEqual(labels.map((l) => [l.imagery_2015, l.imagery_2024]),
                     [['2015', '2024-03'], ['2015', 'unknown'], ['2015', 'unknown'], ['2015', '2024-07']]);
    assert.equal(interpreter, null);
    assert.match(name, /^m3-labels-4of4-/);
  }, {date: ({id, year}) => year === '2015' ? ['2015'] : given[id]});
});

test('a question about the date that is cut off records nothing', async () => {
  await label(async (page) => {
    await ready(page, 1);
    await keysAtOnce(page, '2', 'w');
    await ready(page, 2);
    assert.deepEqual((await answers(page)).a.imagery, {2015: '2015'});
  }, {date: ({year}) => year === '2015' ? ['2015'] : null, expected: NOT_LOADED});
});

test('a date that comes late goes to the square that it is of', async () => {
  const late = later();
  await label(async (page) => {
    await ready(page, 1);
    await page.keyboard.press('2');
    await page.keyboard.press('w');
    await ready(page, 2);
    // Not "unknown": the question was asked, and is open.
    assert.deepEqual((await answers(page)).a.imagery, {2015: '2015'});
    assert.equal((await downloaded(page)).labels[0].imagery_2024, null);
    late.give();
    await page.waitForFunction(() => JSON.parse(Object.values({...localStorage})[0]).a.imagery['2024'] === '2021-06');
    assert.deepEqual(Object.keys(await answers(page)), ['a']);
    assert.equal(await page.textContent('#taken2024'), 'photographed 2024-03');
  }, {date: async ({id, year}) => {
    if (id === 'a' && year === '2024') { await late.given; return ['2021-06']; }
    return [year === '2015' ? '2015' : '2024-03'];
  }});
});

/* --------------------------------------------------------------- older answers, and a second reader */

/** As the tool kept them in September 2026, under the name it gave them for these four squares. */
const STORE = 'sensisat-m3-4-' + (() => {
  let h = 0;
  for (const c of 'a,b,c,d') h = (Math.imul(31, h) + c.charCodeAt(0)) | 0;
  return (h >>> 0).toString(36);
})();
const OLD = {a: {2015: 'built', 2024: 'built', t: 1789913946498}, b: {2015: 'not', 2024: 'not', note: 'track', t: 1789913951792}};
const withOld = (page) => page.addInitScript(([name, old]) => {
  if (!localStorage.getItem(name)) localStorage.setItem(name, old);
}, [STORE, JSON.stringify(OLD)]);

test('answers from before the dates were recorded still load, and get no date', async () => {
  await label(async (page) => {
    await ready(page, 3);                                        // the first without an answer
    let {labels} = await downloaded(page);
    assert.deepEqual(labels[1], {...POINTS[1], label_2015: 'not', label_2024: 'not', imagery_2015: null, imagery_2024: null, note: 'track', t: OLD.b.t,
                                 changed_2015: null, changed_2024: null, changed_note: null});
    // Looked at again and only one answer given anew: only that one has seen today's photograph.
    await page.keyboard.press('ArrowLeft');
    await ready(page, 2);
    await page.waitForFunction(() => document.querySelector('#taken2024').textContent);
    await page.keyboard.press('q');
    ({labels} = await downloaded(page));
    assert.deepEqual([labels[1].imagery_2015, labels[1].imagery_2024, labels[1].t], [null, '2024-03', OLD.b.t]);
    assert.deepEqual([labels[0].imagery_2015, labels[0].imagery_2024], [null, null]);
  }, {prepare: withOld});
});

test('a second reader sees no answer of the first, and the two are kept apart', async () => {
  await label(async (page) => {
    await ready(page, 1);
    assert.match(await page.textContent('#count'), /^0 of 4 done/);
    assert.equal(await page.locator('.answer .on').count(), 0);
    assert.equal(await page.inputValue('#note'), '');
    await page.keyboard.press('3');
    const all = await kept(page);
    assert.deepEqual(all[STORE], OLD);
    assert.deepEqual(pairs(all[`${STORE}-B`]), {a: 'unsure/-'});
    const {interpreter, name, labels} = await downloaded(page);
    assert.equal(interpreter, 'B');
    assert.match(name, /^m3-labels-B-0of4-/);
    assert.equal(labels.filter((l) => l.label_2015 || l.label_2024).length, 1);
  }, {prepare: withOld, query: '?sample=trial&reader=B'});
});

test('a reader\'s name with a space is refused, so that no full name gets into the file', async () => {
  await label(async (page) => {
    await page.waitForSelector('#problem:visible');
    assert.match(await page.textContent('#problem-text'), /1 to 20 letters/);
  }, {query: '?sample=trial&reader=Ana%20P'});
});

/** The one file that is sent to a second reader, made by the script, with the table of its ids. */
async function withFile(use) {
  const folder = mkdtempSync(join(tmpdir(), 'reader-'));
  try {
    const first = join(folder, 'first.json'), from = join(folder, 'trial');
    mkdirSync(from);
    writeFileSync(join(from, 'points.json'), SAMPLE);
    writeFileSync(join(from, 'map_claims.json'), JSON.stringify({claims: POINTS.map(({id}) => ({id, stratum: 'not_built', map_year: 1987}))}));
    writeFileSync(first, JSON.stringify({labels: POINTS.map(({id}) => ({id, label_2015: 'built', label_2024: 'built', note: 'SECRET'}))}));
    const script = fileURLToPath(new URL('../../scripts/m3_recheck.py', import.meta.url)), file = join(folder, 'judge-B.html'), table = join(folder, 'table.json');
    execFileSync(process.env.PYTHON || 'python', [script, '--labels', first, '--sample', 'trial', '--strata', 'not_built', '--reader', 'B', '--file', file, '--table', table],
                 {env: {...process.env, SENSISAT_PROCESSED: folder}});
    await use(file, JSON.parse(readFileSync(table, 'utf8')));
  } finally {
    rmSync(folder, {recursive: true});
  }
}

test('the file for a second reader opens without a server, and holds no answer and no class', () => withFile(async (file, key) => {
  assert.doesNotMatch(readFileSync(file, 'utf8').match(/window\.M3 = .*/)[0], /SECRET|not_built|1987|label_/);
  await label(async (page) => {
    await ready(page, 1);
    await page.keyboard.press('2');
    await page.keyboard.press('w');
    await ready(page, 2);
    await page.reload();
    await ready(page, 2);                                      // kept, without a server too
    const {interpreter, sample, labels} = await downloaded(page);
    assert.deepEqual([interpreter, sample], ['B', key.sample]);
    assert.deepEqual(labels.map((l) => l.label_2015), ['not', null, null, null]);
    // Not the ids of the sample, in the answers either: their numbers tell the class.
    assert.deepEqual(labels.map((l) => l.id), ['s0001', 's0002', 's0003', 's0004']);
    assert.deepEqual(labels.map(({lon, lat}) => [lon, lat]), key.points.map(({lon, lat}) => [lon, lat]));
    assert.deepEqual(Object.keys(await kept(page)), [`sensisat-m3-${key.sample}-B`]);
    assert.equal(labels[0].imagery_2024, '2024-03');
  }, {path: pathToFileURL(file).href});
}));

test('two tabs with that file lose no correction, also if the browser does not tell one of the other', () => withFile(async (file) => {
  for (const told of [true, false]) {
    await label(async (one) => {
      const two = await one.context().newPage();
      await two.goto(one.url());
      await Promise.all([ready(one, 1), ready(two, 1)]);
      // Both give the first answer, and the second tab finishes the square.
      await one.keyboard.press('1');
      if (told) await two.waitForSelector('.on');
      await keysAtOnce(two, 'e');
      await ready(two, 2);
      await two.keyboard.press('ArrowLeft');
      await ready(two, 1);
      // The first tab corrects it. It is finished there too, so the page stays.
      await one.keyboard.press('2');
      await one.waitForTimeout(400);
      assert.equal(await square(one), 1);
      // A note and another answer in the second tab, which may still show the old one.
      await two.fill('#note', 'shadow');
      await two.keyboard.press('Tab');
      await keysAtOnce(two, 'w');
      const [record] = Object.values(await answers(one));
      assert.deepEqual([record['2015'], record['2024'], record.note], ['not', 'not', 'shadow'], told ? 'told' : 'not told');
      // A square that the first tab answers is shown as answered when the second one comes to it.
      await one.keyboard.press('ArrowRight');
      await ready(one, 2);
      await one.keyboard.press('3');
      await two.keyboard.press('ArrowRight');
      await ready(two, 2);
      assert.equal(await two.locator('.on').count(), 1);
      await one.evaluate(() => localStorage.clear());
    }, {path: pathToFileURL(file).href, prepare: (page) => told || page.context().addInitScript(() => {
      for (const kind of ['storage', 'focus']) addEventListener(kind, (e) => { if (e.target === window) e.stopImmediatePropagation(); });
    })});
  }
}));

/* ------------------------------------------------------------------------- the screen */

test('on a phone everything is inside the screen, and a finger can press it', async () => {
  await label(async (page) => {
    await ready(page, 1);
    const {wide, parts} = await page.evaluate(() => ({wide: document.documentElement.scrollWidth,
      parts: [...document.querySelectorAll('button, input, .chip')].filter((e) => e.offsetParent)
        .map((e) => { const r = e.getBoundingClientRect(); return [e.id || e.textContent.trim() || e.className, r.left, r.right, r.width, r.height]; })}));
    assert.equal(wide, PHONE.width, 'the page is wider than the screen');
    for (const [name, left, right, width, height] of parts) {
      assert.ok(left >= 0 && right <= PHONE.width, `${name} goes over the edge`);
      assert.ok(width >= 100 && height >= 44, `${name} is ${width} x ${height}`);
    }
    const [a, b] = await page.locator('.chip').evaluateAll((all) => all.map((e) => e.getBoundingClientRect().top));
    assert.equal(a, b, 'the two photographs are not side by side');
  }, {screen: PHONE});
});

test('on a review sheet each answer is shown by itself', async () => {
  for (const sheet of ['m3-review', 'm3-review-new', 'm3-review-undated']) {
    await open(`/${sheet}.html`, {...DESKTOP, until: 'domcontentloaded'}, async (page) => {
      const shown = () => page.locator('.answer').evaluateAll((all) => all.filter((e) => e.open).length);
      assert.equal(await shown(), 0);
      assert.equal(await page.locator('.answer').count(), await page.locator('.card').count());
      await page.locator('.answer summary').nth(1).click();
      assert.equal(await shown(), 1);
      assert.match(await page.locator('.answer').nth(1).innerText(), /you said .* map said/);
    });
  }
});

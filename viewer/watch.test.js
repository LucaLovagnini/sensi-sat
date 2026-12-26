/** What is said while a layer is on its way, step by step, with invented sources and time. */
import test from 'node:test';
import assert from 'node:assert/strict';
import {watchLayer} from './watch.js';

/** A source as OpenLayers has it: it fails in its state, and getView() then never settles. */
function newSource() {
  const listeners = {};
  let state = 'loading', opens;
  const view = new Promise((resolve) => { opens = resolve; });
  const fire = (type, event = {}) => { for (const f of listeners[type] ?? []) f(event); };
  return {
    on: (type, f) => { (listeners[type] ??= []).push(f); },
    getState: () => state, getError: () => new Error('made up'), getView: () => view,
    open: () => { state = 'ready'; fire('change'); opens({}); return settle(); },
    fail: () => { state = 'error'; fire('change'); return settle(); },
    starts: (tile) => fire('tileloadstart', {tile}),
    arrives: (tile) => fire('tileloadend', {tile}),
    breaks: (tile) => fire('tileloaderror', {tile}),
  };
}
const settle = async () => { for (let i = 0; i < 10; i++) await null; };

/** A watch of 15 s, everything it said, and a way to let time pass. */
function setup(t) {
  t.mock.timers.enable({apis: ['setTimeout']});
  const said = [], watch = watchLayer((problem) => said.push(problem), 15000);
  const follow = (options) => {
    const source = newSource();
    watch.follow(source, options).catch(() => {});
    return source;
  };
  return {said, watch, follow, seconds: (n) => t.mock.timers.tick(n * 1000)};
}

test('a file that opens in time is not talked about', async (t) => {
  const {said, follow, seconds} = setup(t);
  const source = follow();
  seconds(14);
  await source.open();
  source.starts('a'); source.arrives('a');
  seconds(1000);
  assert.deepEqual(said, [null]);
});

test('a file that fails is said once, whatever the name of the failure', async (t) => {
  for (const name of [undefined, 'part']) {
    await t.test(String(name), async (inner) => {
      const {said, follow, seconds} = setup(inner);
      await follow({ifItFails: name}).fail();
      seconds(1000);
      assert.deepEqual(said, [name ?? 'layer']);
    });
  }
});

test('the wait for a piece starts when it is asked for, not when the last one came', async (t) => {
  const {said, follow, seconds} = setup(t);
  const source = follow();
  await source.open();
  source.starts('a'); source.arrives('a');
  seconds(14);                              // the visitor looks at the map, and then moves it
  source.starts('b');
  seconds(14);
  assert.deepEqual(said, [null]);
  source.starts('c');                       // a second one does not start the wait of the first again
  seconds(2);
  assert.deepEqual(said, [null, 'slow']);
  source.arrives('b');
  assert.deepEqual(said, [null, 'slow', null], 'something arrived');
  seconds(16);
  assert.deepEqual(said, [null, 'slow', null, 'slow'], 'and "c" is still on its way');
});

test('a missing piece is said until a newer source has all of its own', async (t) => {
  const {said, follow} = setup(t);
  const source = follow();
  await source.open();
  for (const tile of 'abc') source.starts(tile);
  source.breaks('a'); source.breaks('b'); source.arrives('c');
  assert.deepEqual(said, [null, 'part']);
  const next = follow();
  await next.open();
  next.starts('a'); next.starts('b'); next.arrives('a');
  assert.deepEqual(said, [null, 'part'], 'one of two is not all');
  next.arrives('b');
  assert.deepEqual(said, [null, 'part', null]);
});

test('Play: a step a second goes on with the message and the time of the step before', async (t) => {
  const {said, follow, seconds} = setup(t);
  for (let i = 0; i < 14; i++) { follow(); seconds(1); }
  assert.deepEqual(said, []);
  const last = follow();
  seconds(1);
  assert.deepEqual(said, ['slow']);
  await last.open();
  assert.deepEqual(said, ['slow', null]);
});

test('Play: the start of the file comes from the cache, and its pieces never', async (t) => {
  const {said, follow, seconds} = setup(t);
  const first = follow();
  await first.open();
  first.starts('a');
  // Some steps are over before they ask for anything.
  for (let i = 0; i < 14; i++) {
    const step = follow();
    await step.open();
    if (i % 3) step.starts('a');
    seconds(1);
  }
  assert.deepEqual(said, [null]);
  const last = follow();
  await last.open();
  last.starts('a');
  seconds(1);
  assert.deepEqual(said, [null, 'slow']);
  last.arrives('a');
  assert.deepEqual(said, [null, 'slow', null]);
});

test('a piece of the year before that never comes says nothing of a year that is drawn', async (t) => {
  const {said, follow, seconds} = setup(t);
  let times = 0;
  const first = follow();
  await first.open();
  first.starts('a');
  const next = follow({complete: () => { times += 1; }});
  await next.open();
  next.starts('b'); next.arrives('b');
  assert.equal(times, 1, 'the year is complete');
  seconds(1000);
  assert.deepEqual(said, [null]);
});

test('"slow" goes when the next year is drawn, or has nothing to draw', async (t) => {
  for (const pieces of [['b', 'c'], []]) {
    await t.test(`${pieces.length} pieces`, async (inner) => {
      const {said, follow, seconds} = setup(inner);
      const first = follow();
      await first.open();
      first.starts('a');
      seconds(16);
      const next = follow();
      await next.open();
      assert.deepEqual(said, [null, 'slow'], 'nothing has arrived yet');
      for (const tile of pieces) next.starts(tile);
      for (const tile of pieces) next.arrives(tile);
      seconds(1000);
      assert.deepEqual(said, [null, 'slow', null]);
    });
  }
});

test('a piece of the year before does not mend the picture of this one', async (t) => {
  const {said, follow} = setup(t);
  const first = follow();
  await first.open();
  first.starts('a'); first.starts('b'); first.breaks('a');
  const next = follow();
  await next.open();
  first.arrives('b');
  assert.deepEqual(said, [null, 'part']);
  next.starts('a'); next.arrives('a');
  assert.deepEqual(said, [null, 'part', null]);
});

test('Play: a file that fails at every step is said once, and opens the day it opens', async (t) => {
  const {said, follow} = setup(t);
  for (let i = 0; i < 5; i++) await follow().fail();
  assert.deepEqual(said, ['layer']);
  await follow().open();
  assert.deepEqual(said, ['layer', null]);
});

test('a source that is no longer on the map says nothing of its failure', async (t) => {
  const {said, follow} = setup(t);
  const old = follow(), next = follow();
  await old.fail();
  old.breaks('a');
  assert.deepEqual(said, []);
  await next.open();
  assert.deepEqual(said, [null]);
});

test('a source is complete when none of its pieces is missing or on its way', async (t) => {
  const {follow} = setup(t);
  let times = 0;
  const complete = () => { times += 1; };
  const bad = follow({complete});
  await bad.open();
  bad.starts('a'); bad.starts('b'); bad.breaks('a'); bad.arrives('b');
  assert.equal(times, 0, 'one is missing');
  const good = follow({complete});
  await good.open();
  good.starts('a'); good.starts('b'); good.arrives('a');
  assert.equal(times, 0, 'one is on its way');
  good.arrives('b');
  assert.equal(times, 1);
  bad.starts('c'); bad.arrives('c');
  assert.equal(times, 1, 'and nobody asks about the old one');
});

test('after its end a watch says nothing at all', async (t) => {
  const {said, watch, follow, seconds} = setup(t);
  const complete = () => said.push('complete');
  const source = follow({complete}), other = follow({complete});
  watch.end();
  seconds(1000);
  await source.fail(); await other.open();
  other.starts('b'); other.arrives('b');
  other.starts('a'); other.breaks('a');
  assert.deepEqual(said, []);
});

test('a source that needs a piece and cannot ask for it is slow, and one that needs nothing is not', async (t) => {
  for (const [name, needs, wanted] of [['16 pieces of other years are on their way', ['a', 'b'], [null, 'slow']], ['the open sea', [], [null]]]) {
    await t.test(name, async (inner) => {
      const {said, follow, seconds} = setup(inner);
      await follow({wanted: () => needs}).open();
      seconds(16);
      assert.deepEqual(said, wanted);
    });
  }
});

test('a piece that has come is not missing, and after a move of the map the wait starts again', async (t) => {
  const {said, watch, follow, seconds} = setup(t), piece = (name) => ({getKey: () => name});
  let needs = ['a'];
  const source = follow({wanted: () => needs}), a = piece('a');
  await source.open();
  source.starts(a); source.arrives(a);
  seconds(1000);
  assert.deepEqual(said, [null], 'all it needs is there');
  needs = ['a', 'b'];
  watch.look();
  seconds(10);
  watch.look();                             // moved once more: the wait goes on
  seconds(6);
  assert.deepEqual(said, [null, 'slow']);
  watch.end();
  watch.look();
  seconds(1000);
  assert.deepEqual(said, [null, 'slow']);
});

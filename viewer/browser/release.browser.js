/**
 * What a release relies on (issue #110): each page reads the data of its own version, and the
 * check of a published site (check-site.mjs) sees what is wrong with one.
 */
import test, {after, before} from 'node:test';
import assert from 'node:assert/strict';
import {spawnSync} from 'node:child_process';
import http from 'node:http';
import {mkdtempSync, readFileSync, rmSync, symlinkSync, writeFileSync} from 'node:fs';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {fileURLToPath} from 'node:url';
import {address, drawn, open, publishAs, publishedTotal, start, stop} from './site.mjs';
import {checkSite} from './check-site.mjs';
import {DATA_VERSION} from '../facts.generated.js';
import {numberFormat} from '../number.js';
import {textsOf} from '../text.js';

const DESKTOP = {width: 1280, height: 800};
const statistics = JSON.parse(readFileSync(new URL('../../data/processed/statistics/layers.json', import.meta.url), 'utf8'));

before(async () => { publishAs(DATA_VERSION); await start(); });
after(stop);

/* ------------------------------------------- each page reads the data of its own version */

/**
 * Open the map as sensisat.org, with `online`, {path: JSON}, on data.sensisat.org beside the map
 * files. `use` also gets the lists of the data that the page asked for. `all` is filled with those
 * asked for anywhere, in order.
 */
const asTheSite = (online, use, expected = [], all = []) => open('/about-the-data.html', {...DESKTOP, expected}, async (page) => {
  const asked = [];
  let ended = false;
  const answer = async (route) => {
    const {hostname, pathname} = new URL(route.request().url());
    if (pathname.endsWith('.json')) all.push(hostname + pathname);
    const headers = {'Access-Control-Allow-Origin': 'https://sensisat.org', 'Access-Control-Expose-Headers': 'content-range'};
    if (hostname === 'data.sensisat.org' && pathname.endsWith('.json')) {
      asked.push(pathname);
      const found = online[pathname];
      return route.fulfill({status: found ? 200 : 404, contentType: 'application/json', headers, body: JSON.stringify(found ?? {})});
    }
    // The host of the pages has no data. The map looks there too, after its own version.
    if (hostname === 'sensisat.org' && pathname.startsWith('/data/')) return route.fulfill({status: 404});
    const response = await route.fetch({url: address() + (hostname === 'data.sensisat.org' ? '/data' : '') + pathname});
    return route.fulfill({response, headers: {...response.headers(), ...headers}});
  };
  // A test can end while a file is on its way: nobody waits for that one any more.
  await page.route(/^https:\/\/(data\.)?sensisat\.org\//, (route) => answer(route).catch((error) => { if (!ended) throw error; }));
  await page.goto('https://sensisat.org/');
  await use(page, asked);
  ended = true;
});

/** The index of the invented site: at the top, and as the copy of a version, with links to the same map files. */
async function indexes() {
  const top = await (await fetch(`${address()}/data/index.json`)).json(), copy = structuredClone(top);
  for (const layer of Object.values(copy.layers)) layer.asset = `../../${layer.asset}`;
  return {top, copy};
}

const OURS = `/versions/${DATA_VERSION}/index.json`;

test('the site reads the data of its own version, also when a newer one is online', async () => {
  const {top, copy} = await indexes();
  const newer = {...structuredClone(top), version: '2099-01-01'};
  for (const {islands} of Object.values(newer.layers)) {
    for (const {stats} of Object.values(islands)) for (const year of Object.keys(stats.extent_by_year ?? {})) stats.extent_by_year[year] *= 2;
  }
  await asTheSite({'/index.json': newer, '/versions/2099-01-01/index.json': newer, [OURS]: copy}, async (page, asked) => {
    await drawn(page, 'buildings-dated');
    await page.waitForFunction((all) => window.sensisat.state.scope?.label === all, textsOf('en').where.all(8));
    assert.equal(await page.locator('#version').innerText(), DATA_VERSION);
    const year = await page.evaluate(() => window.sensisat.state.year);
    assert.equal(await page.locator('#readout .big').innerText(),
                 `${numberFormat('en')(publishedTotal('buildings-dated', 'extent_by_year', year))} km²`);
    assert.deepEqual(asked, [OURS]);
  });
});

test('where its version is not online, the site says so, and shows no numbers of another one', async () => {
  const {top} = await indexes();
  const gone = [/^console: Failed to load resource: [^]*404/, /^console: Error(: no catalogue found in| \()/];      // Firefox says less
  await asTheSite({'/index.json': top, '/catalog.json': {links: []}}, async (page, asked) => {
    await page.waitForFunction((said) => document.querySelector('#map-message').textContent.includes(said), textsOf('en').problems.data);
    assert.equal(await page.locator('#readout').innerText(), '');
    assert.deepEqual(asked, [OURS, OURS.replace('index', 'catalog')]);
  }, gone);
});

test('the site asks for its data in one order, and never says that the layers are the published ones', async () => {
  const {copy} = await indexes(), order = (list) => [`data.sensisat.org/versions/${DATA_VERSION}/${list}`,
                                                    `sensisat.org/data/${list}`, `sensisat.org/data/processed/${list}`];
  const gone = [/^console: Failed to load resource: [^]*404/, /^console: Error(: no catalogue found in| \()/];
  for (const [online, wanted] of [[{[OURS]: copy}, order('index.json').slice(0, 1)], [{}, [...order('index.json'), ...order('catalog.json')]]]) {
    const all = [];
    await asTheSite(online, async (page) => {
      if (online[OURS]) await drawn(page, 'buildings-dated');
      else await page.waitForFunction((said) => document.querySelector('#map-message').textContent.includes(said), textsOf('en').problems.data);
      assert.equal(await page.locator('#map-message div').innerText(), online[OURS] ? '' : textsOf('en').problems.data);
    }, gone, all);
    assert.deepEqual(all, wanted);
  }
});

/* ------------------------------------------------------- the map on a developer's computer */

/** The catalogue that a build leaves: a list of the layers, one of the islands of each, and a file for each island. */
function catalogueOf({version, layers}) {
  const json = {'/data/catalog.json': {version, links: Object.keys(layers).map((id) => ({rel: 'child', href: `./${id}/collection.json`}))}};
  for (const [id, {title, asset, islands}] of Object.entries(layers)) {
    const names = Object.keys(islands), file = (name) => `${name.replaceAll(' ', '-')}.json`;
    json[`/data/${id}/collection.json`] = {id, title, links: names.map((name) => ({rel: 'item', href: `./${file(name)}`}))};
    for (const name of names) {
      json[`/data/${id}/${file(name)}`] = {bbox: islands[name].bbox, assets: {data: {href: `../${asset}`}},
                                          properties: {island: name, 'sensisat:statistics': islands[name].stats}};
    }
  }
  return json;
}

/** Open the map on this computer, with `here`, {path: JSON}, as its own data, and the published layers online. */
async function onThisComputer(here, {language = 'en'} = {}, use) {
  const {top, copy} = await indexes(), asked = [];
  const expected = [/^console: Failed to load resource: [^]*404[^]*\/data\//];
  for (const layer of Object.values(copy.layers)) layer.asset = `${address()}/data/${layer.asset.split('/').pop()}`;
  await open(language === 'en' ? '/' : `/${language}/`, {...DESKTOP, expected, prepare: async (page) => {
    await page.route(/\/data\/.*\.json$|^https:\/\/data\.sensisat\.org\//, (route) => {
      const {hostname, pathname} = new URL(route.request().url());
      const online = hostname === 'data.sensisat.org';
      asked.push(online ? `online${pathname}` : pathname);
      const found = online ? {[OURS]: copy}[pathname] : here(top)[pathname];
      return route.fulfill({status: found ? 200 : 404, contentType: 'application/json',
                            headers: {'Access-Control-Allow-Origin': '*'}, body: JSON.stringify(found ?? {})});
    });
  }}, async (page) => {
    await drawn(page, 'buildings-dated');
    await use(page, asked, textsOf(language));
  });
}

test('after a build, which leaves no index.json, the map on this computer shows what was built', () =>
  onThisComputer((top) => catalogueOf({...top, version: '2099-01-01'}), {}, async (page, asked) => {
    assert.equal(await page.locator('#version').innerText(), '2099-01-01');
    assert.equal(await page.locator('#map-message div').innerText(), textsOf('en').problems.built);
    assert.deepEqual(asked.filter((path) => path.startsWith('online')), []);
    await page.waitForFunction((all) => window.sensisat.state.scope?.label === all, textsOf('en').where.all(8));
    const year = await page.evaluate(() => window.sensisat.state.year);
    assert.equal(await page.locator('#readout .big').innerText(),
                 `${numberFormat('en')(publishedTotal('buildings-dated', 'extent_by_year', year))} km²`);
    // The half-years have their names, and not the numbers that the file holds.
    await page.selectOption('#layer', 'settlement-era-b');
    await drawn(page, 'settlement-era-b');
    const labels = Object.values(statistics['settlement-era-b']['Gran Canaria'].properties.epoch_labels);
    assert.ok((await page.locator('#readout').innerText()).includes(labels.at(-1)), await page.locator('#readout').innerText());
    assert.ok((await page.locator('#panel').innerText()).includes(`First detected by ${labels.at(-1)}`));
  }));

test('once publish.py has written index.json, the map on this computer says nothing', () =>
  onThisComputer((top) => ({'/data/index.json': top}), {}, async (page) => {
    assert.equal(await page.locator('#map-message div').innerText(), '');
  }));

for (const language of ['en', 'es']) {
  test(`a computer without data shows the published layers, and the map says so (${language})`, () =>
    onThisComputer(() => ({}), {language}, async (page, asked, {problems}) => {
      assert.equal(await page.locator('#version').innerText(), DATA_VERSION);
      assert.equal(await page.locator('#map-message div').innerText(), problems.published);
      assert.ok(await page.locator('#map-message button').isHidden());
      assert.deepEqual(asked, [...['index', 'catalog'].flatMap((list) => [`/data/${list}.json`, `/data/processed/${list}.json`]), `online${OURS}`]);
      // It stays when another layer comes, whose own trouble would be said first.
      await page.selectOption('#layer', 'covered-agriculture');
      await drawn(page, 'covered-agriculture');
      assert.equal(await page.locator('#map-message div').innerText(), problems.published);
    }));
}

/* ------------------------------------------------------- the check of a published site */

/** Check the invented site. Its map files hold no island as the statistics do, so none is counted. */
async function check(options) {
  const said = [];
  const right = await checkSite(address(), {minutes: 0, island: null, say: (line) => said.push(line), ...options});
  return {right, said: said.join('\n')};
}

test('the check sees another number, another map, and another version of the data', async () => {
  const other = structuredClone(statistics);
  other['loss-events']['El Hierro'].properties.change_km2['2021-2024'].loss_of_cover_km2 += 1;
  for (const [options, wanted] of [
    [{statistics: other}, /loss-events says ".*", and the statistics "−/],
    [{island: {name: 'La Graciosa', layer: 'buildings-dated', view: '&lat=29.26&lon=-13.48&zoom=14'}}, /La Graciosa has .* km² in the map file/],
    [{version: '2000-01-03'}, /data version/],
  ]) {
    const {right, said} = await check(options);
    assert.equal(right, false, String(wanted));
    assert.match(said, wanted);
  }
});

test('the check passes a site with nothing wrong, and waits for a server that still gives the old script, but not for ever', async () => {
  const folder = mkdtempSync(join(tmpdir(), 'sensisat-')), script = join(folder, 'app.bundle.js');
  try {
    for (const name of ['index.html', 'app.bundle.js']) {
      writeFileSync(join(folder, name), Buffer.from(await (await fetch(`${address()}/${name}`)).arrayBuffer()));
    }
    const built = readFileSync(script);
    const headers = readFileSync(new URL('../_headers', import.meta.url), 'utf8');
    writeFileSync(join(folder, '_headers'), headers);               // the invented site sends only one of them
    assert.match((await check({files: folder})).said, /the permissions-policy of the page is not the one in/);
    writeFileSync(join(folder, '_headers'), headers.replace(/^ {2}.*$/gm, ''));      // and now one that no file asks for
    assert.match((await check({files: folder})).said, /the content-security-policy of the page is not the one in/);
    writeFileSync(join(folder, '_headers'), headers.replace(/^ {2}(?!Content-Security).*$/gm, ''));
    writeFileSync(script, 'of another release');
    const never = await check({files: folder});
    assert.equal(never.right, false);
    assert.match(never.said, /app\.bundle\.js is not the file in/);
    let waits = 0;
    const later = await check({files: folder, minutes: 5, pause: async () => {
      if ((waits += 1) === 2) writeFileSync(script, built);
      assert.ok(waits < 9, 'the check never saw the new script');
    }});
    assert.ok(later.right, later.said);
    assert.equal(waits, 2);
  } finally {
    rmSync(folder, {recursive: true});
  }
});

/** The invented site on a computer without data of its own: the published data stands at /online/. */
async function withoutData(use) {
  const {copy} = await indexes();
  const other = http.createServer(async (request, response) => {
    const here = `http://127.0.0.1:${other.address().port}`;
    if (request.url.startsWith('/data/')) { response.writeHead(404).end(); return; }
    if (request.url === `/online${OURS}`) { response.writeHead(200, {'Content-Type': 'application/json'}).end(JSON.stringify(copy)); return; }
    const {range} = request.headers;
    const answer = await fetch(address() + request.url.replace('/online/', '/data/'), {headers: range ? {range} : {}});
    let body = Buffer.from(await answer.arrayBuffer());
    if (request.url === '/app.bundle.js') body = Buffer.from(String(body).replaceAll('https://data.sensisat.org/', `${here}/online/`));
    const headers = Object.fromEntries(['content-type', 'content-range', 'accept-ranges', 'content-security-policy']
      .filter((name) => answer.headers.has(name)).map((name) => [name, answer.headers.get(name)]));
    response.writeHead(answer.status, headers).end(body);
  });
  await new Promise((done) => other.listen(0, '127.0.0.1', done));
  try {
    await use(`http://127.0.0.1:${other.address().port}`);
  } finally {
    other.closeAllConnections();
    other.close();
  }
}

test('the check passes a computer without data, which shows the published layers and says so', () => withoutData(async (place) => {
  const said = [];
  assert.ok(await checkSite(place, {minutes: 0, island: null, say: (line) => said.push(line)}), said.join('\n'));
}));

test('an address that only leads to another site is not checked in its place', async () => {
  const other = http.createServer((request, response) => response.writeHead(302, {Location: address() + request.url}).end());
  await new Promise((done) => other.listen(0, '127.0.0.1', done));
  try {
    const said = [];
    assert.equal(await checkSite(`http://127.0.0.1:${other.address().port}`, {minutes: 0, island: null, say: (line) => said.push(line)}), false);
    assert.match(said.join(), /leads to another site/);
  } finally {
    other.close();
  }
});

test('the check does not wait for ever for a picture, nor for the whole', async () => {
  const other = http.createServer(async (request, response) => {
    if (request.url === '/pictures/place.jpg') return;                                   // no answer, ever
    const answer = await fetch(address() + request.url);
    response.writeHead(answer.status, {'Content-Type': answer.headers.get('content-type') ?? 'text/plain'}).end(Buffer.from(await answer.arrayBuffer()));
  });
  await new Promise((done) => other.listen(0, '127.0.0.1', done));
  try {
    for (const [waits, wanted] of [[{picture: 1000}, /pictures that do not load: \S+place\.jpg/], [{limit: 3000}, /not ended after 3 seconds, at http\S+ on a laptop/]]) {
      const said = [];
      assert.equal(await checkSite(`http://127.0.0.1:${other.address().port}`, {minutes: 0, island: null, say: (line) => said.push(line), ...waits}), false);
      assert.match(said.join('\n'), wanted);
    }
  } finally {
    other.closeAllConnections();
    other.close();
  }
});

test('the check, started without an address or with an empty value, refuses and tries nothing', () => {
  const script = fileURLToPath(new URL('check-site.mjs', import.meta.url)), folder = mkdtempSync(join(tmpdir(), 'sensisat-'));
  const link = join(folder, 'link.mjs');
  try {
    symlinkSync(script, link);
    for (const [file, ...values] of [[script], [link], [script, ''], [script, 'sensisat.org'], [script, 'http://sensisat.org'], [script, address(), '--files', ''],
                                     [script, address(), '--minutes', '']]) {
      const {status, stderr} = spawnSync(process.execPath, [file, ...values], {encoding: 'utf8', timeout: 20_000});
      assert.deepEqual([status, /npm run check:site -- <address>/.test(stderr)], [2, true], values.join(' '));
    }
  } finally {
    rmSync(folder, {recursive: true});
  }
});

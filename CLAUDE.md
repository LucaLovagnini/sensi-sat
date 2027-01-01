# CLAUDE.md

Guidance for Claude Code (claude.ai/code) when working in this repository.

## Project Overview
<!-- figures: sensisat/config.py; external:design target set by Luca (plan §4 decision 4) @ 2026-09-18 -->

SensiSat visualises urban expansion in the Canary Islands over time from open
land-cover and cadastral datasets, for researchers, conservation NGOs and
environmental planners.

**Geographic scope:** Canary Islands, bbox `(-18.50, 27.50, -13.20, 29.60)`.
**Temporal scope:** 1900–2026, from the Spanish cadastre and satellite products.
**Design target:** ~1,000 visitors/month — every hosting option is free at that
scale, so choices are about simplicity, not cost.

## The user, and how to work with him

Luca is a **senior software engineer with no geospatial background**, and the
project exists so he can learn the domain. This is the single most important thing
about working here:

- **Define every domain term the first time it appears**, in the code, in commit
  messages and in the docs. Not "we reproject to EPSG:3035" but what a projection
  is and why this one.
- **Show the arithmetic** behind any estimate, so it can be checked.
- **Park options, don't drop them.** If an approach is rejected, record the number
  that rejected it.
- When he says he is stepping out, **keep going** — do not block on questions that
  a stated assumption can carry.

## Current state (2026-09-20)
<!-- figures: docs/validation.md; docs/data-evaluation.md; scripts/m3_rescore.py @ 2026-12-25 -->

M0 (data evaluation), M1 (source decisions), M2 (processing pipeline), M3
(accuracy assessment), M4 (viewer) and M4b (the public "about the data" page) are
complete. The site is live but **unannounced** at
`https://sensisat.org`, and since 2026-12-31 **every merge into `main` is published there by
itself** (see "Releases"). **M4c** — figure provenance, every published
number accounted for — was **implemented 2026-09-21** (`docs/design/figure-provenance.md`;
acceptance `python scripts/verify_m4c.py`). **The repository went public on
2026-09-21** after the checklist at the end of this file was walked. **M5** — the
per-zone statistics panel, attribution and releases — remains.

M3's result, in `docs/validation.md`, measured on **30 m squares** (see point 16) and
judged by one interpreter, the author, **was for the building layer with 10 m pixels.** The
layer has had 5 m pixels since 2026-12-25; §11 there scores the same judgements against
it. Only "holds no building" can be scored whole (**98.4 % ± 1.1**). The other three
classes gained land that no judged square, or only three, stands for (21, 24 and 31 % of
their area), so they have a figure only where both maps agree: 98.1 % ± 2.7, 70.4 % ± 10.0 and 69.7 % ± 10.4.
Always give the share with the figure, and never say the finer map is more accurate: that
is not shown. The 10 m results, user's accuracy, first reading: **98.1 % ± 2.7**
for "holds a pre-2015 building" and **98.0 % ± 1.2** for "holds no building" (both
read once), **64.1 % ± 9.9** for "holds a building that appeared 2015–2024" and
**71.8 % ± 9.6** for the undated class. A second, non-blind reading of those two weak
classes only (228 squares) is a check on the interpreter, not the other end of a
range (§7). The error-adjusted area (**462.65 ± 82.74 km²** of cells holding a
building, against 324.41 km² mapped) is **withdrawn** until the empty-land squares it
rests on are judged again (issue #24). It was an extent measure, never to be set
against the 100 km² of footprint.

**The layer's years mean "built OR comprehensively rebuilt"**, by the Catastro's own
definition — a *reforma integral* resets the year (`data-evaluation.md` §11). That is
one of three observed reasons why about a third (32.6 % ± 9.6) of the squares the 10 m map
marked as new construction 2015–2024 already held a building in 2015. The other two are
older registered buildings that raster lost or drew just outside the square, and shells left
unfinished in the 2008 crash and completed years later (`validation.md` §5). The
renovation part is a definition we misread, not a data fault. Among the squares that the
10 m and the 5 m map both call new, 25.9 % ± 9.6 (21 of 81) already held a building in 2015.
That is another set of squares, not an improved figure, and only 1 of the 21 has an older
registered building inside it (§11).

**The decisions are in `docs/decisions.md`.** The plan that held them
(`~/.claude/plans/ok-i-think-that-purrfect-horizon.md`, kept outside the repo on
purpose) was deleted by Claude Code's automatic cleanup of old sessions and plans,
found 2026-11-24. Retention is now set in Luca's user settings
(`cleanupPeriodDays`). Its §4 held all 19 decisions, which the code still cites by
number; the register reconstructs every one that can be placed, marks the numbers
that cannot, and says where the plan's other sections survive. **M5 has no
surviving spec and needs re-planning.**

### Google Earth Engine is no longer used

The original prototype used GEE with Google Dynamic World. **Dynamic World was
disqualified in M0**: it reported 308 km² built on Gran Canaria alone, more than
double CORINE's artificial total for that island, and more than the whole
archipelago in every other product. The notebooks under `geeLocalTesting/` are kept
as history. Nothing in `sensisat/` touches GEE, and no new work should add it.

## Layout
<!-- figures: scripts/build.py; scripts/fetch_m0.py; docs/pipeline.md @ 2026-09-21 -->

| | |
|---|---|
| `sensisat/` | the package — adapters, grid, encoding, derivation, QA, catalogue |
| `scripts/analysis_01..30` (no 04, 05, 06 or 15) | the evidence; every number in the docs is reproducible from these |
| `scripts/build.py` | M2: produce, check and catalogue the seven layers. It works in `data/processed-staging/` and changes `data/processed` only if the layers pass their checks |
| `scripts/verify_m2.py` | M2's acceptance criteria as an executable check |
| `scripts/m3_*.py` | M3: `sample` (draw), `label` via viewer, `score` (Olofsson), `rescore` (the same judgements against the 5 m layer, Stehman), `diagnose`, `recheck`, `review` |
| `scripts/sync_docs.py` | rewrite (or `--check`) every live figure in the documents |
| `sensisat/translation.py`, `scripts/translation.py` | the check that blocks a release while a Spanish text no longer matches the English it was translated from; `--check`, `create`, `accept`. How to use it: `docs/viewer.md` §8 |
| `scripts/plan_review.py` | list the plan's forward-looking sentences and the build figures typed into it — the plan is outside the repo, so nothing else checks it |
| `sensisat/facts.py` | the published figures as functions — the single source for prose. The size figures are read from `data/processed/statistics/sizes.json`, which `build.py` writes, so they need no rasters |
| `sensisat/provenance.py` | where every hand-written figure on the public page came from |
| `viewer/` | M4: the map. `python viewer/serve.py` then open `/viewer/`. The words on the map are in `viewer/text.en.js` and, in Spanish, `viewer/text.es.js`; the Spanish pages are in `viewer/es/`. **The page loads `app.bundle.js`** — after editing `app.js`, a `text.*.js` or any other module of the map, run `cd viewer && npm run build` |
| `viewer/browser/` | the pages in a real browser, at phone and desktop size: `cd viewer && npm run test:browser` (needs `npx playwright-core install --only-shell chromium` once). Not part of `npm test` or `pytest`; CI runs it in the `tests` job. After changing a page, `style.css` or `about.css`, run it: `docs/viewer.md` §9 |
| `scripts/social_image.py` | draws `viewer/social-preview.png` and `social-preview-es.png`, the picture a shared link shows in each language, and `favicon.ico`; full-resolution pixels only, no basemap, and one figure, the cadastre's access date, because the figure gate cannot read a picture. Redraw after reading the cadastre again |
| `scripts/layer_pictures.py` | draws `viewer/pictures/`: one town in each layer, for the first table of the public page, and one village in the two datasets behind the settlement layer, for the figure on places without a year. Redraw after a rebuild; a test fails until then |
| `tests/` | the pytest suite over small fixture rasters — `pytest` counts them |
| `sensisat/figures.py`, `tests/test_documented_numbers.py` | the figure gate: what a figure is, and the tests that every one is accounted for |
| `scripts/review_figures.py`, `.claude/skills/verify-figures/` | the three judgements the gate cannot make, and their attestation `docs/figures-review.json` |
| `.githooks/pre-push` | refuses to push while the review is stale; enable per clone with `git config core.hooksPath .githooks` |
| `tests/conftest.py` | the rules every test runs under: no network for the whole session (Python sockets in the test process, proxies cleared); a test reading the untracked build carries `needs_rasters` or `needs_index`; every skip and xfail is counted by reason; `SENSISAT_CI` refuses any skip not in `ALLOWED_IN_CI` or not in its recorded count; `SENSISAT_NO_SKIPS`, set by every gate that runs pytest, refuses them all |
| `.github/workflows/tests.yml` | CI on every pull request and merge: ruff, pytest under `SENSISAT_CI` with coverage, the viewer's coverage, the bundle build, the browser tests, and that the figure review is current; forks get no secrets. The figure gate runs there; only the tests that read the rasters, STAC items or `index.json` skip |
| `scripts/coverage_summary.py`, `coverage-floor.json` | the share of lines the tests executed, per language, from `pytest --cov` (`[tool.coverage]` in `pyproject.toml`) and `npm run coverage` (monocart-coverage-reports, set up in `viewer/mcr.config.mjs`), which first needs a whole `npm run test:browser` in Chromium. **Required since #107**: the `tests` check fails when a language is below its floor in the json file. The floor is 80 %, and we measure more than that, so it does not notice every new script without tests: write them anyway. `--set-floor` writes it, in a fresh clone. Any file left out is listed there with its reason |
| `tests/toy/` | three invented islands in the real format of every source. A test that takes the fixture `toy` has the whole package at work on them, and may write only in its own temporary folder |
| `sensisat/data_version.py` | the name of the published data, a day, for a paper to cite. `build.py` gives it; a test refuses data that changed and kept its name |
| `.github/workflows/release.yml`, `.github/release/` | **merging into `main` publishes**: the pages are built, tried in a browser at a test address, put on sensisat.org, tried there, and taken back if that fails. `docs/viewer.md` §7, "The release that GitHub makes" |
| `constraints.txt` | the exact Python package versions CI installs; install with `-c constraints.txt` to test what CI tests, and refresh it on purpose in its own pull request |
| `.coderabbit.yaml` | the second reviewer's instructions — points it at the traps below, per path |
| `.claude/skills/triage-review/` | how every review thread is answered: verify, then fixed / rejected / parked, reply, resolve |
| `scripts/review_sweep.py` | put existing code in front of the reviewer, which only ever sees diffs |
| `data/` | gitignored: `raw/` downloads (~13 GiB), `processed/` published layers. Except `processed/statistics/`, tracked: the statistics, the seam and the published sizes, which every live figure is computed from; and `processed/m3_30m/`, the accuracy sample. The list of the downloads, with their checksums, is `docs/figures/data/downloads.csv`, written by `scripts/list_downloads.py` |

### The documentation, and which question each file answers

Nothing under `docs/` is loaded automatically — **this file is the only router**, so
a question not indexed here is a question a fresh session will not know to look up.

| file | answers | published? |
|---|---|---|
| `docs/concepts.md` | what a raster, projection, COG, extent-vs-surface *is* | internal |
| `docs/decisions.md` | what a cited decision (decision 7, decision M1.2) means and where its evidence is; where the lost plan's other sections survive | internal |
| `docs/data-evaluation.md` | M0: which datasets to trust and why; §10 the bucketed pre-1980 years; **§11 what the cadastre's year actually means**; §12 GHSL vs the cadastre on timing | internal |
| `docs/design/seam-harmonization.md` | why 2015/2016 is declared and never blended | internal |
| `docs/pipeline.md` | M2: the seven layers, the grid, the QA gates, the results | internal |
| `docs/validation.md` | M3: the accuracy numbers, how they were measured, and §9 why the first attempt was discarded | internal |
| `docs/viewer.md` | M4: how the map works, why OpenLayers, the WebGL constraints | internal |
| `docs/spanish-glossary.md` | which Spanish word stands for each term of the site, and the words with a legal meaning that it avoids | internal |
| `docs/design/scaling.md` | hosting cost, guardrails G1–G7, the R2 migration and the pre-flight that de-risked it | internal |
| `docs/design/figure-provenance.md` | M4c: how every published number is generated, declared or excepted; the limits; what building it found | internal |
| `viewer/about-the-data.html` | **the public page** — every figure with its conditions, for a cold reader | **PUBLISHED** |
| `viewer/how-it-works.html` | the page for software engineers — the whole system and what was decided against. English only (`ENGLISH_ONLY` in `sensisat/translation.py`). It sums up the documents above, so a change of design there may need a change here | **PUBLISHED** |

**The repo is public since 2026-09-21** (github.com/LucaLovagnini/sensi-sat; the
going-public checklist below was walked, `verify_m4b.py` 18/18, but for its step 4: no
full reading of the figures by a person is on record, #76). `docs/`
is therefore readable by anyone, though written for us; the page remains the only
thing written *for* a cold reader, and it links to the repository from "How to
cite". Being public changes one habit — see `CONTRIBUTING.md`: the documents
execute code, so never run the gate on a branch you have not read.

**Keeping this honest.** When something load-bearing is learned, the one-line
version belongs here and the working detail belongs in `docs/`. A fact that exists
only in `docs/` will be missed; a fact that exists only here loses its evidence.

```bash
pip install -e ".[zarr,dev]" -c constraints.txt   # the versions CI tests with
python scripts/build.py --all       # 7 layers x 8 islands -> data/processed/
python scripts/verify_m2.py
pytest && ruff check .          # M0 analysis scripts have relaxed layout rules
```

## Things that are easy to get wrong here
<!-- figures: docs/data-evaluation.md; docs/validation.md; docs/pipeline.md; docs/design/seam-harmonization.md; docs/viewer.md; scripts/analysis_22_extent_and_surface_one_source.py; scripts/analysis_28_tracker_2607.py; sensisat/facts.py @ 2026-12-31 -->

These each cost real time to find. Read before touching the data code.

1. **Never subtract two maps made at different times by different methods.** Found
   three times in M0. WSF 2015 vs 2019 implies 9.7 %/yr growth; Copernicus's own
   status layers read 215 → 185 → 259 km². Only purpose-built *change* layers
   measure change. `datasets/copernicus.py` carries this warning in its docstring.
2. **Pixels are degrees, not metres.** A "10 m" pixel is ~88 m² at 28°N, not 100.
   Counting pixels and multiplying overstates area by ~12 %. Use
   `raster.area_km2`, which integrates row by row. **And they are not all one size:**
   since 2026-12-25 `buildings-dated` has 5 m pixels, four in each shared 10 m one
   (issue #86). Read a file's transform; count in 10 m pixels with `grid.parts_of`; make
   a finer grid with `grid.split`, never with `for_island(island, PIXEL_DEG / 2)`, which
   does not line up on every island. In the viewer, `entry.pixelDeg` and `rowAreas()`.
   **A map file that changes in any way gets a new name** (`LayerSpec.mosaic_name`,
   `catalog.mosaic_path`; never type `archipelago.tif`), and the old file stays on the
   server, because maps and indexes already in browsers go on reading it.
3. **Extent and surface are different quantities.** Extent = pixels *containing*
   settlement (saturates); surface = m² of built cover (keeps growing). Never compare
   one against the other, and compare their growth only when both come from **one
   source**. Until 2026-12-24 this list said the gap "reverses" on Fuerteventura (+400 %
   extent vs +162 % surface, 1990→2015): that set WSF Evolution against GHSL. On the
   cadastre alone it is +135.8 % vs +167.1 %, and surface grows faster on all four large
   islands (analysis 22, on the 5 m layer). WSF Evolution's 1994 and 2000 jumps on Fuerteventura and
   Lanzarote are late detection, not building.
4. **Every product means something different by "built".** Archipelago totals:
   CORINE 469.5, WSF Evolution 376.9, Copernicus sealed 341.5, WSF Tracker 296.3 (measured on
   release 2607, with greenhouses; 305.2 in the one M0 measured), Copernicus built-up 259.3, GHSL 152.9, cadastre 100.3 km². None is wrong. State the definition.
5. **Never resample a category.** Years, epochs and class codes move with
   nearest-neighbour only; averaging 1994 and 2006 gives a date nothing happened.
6. **A COG is defined by its byte layout**, not by having overviews. Write through
   `raster.write_cog`, which uses GDAL's COG driver; appending overviews to a
   GeoTIFF fails `rio cogeo validate --strict`.
7. **The 2015/2016 seam is declared, never blended.** Measured on the two source
   products, the masked 10 m Tracker baseline reads 28–52 % less than WSF Evolution's
   30 m map on the five largest islands (26–52 % in M0, on a release that no longer exists), because
   the method changed. On the published layers it shows as
   era-a's undated class, not as a drop. See `docs/design/seam-harmonization.md`.
8. **Greenhouses read as buildings to radar.** WSF Tracker's release 2607 flags 69 % of
   the ground of Gran Canaria's greenhouse parcels as built-up (72 % in the release M0 measured). They are masked out of the urban
   layers and published as `covered-agriculture` (decision M1.2).
9. **`stats.zonal()` must stay the only implementation** of per-zone statistics
   (decision 7). `tests/test_api_parity.py` enforces it.
10. **A protected area is not automatically a negative control.** The legal
    category decides it: *Parque Nacional* / *Reserva Natural Integral* /
    *Reserva Natural Especial* forbid settlement, but *Parque Natural*,
    *Paisaje Protegido* and *Parque Rural* explicitly include inhabited land — a
    product finding buildings inside one is **right**. And no control works until
    known roads and buildings are buffered and subtracted: Teide contains 127
    OSM-mapped buildings.
11. **A skipped check is not a passed check.** `qa.summarise()` reports measured,
    skipped and failed separately, because a build once claimed "217/217 passed"
    when 49 of those had never run.
12. **Do not write sparse COGs.** `SPARSE_OK` saves ~5 % (DEFLATE already squashes
    ocean) and makes the file unreadable by geotiff.js, so no browser can open it.
13. **Overviews use `mode`, not `nearest`.** Nearest makes sparse buildings vanish
    when zoomed out; mode keeps them and never invents a value. `average` would
    also keep them but would invent years, so it is only for the continuous layers.
14. **A valid STAC catalogue is not a usable one.** Schemas never check that an
    href resolves. The `assets-resolve` gate does.
15. **A partial build must not erase the rest of the catalogue.** It is assembled
    from what is on disk, not from one run's records.
16. **An accuracy assessment's unit must be bigger than the geolocation error it
    is measuring across.** M3's first run judged single 10 m pixels and had to be
    thrown away: the median Canary building is 121 m² against a 100 m² pixel and
    81 % are ≤ 2 pixels, so a built pixel has no interior and 78–87 % of drawn
    points landed on a class boundary — against a photograph showing a **roof**
    while the map stores a **ground footprint**, which orthorectification does not
    reconcile because it corrects terrain and not building height. The redraw uses
    30 m squares and asks "is there a building anywhere inside", which is a question
    a photograph can answer. Do not compare the two runs' km²: 30 m cells
    *containing* a building is extent (324 km²), building footprint is surface
    (100 km²).
17. **Per-class accuracy and error-adjusted area need opposite allocations.** User's
    accuracy for a class uses only that class's own points, so ~100 is plenty and
    more buys almost nothing. Error-adjusted area is decided entirely by the
    95 %-of-land `not_built` stratum, where each point carries 12.8 km². Raising
    only that stratum from 123 to 557 points moved the area interval from ±201 km²
    (unpublishable) to ±83 km² (publishable).
18. **A mis-dated building is invisible to every automated gate.** They all compare
    our totals against other products' totals, where a building given the wrong
    year is still a building. M3 found 29 % of the `new 2015–2024` class was
    already standing in 2015, and the 30 m redraw raised it to 33 % (32.6 % ± 9.6).
    The Catastro's year means "built or comprehensively rebuilt", so a comprehensive
    rebuild resets it; that is one of three observed reasons, the others being older
    buildings too small for the raster and shells finished years later
    (`validation.md` §5). Only human interpretation finds this class of error.
19. **GHSL cannot date recent growth.** Its 1975, 1990 and 2000 epochs are
    observed Landsat and agree with the cadastre to within a 0.58–1.26 increment
    ratio — the only corroboration the unphotographed pre-2005 decades have. But
    after 2010 the two diverge 5× then 8×, because GHSL interpolates between sparse
    observations and smooths Spain's 2008 construction crash out of existence: it
    puts its **largest increment of the whole series in 2015–2020**, when the
    cadastre records 11 % of the pre-crash rate. Use it for the long trend and for
    density, never for timing after ~2005 (`data-evaluation.md` §12).
20. **The viewer reads `index.json`, not the STAC items**, and `publish.py` writes it, not
    `build.py`. It is a flattened runtime index (one request instead of a 64-file STAC walk).
    `build.py` deletes it, because a stale one shows old numbers while every gate passes. Run
    `python scripts/publish.py` after any rebuild. Without it the map on your own computer reads
    the catalogue that the build wrote, with numbers for whole islands only; without both it shows the
    published layers. It says which (issue #100). Online, each page
    reads the index of its own version, `versions/<name>/index.json`, whose folder never changes
    (`docs/viewer.md` §7). So **new data is uploaded BEFORE its pull request is merged**.
21. **Numbers in documents are generated, not typed — but only the marked ones.**
    A figure derived from the current build goes in `sensisat/facts.py` and is
    written into the document by `cog` through `scripts/sync_docs.py`. `build.py`
    regenerates them (a rebuild is what makes them stale, so it fixes them and you
    review the diff), `pytest` checks them, and `publish.py` refuses to assemble
    `dist/` while any disagrees. **Never hand-type a live figure** — mark it, or it
    will go stale in silence, which has already happened twice.
22. **No figure may reach a reader unaccounted for.** Every run of digits on the
    page, in the map's strings (`viewer/text.en.js`) and in `README.md` must be
    generated, in `sensisat/provenance.HISTORICAL`, or excepted by a positional rule; every
    section of `docs/` and this file that states a figure carries
    `<!-- figures: <source>; … @ <date> -->` under its heading; every headline
    value `facts.py` computes is searched for typed by hand (the collision check).
    `sensisat/figures.py` is the one definition; `pytest`, `build.py` (exit 4) and
    `publish.py` (exit 3) run the same tests. Adding a number forces a choice —
    **generate it, or declare where it came from** — and the failure names the
    token and the file. The first fail-closed run surfaced 45 figures the old
    regex had silently exempted, and four viewer figures wrong on the live site.
23. **A quantity word must carry its digits.** Write "three in ten (31 %)", not
    "three in ten"; "a third (33.8 %)", not "a third". The figure gates are
    digit-based, so a number written as a word escapes them — which would make
    dodging the gate easier than satisfying it. This is the one way the whole
    arrangement could leave the project worse off than before, so it is a writing
    rule, not a preference, and a lint enforces it (`docs/design/figure-provenance.md` §4).
24. **Historical measurements must NOT be updated, and must be distinguishable.**
    Most of the ~1,300 numbers in `docs/` record why a decision was taken — the
    figure that disqualified Dynamic World, the recall that rejected GAIA. Rewriting
    them to match a later build destroys the reasoning they exist to support. But a
    reader cannot tell a frozen measurement from a stale one, so every document
    carries a generated block (`facts.contract()`) stating which is which, and a
    historical figure names the analysis script that produced it — per token in the
    registry, per section in the declaration. **The gate cannot judge** whether a
    generated figure comes from the right fact, whether a registry entry is really
    a live claim, or whether a declared source fits: that is `/verify-figures`,
    attested in `docs/figures-review.json`, which `publish.py` and the pre-push
    hook require to be current.
25. **Never let an import shadow a JavaScript built-in.** `viewer/app.js` had
    `import Map from 'ol/Map.js'` for months. The first `new Map()` anyone wrote in
    that file — a cache for the readout — silently constructed an OpenLayers map, so
    every counted view failed at `.has()` and fell back to island sums with no error
    a user could see. Minified it reads `yE.has is not a function`, nowhere near the
    import. It is `OLMap` now, and `viewer/app.test.js` refuses any import bound to a
    built-in's name.
26. **`rasterio.windows.from_bounds` returns a fractional window** whose transform
    is offset from the array `read()` actually returns. Distances computed that way
    carry a ~2.6 m floor, which silently hides exactly the sub-pixel cases that
    matter. Take the window in integer pixels around `src.index(lon, lat)`; a point
    on a built pixel must then measure 0.0 m from one.
27. **Changing an English text on the site makes its Spanish outdated, and that blocks
    the release.** Change the Spanish, then run
    `python scripts/translation.py accept <file> <text>`. Never edit the `<!-- en … -->`
    comment above a Spanish text by hand.
28. **Joining tiles with rasterio's `merge` moves them, unless the box asked for starts on a
    pixel's edge.** It returns the box's corner as if nothing had moved. Until December 2026
    GHSL was drawn 46 m north and 41 m east of its place because of it, Copernicus up to 17 m and the years of
    `settlement-era-a` up to 30 m (issue #69, `docs/pipeline.md` §3). Read with
    `raster.read_window`, which widens the box to whole pixels first, or with
    `raster.place_tiles` for a grid that is not the source's. Never call `merge` on a box
    directly (analysis 22 still does, for its scores of the images).
29. **WSF Tracker is read from our own copy, never from its producer.** Each release is deleted
    when the next comes out, about twice a year, and can revise the past: 2607 dropped 11 km² that
    the one before called built. Move to another only on purpose, after comparing the two
    (`docs/pipeline.md` §3).
30. **Do not ask GDAL's `max` whether a large pixel holds any small one.** It also asks the
    neighbours that touch the edge within its rounding error, which made extents 6 to 10 % too
    large (issue #128). Where the two grids nest, group the small pixels:
    `reshape(h, k, w, k).any(axis=(1, 3))`, after `grid.nests`.

## Before the site goes public
<!-- figures: scripts/build.py; scripts/publish.py @ 2026-09-21 -->

It must carry an **"about the data" page** (plan M4b) explaining every number's
conditions for a reader who is not us — the ladder of definitions, extent vs
surface, the 2015/2016 seam, the undated class, the cadastre's pre-1980 buckets,
growth-only encoding, greenhouses, and per-island quality. The audience quotes
these figures; publishing them without their conditions is the failure M0 spent
three findings learning to avoid.

**Checklist — nothing runs when the repository is made public, so this is the
gate (M4c).** Walk it in order; each line is a command or a look.

1. `python scripts/build.py --all` exits 0 — layers, QA gates and the figure gate.
2. `python -m pytest -q && ruff check .` clean.
3. `python scripts/verify_m4c.py` passes every criterion it can run.
4. **Luca runs `/verify-figures` himself** — the review on file was made by the
   implementing session; the three judgements need his eyes once — and attests.
5. `python scripts/publish.py` assembles `dist/` (it refuses while anything above
   is stale); open the viewer and the page from `dist/` in a browser.
6. `git config core.hooksPath .githooks` is set in the clone that will push.
7. `python scripts/verify_m4b.py` — every promised topic present, every external
   link resolving (a DOI is looked up in its registry and not opened), the accuracy section carrying real figures. **Its repository-link
   check fails until step 9**; everything else must pass here.
8. The repository README says what the numbers are conditional on, and links to
   the page rather than restating figures.
9. Only then the GitHub settings click — then `python scripts/verify_m4b.py` once
   more, which is the only check that can see the result of the click.
10. **Decided 2026-09-21:** code MIT (`LICENSE`), published layers / statistics /
    docs / page **CC BY 4.0** (`LICENSE-DATA.md`, with every source's terms read at
    source and the attribution block). Every input but one is attribution-only, so
    CC0 was unavailable. The exception is OpenStreetMap (the island outlines, ODbL):
    its share-alike clause is judged not to reach layers cut to an OSM coastline
    (decided 2026-12-22, issue #40, `LICENSE-DATA.md`). The STAC collections say `CC-BY-4.0`
    (`python scripts/build.py --catalog-only` rewrites the catalogue from disk).

## Releases: merging is publishing
Since 2026-12-31 (#110) a merge into `main` puts its pages on sensisat.org without another step.
`docs/viewer.md` has the details, the way back and the two trials. The rules:

- **Merge only what may go online now**, and watch the run of `release` until it ends. If the job
  `live` or `try-live` does not pass, look at the job `back`. If it ran, it must be green and its
  summary must say "Went back" or that the version before is the one online. If it was skipped,
  `live` stopped before it changed anything. In any other case somebody must go back by hand.
- **New data goes up first**: `python scripts/publish.py && python scripts/upload_r2.py --allow-index`, on the computer that
  built it. Then merge. The other way round, the release refuses.
- By hand: `python scripts/publish.py --pages` assembles the pages alone, and `npx wrangler deploy`
  puts them online, only if GitHub cannot. `cd viewer && npm run check:site --
  https://sensisat.org` tries a published site in a browser.
- **Give `npx wrangler rollback` a version id, always.** Without one it takes the
  deployment before the current one, which after a way back is the wrong one.
- Start "Run workflow" on `main` to repeat a release. Never re-run a run from before the merge of
  `feat/go-live` (#130): those have no job `turn`, and ignore these rules.
- Cloudflare's Web Analytics stays off for sensisat.org: its script breaks the check.

## Planning: work lives in GitHub issues

**Adopted 2026-11-24**, after the plan file under `~/.claude/plans/` was deleted by
Claude Code's cleanup of old sessions. Every piece of pending work is an issue on
the repository; the plan for it is written into the issue or its pull request, not
left in a local file. A plan-mode draft is a working copy: once approved, its
substance goes into the issue. Settled decisions go to `docs/decisions.md`.
**Issues are public**, like everything in this repository: no personal details, no
account identifiers, nothing about which credentials a machine uses. That stays in
local notes.

## Review lifecycle

**Every change reaches `main` through a pull request reviewed by a second model.**
Adopted 2026-09-27. The reviewer is **CodeRabbit**, a GitHub App that is free for
public repositories, configured by `.coderabbit.yaml` and reading this file as its
guidelines. It is a different *system* from the Claude sessions that write most of
the code — its own prompts, retrieval and linters — but not a guaranteed different
model family: CodeRabbit states that code is sent to "OpenAI and/or Anthropic".

1. Work on a branch, never on `main`.
2. **Before opening the pull request, always run `/code-review`** on the finished change, in
   a session that did not write it, and wait for its result. Fix what it finds, and run it
   again if the fixes change code. Only then push and open the pull request. Never run it at
   the same time as CodeRabbit, whose reviews are rationed: they are not for problems that
   our own review finds. (Added 2026-12-25.)
3. **Trigger the review by hand** — comment `@coderabbitai review` on the pull request.
   Since 2026-11-24 CodeRabbit skips automatic reviews here because the repository
   has too few stars, and its check then concludes *skipped*, which GitHub counts as
   passed. Wait for "Review completed" on the head commit (the merge step has the one
   exception); `/triage-review` has the commands, and re-triggers after every push.
4. Answer every thread with `/triage-review <PR>`: verify the claim, then **fixed**
   (with the commit), **rejected** (with the evidence) or **parked** (with the issue),
   reply, and only then resolve. **If the answers change code, run `/code-review` again**
   before pushing and triggering CodeRabbit again.
5. Merge, **only when the commit being merged says "Review completed"**. Merging also
   publishes (see "Releases"). Branch
   protection refuses the merge until CodeRabbit's status exists, the `tests` workflow
   has passed (required since 2026-12-03, #55) and every conversation is resolved, but
   it cannot tell a skipped or paused review from a real one, so this check is ours
   (#11). One exception, spelled out in `/triage-review`: a commit that changes only files
   CodeRabbit is told to ignore is never reviewed. Then the last commit that changed
   anything else must carry "Review completed", or, when the whole pull request is such
   files, the owner decides. **It never requires CodeRabbit to approve**:
   an advisory model that can block at random trains everyone to click past it. The
   requirement is that the review *ran* and every comment was *answered* — a skipped
   review must not read as a passed one (#11).

Why the server enforces it and not a hook: a hook runs on one clone and is bypassed
by `--no-verify`, so it can only catch "forgot". Branch protection is the one place a
requirement can live. The pre-push hook stays, for the figure review.

**Existing code** is never in a diff, so it is never reviewed by the above.
`scripts/review_sweep.py` builds, per part (package, scripts, viewer, docs), an
orphan base without the part and a tip with it, so the pull request between them adds
exactly that part. Those pull requests are triaged and closed, never merged.

**Parked, with the reason:**
- *Gemini Code Assist* — its free consumer GitHub app was withdrawn in the summer of
  2026. *Copilot code review* — not included in Copilot Free. Both fail "free".
- *GitHub Models in an Action* — free and rate-limited through the workflow's own
  token, and able to pin a non-Anthropic model; the fallback if model-family
  independence becomes the requirement. Costs a workflow to maintain, and fork pull
  requests may not get the model permission.
- *A check that every resolved thread carries a reply* — GitHub Actions has no event
  for a thread being resolved, so the check would go stale between runs. Until then
  "reply before resolve" is the skill's rule, not a gate.

**Setup — done.** Luca installed the CodeRabbit app in the browser. Branch protection
on `main` was set through the API at his request on 2026-09-30, with the personal
token: a pull request is required with no approvals, the status contexts `CodeRabbit`
and `tests` must pass (`tests` since 2026-12-03, #55), every conversation must be
resolved, administrators are included, and
force-pushes and deletion are refused. Merged head branches delete themselves
(`delete_branch_on_merge`). Changing any of this is a repository-security setting:
it is Luca's decision, never a session's own initiative. Read the rule back with
`gh api repos/LucaLovagnini/sensi-sat/branches/main/protection`, token prefixed.

## Git

The remote is **Luca's personal GitHub**, and work credentials must never be used:

```text
origin  github-personal:LucaLovagnini/sensi-sat.git
```

`github-personal` is an SSH host alias in `~/.ssh/config` using
`~/.ssh/id_ed25519_personal`. The repo-local git identity is `lucalova91@gmail.com`.

**`gh` is not safe by default here:** the machine's active `gh` account is a work
account. Before any `gh` command that writes to this repository, run
`gh api user --jq .login` and continue only if it prints `LucaLovagnini`. Reading
needs no login — the repository is public — so read with `curl` against
`api.github.com` when in doubt.

The personal account sits in the same `gh` keyring, not active. Use it per command,
never by switching the default — switching would change the work account for every
other shell on the machine. And never `export` it: an exported token is inherited by
everything that shell runs next, including the tests and the pre-push hook, which
execute a branch's code. Prefix each `gh` write instead, so only that one process
holds it:

```bash
GH_TOKEN=$(gh auth token --user LucaLovagnini) gh api user --jq .login   # must print LucaLovagnini
GH_TOKEN=$(gh auth token --user LucaLovagnini) gh pr create …
```

On Luca's machine that prefix is also a command, `ghp` (`~/.local/bin/ghp`, a short
script): `ghp api user --jq .login`, `ghp pr view <N>`. It is a script on
`PATH` rather than a shell function because Claude Code's `!` commands and tool calls
run in fresh non-interactive shells, which never load functions. Anywhere else — a
fresh clone, another machine — use the explicit prefix above. Opening a pull request
needs no `gh` at all: use the link `git push` prints for a new branch.

# M2 — the processing pipeline, in plain language

<!--[[[cog cog.outl(f.contract()) ]]]-->
**About the numbers in this document.** Figures fall into two kinds.

*Live figures* are generated from the current build — the same `data/processed/statistics/layers.json` that produced the 7 published layers — by `scripts/sync_docs.py`. They cannot be stale: `scripts/build.py` regenerates them, `pytest` checks them, and `scripts/publish.py` refuses to assemble the site while any disagrees.

*Historical measurements* are recorded as they were when they were taken, and are deliberately NOT updated. They are the evidence for a decision — the number that disqualified a dataset, or justified a threshold — and rewriting them to match a later build would destroy the reasoning they exist to support. Where one is reported, its analysis script is named, so it can be re-run and compared rather than trusted.
<!--[[[end]]]-->

**What this milestone produced:** seven map layers covering the eight Canary
Islands, written to disk as files a web browser can read directly, each one
checked by automatic tests and described by a machine-readable catalogue.

M0 measured which datasets could be trusted. M1 chose between them. M2 turns those
choices into actual files. Nothing here runs in the cloud: everything is built on a
laptop into `data/processed/`, and that folder is exactly what a web host would
later serve, so the deployment step has nothing left to decide.

---

## 1. The idea that makes all of this work: one shared grid
<!-- figures: sensisat/grid.py; sensisat/config.py; docs/figures/data/m0_buildings_not_drawn.csv @ 2026-12-25 -->

Seven layers come from five producers who each use a different coordinate system —
a different way of flattening the round Earth onto a flat grid of pixels. WSF uses
plain longitude and latitude. Copernicus uses a metre-based European projection.
The Spanish cadastre uses a UTM zone.

If we published each layer on its own grid, two problems follow. The viewer could
not stack them, because their pixels would not line up. And every comparison
between them — "is this pixel built in both?" — would need the computer to
re-project one onto the other on the spot. Re-projecting is not free: when values
are *categories* rather than quantities, it can invent values that were never
measured. Averaging the years 1994 and 2006 gives 2000, a date on which nothing
happened, in a layer whose whole purpose is to say when things happened.

So everything is put on **one grid, once, at build time**. Two 10 m layers of the same
island then have identical pixels, and `A and B` is a valid question about the same
piece of ground.

**One layer is finer, and still fits.** The building layer has 5 m pixels, because its
source gives exact outlines and at 10 m one registered building in seven (15.1 %) covered
no pixel centre and was not drawn. Each shared pixel is cut in two each way, from the same
corner (`grid.split`), so four small pixels make exactly one large one and nothing is ever
resampled to compare them. Asking for smaller pixels directly is not the same: an island's
box is rounded outward to whole pixels, and rounded to small ones it can start 5 m further
in, as it does on El Hierro. The build checks the fit on every island. Code that counts in
10 m pixels asks the file how many of its own make one (`grid.parts_of`).

**Which grid?** WSF Tracker's own, unchanged. It is in longitude/latitude, which
four of our seven sources already use; it is the native grid of the layer carrying
2016 to today, which we least want to disturb; and web maps want geographic
coordinates anyway. The cost is that the Copernicus layers get re-projected once,
here, deliberately, and the fact is recorded in their catalogue entry.

> **A trap worth naming.** These pixels are a fixed number of *degrees*, not
> metres. A "10 m" pixel is 9.98 m tall but only 8.81 m wide at the Canaries'
> latitude — about 88 m², not 100 m². Counting pixels and multiplying by 100 would
> overstate every area by roughly 12 %. All areas here are integrated row by row
> with the true latitude, never counted.

## 2. The seven layers
<!-- figures: sensisat/layers.py; docs/figures/data/m0_seam_factors.csv; docs/figures/data/m0_undated_vs_crops.csv; docs/figures/data/m0_buildings_not_drawn_5m.csv @ 2026-12-25 -->

| layer | what it shows | resolution | source |
|---|---|---|---|
| `buildings-dated` | the ground covered by registered buildings (one too small to cover a pixel centre is not drawn: 1.0 % of them, analysis 24) and the year each was built or comprehensively rebuilt (the cadastre's own definition, `data-evaluation.md` §11), 1900 to the register's newest year (below) | 5 m | Spanish cadastre |
| `settlement-era-a` | settlement extent, few streets and almost no roads outside towns, dated 1985–2015 | 10 m | WSF Evolution + WSF Tracker |
| `settlement-era-b` | settlement extent twice a year, 2016 → 2026 | 10 m | WSF Tracker |
| `covered-agriculture` | greenhouse parcels | 10 m | Mapa de Cultivos |
| `density-current` | % of each pixel sealed by any hard surface, 2024 | 10 m | Copernicus Imperviousness |
| `density-trend` | m² of built surface per cell, ten epochs 1975–2020 | ~92 m | GHSL |
| `loss-events` | built-up gained **and lost**, 2018–21 and 2021–24 | 20 m | Copernicus change layers |

<!--[[[cog
# The cadastre has no fixed end year: it ends wherever the register did when it was
# read. A typed "1900–2020" sat in this table, the STAC collection and the viewer
# while the layer held 2026 (issue #31), so the range is generated here and the
# catalogue reads it through the same function (layers.temporal_end).
lo, hi = f.unsettled_years()
cog.outl(f"The cadastre's years run from 1900 to {f.last_year()}, the newest year in the "
         f"register as it was read on {f.cadastre_read_date()} (`LayerSpec.read`; the "
         "catalogue's time span ends that day, not on 31 December). "
         f"The newest years are still filling in, {lo}–{hi} most "
         "of all: the register records a building some time after it is finished, so a "
         "flatter end to the series is not evidence that building slowed "
         "(`facts.unsettled_years` holds the measured tail).")
]]]-->
The cadastre's years run from 1900 to 2026, the newest year in the register as it was read on 2026-09-19 (`LayerSpec.read`; the catalogue's time span ends that day, not on 31 December). The newest years are still filling in, 2025–2026 most of all: the register records a building some time after it is finished, so a flatter end to the series is not evidence that building slowed (`facts.unsettled_years` holds the measured tail).
<!--[[[end]]]-->

After reading the cadastre again, redraw the link-preview picture too
(`python scripts/social_image.py`): it is drawn from this layer and prints the read
date. `tests/test_publish.py` fails until that is done.
After any rebuild that changes a layer, redraw its picture on the page about the data
(`python scripts/layer_pictures.py`); the same test file checks those.

### Why two settlement layers instead of one timeline

The obvious thing to build is a single raster running 1985 to today. We
deliberately did not, and this is the most important design decision in M2.

At 2016 the source changes: instrument, resolution and definition all at once.
Measured on the two **source products**, the masked 10 m Tracker baseline reads
**26–52 % less** settled land than WSF Evolution's own 30 m map on the five main
islands (in September 2026; the page about the data gives today's range) — not because anything was demolished, but because the map started being
made a different way. Splicing the eras into one raster would bake that artefact
into the data, and no reader could then tell it apart from a real event.

On the **published layers** the drop is not visible as a fall: era-a is built on the
same masked Tracker footprint as era-b's baseline and only takes its *years* from WSF
Evolution, so the two layers' 2016 footprints are equal by construction, and the
method change shows up as era-a's undated class instead (§3). *Wording corrected
2026-12-01 (issue #27): this said "the measured extent drops by 26–52 %", which a
reader checking the published layers would not find.*

So the eras stay separate, the viewer announces the transition, and the measured
size of the discontinuity ships alongside the data in `statistics/seam.json`. This
follows the practice of published land-cover products, which describe a
discontinuity rather than blending across it.

> **Do not add the two eras together.** They overlap on purpose. Era-b's first
> epoch is not the settlement built during 2016 — it is everything standing by July
> 2016, which is the same ground era-a describes, dated differently. Era-a answers
> "when did this appear, before 2016"; era-b answers "what has appeared since".
> Summed, they count the 2016 baseline twice.

### Why greenhouses are removed from three layers and given one of their own

Radar sees a plastic greenhouse roof much the way it sees a building roof. When we
measured it in M0, WSF Tracker classified **72 %** of the ground of Gran Canaria's greenhouse
parcels as built-up, and Copernicus's Imperviousness reported **43.7 % mean sealing** inside
them. Leaving that in would put roughly 17 km² of tomatoes into one island's urban total.

But simply deleting it would throw away real ground cover, and for a conservation
reader the soil under a greenhouse is no less covered than the soil under a car
park. So covered agriculture is **subtracted from the urban layers and published as
its own layer**. Because it ships beside the others on the same grid, anyone who
disagrees with the call can add it back exactly.

## 3. How "we don't know" survives to the map
<!-- figures: scripts/analysis_03_seam_factors.py; sensisat/encoding.py; docs/figures/data/m0_seam_factors.csv @ 2026-09-19 -->

`settlement-era-a` carries a **provenance band**: a second band saying, per pixel,
whether that pixel's year came from its source or is unknown. The building layer had one
too until its pixels went to 5 m. There it repeated the first band at every pixel of every
file (a year means dated, 255 means undated), so it was dropped and nothing was lost.

This exists because of a real gap. Draping WSF Evolution's 30 m years onto the 10 m
footprint only dates about **57 %** of it. The rest — 115 km² across the
archipelago — is real settlement that existed by 2016 with no year attached.

There are three things one could do with it: guess a year from the nearest dated
pixel, assign it the first epoch, or admit it. The first two manufacture 115 km² of
history that was never observed. So the encoding has a **third state**:

```text
0          not built
1..200     the year the pixel is dated to  (1 = 1900, 121 = 2020)
255        built, but the year is unknown
```

What that year means depends on the source. In the settlement layers it is when the
satellite first saw settlement there; in `buildings-dated` it is the cadastre's year,
which records when a building was built **or comprehensively rebuilt** — a *reforma
integral* resets it (`data-evaluation.md` §11).

A time slider never switches the undated class on; the map draws it in its own
colour. The same code covers the cadastre's 1.3 % of buildings whose date field is
malformed — and those are malformed in an instructive way: `--01-01` with no year,
or `88-01-01`, which could be 1888 or 1988. A two-digit year is genuinely
ambiguous, so it stays undated rather than being resolved to whichever century
looks likelier.

### Where the years were, until 2026-12-25
<!-- figures: scripts/analysis_27_where_the_years_were.py; docs/figures/data/settlement_years_moved.csv; docs/figures/data/settlement_years_position.csv @ 2026-12-25 -->

WSF Evolution comes in *tiles*, separate files of 2 × 2 degrees each. To cut an island out of
them, `raster.read_window` joins them with rasterio's `merge`. That function makes one
picture whose corner is the corner of the box asked for, and moves every tile by a whole
number of its 30 m pixels to fit. The box never starts at the edge of a pixel, so every
tile was drawn out of place, and two tiles of one island by different amounts (issue #69).

On our 10 m grid the published years were one square away on most islands, two on the east
of El Hierro (18 m west), and three on Gran Canaria south of 28.01° N, where one tile ends
and the next begins: 30 m too far north, and 9 m west. The places were right all along.

Now `raster.place_tiles` puts each tile on the grid by itself, from its own corner. No
rounding is left: a WSF Evolution pixel is exactly three of ours wide, and its edges fall on
edges of ours. The places are the same, square by square. The year changed on 22.84 km² of
239.06 (9.6 %):

| island | settled km² | got a year | lost it | another year | no year, before → after |
|---|---:|---:|---:|---:|---|
| El Hierro | 2.48 | 0.04 | 0.05 | 0.03 | 75.5 → 75.9 % |
| La Palma | 11.40 | 0.29 | 0.50 | 0.13 | 61.4 → 63.3 % |
| La Gomera | 3.22 | 0.03 | 0.04 | 0.03 | 78.1 → 78.5 % |
| Tenerife | 95.05 | 1.80 | 2.13 | 1.15 | 41.2 → 41.6 % |
| Gran Canaria | 75.43 | 3.06 | 2.00 | 2.89 | 33.4 → 32.0 % |
| Fuerteventura | 23.26 | 0.59 | 0.42 | 3.69 | 31.9 → 31.2 % |
| Lanzarote | 28.07 | 0.32 | 0.28 | 3.30 | 15.1 → 14.9 % |
| La Graciosa | 0.16 | 0.01 | 0.00 | 0.05 | 8.8 → 7.7 % |
| all islands | 239.06 | 6.15 | 5.43 | 11.26 | 36.6 → 36.3 % |

**How we know that they are in place now.** Since every 10 m square lies inside one WSF
Evolution square, there is one right answer for each, and it can be read in the original
file. Each tile was put on the grid a second time by GDAL's own reprojection, which our code
does not use here. In the new file every settled square carries the value of the WSF
Evolution square around it (100 %). In the old one 9.6 % did not, and they matched best
1 to 3 squares away, on every island.

**What this does not repair.** WSF Evolution is itself out of line with what stands on the
ground. In its true position it fits the places of WSF Tracker best when it is moved, and
the buildings of the cadastre agree on where:

| where | WSF Evolution lies, against WSF Tracker | against the cadastre |
|---|---|---|
| Gran Canaria, south of 28.01° N | 14 m north | 13 m north, 1 m west |
| Gran Canaria, north of it | 15 m north, 4 m east | 17 m north, 4 m east |
| La Palma | 38 m north, 22 m east | 37 m north, 24 m east |
| La Gomera | 17 m north, 19 m east | 24 m north, 17 m east |
| Tenerife, north of 28.01° N | 8 m south, 12 m west | 7 m south, 13 m west |
| Fuerteventura and Lanzarote | about 6 m at most | about 4 m at most |

El Hierro, La Graciosa and the southern tip of Tenerife are not in the table: each part has
less than 2 km² of settled land, too little for a clear best fit.

So the two halves of Gran Canaria now agree, where before the southern one was about 30 m
further north. But on La Palma, La Gomera and Tenerife the old mistake happened to push the
years part of the way back. There, putting them where their producer says they are makes them
fit WSF Tracker slightly less, and a little more land has no year. We do not move the dataset
to fit another one: the offset differs from island to island, nobody has published a
correction, and one of our own would be a guess drawn as a measurement.

The other sources had the same fault, and the next section says what was done.

### Every source in its own place, since the data update of December 2026
<!-- figures: measured:the published files against each producer's own tiles, all eight islands, 2026-12-26 (issue #69); sensisat/raster.py; sensisat/datasets/copernicus.py @ 2026-12-26 -->

`raster.read_window` now widens the box to whole pixels of the source before it joins the
tiles, and refuses tiles that do not lie on one grid. All of ours do. Until then the first
pixel of the picture was drawn at the corner of the box, wherever it really began:

| layer | how far from its place it was drawn |
|---|---|
| `density-trend` (GHSL) | 46 m north and 41 m east, half a cell, on every island |
| `density-current` (sealed ground) | up to 8 m along each axis, by another amount on each island |
| `loss-events` | up to 17 m, the same way |

The totals hardly move, because squares near an edge are swapped and not lost: GHSL's 2020
goes from 152.87 to 153.08 km², because some cells at the coast now fall inside the outline.

Two details of moving Copernicus from its projection (EPSG:3035, in metres) to our grid
changed with it. GDAL, the library that does it, works out the position of a few pixels in
each row and draws straight lines between them; we now ask for every pixel. And for the
percentages it blended more than the four nearest squares, because it took our turned picture
for a coarser one (`copernicus.on_grid`). That blur was 1 to 3 points on average.

**How we know.** The GHSL layer equals the producer's tile cell by cell. `loss-events` equals
GDAL's own reprojection of each original tile, which does not use our reader, at every pixel
of every island. The percentages equal the blend worked out by hand.

### WSF Tracker: our copy, and moving to a newer release
<!-- figures: scripts/analysis_28_tracker_2607.py; docs/figures/data/seam_2607.csv; docs/figures/data/wsf_tracker_releases.csv; docs/figures/data/wsf_tracker_dropped.csv; docs/figures/data/wsf_tracker_checks.csv; sensisat/datasets/wsf_tracker.py; measured:both releases on the same grid through our own layer code, 2026-12-26 (issue #58) @ 2026-12-26 -->

Its producer publishes a release about twice a year and deletes the one before. So the build
reads a copy of our own, `data/raw/wsf_tracker/World_WSF_2607/`, and checks its values against
checksums in `sensisat/datasets/wsf_tracker.py`. It never looks for a newer one. The files are
not in git, and after the next deletion nobody else has this release: keep them.

This release also revised the years before it. From the one behind the maps of 2026-12-01 (up to
January 2026) to this one (up to July 2026), inside the islands and without greenhouses:

| | km² |
|---|---:|
| settled land, before → after | 262.48 → 254.99 |
| no longer called built | 11.02 |
| of it, from the first map, July 2016 | 8.92 |
| added to the same dates | 3.12 |
| the same land with another date | 0.90 |
| the new half-year | 0.41 |
| the places of the layer to 2015 | 239.06 → 232.67 |

What was dropped looks less like settlement than what stayed: 28 % of it has a registered
building in the same square, against 52 %, and it is 23 % sealed, against 61 %. But that 28 %
does hold a building. Against Copernicus' map of 2021 the new release agrees hardly better
than the old one: 0.419 against 0.415, as the area both call built over the area either does.
The newest half-years move most: the last two went from 0.55 and 0.63 km² to 0.38 and 0.37.

**To move to another release:** `python scripts/fetch_wsf_tracker.py --release World_WSF_YYMM`
saves it beside this one. Do it soon after it comes out. It checks that the release reaches its
own last half-year, and that no block of the producer's store is empty where our copy of the
release in use has settlement: a block that is missing there reads as "no settlement", without
an error. If it refuses, it says what to do. Nothing is deleted or downloaded twice. If it says
NOT CHECKED, our copy of the release in use is missing or damaged: put it back and run it again.

A refusal can be a mistake. The command it prints, with `--accept-refused` and a code, saves the
release after somebody has looked, and `SOURCE.json` then says why it had been refused. The code
stands for these files and these reasons, so anything else that is wrong refuses again.

Read the producer's README again for the encoding. Compare the two before you choose:
`python scripts/analysis_28_tracker_2607.py --releases World_WSF_2607 World_WSF_YYMM` needs no
build of the new one, and also measures the join of 2015/2016 on it. Its tables go to
`data/interim/`, which is not in git: copy the numbers that decide into this section. Then change
`RELEASE` and the checksums, run `python scripts/list_downloads.py`, which adds the release to the
list of the source files (a test asks for it, §6), give the changed files a new name (`LayerSpec.mosaic_name`, and
`KEPT` in `scripts/prune_r2.py`), and build everything. Last, run analysis 28 with `--seam`: it
writes the join of the release now in use into `docs/figures/data`, where `scripts/verify_m2.py`
looks for it. Without options it then refuses, because it would write over the tables of release
2607, which this section cites.

## 4. The checks that run on every build
<!-- figures: sensisat/qa.py @ 2026-09-19 -->

These are cheap, automatic, and run in seconds. They are **not** an accuracy
assessment — that is M3, needs a human reading aerial photographs, and produces a
number with a confidence interval. These catch the failures that are knowable
*without* ground truth:

| gate | what it catches |
|---|---|
| **totals in band** | a layer whose total has moved by a factor — the failure that disqualified Dynamic World, which reported more built-up on Gran Canaria alone than every independent product found in the whole archipelago |
| **negative control** | settlement appearing inside Timanfaya, a lava desert with no buildings |
| **growth-only** | a year encoding that has been broken by merging sources in the wrong order |
| **loss rate** | loss faster than anything physical could produce — which is how a method change disguises itself |
| **agreement** | our footprint disagreeing with an unrelated producer's beyond what different definitions explain |
| **same places** | one settlement layer rebuilt without the other: the layer to 2015 must stand exactly on the first map of the layer from 2016 |
| **labels** | a published file that does not name its layer, its measure or all eight islands. All seven called themselves "El Hierro" until December 2026 (issue #77) |
| **grid alignment** | two layers of one island silently half a pixel apart, and a 5 m layer that does not cut the shared pixels exactly in four |
| **nothing missing** | a municipality absent from the building register, or with another number of buildings, or of buildings with a year, than last time. It runs before the build and stops it (section 6) |
| **valid COG / valid STAC** | a file a browser or another person's tools cannot read |

A **COG** (Cloud-Optimised GeoTIFF) is an ordinary GeoTIFF raster whose bytes are laid
out so that a browser can fetch just the tiles and zoom level it needs with HTTP range
requests, instead of downloading the whole file. **STAC** (SpatioTemporal Asset
Catalog) is the standard JSON format for describing such files — what each one
covers, where, when and in what encoding — so another person's tools can find and
read them. `docs/concepts.md` explains rasters and pixels from zero.

Each gate reports its **measured value**, not just pass or fail, so a pass leaves a
number worth reading and a failure says how far off it is.

> **Why the totals gate compares against CORINE rather than another satellite
> product.** CORINE is an official map made by a different method. Agreeing with it
> is weak evidence of being right — but being far outside its range is strong
> evidence of a bug. The bands are M0's measured ratios, widened, so a
> *definitional* difference passes and a *broken build* does not.

> **Why agreement uses IoU and not plain agreement.** IoU is *intersection over
> union*: the area two built masks share, divided by the area either one covers.
> About 95 % of pixels are
> "neither built". Any two maps of the Canaries agree on those, so plain agreement
> would score almost anything above 0.9. IoU only looks at the union of what the
> two maps call built.

## 5. One implementation of the statistics, not two

Decision 7 says per-zone numbers are precomputed now and may be served by a web API
later. The classic failure there is that the batch job and the web endpoint drift
apart, and the website starts quoting numbers the published tables do not contain.

So `stats.zonal()` is one function with no assumptions about where its data came
from. The build calls it. A test stands up a throwaway web route that calls it too,
and asserts the two return **byte-identical JSON**. If someone later writes a second
implementation, that test fails.

## 6. Running it
<!-- figures: sensisat/datasets/cadastre.py @ 2026-09-19 -->

```bash
python scripts/build.py --all                              # everything
python scripts/build.py --layer buildings-dated             # one layer
python scripts/build.py --layer buildings-dated --island "Gran Canaria"   # the other islands must be on disk
python scripts/build.py --seam-only                         # measure only the seam again
python scripts/build.py --accept-cadastre                   # accept a new reading of the register
python scripts/build.py --layer settlement-era-a --no-seam  # draw only the years to 2015 again
pytest                                                      # the unit tests
```

**`settlement-era-a` is drawn from `settlement-era-b`.** Its places are code 1 of that layer's
island files (the first map: greenhouses already taken out, already clipped to the island), so
the two always stand on the same ground, and `build.py` builds the later layer first. The file
itself says which release its places come from and which crop survey took the greenhouses out,
and the earlier layer reads both there. Its years come from the WSF Evolution tiles in
`data/raw/wsf_evolution/`.

Since 2026-12-25 the island files of that layer say how they were drawn. In a checkout whose
files are older than that mark, any build that would keep one of them is refused, even a build
of another layer. Since the data update of December 2026 four more layers carry one, so in an
older checkout only `build.py --all` runs, once.

**All or nothing.** A build works in a copy, `data/processed-staging/`, and moves the changed
files into `data/processed/` only when everything asked for is made and every check has passed.
Whatever stops it before that, a failed island, a failed check, a closed laptop, `data/processed/`
is exactly as it was, and the next build starts again from a new copy. After a failure the copy
stays until then, to look at. The documents are updated after the move.

The move takes a moment. If it is interrupted, the next `build.py` or `publish.py` says so and
moves the rest. **Let the same version of the code finish it, before a `git pull` or a change of
branch**: either can change a file that has moved already, and another version may not read the list
of what is left. If that happened, the next run refuses and says to move the copy somewhere else.
Do not delete it until the same build was run again and has worked: it can hold the only copy of files that were still
to move, and one source is gone (issue #58). Two builds, or a build and `publish.py`, do not run at the same time: the second
one refuses. If a file the build made was meanwhile changed in `data/processed/` too, by a git
merge for example, nothing is moved, and the message names the file. The same if the code changed
(`sensisat/`, `build.py` or `publish.py`): do not switch branch or edit them during a build.

One consequence: the two settlement layers must stand on the same places, so when the places
change they have to be built in one run:
`python scripts/build.py --layer settlement-era-a --layer settlement-era-b`.

The first run of anything cadastral downloads 88 municipality archives from the
Spanish Catastro. That is the one slow step, it is cached, and only the building
files are unpacked — the building-part files are three times the size and nothing
uses them.

### A newer archive in the place of an old one
<!-- figures: measured:the time to compare the largest crop map, 2027-01-01; sensisat/archives.py; tests/test_archives.py @ 2027-01-01 -->

Most sources come as an archive (a zip file) that is unpacked once. Put a newer one in its place, and
what lies unpacked is still the old one. So the build does not trust a file because it is there
(issue #127). Every zip file holds a list of what is in it, with the length and a checksum of each
file, and the unpacked files are compared with that list each time they are read:

| source | unpacked by | when a file is not the one in the archive |
|---|---|---|
| crop map, protected areas, GHSL | the build | it is unpacked again, and the build says so |
| cadastre | the build | the same; the next section has its other rules |
| Copernicus, CORINE, HISDAC-ES | a person, because of a login or of the compression | the build or the analysis stops and names the file |

There is no record of what was unpacked when, so nothing has to be done for a `data/raw/` from before
this check: its folders are compared like any other, and nothing is downloaded again. An unpacking
that was interrupted is found in the same way. It takes 0.1 s for the largest crop map.

**Without the archive, what is unpacked is used as it is**, and there is nothing to compare it with. For
the crop map, the protected areas and GHSL the build says so, and does not download: the producer can
have another map under the same address by now, and it would take the place of the only copy of ours. To
get the map of today, move what is unpacked away too; the message about a damaged archive says the same. Only the cadastre differs: a missing archive is
downloaded again, as the next section says, and its buildings replace those on disk.

The build never deletes an archive. An older survey with another name stays in its folder and is not
read: the map is the one named in the archive. If the archive is gone and the folder holds two surveys, the
build stops and names them. It also stops when a Copernicus order holds two revisions of one map (R01 and
R02 in their names). Parts of a shapefile (a map in several files of one name) that the new archive does not have are deleted.

### A municipality that is missing stops the build
<!-- figures: measured:Gran Canaria's building layer without its largest municipality, for issue #70; sensisat/datasets/cadastre.py; tests/test_cadastre.py @ 2026-12-26 -->

The buildings come from one download per municipality, and a town left out is hard to see
afterwards: without its largest municipality, 28.8 % of Gran Canaria's built area, the check on
the island's total still passed (issue #70). So the build asks first, before it writes
anything, and stops when:

- a municipality cannot be downloaded or unpacked, holds no buildings, has no position, or lies on
  none of the islands. No such failure is ever stored in the index of municipalities, so the next
  run tries again;
- a municipality is gone, is new, or has another number of buildings, or of buildings with a year,
  than in the last accepted reading.

A file that is not the one in its archive, by length and checksum, is unpacked again first. That
covers one cut short and one left from an older archive. The archive itself must be the one that
`data/raw/manifest.json` says was downloaded: a missing one is downloaded again, and the build
stops if that fails or if the file is another one.

**Where the accepted reading lives:** `sensisat/datasets/cadastre_buildings.json`: how many
buildings each municipality of each island has, and how many of them have a year. It is in git
because the downloads are not, so a new computer compares with it too. It is not among the
published statistics.

**How to accept a change.** A new reading of the register moves nearly every number, and that is
right. The build prints each difference, the largest falls first, and stops. Read them, then run
the command it prints:

```bash
python scripts/build.py --accept-cadastre --island Tenerife          # the ordinary changes
python scripts/build.py --accept-cadastre 38023 --island Tenerife    # and this town's large fall
```

The first form is refused while any municipality is gone, or has lost more than 5 % of its
buildings or of those with a year: each of those has to be named, so that accepting a new
reading cannot accept a missing town with it. Then set the new reading date and a new file name for the layer in
`sensisat/layers.py` (the command says which fields), build, and commit all of it with the reason.

### The list of the source files

The downloads are not in git, and some of them cannot be downloaded again. So
`docs/figures/data/downloads.csv` says which files the maps were made from: source, size, SHA-256
(a fingerprint of the content), date, address, and whether that address still gives the same file
later. The code does not read it: it goes on with its own record, `data/raw/manifest.json`.

```bash
python scripts/list_downloads.py                       # after a download: adds the new files
python scripts/list_downloads.py --replace catastro    # after a new edition of a source took the place of the old
python scripts/list_downloads.py --check               # only compares
```

The list is a record: it grows, and a line changes only on purpose. A listed file that is not on
your computer stays in it. One that is there with another content stops the script, and nothing is
written: put the right file back, or, if the maps are now made from a new edition, name its folder after
`--replace`. Only the lines of changed files are written again, but for the cadastre all of them, because its
reading has one date. To take a line out, delete it in the file. A release that is only kept beside the one in use, to
compare them, does no harm, listed or not.

It adds what the code's record does not have: the Copernicus orders, CORINE, and the roads and
outlines of OpenStreetMap. Their date is the one of the file on disk.

Two checks keep the list true. `scripts/publish.py` compares every listed file that is on the
computer before it assembles the data. It refuses if one has another content, and says what to run; a
file that is not listed is only mentioned. `--pages` does not compare, because it needs no downloads. The
tests do not either: OpenStreetMap and the cadastre change, so somebody who downloads them today gets
other files, and that is no fault of the code. What the tests ask, also on GitHub, is that everything
that the code says the build reads is listed: each municipality of the cadastre and its reading date, the
release of WSF Tracker, the crop maps, GHSL, the Copernicus orders, the outlines.

The sample of the accuracy assessment, `data/processed/m3_30m/`, is in git since 2027-01-01, where
the scripts read it. A test compares its places with those of the judgements.

---

## 7. What M2 actually produced
<!-- figures: scripts/verify_m2.py; scripts/build.py; sensisat/mosaic.py; data/processed/statistics/layers.json; measured:archipelago mosaic sizes and the share of the archipelago bounding box the island boxes cover, 2026-09-24; measured:the building layer's file at 10 m and at 5 m, with and without its second band, 2026-12-25 (issue #86) @ 2026-12-25 -->

Built with `python scripts/build.py --all`: **56 files, seven layers across eight
islands, 185/185 measured QA gates passing** (24 further checks did not apply),
every COG passing `rio cogeo validate --strict` and every catalogue object passing
STAC validation.

The gates break down like this, and the skips are worth reading rather than
glossing — a check that did not run is not a check that passed:

| gate | measured | did not apply | catches |
|---|---|---|---|
| `cog-valid` | 56 | — | a file a browser cannot read by byte-range |
| `totals` | 35 | 21 | a layer whose size has moved by a factor |
| `grid-alignment` | 32 | — | two layers of one island half a pixel apart |
| `negative-control` | 21 | 3 | settlement hallucinated onto protected ground |
| `loss-rate` | 16 | — | a method change disguised as demolition |
| `growth-only` | 16 | — | a year encoding broken by a bad merge |
| `agreement` | 8 | — | disagreeing with an unrelated producer |
| `stac-valid` | 1 | — | a catalogue other tools cannot read |

The 21 `totals` skips are layers with no meaningful CORINE band — greenhouses are
not "artificial surfaces" and a change layer is not a stock of anything — plus La
Graciosa, whose CORINE total of 0.27 km² is about one CORINE mapping unit and too
small to police. The 3 remaining skips are La Graciosa's missing control.

Measured values, not just verdicts: loss **0.002–0.083 %/yr** outside the
whitelisted Tajogaite polygon against a 0.2 % limit; agreement with Copernicus
**IoU 0.34–0.53** against a 0.30 floor.

### The negative controls

This is the only gate that can catch a product *inventing* settlement, and it used
to run on one island. Timanfaya alone meant Tenerife and Gran Canaria — which hold
most of the built-up area — had no commission check at all. Seven islands now have
one, **591 km² of protected ground against the previous 51**:

| island | control | clean km² | worst settlement reading |
|---|---|---|---|
| Tenerife | 11 areas (tier 1) | 247.3 | 0.023 % |
| Gran Canaria | 8 areas (tier 1) | 99.8 | 0.008 % |
| Fuerteventura | 7 areas (tier 1+2) | 81.0 | 0.024 % |
| La Palma | 3 areas (tier 1) | 63.3 | 0.004 % |
| Lanzarote | Timanfaya NP (tier 1) | 50.7 | 0.047 % |
| La Gomera | 3 areas (tier 1) | 39.5 | 0.005 % |
| El Hierro | 3 areas (tier 1) | 10.2 | 0.000 % |

The polygons come from the **Red Canaria de Espacios Naturales Protegidos**, the
official register — 147 areas, each carrying its legal protection category. That
replaced looking parks up by name in OpenStreetMap, which was fragile twice over:
a stale query once made the whole gate skip silently, and OSM has no polygon at
all for several of these areas.

**The protection category decides everything, and the categories are not
interchangeable:**

- **Tier 1** — *Parque Nacional*, *Reserva Natural Integral*, *Reserva Natural
  Especial*. Settlement is forbidden outright. Any built-up pixel is an error.
- **Tier 2** — *Monumento Natural*, *Sitio de Interés Científico*. These protect a
  specific feature: a volcanic cone, a cliff, a dune field. Usually unbuilt, but
  small and often close to towns, so they are used only where an island has no
  tier 1 area — which is Fuerteventura alone. Measured: adding them everywhere
  raised Tenerife's reading from 0.023 % to 0.085 %.
- **Tier 3** — *Parque Natural*, *Paisaje Protegido*, *Parque Rural*. These
  **explicitly include inhabited land**. A product finding buildings inside one is
  *right*, so they can never be controls however scenic.

**A protected area means nothing until it is cleaned.** Every one of these
contains real structures: Teide has the Parador hotel, mountain refuges and the
cable-car stations — 127 buildings in OpenStreetMap. Those are real, so the
control is the polygon *minus* a 30 m buffer around every known road and building.
Without that subtraction the control would generate false alarms instead of
catching them.

**La Graciosa has no control, and that is a deliberate refusal.** Its only
protected area is the Chinijo *Parque Natural*, which covers nearly the whole
island including the village of Caleta de Sebo. Cleaning it would mean trusting
OpenStreetMap to know where the village is — and OSM holds **299 of the island's
539 cadastral buildings, 55 %**. A control leaving 240 real buildings unsubtracted
would report correct detections as errors, which is worse than no control at all.
The gate reports a SKIP naming the reason.

**One layer is deliberately exempt.** `covered-agriculture` is a rasterised
official crop survey, not a classifier output, so there is no false positive for a
control to catch — and farming is permitted inside most protected areas, so
greenhouses found there are real. Testing it against a no-settlement control
measured 0.333 % on La Palma and read as a failure when it was the gate being
misapplied.

### Totals, and how they check out against M0

M0 measured these quantities independently, months of analysis before any of this
code existed. The pipeline reproducing them is the real test that it is doing what
it claims.

<!--[[[cog
# Left column: this build. Right column: M0's own measurement of the same quantity,
# typed here from docs/figures/data/m0_totals.csv, m0_imd_2024.csv and
# m0_undated_vs_crops.csv — historical by design, so a rebuild moves only the left.
# Two layers have no comparable M0 total, so their right cell is "—" and what used
# to sit there (our own Gran Canaria greenhouse figure, our own unmasked era-b
# total) has moved left, where it belongs. A generated number in a column headed
# "independent M0 figure" reads as corroboration and is not.
bd = area_by("buildings-dated", 2020)
dc, dc_all = area("density-current"), f.prop_sum("density-current", "sealed_km2_including_greenhouses")
eb, eb_all = area("settlement-era-b"), area("settlement-era-b") + f.prop_sum("settlement-era-b", "greenhouse_removed_km2")
rows = [
    ("buildings-dated", f"**{km2(bd)} km²** (by 2020)", f"100.3 km² — agrees to **{bd / 100.3:.3f}×**"),
    ("density-trend", f"**{km2(area('density-trend'))} km²** (2020)",
     f"152.9 km² — differs by {abs(area('density-trend') - 152.9):.2f} km²"),
    ("density-current", f"{km2(dc, 1)} km² masked / {km2(dc_all, 1)} incl. greenhouses", "341.5 km² sealed"),
    ("settlement-era-a", f"{km2(area('settlement-era-a'), 1)} km² (2016 baseline, masked)",
     "— (M0 measured another release of WSF Tracker)"),
    ("settlement-era-b",
     f"{km2(eb, 1)} km² masked / {km2(eb_all, 1)} unmasked — the "
     f"{km2(eb_all - eb, 1)} km² gap is the greenhouses", "—"),
    ("covered-agriculture",
     f"{km2(area('covered-agriculture'), 1)} km² "
     f"({km2(area('covered-agriculture', 'Gran Canaria'), 1)} on Gran Canaria alone)", "—"),
    ("loss-events", f"{km2(area('loss-events'), 1)} km² of change-layer built-up", "—"),
]
cog.outl("| layer | archipelago | independent M0 figure |")
cog.outl("|---|---|---|")
for name, ours, m0 in rows:
    cog.outl(f"| `{name}` | {ours} | {m0} |")
]]]-->
| layer | archipelago | independent M0 figure |
|---|---|---|
| `buildings-dated` | **101.98 km²** (by 2020) | 100.3 km² — agrees to **1.017×** |
| `density-trend` | **153.08 km²** (2020) | 152.9 km² — differs by 0.18 km² |
| `density-current` | 320.9 km² masked / 342.1 incl. greenhouses | 341.5 km² sealed |
| `settlement-era-a` | 232.7 km² (2016 baseline, masked) | — (M0 measured another release of WSF Tracker) |
| `settlement-era-b` | 255.0 km² masked / 296.3 unmasked — the 41.3 km² gap is the greenhouses | — |
| `covered-agriculture` | 63.3 km² (27.1 on Gran Canaria alone) | — |
| `loss-events` | 167.2 km² of change-layer built-up | — |
<!--[[[end]]]-->

<!--[[[cog
excess = f"{100 * (area_by('buildings-dated', 2020) / 100.3 - 1):.1f} %"
cog.outl(f"The cadastre's {excess} excess over M0 is not an error in either: M0 used HISDAC-ES, "
         f"which sums exact polygon areas, while this rasterises polygons onto {f.resolution_m('buildings-dated')} m "
         "pixels. A pixel is built when a building covers its centre, so each building comes out a "
         "little large or a little small and the errors cancel. The two measure "
         f"slightly different things and agreeing to {excess} is what should happen.")
]]]-->
The cadastre's 1.7 % excess over M0 is not an error in either: M0 used HISDAC-ES, which sums exact polygon areas, while this rasterises polygons onto 5 m pixels. A pixel is built when a building covers its centre, so each building comes out a little large or a little small and the errors cancel. The two measure slightly different things and agreeing to 1.7 % is what should happen.
<!--[[[end]]]-->

Until the data update of December 2026 the seam factors reproduced `m0_seam_factors.csv`
**exactly** — five islands × four extents, to the last published decimal. That file measured a
release of WSF Tracker that no longer exists. `verify_m2.py` now compares them, on all eight
islands, with the second measurement of the release in use, `seam_2607.csv` (section 3).

### Two things worth knowing that came out of the build

**El Hierro can barely be dated by satellite.** Only **24.5 %** of its 2016
footprint inherits a year from WSF Evolution, against 66–68 % on Gran Canaria and
Fuerteventura. La Gomera is the only island where the 30 m product measures *less*
settlement than the 10 m one (a resolution factor of 0.88 where every other island
is 2.1–2.6). Both are the same known weakness: WSF Evolution maps settlement
clusters, and the small western islands are dispersed hamlets, not clusters. For
these islands the cadastre is not merely preferable — it is close to the only
usable source, which is what decision M1.1 chose.

**Cadastral dating is better than assumed.** Measured directly across all 88
municipalities: **474,292 buildings, 98.92 % carrying a construction year.** The
1.08 % that do not are undated for an honest reason — `--01-01` with no year at
all, or `88-01-01`, which could be 1888 or 1988. A two-digit year is ambiguous, so
those stay in the undated class rather than being resolved by guesswork.

### Two ways a partial build leaves the published folder inconsistent
<!-- figures: scripts/build.py; scripts/publish.py; sensisat/facts.py; sensisat/catalog.py; measured:size_published() with and without index.json, the two index serialisations compared byte for byte, and the index measured before and after the contract step (53,202 -> 50,920 bytes), 2026-10-06; size_published() before and after the catalogue fix, 2026-10-07 @ 2026-10-07 -->

Both were found on 2026-09-30 by changing one layer's band description and watching
what did *not* follow. Both are the same shape as CLAUDE.md #20 — a build leaves the
folder in a state every gate calls healthy.

**A per-island STAC item is only rewritten while that island's intermediate COG is on
disk.** `write_catalog` (`build.py`) walks `PROCESSED/<layer>/<island>.tif` and skips
any island whose file is absent. Since C2 those per-island COGs are intermediates —
the published asset is the layer's one archipelago file — so on a cleaned tree the walk
finds nothing and the items on disk are silently kept as they were. Changing one
island's build therefore left **1 item describing the new band description and 7 still
describing the old one**. `assets-resolve` cannot see it, because that gate asks only
whether an href points at a file that exists, never whether what it says is still
true — and all eight files existed throughout.

**Corrected 2026-10-06.** This paragraph first said the eight items "all point at the
same file". They do not: each names its own island's intermediate, `../tenerife.tif`.
The correction mattered because it reversed a conclusion: at the time, the per-island
COGs were not spare copies left behind by the mosaic, they were what the published
catalogue linked to, so deleting them as orphans would have broken every item. That
link is now to the mosaic — see the section below — but the items still carry their
own island's bbox, which is the part this paragraph is about. `--catalog-only`
does not repair it either, for the same reason — it re-runs exactly this walk. The
repair is a full build of the layer (`--layer <name>` with no `--island`), which
regenerates all eight intermediates and so all eight items — but only if all eight
succeed: `build.py` prints a failure and *continues* to the next island, so a layer
build that fails on one island leaves that island's item stale and still rebuilds the
catalogue. Such a run ends with an INCOMPLETE message naming the layer and island, and a
non-zero exit code (issue #58: it used to depend on some later gate noticing).

**`facts.size_published()` is measured from a tree `build.py` has just made
incomplete.** It sums everything under `data/processed/` that is not a build
intermediate, and `index.json` is not one — it is a published file, 52.0 KiB of it.
`build.py` *deletes* `index.json` at the end of every run (correctly: it would
otherwise be stale, CLAUDE.md #20) — but it deletes it **after** syncing the
documents, not before. So a single build measures the index it inherited and is
right. **The undercount needs two builds**: the first deletes the index, nothing
republishes it, and the second syncs the documents against a tree that is already
missing a published file. That is the state this repository was in on 2026-09-30,
and it wrote **67.8 MiB where the true figure was 67.9**. (Both numbers are frozen at that
date. Read them beside the size table above with care, because **this figure sits on a
rounding edge** — close enough to the midpoint between 67.8 and 67.9 that changes of a
few kilobytes flip which one the table shows. It has flipped three times: the
2026-09-30 incident; the contract step taking 2.2 KiB out of `index.json` on
2026-10-06; and the STAC items growing by 3.1 KiB on 2026-10-07, when their links were
pointed at the mosaic and each asset was given its own grid. Whichever the table shows today, it says nothing about which of these two
was right on 2026-09-30.) It is small, it is in a
document, and nothing downstream disagrees with it, because every check re-measures
the same incomplete tree. The order matters for the fix as much as for the diagnosis:
no amount of care *within* one build closes it, because the run that writes the wrong
figure is not the run that removed the file.

Running `publish.py` restores both the file and the figure. It writes the index before it
runs the tests, because some of them read it, so the file is there even when a test then
stops it (issue #72). If it refuses earlier — a stale document, an outdated Spanish text, a
map that disagrees with its statistics — nothing has been written and the index must be
restored by hand. `runtime_index()` only builds the dictionary; `publish.py` serialises it to two
paths, `data/processed/index.json` (which `size_published()` counts) and the copy
inside `dist/`. Restoring the first and re-running `sync_docs.py` is what returns the
figure to 67.9:

```python
import json, sys; sys.path.insert(0, "scripts")
from publish import runtime_index
from sensisat.config import PROCESSED
# Compact, exactly as `index_json` in publish.py writes it. The serialisation is not cosmetic:
# size_published() counts these bytes, and indent=1 would write 79.2 KiB where
# publish.py writes 52.0 — a 27.2 KiB difference, enough to move the figure this
# whole paragraph is about.
(PROCESSED / "index.json").write_text(json.dumps(runtime_index(), separators=(",", ":")))
```

then `python scripts/sync_docs.py`, and re-attest if the figure moved.

**Closed by the tracked size record (issue #46).** The size figures are no longer
measured from this tree when the documents are synced. `build.py` measures them once,
after every published file is written, into `data/processed/statistics/sizes.json`,
and counts `index.json` at the size `publish.py` will write, computed from the same
files, whatever copy is or is not on disk (`catalog.published_sizes`). A missing or
stale index therefore no longer moves the figure, and the restore above is no longer
needed for it. What can still go stale is the record itself, if a published file
changes without a build (an M3 script rewriting its folder, say). Wherever the files
exist the figure gate measures them again
(`test_the_tracked_sizes_still_describe_the_build`) and fails until
`python scripts/build.py --catalog-only` rewrites the record. CI cannot do that
measurement, so a pull request that edits the record by hand, or changes how it is
measured, passes CI as long as its documents agree with it, and is caught at the
owner's next pre-push or `publish.py`: the same trust CI already places in
`layers.json`.

### The catalogue linked to files the publisher does not ship — fixed 2026-10-07
<!-- figures: sensisat/catalog.py; scripts/publish.py; sensisat/qa.py; tests/test_publish.py; measured:HEAD requests against data.sensisat.org, 2026-10-06 @ 2026-10-07 -->

Found while preparing to prune what was believed to be dead weight, which is the
only reason it was found at all.

Every STAC item named its own island's intermediate — `buildings-dated-tenerife`
carried `href: ../tenerife.tif` — while `publish.py` ships **one** raster per layer,
`archipelago.tif`. So the published items linked to files the published tree does not
contain. On the live bucket those links answered 200 only because the per-island
objects uploaded before the archipelago migration had never been deleted. **All 56
were verified present by HEAD request**, and the pruning about to remove them would
have 404'd every item in the catalogue at once.

The design had been written down three times and wired in nowhere: `catalog.py`'s
module docstring says "the asset gets the archipelago, and the item's bbox says which
part is that item's"; `is_build_intermediate` says the per-island COGs are built but
not published; `build.py` writes mosaics before items *because* "every item's asset
href names one". A helper returning that href existed and had no callers. The href
came from the per-island path instead.

**The fix.** `mosaic_path()` replaces that helper and is actually called. The item's
`bbox` and `geometry` still come from the island's own COG — a reader asking what
covers Tenerife gets Tenerife's extent and Tenerife's statistics — while `proj:shape`,
`proj:transform` and the asset href now describe the file the asset *is*. Tenerife's
item reads `../archipelago.tif` with `proj:shape` 19148 x 53991 and its own bbox.
The per-island confidence files, published until 2026-12-25, were unaffected.

**Why no gate caught it, and this is the transferable part.** `assets-resolve` runs
inside `build.py` against `data/processed/`, where the intermediates are present by
construction — they were written moments earlier. Nothing resolved an href against
the set of files that actually ship. The gate proved the catalogue usable *where it
was built*, which is not the claim a reader needs. CLAUDE.md #14 says a valid
catalogue is not a usable one; this adds that one usable in the source tree is not a
published one.

`test_every_item_links_only_to_files_that_are_published` closes it, and deliberately
asserts against `is_build_intermediate` — the predicate that *decides* what ships —
rather than against a directory listing, so it holds whether or not `dist/` has been
assembled, and moves automatically if that predicate ever changes.

### Size — the one criterion not met as written

M2's plan asked for the published output to stay in **single-digit MiB**. The total is

<!--[[[cog cog.out("**" + km2(f.size_published(), 1) + " MiB**") ]]]-->
**47.4 MiB**
<!--[[[end]]]-->

That target was set before the sealing layer had been measured, and it is worth
being precise about where the bytes went rather than quietly widening the goal:

<!--[[[cog
cog.outl("| | MiB |")
cog.outl("|---|---|")
cog.outl(f"| six layers (buildings, both settlement eras, greenhouses, trend, loss) "
         f"| **{km2(f.size_six_layers(), 1)}** |")
cog.outl(f"| `density-current` — the sealing map itself | {km2(f.size_mib('density-current'), 1)} |")
cog.outl(f"| **total published** | **{km2(f.size_published(), 1)}** |")
]]]-->
| | MiB |
|---|---|
| six layers (buildings, both settlement eras, greenhouses, trend, loss) | **34.3** |
| `density-current` — the sealing map itself | 12.3 |
| **total published** | **47.4** |
<!--[[[end]]]-->

**It was 54.1 MiB when M2 closed and 60.2 MiB when the figure gate shipped.** Two
separate changes moved it, and both cost bytes on purpose.

M4 changed how COGs are written: overviews moved from `nearest` to `mode`, because
nearest made scattered 10 m buildings vanish when zoomed out, and `SPARSE_OK` was
removed, because geotiff.js cannot read zero-length tile offsets so no browser could
open the files at all. The six layers account for that **+5.0**.

The rest arrived on 2026-09-24, when each layer became **one archipelago-wide COG
instead of eight per-island ones**, so that the map can show the Canary Islands as
an archipelago rather than one island at a time. The island bounding boxes cover
21.1 % of the archipelago's box, so four fifths (78.9 %) of the new grid is ocean;
DEFLATE squashes ocean to almost nothing but does not erase it, and the measured
cost is a fifth more bytes on disk (22 %: the layer files go from 33.9 to 41.5 MiB). The per-island files are
still built — they are what the statistics and the QA gates are computed on — but
they are no longer published, or the same pixels would ship twice.

The third change is the 5 m building layer, on 2026-12-25. Its file was 7.5 MiB, and for
four times the pixels it is under twice that; with the second band it would be 22.8 MiB.

The fourth is a removal, the same day: the confidence files, 25.5 MiB, a third (35 %) of
everything published until then. They are described below.

Correctness and reach bought with bytes, in a project whose per-visitor download is
what actually matters — and that is unchanged, because a COG is read by range
request whatever its extent.

**The confidence files, split off and then dropped.** Copernicus ships, with its sealing
percentage, a second map saying how confident it is in each value. It is 52 distinct
values scattered across tens of millions of pixels, which is close to incompressible.
Originally it was a second band of the sealing layer, which tripled that layer's download
for every visitor to carry something almost none of them would open. So it was split off
into one file per island, listed in the catalogue beside the layer, and Tenerife's sealing
layer went from 13.7 MB to 4.3 MB. The eight files were then the largest object in the
project, larger than any map layer. The map never read them and the page never mentioned
them, so since 2026-12-25 they are not built, published or catalogued (issue #86). Two
numbers per island stay in the statistics: the mean confidence and the share of land below
80 %. The copies on the server were deleted the
same day, after the release.

**To make them again** from the Copernicus originals (order 110282, "Imperviousness Density
Confidence Layer 2024", in `data/raw/hrl/`): for each island,
`conf, transform, crs = copernicus.on_grid("imdcl_2024", island)`, then
`conf = np.where(derive.island_mask(island, transform, conf.shape) & (conf <= 100), conf, 0).astype("uint8")`,
then `raster.write_cog(path, conf, transform, crs, nodata=0)`. That gives back the pixels
of the old files exactly (checked on all eight).

**The number that actually decides the architecture** is not the total but what one
visitor downloads. For all five layers that had 10 m pixels when M2 closed, of one island:

- La Gomera **0.59 MiB** · Gran Canaria **6.26 MiB** · Tenerife **8.04 MiB**

That is comfortably within what a browser reads directly from static files by
range request, so the conclusion the criterion was protecting — **no tile server is
needed** — holds. M0's 3.6 MiB figure was for the WSF timeline alone: sparse,
categorical, mostly ocean. A continuous 10 m sealing percentage over an entire
archipelago is a denser object by nature. At 11.5 MiB for all eight islands it is
not bloated; it is simply information the other layers do not contain.

# M4 — the viewer

**What exists:** an interactive map over M2's seven published layers, running from
static files with no server of any kind. Built and verified in a browser, and **live
but unannounced** at `https://sensisat.org` (§7). To run it locally:

```bash
python viewer/serve.py       # then open http://127.0.0.1:8777/viewer/
```

---

## 1. Why the time slider costs nothing
<!-- figures: measured:arithmetic stated in the text (years × zoom levels) @ 2026-09-20 -->

This is the idea the whole project was arranged around, and it is worth stating
plainly because it is what removes the infrastructure.

Our rasters encode **the year a pixel was first built**, not whether it was built
in some particular year. So "show me 1985" is not a different map — it is the same
map with a different threshold. Moving the slider changes one number in a GPU
shader applied to pixels already in memory. **No request is made. No tile is
rendered. Nothing is fetched.**

*Two exceptions, seen in the browser's network panel on 2026-12-25.* The GHSL layer holds
square metres per date and not a year, so each step of its slider reads another band of the
file (`restyle` in `viewer/app.js`). And the aerial photograph that follows the slider is a
new picture from IGN whenever another flight becomes the nearest to the year.

The alternative — a raster per year — would mean 120 pre-rendered tile sets per
layer and a server to cut them. Instead there is one file per layer, a mosaic covering
the whole archipelago (`docs/pipeline.md` §7 gives the sizes), read straight off
static hosting by HTTP range request.

## 2. Why OpenLayers, finally decided

Decision 12 left this provisional pending a prototype. It did not need one, because
one verified fact settles it: **MapLibre cannot colour a raster by pixel value**
([maplibre-gl-js#4479](https://github.com/maplibre/maplibre-gl-js/issues/4479),
open, unreleased — Mapbox added `raster-color` in January 2024 and MapLibre has
not followed). Colouring by pixel value *is* the mechanism above. Without it every
year needs its own pre-rendered tiles, which is exactly the tile server this design
exists to avoid. OpenLayers' `WebGLTile` does it natively.

## 3. Things that had to be got right, and were not obvious
<!-- figures: sensisat/raster.py; measured:M4 experiments on a synthetic island and Tenerife's building layer on 2026-09-20; tests/test_coverage.py; measured:the published loss-events mosaic read back against statistics/layers.json on 2026-12-01 @ 2026-12-01 -->

Each of these cost real time, and each is a property of the published data rather
than of the viewer code — which is why they are written down here.

**A Cloud-Optimized GeoTIFF (COG) must not be sparse.** `SPARSE_OK=TRUE` looks ideal for
islands surrounded by ocean: all-nodata blocks cost no bytes. But it writes
zero-length entries into the tile offset table, and **geotiff.js — the library
every browser-side COG reader is built on — cannot read them**. It fails with
`Cannot read properties of undefined (reading 'offset')` and the layer silently
never appears. Measured, sparse was buying almost nothing anyway: Gran Canaria's
building layer is 1.435 MiB sparse against 1.513 MiB dense, **a 5 % difference**,
because DEFLATE already compresses a 256×256 block of ocean to a few dozen bytes.

**Overviews must not use nearest-neighbour.** The obvious choice for categorical
data is the wrong one: nearest picks one child pixel arbitrarily, so scattered 10 m
buildings vanish as you zoom out and an island reads as empty until you are almost
on top of it. Measured on a synthetic island at 0.5 % built, nearest keeps 0.47 %
of pixels at 4× zoom-out and **mode keeps 7.67 %**. Mode wins for two reasons:
nodata is 0 and GDAL excludes it from the aggregation, so "not built" cannot
outvote a real value; and mode always returns a value that was actually observed,
so unlike *average* — which scores identically on visibility — it can never invent
a year in which nothing was built.

**The averaged layers must not declare nodata at all.** The two density layers build
their overviews with *average*, and GDAL leaves nodata out of an average exactly as
it leaves it out of a mode. But their 0 is a measurement: ground with nothing sealed
or built on it. Declared as nodata, every empty pixel dropped out of the average,
each zoomed-out pixel showed the mean of only its non-empty children, and the map
drew Gran Canaria at 2.15× its real sealing (9.60 % against 4.46 %). Exclusion is
right for *mode*, where it keeps a lone building visible, and wrong for *average*,
where it inflates the quantity averaged. So `density-current` and `density-trend`
are written with no nodata (issue #18); the viewer never needed one, because it
draws 0 as transparent on its own. `Built` in `sensisat/layers.py` records the check
that their 0 does not stand for "not measured" on land.

**Nodata goes on the output file, never on the source of the copy.** The COG writer
copies each layer through GDAL's warper (its reprojection engine, which copies pixels
from one raster onto another grid; nothing is reprojected here, but every pixel still
passes through it), and a warper given a source nodata of 0 treats a pixel as
measured when *any* band is non-zero, then bumps a measured 0 to 1
so that it cannot read back as nodata. In a multi-band file every 0 beside a
non-zero band became 1. On `loss-events`, where 1 is "new built-up cover", the
published map held 92.90 km² of new cover for 2018–21, 47.8× what its own
statistics report (issue #32), and every gate passed, because every gate measured
the array in memory. The build now reopens every file it writes, island and mosaic,
and compares it value by value with what it meant to write (`qa.readback`). That
proves only what the run itself wrote: an island file left on disk by an older build
passes into the mosaic unchanged. So each mosaic is also measured against the
statistics the readout prints (`qa.mosaic_statistics`), in the build and again in
`publish.py`, which refuses to assemble `dist/` while any map disagrees with its own
numbers. The rasters are not in git, so after a merge that changes them, rebuild
before publishing.

**The map view must be in the data's projection.** `WebGLTileLayer` does not
reproject. A GeoTIFF source whose projection differs from the view simply never
renders, with nothing in the console to say why. So the view is EPSG:4326 (the
registry code for plain longitude and latitude), the projection the COGs are already
in. A basemap in another projection can be bent to it, which an ordinary raster tile layer
does; IGN gives the grey map in degrees already, so nothing is bent (§12).

**The map cannot be turned** (`enableRotation: false`). North is always up, so there is no button
to straighten it, and two fingers only move and zoom.

**Only numbers may be style variables.** OpenLayers compiles `['var', x]` to a
`uniform float`, so putting a colour in a variable fails shader compilation with
`mismatching ternary operator operand types` — and then **nothing** renders,
basemap included. The year window travels as two numbers and the mode as a third;
every colour is a literal.

**A dev server must support HTTP range requests.** `python -m http.server` does
not — it ignores the `Range` header and returns the whole file with a 200, which
geotiff.js treats as a failure. `viewer/serve.py` exists for this, and speaks
HTTP/1.1 so that connections stay alive for the several parallel range requests a
COG read needs. This is not a local-only concern: range support is the one thing
the real host must provide, and every static host we would use (Cloudflare's R2 file
storage, S3 + CloudFront, GitHub Pages) provides it.

## 4. What the viewer shows
<!-- figures: viewer/app.js @ 2026-12-26 -->

All seven layers over the whole archipelago, each drawn from its single mosaic, and
nothing hard-coded: the layer picker is populated by what the catalogue actually
contains. The viewer reads `index.json` (which one: §7), a flattened copy of the catalogue that
`publish.py` writes, in one request. When that file is missing it walks the STAC catalogue
instead (SpatioTemporal Asset Catalog, the standard JSON description of each layer), which takes
more requests. On a developer's computer this is what happens after a build, which deletes
`index.json`: the map shows what was built, with numbers for whole islands only, because both lists on
the computer are tried before the published ones (§7, issue #100).

**Two display modes, from day one** (the plan's requirement):

- **State at year** — everything built up to that year.
- **Added since** — only what appeared after it. This exists because two states
  side by side *hide* change: Gran Canaria's settlement extent grew by a few per
  cent between 1995 and 2015 (the exact figure is in the viewer's note, generated
  from the layer) and the two maps look identical to the eye.

That sentence is shown on `settlement-era-a` only, the layer it was measured on.
It used to appear on every timed layer, including the cadastre, where it is not
true: there the same island and years give two maps that do not look alike
(issue #30). The cadastre's own "added since" note says instead that red
does not mean the land was empty before: some of these buildings replaced an older one, and
a rebuilt one takes a new year. Without it, a building under a red square in an old
photograph looks like a mistake (issue #113). The panel does not
repeat it in "State at year", where the list under the chart says that demolished buildings
are missing. The mode is not offered on the GHSL trend layer, whose map does not draw it, and every
layer opens in "State at year".

**The round button plays the years**, and goes round again after the last one. While they play it
is called "Stop", and its picture and its name change in one step (`setPlaying` in `app.js`).
Moving the slider does not stop it: the years play on from there. Another layer does, because it
opens on a year of its own, and some layers have no button to stop it with. A screen reader is
not given the years that go by (`aria-live`), only the one where it stops.

**Play waits at ten round years on purpose, and shows it** (issue #108). The years the register rounded
to (`docs/data-evaluation.md` §10) add many buildings at once, which looks like a building boom that never
was. So Play stays 1.5 s on each of them, time to read the warning under the number, and 0.13 s on any
other year. While it waits, the year and the warning light up: a frame and a pale tint come and go in
that time. The frame is there so that it is not said by colour alone, and it is what high contrast
leaves. The letters keep their colour, so they are as easy to read at every moment. A visitor who has asked for less movement gets
the frame and the tint at once, without the animation. It ends when Play is stopped, when the wait is
over, or when another year or layer is chosen. A screen reader is told nothing, as of the years that go by.

**Nothing moves when it lights up.** The warning of a round year has more lines than that of the
years between, and from 1981 there is none, so the legend and the chart used to jump at each of them.
Now the warning takes the room of its longest text the first time it is needed, when a visitor moves the
year to or from one up to 1980 or presses Play, and keeps it until another layer is chosen. Not before: as
the map or "Added since" opens, that room would push the legend out of sight on a low phone and on a large
desktop, and the chart on a laptop (§9). `style.css`
draws that text unseen behind the one on show, so the room is right in every language, width and font.
The room comes under the slider and Play, so it moves neither while a finger is on it.

**Pressing Play scrolls the panel as far as the warning needs**, because on a low phone it is below the
edge, but never so far that the year and the button are out of sight. The panel moves only once the finger
is lifted. The button is then higher, so on those phones a second press on the same spot does not stop the years.

**"Layer opacity", a slider under the background buttons, fades the coloured squares**, so that
the photograph under them can be seen (issue #113). It is one rule for every layer and
background: `strength()` in `app.js` turns it into the opacity of the layer, and whatever draws
a layer must ask it. It reads nothing from the file and changes no number, and the legend keeps
its full colours. Its lowest value, `min` in `index.html`, is not zero: a layer that is gone
would seem to be missing. It is one lowest value for all the layers, and it is chosen for the
photograph. The palest squares, such as ground that is hardly sealed, are close to invisible
there, as they are pale at full strength too. The setting stays when the layer or the background
changes. A link does not carry it, and opening one puts it back, so that whoever opens a link
sees the colours of the legend. It is `hidden` in the page and `showLayer` shows it, so nobody
can move it while nothing answers: before the data has come, without WebGL, or in the minutes
after a release when a browser can have the new page and the script before it. The slider stands
above the note about the photograph, whose length changes with the year: below it, Play would
move it under the finger.

The panel has no room to spare, and nothing may leave the screen for this slider: so "View" and
"Period" stand beside their buttons, as on a phone, the space between the blocks is smaller, and
where a finger can touch the screen the slider answers over a larger area than it takes. Measure
the panel again before adding a line to it.

**"We don't know" survives to the screen.** The undated class — pixels that are
built but carry no year — is drawn in its own colour and never given an invented
date. In the "added since" view it is **hidden**, with the legend saying so,
because a pixel with no year cannot honestly be placed in a period.

**The 2015/2016 seam is announced, not smoothed.** Each settlement era carries a
note saying what it is and that it does not join continuously to the other, and
that the two must not be added together because they share the 2016 baseline.

**The change layer shows one period at a time.** `loss-events` holds one band (one of
the images stacked in a raster file) per period, and two buttons choose which is
drawn. It opens on the newest, because that is the one holding the loss of Todoque;
until issue #64 the map always drew the first band and that loss could not be seen.
The buttons, and the band each one draws, come from `stats.periods` in the index, so
no period is typed into the viewer. All the bands are read together and a style
variable picks one, as the year slider does: a switch fetches nothing, and the
picture, legend, readout and status line change in the same step. With a new read per
period the words would be ahead of the picture until the file answered, and a number
for one period beside the map of the other is the worst this layer could do. The rules
are in `viewer/change.js`, tested in `viewer/change.test.js`.

Two things about its colours. "Denser" and "less dense" (built-up at both dates, with
more or less building in it) are drawn and named in the legend, in colours of their
own; they are not in the readout, which counts new and lost cover only. And the grey,
unchanged built-up land covers much more ground in the second period than in the
first. That is not growth: the two change products do not start from the same map of
the year they share (`docs/data-evaluation.md` §6e), so the legend warns against the
comparison.

Zoomed out, the loss at Todoque stays visible and an isolated loss in a town may not.
The overviews (the coarse copies a zoomed-out map reads) are built with *mode*: each
coarse pixel takes the commonest value beneath it, empty ground left out. At Todoque
the red pixels stand in empty ground, so the cluster stays red, and is drawn larger
than it is (§5). A lost pixel among unchanged buildings is outvoted and
turns grey until one zooms in, and the legend says so. The readout is not affected: it
never counts an overview.

**The map's words are in one file per language.** Everything the map says is in
`viewer/text.en.js`; what the page holds from the start is in `viewer/index.html`. The
page's `<html lang>` decides which language is used, for the words and for the way
numbers are written (`viewer/number.js`). The numbers used to follow the browser's
settings, so a Spanish browser put decimal commas in the middle of English sentences. A
sentence with a value in it is a function that returns the whole sentence, because word
order and plurals differ between languages. To add a language, write its file, import it
in `viewer/text.js` and add it to the list there. `viewer/text.test.js` checks every
language in that list: nothing the map asks for is missing, and the entries are the same
as in English. The figure gate reads the file too (issue #80). How to translate a text,
and how to update one, is in §8.

Per-island figures come from the published statistics, so the number on screen is
the same number the build measured:

<!--[[[cog
cog.outl(f"{km2(area('buildings-dated', 'Gran Canaria'))} km² of buildings on Gran Canaria, "
         f"{km2(area('covered-agriculture', 'Gran Canaria'))} km² of greenhouses, "
         f"{km2(area('density-current', 'Gran Canaria'))} km² sealed.")
]]]-->
35.63 km² of buildings on Gran Canaria, 27.06 km² of greenhouses, 110.61 km² sealed.
<!--[[[end]]]-->

## 5. The readout follows the map
<!-- figures: viewer/count.js; scripts/publish.py; sensisat/raster.py; measured:browser decode timings and a slider sweep in Chrome against the published layers on 2026-09-25; measured:browser-versus-rasterio parity on identical windows over HTTP on 2026-09-25; measured:overview inflation read off the published buildings-dated mosaic at 8x and 32x, and per island, on 2026-09-25 — pinned in tests/test_coverage.py; tests/test_coverage.py; measured:the same overview inflation, the bytes of every 1024-pixel block and the phone measurements below, on the 5 m building layer and the 10 m one it replaced, 2026-12-25 (issue #86) @ 2026-12-25 -->

The number beside the map describes **what is on screen at that moment** —
the archipelago, an island, a city, a neighbourhood — and updates as you pan and
zoom. Over open sea it reads `0 km²`, which is an answer rather than a blank.

### Why it cannot simply count the pixels the map is drawing

A Cloud-Optimized GeoTIFF ships pre-made coarse copies of itself, called
**overviews**, so a zoomed-out map need not read every pixel. Ours are built with
`mode` resampling and `nodata` excluded, which means a coarse pixel reads "built"
if **any** of the pixels beneath it is built. That is the right rule for drawing —
otherwise villages vanish as you zoom out (§3, CLAUDE.md #13) — and it is
catastrophic for counting, because counting then assumes every one of those
children is full. On `buildings-dated`:

<!--[[[cog
cog.outl("| what the browser holds | implied built area |")
cog.outl("|---|---|")
cog.outl(f"| full resolution | **{km2(area('buildings-dated'))} km²** ← the published figure |")
cog.outl("| zoomed out 8× | 579.7 km² |")
cog.outl("| zoomed out 32× | 2,012.5 km² |")
cog.outl("| zoomed out 64× | **3,463.3 km²** |")
]]]-->
| what the browser holds | implied built area |
|---|---|
| full resolution | **104.32 km²** ← the published figure |
| zoomed out 8× | 579.7 km² |
| zoomed out 32× | 2,012.5 km² |
| zoomed out 64× | **3,463.3 km²** |
<!--[[[end]]]-->

(On the 10 m layer it was 1,026.7 km² at 8× and 3,310.3 km² at 32×: about the same at the
same size of pixel on the ground.)

No correction factor exists, because the error depends on how clustered the
buildings are: at 64× it is 24.6× on dense Gran Canaria against 114.9× on
scattered El Hierro. `tests/test_coverage.py` pins the principle on made-up islands.

This is also why the map warns that a zoomed-out picture looks too full, from the point
where one screen pixel is as wide as 4 of the layer's own, and so covers 16. The size of those is read from
each file when it opens, so on the 5 m building layer the warning comes at half the
distance it does on the 10 m layers. At that point the picture covers 3.4 times the
ground that is built; on the 10 m layer it covered 4.6 times.

### Two regimes, and no new published data

**Near** — while the view is small enough, the raster is read at full resolution for
the window on screen and counted. This is not a second implementation of the build's
arithmetic: it reads the same bytes and applies the same rule. Checked in a browser
against `rasterio` on the identical integer-pixel window over HTTP — 0.477047 km²
against 0.477048, the difference being the viewer's own rounding.

**Far** — above it, the published `extent_by_year` of every island the view touches
is summed. Free, instant and exact, because those figures are already in
`index.json`.

The caption says which: `in view` near, the island names far. That distinction is
the honest cost of the design, not decoration — an island's published total covers
the whole island, which is more ground than the screen shows whenever the island
runs off the edge, so claiming "in view" there would be false and unfalsifiable at
a glance.

### The budget is in blocks, which is what the cost is actually paid in

The first version of this threshold counted the pixels in the view, and that
describes the wrong thing. A COG stores its pixels in fixed square tiles — ours are
1024 × 1024 — and a reader cannot fetch less than a whole one. The floor for **any**
count, however small the view, is therefore 1,048,576 pixels.

Measured on the published `buildings-dated` mosaic:

| view | window | blocks | time |
|---|---|---|---|
| 3.2 km | 82,364 px | 4 | ~280 ms |
| 12.6 km | 1,317,818 px | 6 | ~280 ms |
| 50.6 km | 21,085,093 px | 35 | ~2,500 ms |

The first two rows differ sixteenfold (16×) in pixels and cost the same. So the budget is
`NEAR_MAX_BLOCKS = 8`, roughly a 25 km view — most of an island, which is the range
over which a reader expects the number to follow the map. Beyond it the published
island totals are instant and exact, and counting would buy nothing but seconds of
waiting.

**The budget is measured against the window's SIZE in blocks, never its alignment**,
and that distinction is the whole of a defect worth recording. Counting the blocks a
read actually touches is the honest estimate of its cost — a window straddling a
boundary really does cost more. Using that to choose the regime made the answer
depend on where the view happened to land: at about 25 km a window spans roughly
2.8 × 1.95 blocks, which touches 3 × 2 = 6 aligned and 4 × 3 = 12 straddling, so
nudging the map a few hundred metres at a fixed zoom flipped the readout between
counting the view and reporting the whole of Gran Canaria. The same picture, answered
two different ways, for a reason invisible to the reader. `blockSpan()` uses
`ceil(width / tile)`, which cannot change while the zoom holds still; the real read
may touch one extra row and column, and the budget is set knowing it.

**On the 5 m building layer the budget is the same view, not the same blocks.** One of
its blocks covers a quarter (1/4) of the ground. Counted in its own blocks, the number would
stop following the map at views half as wide, on that layer alone. So `budgetBlock()`
measures a file's blocks in the ground they would cover at 10 m, and counting ends at the
same zoom on every layer. The price is bytes, not four times as many, because most of a
finer picture is empty: for the heaviest view that is still counted, anywhere on Gran
Canaria or Tenerife, 970 KiB of blocks against 640 KiB at 10 m.

Measured in a simulated phone (390 × 844, three pixels per point, processor slowed four
times, fast 4G), on local copies, building layer only:

| | 10 m | 5 m |
|---|---:|---:|
| opening the map | 192 KiB | 192 KiB |
| zooming into Las Palmas, 4 views of it about 6 km wide | 576 KiB | 512, 512, 704 and 704 KiB |
| zooming into Santa Cruz | 576 KiB | 640 KiB |
| the two cities in views twice as wide | 576 KiB | 768 and 896 KiB |
| first count of Las Palmas, download included | 1.1–1.2 s | 1.2–1.5 s |
| counting again, nothing to download | 0.03–0.04 s | 0.08–0.11 s |

The areas in view agree: 5.93 km² at 10 m and 5.92 at 5 m over Las Palmas, 5.74 and 5.75
over Santa Cruz. The accepted price was about 0.7 MB for a city (issue #86). Smaller
blocks were tried and cost more (`sensisat/mosaic.py`).

**Both numbers were set by testing, not by argument.** A first attempt used a 2 km
threshold, and in use the number then sat unchanged on an island total across a
tenfold (10×) zoom range, which reads as a broken panel rather than a design.

### Decoding runs on workers

Even a modest window inflates more than a million pixels, and a 25 km view inflates
tens of millions, so `readRasters` is given a `geotiff.js` worker pool. Measured on a
25 km view over Tenerife: **533 and 601 ms with the pool, against 616, 878 and
1,013 ms without**. The pool survives bundling because geotiff.js embeds its worker
source and builds it from a Blob — which is not obvious, and is why the numbers are
recorded. It is constructed lazily inside a `try`, because worker creation is the
kind of thing a bundler or a strict CSP (Content Security Policy, the header limiting
what a page may load) can break, and a slower readout beats one
that throws.

### The slider still fetches nothing

§1 is about the map; the same has to be true of the number, or the slider would
start a decode per year. It is, by construction: one pass accumulates the ground
area held by **every** stored value, and because the rasters encode the year a
pixel was first built, the running total of those bins *is* `extent_by_year` for
every year at once. Measured in Chrome with `fetch` and `XMLHttpRequest.open` both
instrumented, a sweep of all 127 years took 16 ms and issued **zero** requests.

### Ground areas ship as data

Turning a pixel count into square kilometres needs the true ground area of a pixel,
which varies with latitude: a "10 m" pixel is 9.98 m north-south but 8.83 m
east-west at 28°N, about 88 m² rather than 100 (CLAUDE.md #2). The viewer must not
work that out for itself — that would be a second definition of ground area, in a
language where nothing checks it, and the wrong answer looks entirely plausible.

`publish.py` writes 22 values into `index.json` (under 300 bytes), generated by
`raster.row_areas_m2`, the same function every published figure comes from; the
viewer interpolates between them. They are the areas of a 10 m pixel, and the table says
so (`pixel_deg`). The size of a file's own pixels is read from the file, and
`rowAreas()` scales one to the other: a 5 m pixel is a quarter of a 10 m one. Nothing in
the viewer assumes a pixel size. The table's name in `index.json` changed when this did
(`pixel_area_m2` is now `ground_area`), so that an older map reading the new index does not
find it and falls back to island totals, instead of reporting four times the buildings.
That is half of the protection; the other half is the raster's own name (§7). Sampling every 0.1° is enough because the
quantity follows `cos(latitude)` and moves only about 2 % across the archipelago.
`tests/test_viewer_count.py` runs the real JavaScript lookup over the real table
and compares it against the Python function at eight latitudes, for both sizes of pixel,
and `tests/test_count_real_data.py` counts whole islands of the published files and
compares every year with the build's own statistics.

### What is deliberately not counted

`density-trend` and `loss-events` always report the far way and say so rather than
guessing. The first is on GHSL's native 3-arcsecond grid with values in square
metres per cell, so summing it needs that grid's own cell accounting; the second
reports gain and loss per period across separate bands, which is four numbers
rather than one. The readout shows the two of the period on the map, summed over whole
islands. A counted path for it would have to read that same band.

### A defect only a browser could find

`import Map from 'ol/Map.js'` shadows the JavaScript built-in `Map` for the whole
module. The readout's file cache was the first `new Map()` this file had ever
contained, so it silently constructed an OpenLayers map, and every counted view
failed at `.has()` and fell back to island sums. Minified, it read
`yE.has is not a function`, nowhere near the import that caused it. The import is
now `OLMap`, and `viewer/app.test.js` refuses any import bound to the name of a
built-in.

## 6. Not done
<!-- figures: viewer/count.js @ 2026-09-25 -->

**A per-zone panel beyond what the view implies** — statistics for a named
municipality or protected area (M5).
Views up to about most of an island are counted exactly; above that the answer is
whole islands, and a reader looking at two islands at once has no way to ask about
the ground between them. Two options were measured for the first plan: a coverage grid
(retired — it cannot carry per-year at acceptable size) and a sparse per-cell table
(viable), which does not need a database to be useful because what makes it small is
sparsity, not query execution. That plan is lost. Since 2027-01-01 the panel is planned
again in [issue #20](https://github.com/LucaLovagnini/sensi-sat/issues/20).

---

## 7. Deployment
<!-- figures: scripts/publish.py; viewer/app.js; scripts/upload_r2.py; measured:curl range-request pre-flight against the live site on 2026-09-20 and against R2 on 2026-09-24; measured:Worker CPU per invocation from wrangler tail and the Workers dashboard on 2026-09-23; measured:every mix of old and new viewer, index and raster in Chrome on local copies, 2026-12-25 (issue #86); external:Cloudflare Workers platform limits (CPU time per request on the Free plan) read 2026-09-23 @ 2026-12-31 -->

Live, unannounced, at **`https://sensisat.org`** — deployed 2026-09-20, on that
domain since 2026-09-24. **The pages go live by themselves after a merge** ("The release that GitHub makes", below). New
data is made and uploaded by hand, before the pull request with its new name is merged:

```bash
python scripts/build.py --all     # produce the layers (--layer X for one)
python scripts/publish.py         # check everything, assemble dist/site and dist/data
python scripts/upload_r2.py --allow-index      # dist/data/ -> R2 (sends only what changed). Then merge
```

Only if GitHub cannot make the release, by hand, from `main`:

```bash
python scripts/publish.py --pages && npx wrangler deploy       # dist/site/ -> Workers Assets
python scripts/verify_m4b.py      # every link on the page leads somewhere
(cd viewer && npm run check:site -- https://sensisat.org --files ../dist/site)     # in a browser
```

The last two come after the release. The page links to the files of its version of the data, and before
the first upload of a version that address answers 404.

If something is wrong once it is online: "Going back to the release before", below.

`upload_r2.py` refuses to replace the `index.json` at the top without `--allow-index`: people use that
file directly, and so do pages from before 31 December 2026. It sends the rasters first, then the copy of the
version of the data (below), then the catalogue and the statistics, which say its name, then `index.json`. If a file fails, what comes after it waits,
and the same command run again sends only what is missing.

**A map file that changes in any way gets a new name, and the old file stays.** Even one
changed value counts: the blocks are compressed, so it moves the ones behind it, and a map
that has read the old file's list of blocks would look for them in the wrong place. The files are read
by pages we no longer control: a map somebody opened before the release, and an `index.json`
or the first bytes of a raster kept by a browser. Under one name those mix with the new
file. Both failures were reproduced with the 5 m building layer (issue #86): an old viewer
with an old index read the 5 m file as a 10 m one and reported four times the buildings
(19.89 km² for 4.97), and a map left open while the file was replaced could not decode the
blocks it had not read yet. So the layer became `buildings-dated/archipelago-5m.tif`
(`LayerSpec.mosaic_name`), and `buildings-dated/archipelago.tif` stays on the server for
the maps that ask for it: `KEPT` in `scripts/prune_r2.py` refuses to delete it.

**The name says when the file last changed.** In the data update of December 2026 all seven
files became `archipelago-2026-12.tif`. In two of them, the buildings and the greenhouses,
only the labels inside the file changed (issue #77). That still needs a new name: a longer
label moves every byte behind it. It costs somebody who comes back what a first visit does,
and links to an old file go on working.

The same day the settlement layer to 2015 became `settlement-era-a/archipelago-aligned.tif`,
when its years were put in their true place (issue #69), and its old file stays for the same
reason. There the grid and the codes did not change, so no mix can give a wrong area, but one
name for both would still let a map read the block index of one file and the blocks of the
other. Any order is safe for the map, since `index.json` names the new file and the old viewer
reads it as well as the new one. But upload the data first: the page links to the new file.

With both files of the building layer there, the same view of Las Palmas in every mix, checked in a browser:

| viewer | index.json | raster it reads | the number |
|---|---|---|---|
| old | old | 10 m, by its old name | counted in view, right |
| old | new | 5 m | the whole island, right |
| new | old | 10 m, by its old name | the whole island, right |
| new | new | 5 m | counted in view, right |

So no order of upload and deploy shows a wrong number. Data first and the site straight
after keeps the time short in which the number is for the whole island.

This holds for pages from before 31 December 2026. Later ones read only their own version (next section), so
their data has to be online first.

### Each page reads its own version of the data
<!-- figures: viewer/app.js; scripts/publish.py; viewer/browser/check-site.mjs @ 2026-12-31 -->

The map reads `versions/<name>/index.json`, the copy that belongs to its version of the data, and never
the `index.json` at the top, which each update of the data replaces (issue #110). The name,
`DATA_VERSION`, is in the script, next to the figures that were taken from the same data
(`viewer/facts.generated.js`, written by `sync_docs.py`). The folder of a version never changes, so:

- **The data can go online before the pages.** A map that is open, or opened, meanwhile goes on
  reading the version it was made with. The new data shows when the new pages are online.
- **The pages can go back alone.** `npx wrangler rollback <version id>` brings back their numbers and maps too.
- **If the folder of its version is not online, the map says that the data could not be loaded.** It does
  not take the `index.json` at the top instead: those numbers could be of another version, and would look right.

On a developer's computer (`localhost`) the map takes the data beside it first, whatever its version:
`index.json`, and without it the catalogue, which a build writes. The catalogue has no areas of the pixels, so
the map cannot count what is in view and gives the numbers of whole islands; a message at the top of the
panel says so, and that `scripts/publish.py` brings the rest. Only if it finds neither list does it read the
published version, and then it says that (issue #100). `DATA_ROUNDS` in `viewer/app.js`
holds the order. Everywhere else it is: `index.json` of the version online, then the catalogue.

**Something new in `index.json` needs a new version of the data**, also when no number changed. The copy online
stays as it was first sent, so a new field would be missing there, while the map on your computer has
it. `upload_r2.py` refuses such a copy, and says which name to give.

**The pages alone.** When only pages changed, no map file is needed, and no upload:

```bash
python scripts/publish.py --pages && npx wrangler deploy
```

It makes `dist/site/` and no `dist/data/`. In place of the checks that read the map files it asks the data
server two things: is this version of the data online, with the same digests (`version.json`), and is its
`index.json` the one that this code makes? If not, or if the server does not answer, it refuses. Of the
tests, those that read the map files are left out if the files are not there, as in GitHub's run of the
tests. `releases/` does not get a copy of such a release: "Going back", below, does not need one.

**The check of a published site**, `npm run check:site -- <address> [--files <folder>] [--minutes <number>]`
in `viewer/`, opens an address in Chromium: sensisat.org, or any other that the data server answers. On a
laptop and on a phone, in both languages, it opens the seven layers and compares each number with the
statistics of this checkout, added up in its own way. It has the map count La Graciosa in the real map file,
follows a link to a view and the copy button, and opens the pages to read. An error in the console is a
failure. With `--files` the address must also serve exactly the files in that folder, with the headers of its `_headers`. Run it from the commit
that is online: another version of the data is a failure too.

It tries again for five minutes before it says `WRONG` (one try ends after three minutes, whatever does not answer), because for some minutes after a release one of
Cloudflare's servers can still give the old script. IGN's servers are not asked: it puts a grey picture
where the background would be, so a background that does not come is not seen. Its own tests are in
`viewer/browser/release.browser.js`.

### The release that GitHub makes
<!-- figures: .github/workflows/release.yml; .github/release/release.sh; external:GitHub Actions and Cloudflare Workers documentation read 2026-12-31 @ 2026-12-31 -->

After every merge into `main`, `.github/workflows/release.yml` builds the pages, uploads them as a new
version at a test address, https://test-sensisat.ensi-at.workers.dev, and tries them there in a browser with the real maps
(issue #110). The data server answers that address too.

| job | what it does | has the key |
|---|---|---|
| turn | waits for a trial to end; a trial stops here if any other run has not ended | no |
| build | `publish.py --pages`; its files are the ones that are uploaded, tried and put live | no |
| upload | `wrangler versions upload --preview-alias test`, which leaves sensisat.org as it is | yes |
| try | `check:site` on the test address, which must serve exactly those files | no |
| tests-passed | waits for the `tests` workflow of the same commit | no |
| live | `wrangler versions deploy`, if this is still the newest commit on `main` | yes |
| try-live | `check:site` on sensisat.org | no |
| back | the version before, if the job above did not pass; the run is red. If the version before is live already, it looks once more, 20 seconds later | yes |

**Merging into `main` is publishing**, since `GO_LIVE` in that file is `"on"`. With `"off"` the run ends after `try`, and
going live is by hand, with the commands above.

**A change of the data** goes up by hand first (`upload_r2.py`, on the computer that built it). Then the pull request
with the new name of the data version is merged. The other way round, `build` refuses, and nothing changes.

**The key** is a secret of the GitHub environment `release`, which only `main` can use. The jobs that have it run
wrangler, at one exact version (`.github/release/package-lock.json`), and `release.sh`. A pull request never starts this workflow.
It is an account token with two policies: "Editor" for the one Worker `sensisat`, and "Workers Metadata Read-Only" for the
account, because wrangler reads the name of the workers.dev address. The log of a run is public, so of an error
`release.sh` shows only what Cloudflare refused, not the name of the account.

**Cloudflare must add nothing to the pages.** Its Web Analytics must stay off for sensisat.org: it puts a script of its own into
the pages for visitors outside the EU, our Content Security Policy blocks it, and the check fails on the error in the console.

**A merge can lose its release**, because GitHub keeps one waiting run. While a release waits, do not use "Re-run" on an old run: it
takes the place of the one that waits. The old run then ends red and says so. Start "Run workflow" on `main`. **Never re-run a run from before the release job "turn"
existed** (before the merge of `feat/go-live`, 31 December 2026): GitHub runs the old workflow again, without these rules.

**Two trials** are in the list of "Run workflow", on the Actions page. "A broken map at the test address" must stop at
`try`. "A failed check of sensisat.org" puts a good version live, also while the switch is off, then says that the check failed, and the
version before must come back. Both runs end red, which alone says nothing: in the first, `try` must be the job that failed.
In the second, the job "Bring back the version before" must be green, and its summary say "Went back". (The second ends green and does nothing if `main` gets a
newer commit meanwhile.) After the first, the test address has the broken map until the next run.
A repeated release that meets a trial stops and says so. A trial that changes sensisat.org brings the version before back by itself, so do not
go back by hand meanwhile, unless the job says that this release's own version is live: that one failed its check, and nobody takes it away.
When the trial has ended, start "Run workflow" on `main`.
Start a trial again with "Run workflow", never with "Re-run": a repeated run can find the test address in use, and then it stops. "Re-run
failed jobs" of the first trial also ends red at `try` when the test address has another build by then, which proves nothing.

### The version of the data
<!-- figures: sensisat/data_version.py; scripts/publish.py; scripts/upload_r2.py; measured:the copy of version 2026-12-25 as publish.keep_version writes it, and the seven map files, 2026-12-26; list-price:the 10 GB that R2 stores for free, docs/design/scaling.md §6; measured:HEAD requests against data.sensisat.org, 2026-12-26; external:Cloudflare, "Gradual rollouts" of static assets, read 2026-12-26 @ 2026-12-26 -->

A paper has to be able to say which data it used, and its reader to get the same files later (issue #74).

**The name is a day: `2026-12-25`.** It is the day the data was made. It changes when a published map
file, `layers.json` or `seam.json` does, and not when only a page or the wording of the catalogue does. A
second version of one day is `2026-12-25-2`. `layers.json` also holds a few sentences, the caveats of the
layers. Another wording there gives a new name too, although no number changed: a paper cites the file,
and it is another file.

**Nobody has to remember it.** `statistics/version.json` holds the name, and a SHA-256 digest (a
fingerprint of the bytes) of each file it stands for. `build.py` compares them at its end, and gives
data that is different the name of the day. Building the same data again keeps the name, because the same
sources give the same bytes. The name goes from there into the citation on the page in both languages,
`CITATION.cff` (what GitHub shows under "Cite this repository"), the STAC catalogue, and `index.json`. The map
shows the one in `index.json`, so it is always the name of the numbers on screen.

| what goes wrong | what stops it |
|---|---|
| the statistics or the name of a map file changed, and the version did not | `tests/test_data_version.py`, on every pull request |
| a map file changed, and the version did not | the same test and `publish.py`, where the map files are |
| the catalogue says another version, because it is not in git | the same two |
| other data under a name that is already online | `upload_r2.py`, which asks the server when its own record does not know |
| other numbers or dates in the index or the catalogue from the same statistics, because the code works them out in another way | the same |
| another map under the name of one that is online | the same |

To give a name by hand: `python scripts/build.py --catalog-only --data-version 2026-12-25-2`.

**Old versions stay online.** The map files do by themselves, since a changed one has a new name. The
index, the catalogue and the statistics are replaced by each release, so `publish.py` puts a copy of them
in `versions/<name>/`, with links to the map files of that version. **Once a version is online, its folder
never changes**, not even in the wording of the catalogue: `upload_r2.py` leaves it as it was first sent. Its
`version.json` is sent after the other files of the folder, and closes it. While a version is being sent, some
of its addresses answer already: **`version.json` in the folder is the sign that the version is complete.** An
upload that stopped before that has published no version, and the next one replaces what it left. The copy is 69 files and 0.43 MiB. A
version in which all seven maps are new takes about 50 MB with them, and the 10 GB that R2 stores for free
hold 200 of those (10,000 / 50). `prune_r2.py` refuses to delete any of it: of the
map files, whatever their names, only the old ones of a single island can go.

**What a browser keeps.** `upload_r2.py` sends each file with a rule. A map file may be kept for a year. For
everything else the browser asks at every visit whether it has changed. Without a rule each browser
chose a time of its own, so a visitor could see the numbers of the release before. The rule
arrives with a file when the file is next sent. The maps that were online before the rule do not have it,
and it is not worth sending them all again with `--force`: browsers keep those for 4 hours, which
Cloudflare says by itself, and the next version of a map brings the rule. Cloudflare's own copies are no problem here: it keeps
none of the JSON files (`cf-cache-status: DYNAMIC`).

**The script keeps its plain name, `app.bundle.js`.** For some seconds after a release, one of
Cloudflare's servers can still have the pages of the release before. The new page then gets the old
script, which happened on 2026-12-26 and was over at the next reload. With a name that changes at each
release, such a server would not have the file at all, and the map would not start: Cloudflare's
documentation describes that failure. So a new script must work with the old page, and an old one
with the new page, as the browser tests check for the page.

### Going back to the release before
<!-- figures: scripts/upload_r2.py; tests/test_data_version.py @ 2026-12-26 -->

**First stop what GitHub makes**, or the next merge brings the wrong pages back: on the
[Actions page](https://github.com/LucaLovagnini/sensi-sat/actions/workflows/release.yml), "…", "Disable workflow", then cancel the runs of
"release" that have not ended. Enable it again when the revert (below) is merged, and start it by hand with "Run workflow".
It has gone back by itself only if the job "Bring back the version before" is green **and** the summary of the run
says "Went back: sensisat.org has version … again". GitHub lists that job in every run, also when it was skipped or failed.
If it failed, do not use "Re-run all jobs": the wrong version is live, and that run refuses to go on. Go back by hand: the summary has the command. A new "Run workflow" on a commit that is live
already ends green and changes nothing, so it does not say that the site is right.

**Then the pages.** Each one brings the data of its version with it, so for a visitor of the map this is all:

```bash
npx wrangler deployments list            # what was live, and when
npx wrangler rollback <version id>       # the version that was live before
```

Always give the version id, and read the list first: after a way back, the one before is the wrong one.

**Last the files at the top** (`index.json`, the catalogue, the statistics), only if the release brought new
data. People use them directly, and pages from before 31 December 2026 read that `index.json`.
`upload_r2.py` keeps what it has put online in `releases/`, one folder for each upload, named after the
moment. The map files are not in it, because they are still on the server. A folder says what the data server
got, not that the pages with it went live: those go online by themselves, after the merge. If only the wording of the catalogue
had changed, `versions/` in the folder has the new words, and online it keeps the first ones. Sending the folder
again does not change those.

```bash
ls releases                                 # the last one that holds the data that is wanted
# only small files are sent, and index.json last
mv dist dist-withdrawn && cp -Rp releases/<that one> dist && python scripts/upload_r2.py --allow-index
```

Do not deploy `dist/site/` of such a folder: `releases/` knows nothing of pages that went online alone, so its
pages can be older than those that were live. If the upload fails, repeat only
`python scripts/upload_r2.py --allow-index`: the whole command would stop at `mv`.

If the upload of the release stopped halfway, these steps are right too: the record says which files are
in doubt, and they are sent. That release is not in `releases/`, and the last folder is
the wanted one.

- **Do not run `publish.py` in between.** It makes `dist/` again from the data that is being withdrawn.
- **Do not put back an old `.r2-manifest.json`.** It is the record of what the server holds, and with an old one
  the upload finds nothing to send.
- **Only the main checkout makes releases, and goes back.** Each copy of the repository, a worktree too, has its
  own `releases/` and its own record, and cannot see what another has sent but for `index.json`. In another copy the upload is refused, and names the
  data version that is online. If the right copy is gone, `releases/` here ends with the last release made
  here: use that folder, if it is the wanted one, with `--allow-index --force`, which replaces what is online.
- The withdrawn version stays under `versions/`, because someone may have cited it.

Then revert the pull request. Until that is merged, do not publish from `main`, and leave the workflow disabled. The data in
`data/processed` is still the withdrawn one: build the old one again, or put back a copy. **Copy
`data/processed` before a build that changes the data**, because a source can disappear (issue #58).

A test makes two releases and goes back, on a server that is a dictionary
(`test_the_way_back_puts_the_release_before_online_and_sends_no_map`).

### Where the files are

**Two trees, because they go to two hosts.** `dist/site/` is the shell — 7 files,
0.88 MiB when measured on 2026-09-24 — on Workers Assets, where requests to static assets are free and
unlimited. `dist/data/` is the published layers, served from R2 (§5 carries the current total). They are
split because the rasters need a host that implements `Range` and the assets platform
does not, and because Workers Assets offers no way to exclude a directory from upload
(`.assetsignore` was tried on 2026-09-24 and is not honoured — it uploads the ignore
file too). The repository is not the website: scripts, docs, raw downloads and
notebooks reach neither.

`dist/site/_headers` (from `viewer/_headers`) carries a Content Security Policy and
three hardening headers, applied to every response at no cost. **Its `connect-src`
must name the R2 origin.** Without it the browser blocks every raster fetch and the
map stays empty — with no network error any test would catch.

### What a shared link shows

Social networks and chat programs read a page's `<head>` and draw a card from it: a
title, a sentence and a picture. Three things about ours are easy to undo by accident.

- **The canonical address of the data page has no `.html`.** (Canonical: the one
  address a page asks to be known by, when several lead to it.) The host redirects
  `/about-the-data.html` to `/about-the-data` and `/index.html` to `/`, and
  `www.sensisat.org` answers with the same pages, so every page names the short
  `sensisat.org` form.
- **The picture is drawn from full-resolution pixels, never from the zoomed-out copies
  inside the file** (`scripts/social_image.py`). Those keep a lone building visible by
  colouring the whole coarse cell, which is right on a map and an exaggeration in a
  still picture.
- **Neither the picture nor the head may state a figure**, except the cadastre's access
  date in the picture's credit, which its licence asks for. The figure gate reads text
  between tags; it sees neither pixels nor attributes. The date is generated, and
  `tests/test_publish.py` fails when the picture was drawn with an older one.

A new file for any page must also be added to `VIEWER_FILES` in `scripts/publish.py`,
or it works here and is missing on the site; `tests/test_publish.py` compares the two.

### The thing that nearly stopped this working

**Cloudflare's Workers Assets platform ignores the `Range` header.** Measured on
the live site: 5 consecutive requests for the first kilobyte of a 1.5 MB COG
all came back `200` with the whole file. Since a Cloud-Optimized GeoTIFF is
*defined* by being read in slices, and geotiff.js fails outright rather than
degrading, every data layer silently failed to render while the page itself looked
fine.

Neither obvious escape worked: classic Pages, which supported ranges, can no
longer be created for a new project, and R2 has to be enabled in the dashboard
first.

The first fix was `worker/index.js` — a Worker in front of the asset store doing the
slicing the platform does not, setting immutable cache headers on rasters while it
was there (guardrail G4). It needed `"run_worker_first"` in `wrangler.jsonc`, without
which a request matching a static asset is served straight from the asset store and
the Worker never runs — which is why the first deployment of it changed nothing at
all. It was verified on the live site for normal, suffix and mid-file ranges, and it
served the site from 2026-09-20 to 2026-09-24.

**It was always a workaround, and the measurement says why.** The Worker could not
ask the asset store for a byte range — that is precisely the thing that does not
work — so it had to pull each whole object into memory to return a few kilobytes of
it. Measured 2026-09-23 with `wrangler tail` and the Workers dashboard, that costs
**≈1.27 ms of CPU per MiB buffered** (a memcpy rate), so the Workers Free limit of
**10 ms** per request is crossed at about **8.5 MiB**. The published per-island
layers peak at 4.22 MiB, roughly **4.6 ms**, so the live site was never near the
limit — but the ceiling was real, and it was low enough to block a larger layer.

**Removed 2026-09-24.** R2 honours ranges at the storage layer, so the shim has no
reason to exist. `worker/index.js` is deleted and `wrangler.jsonc` carries no
`main`, no `binding` and no `run_worker_first`: the deployment has **no script at
all**. Cloudflare's API states it plainly — a tail request returns *"Cannot tail a
Worker which only has assets"* `[code: 100311]`. There is no CPU limit to exceed
because there is no execution. The pre-flight against R2 was run first, on a
throwaway bucket, for normal, suffix and unsatisfiable ranges, comparing returned
bytes against the local file; `docs/design/scaling.md` §6 records it and the four
traps it found.

### What a visit actually costs, measured in production

| | |
|---|---|
| requests to origin | **6** (was ~70 before the runtime index) |
| COG bytes read for Gran Canaria's buildings | **64.3 KiB** of a 1.5 MB file |
| JS bundle | 850 KB, 292 KB gzipped, cached forever after first visit |

That is the architecture working as designed: the file is big, the read is small,
and moving the time slider fetches nothing at all.

## 8. The Spanish texts

The site is written in English and translated by hand into Spanish (issue #80). A
translation goes wrong in silence: someone corrects an English sentence, and the Spanish
goes on saying what the English said before, on a site people quote numbers from. So each
Spanish text carries the English it was translated from, in a comment above it, and a
check compares the two on every pull request. While it fails, `scripts/publish.py` does
not assemble the site. How it works is explained in `sensisat/translation.py`.

| English | Spanish |
|---|---|
| `viewer/index.html` | `viewer/es/index.html` |
| `viewer/about-the-data.html` | `viewer/es/about-the-data.html` |
| `viewer/text.en.js`, the map's words | `viewer/text.es.js` |

`viewer/how-it-works.html`, the page for software engineers, is in English only. It is listed
in `ENGLISH_ONLY` in `sensisat/translation.py`, and a page that is in neither list fails the
tests.

The words come from [the glossary](spanish-glossary.md), which was settled first: which Spanish
word stands for each term, and which words have a legal meaning in the cadastre or in the
planning law and must be avoided. Use its word every time.

A Spanish text looks like this. The comment is written by the tool, never by hand:

```html
<!-- en <stamp> <stamp>: Never compare an extent figure with a surface figure. -->
<p>Nunca compare una cifra de extensión con una de superficie.</p>
```

A stamp is a short code computed from a text, so it changes when the text does. The first
one is of the English and the second one of the Spanish.

**The two languages on the site.** The map is at `/es/` and the page at `/es/about-the-data`;
the English addresses did not change. Each page links to itself in the other language, and
nothing redirects or is remembered. On a small screen the map's link is in the corner of the
map, because the panel has no line to spare. Things that follow the language of the page:

- **the words and the numbers**, from `<html lang>` (`viewer/text.js`, `viewer/number.js`). A
  period has a dash in English and a hyphen in Spanish;
- **the picture of a shared link**, because it has words in it: `scripts/social_image.py` draws
  one per language;
- **where the map looks for its data on a developer's machine**: from the place of the script,
  not of the page, because the Spanish page is one folder deeper.

Spanish needs more words, and the panel has the same size in both languages: the browser test asks
for the same blocks in sight in both. When a Spanish text pushes one out, shorten the text.

**What is still in English for a Spanish reader:** `how-it-works.html`, the form that reports an
error, the repository, the third-party notices and the credits of the basemaps. The links on the
Spanish page about the data say so. The menu of the form has the English names of the layers.

### Starting the Spanish

```bash
python scripts/translation.py create       # the English files, each text under its comment
# translate the text under each comment, in the three files
python scripts/sync_docs.py                # writes the generated figures the Spanish way
python scripts/translation.py accept es/about-the-data.html    # and each of the others
python scripts/translation.py --check
```

`create` already sets the addresses, which are one folder deeper, and the typed numbers of
the pages. Until a text is translated the check calls it "never translated". For
`text.es.js`, also import it in `viewer/text.js` and add it to the list there. All this was
done on 2026-12-25; it is here for the next page.

### When the English changes

1. The check fails and names the text: its number, its line and which words changed.
2. Change the Spanish under the comment. Leave the comment alone.
3. Run `python scripts/translation.py accept es/about-the-data.html <number>`. For the map's
   words the text is named by its path, such as `layers.loss-events.note`.

If the English change means nothing in Spanish, such as a spelling mistake, `accept`
refuses, because the Spanish is still the old one. Say it is right as it is with
`--no-change-needed`.

A new paragraph is written in both pages, the Spanish one without a comment, and then
accepted with `--no-change-needed`: `accept` writes the comment.

### When only the Spanish changes

Edit it, on GitHub if you like. Nothing has to be run. The next time someone has the
repository at hand, `accept` with the file and no text records the new wording. That
matters: `accept` recognises a forgotten translation by the Spanish being the same as
when it was last recorded.

### What a Spanish text may and may not do

- **Numbers** have a comma for decimals and a space for thousands (four digits have none).
  A point in a number is an error, and so is a number, unit, sign or year that differs
  from the English. A range has a hyphen, 1987-1999, where English has a dash. A date can
  stay as it is or be written out ("de septiembre de").
- **Generated figures** use the same code as the English page, and `sync_docs.py` writes the
  Spanish notation. Where the code writes a sentence, its function in `sensisat/facts.py`
  needs a Spanish version, asked for with `language="es"`; that is the one difference
  allowed. That version writes its numbers with `figures.spanish_notation`. In `text.es.js` the figures come from `FACTS_ES`.
- **Order.** Numbers, generated figures and tags come in the same order as in English. If
  Spanish needs another one, accept the text with `--order`. It is kept until the order is
  the English one again.
- **Shorter than the English.** With fewer sentences and clearly fewer words, the check asks
  whether something is missing. If nothing is, accept the text with `--short`. When the
  English changes it has to be said again.
- **The same in both languages**, such as a name: accept the text with `--same`.
- **English inside a Spanish text**, such as the title of a paper, goes in
  `<span lang="en">`, which also makes a screen reader say it in English. It is the one
  tag a Spanish text may add. Some of the map's texts are shown as plain text, where no
  tag works; the check names them.
- **"Un tercio", "tres de cada diez", "cinco veces"** need their digits beside them, as in
  English.
- **Plurals in the map's texts.** Print the value once, outside the choice between words:
  `${count} ${count === 1 ? 'isla' : 'islas'}`. With the value inside both branches the
  check counts it twice and refuses it. A value joined with `+` is refused too.
- **The structure** is the same, tag by tag. A text beside other elements, or an attribute the
  check does not know, is an error that says what to do.

What the check cannot see is listed in `docs/design/figure-provenance.md` §7. Above all, it
does not read Spanish: that a sentence says what the English says is judged by the person
who reviews the pull request.

## 9. On a phone, and the test in a real browser
<!-- figures: viewer/style.css; measured:the panel in Chromium at 390 × 844, 1280 × 800 and 1920 × 1080, before and after the change, 2026-12-25 (issue #84); measured:the panel in Chromium at 1366 × 650, 1536 × 730, 1133 × 744 and 1280 × 800, in both languages and at every year of the slider, with the usual letters, 2026-12-26 @ 2026-12-26 -->

On a phone the panel used to open on the basemap buttons, the layer menu and a long note. The
slider, the number and the legend came after them, so nobody saw them without scrolling. On a
small screen the order is now: layer, year, number, the warning about the year if there is one,
legend, the warning about a zoomed-out picture, chart, the other notes, the button that copies the link
(§11), basemap, links. A small
screen is one up to 760 px wide or 500 px high, so a phone on its side counts too. A larger
screen keeps the old order, with three changes:

- the number comes directly under the slider, before every warning and the legend, as on a phone.
  Above it, the warnings pushed it below the edge of a laptop's panel in "Added since", and moved
  it each time one of them came or went;
- the note about the change of method comes after the legend. It has five lines, and before the
  legend it pushed it below the edge at 1536 × 730;
- on a screen lower than 800 px, the note about "Added since" comes after both. Above the slider,
  it pushed the warning about rounded years, which is about the number, below the edge at
  1366 × 650.

- **The map keeps 40 % of an upright screen** and the panel takes 60 %, or 360 px if that is
  more: a short phone needs that much to show the number. The panel never takes more than 75 %,
  so that a page enlarged to twice its size still has a map.
- **The layer's note is folded** behind a button that says it holds the layer's limits, on every
  screen lower than 1080 px. On a laptop, 1280 × 800, the number was 144 px below the edge of
  the panel, and now it is in sight, in "Added since" too, down to 1366 × 650. From 1080 px of
  height up the note is open and there is no button, except where the screen is up to 760 px wide.
- **What can still need a scroll on a low laptop**, with the usual letters: at 1366 × 650 the end
  of the legend, on "Buildings, dated" once the warning about rounded years has its room (§4), and the note about "Added
  since". At 1536 × 730 and on a tablet of 1133 × 744 the legend is in sight at every year, and
  that note can be below the edge.
- **The button is hidden until `app.js` can answer it.** Without the script, the note and the
  link in it are simply there.
- **The warning about rounded years has no room as the map opens** (§4). With its empty lines from the
  start, the legend would be out of sight at 360 × 640, and the curve at 1280 × 800.
- **Warnings that depend on the year or the zoom are never folded.** When there is more below,
  the bottom edge of the panel is lighter on a small screen, because phones show no scroll bar.
- **With forced colours** (high contrast, where the system replaces the colours of the page) the
  slider and the menu are the browser's own. Ours are made of backgrounds, which are taken away.
- **Everything you press is at least 44 px high**, on small screens and on any screen that can
  be touched. A laptop with a mouse too has them only from 800 px of height up.
- **`order` in `style.css` moves the picture, not the Tab key or a screen reader.** So
  `arrangePanel` in `app.js` puts the blocks in the same order. It asks `style.css` whether
  the screen is small or low (`--small-screen`, `--low-screen`), so the sizes are written in one place.
- **The chart (§10) comes after the legend and the warning about a zoomed-out picture.** What the
  map can make a reader believe matters more than the chart: the browser test asks for the whole
  warning in sight as the map opens. At 1280 × 800 the curve is in sight too. On a phone it is
  one scroll away.

On "About the data", Tables 1, 2 and 3 become blocks, one per row, up to 640 px. Their tags carry
`role` attributes that repeat what the tags already say: a table that is drawn as something else
stops being a table for some screen readers. Table 3, which compares the datasets (class
`compare`), has nine columns, and a value such as "yes" says nothing without its column. So each
of its cells begins with the name of the column (`.label`), which only a phone shows. Whoever
changes a header of Table 3 changes the labels too; the browser test compares them. Between 641
and about 950 px the table scrolls sideways in its box.

**The test.** `viewer/browser/` opens the real pages in Chromium with Playwright, a library that
drives a browser:

```bash
cd viewer
npx playwright-core install --only-shell chromium     # once, and after a Playwright update
npm run test:browser
```

It checks what no test of the source can: that the slider and the number are in sight on every
layer, that nothing runs off the side, that another year or layer changes the number to the
published one, and that everything is large enough for a finger. On every page it also fails for
an error in the console, and for a request to another machine: IGN's requests are
answered with a grey picture, and the browser cannot look up any other name. The pages come with
the same Content Security Policy as on the site. The rasters are invented (`site.mjs`), and the
statistics are the published ones.

It is not part of `npm test`, so `pytest` and the publishing scripts do not need a browser. In CI
it is a step of the `tests` job. A missing browser fails it, and so does a skipped test or fewer
tests than `run.mjs` records. In Chromium it also writes down which code of the bundle the
pages in English on a screen of 1280 × 800 ran (`viewer/browser/coverage.mjs`; every page would
take too long), and `npm run coverage` turns that into lines of `app.js` and
the other modules and adds the lines that `npm test` ran. The bundle under test is the one the site
ships, byte for byte: its source map is a file of its own, which is not published. The figure counts
a line as covered when a page or a test ran it, whether or not a test looked at the result.

The clone must have the whole history of git: the test of a release,
when a visitor can get the new script with the old page, takes that page from its commit.

The tests of the map run twice, in English and in Spanish, because Spanish needs more room.

CI runs Chromium only. To run the same tests in the engines of Safari and Firefox, by hand:

```bash
npx playwright-core install webkit firefox
SENSISAT_BROWSER=webkit npm run test:browser
SENSISAT_BROWSER=firefox npm run test:browser
```

In Safari's engine they press Option and Tab together. Safari's Tab key alone goes only to fields
and menus, unless the visitor has changed that in the settings.

The letters are the system's own, and those of Linux and of many phones are wider than a Mac's:
more lines, less room. So the phone tests run a second time with wide letters (`wide` in
`site.mjs`), and there must be room to spare: two lines under the
warning about the picture on a phone, and one under the curve on a desktop. Before that only CI saw
such letters.

### When a file does not come, or the browser cannot draw
<!-- figures: viewer/app.js; measured:the built map against a server on this machine, with Chrome's network emulation and with a server that never answers the first request, 2026-12-26 (issue #65) @ 2026-12-26 -->

Until issue #65 a file that failed left "loading raster…" on screen for ever. OpenLayers reports
such a file only in the *state* of its source: there is no `error` event, and `getView()` never
settles. `viewer/watch.js` watches the state, and every piece of the picture too.

| what happens | what the map says | button |
|---|---|---|
| the file cannot be opened | the layer could not be loaded | yes |
| a piece of the picture fails later | part of the layer is missing, and a place that looks empty may not be | yes |
| nothing at all arrives for 15 s | it is slow, never that it failed; the message goes when the file arrives | yes |
| `index.json` and the catalogue both fail | the data could not be loaded | yes |
| no WebGL (the feature that draws with the graphics card) | the layers cannot be drawn, the numbers still work | no |
| the browser takes WebGL away from the running page, and it is not back after 3 s | it has stopped drawing the layers | yes |
| a square of the background does not come, and is missing from the view | part of the background is missing, and the layer is not affected | yes |

- **Why 15 s.** A file opens with one request of 64 KiB. At 400 kbit/s, with 2 s before each
  answer, the first layer was open 3.3 s after `index.json` was read. The wait starts again each
  time something arrives. A step of the GHSL slider is a new source of the same layer, so the
  message and the time go on: with Play they would start again at every step. Only the pieces of the
  year on screen count, so one of the year before that never comes says nothing. The list of the
  layers (`index.json`) is different: there the message comes 15 s after the start, whatever has
  arrived.
- **What is not needed any more is stopped, not only forgotten** (`beginReading` in `viewer/app.js`).
  Chrome lets no second request for an address through while the first one is filling its cache: with
  a first request that was never answered, the second waited 20 s. Stopping the first frees the
  place at once (2 ms). OpenLayers, too, does not ask for a piece while an older source is waiting
  for the same one. With either, "Try again" did nothing. Some of the browser tests therefore run
  without interception (`cached` in `site.mjs`), because Playwright's switches the cache off.
- **The years of the GHSL layer are not stopped when the slider goes on.** What they bring stays in the
  browser's cache, so Play has something to draw the next time round. So each file that is opened has a
  name of its own for OpenLayers: a year left before it came, and chosen again, is asked for again. They
  cannot take the place of the year on the map: 1024 pieces can be on their way at once here, and not
  OpenLayers' own 16 (§12). If it ever could not ask for its pieces, that is said as slow too, and trying
  again stops them all.
- **A request that we stop ends without a word** (`STOPPED` in `viewer/app.js`). geotiff.js listens to some of its
  requests a moment after it has sent them, and one that is stopped in between was reported as an error that nobody caught.
  Every stop carries one object of ours, and only what ends with that very object is left out. A real error is still reported.
- **Trying again does not move the map.** A view opened from a link (§11) is there before any file is,
  and is still there when the file comes at last. What was drawn stays until the new picture is
  complete, so trying without a connection takes nothing away.
- **The message stands over the map on a large screen, and at the top of the panel on a small
  one**, where the map has no room beside its buttons and credits. It is a live region (an element
  whose changes a screen reader reads out), so it is in the page, empty, from the start.
- **A browser can say that it has WebGL and not draw with it.** Then OpenLayers draws no frame with the
  layer, and nobody would hear of it. So 3 s after a layer opens the map asks for one frame. If that fails,
  the layer is taken off, so that the number and the address still follow the map, and the map says that
  the browser has stopped drawing.
- **Only a canvas in use can be lost.** OpenLayers gives up the WebGL of a layer that is replaced,
  and in a tab out of sight its canvas stays in the page. Such canvases are marked. The message goes
  as soon as the map is drawn again. If WebGL is refused, the button stays, and each new layer asks
  for it again.
- **A count that fails** still shows the sum of the islands in view, as before. The file it failed
  to read is now opened again at the next move of the map.

`viewer/browser/failures.browser.js` tests all of this by blocking files or holding them back.

`viewer/browser/label.browser.js` is not about the map. It tests `viewer/label.html`, the tool with
which a person judges photographs for the accuracy figures, and the review sheets. Neither is
published. How to use the tool: `docs/validation.md` §12.

What the tests do not see: a real finger, a real screen reader, and the browser's own bars, which
take part of a phone's screen.

## 10. The chart of the area on screen
<!-- figures: viewer/growth.js; data/processed/statistics/layers.json; measured:new footprint per year on all the islands, read from the published statistics on 2026-12-25 (issue #83); measured:the curve and the panel in Chromium at 1440 × 900 with wide letters, 2026-12-25 (issue #80); measured:the lines of every layer's caption in Chromium, on panels of 1280, 844, 390, 360, 320 and 195 px screens, in both languages, with usual and wide letters, 2026-12-26; measured:the legend in Chromium at 844 × 340, 844 × 390 and 320 × 568, on every layer, 2026-12-26 @ 2026-12-26 -->

"Buildings, dated" has a small chart under its number: a curve of the footprint by year, with the
chosen year marked, and the year after which half of it was built. One press opens the new
footprint per decade, and what the chart cannot show.

**It counts nothing itself.** It is drawn from `extent_by_year`, the same series the number is
read from: counted in the view when zoomed in, added up over whole islands when zoomed out, and
its title says which, as the number's caption does. Both read it with one function, `totalAt` in
`count.js`. So the dot on the curve is the number: its height in "State at year", and what is
left from it to the end of the curve in "Added since". `growth.test.js` checks this for every
year of every island, and the browser test on the page.

**Up to 1980 the curve is a band.** The register rounded many old years (`data-evaluation.md`
§10). On all the islands together, 1959 adds 0.24 km², 1960 adds 3.96 and 1961 adds 0.28. Drawn
year by year, that is a building boom in 1960, and others in 1950 and 1970, that never happened.
Three forms were possible:

| form | why, or why not |
|---|---|
| a step for each round year | shows booms that are only rounding |
| straight lines from one round year to the next | no booms, but in 1955 the dot would be off the line |
| **a band between two such lines** | no booms, and every yearly total is inside it |

A building registered as 1960 may be somewhat older or younger. So the lower edge of the band
joins the totals just before each round year, and the upper edge the totals just after it. The
band is thicker where more years were rounded: on La Gomera it is easy to see. 1900 stands for
"1900 or earlier", so the curve starts at that total and not at zero. The weaker rounding of 1990
and 2000 is left in the line.

**A decade is 1951 to 1960, not 1950 to 1959.** Its bar is then the number of 1960 less the
number of 1950, which a reader can check with the slider, and "1900 or earlier" is in no decade.
A rounded year can still put a building in the decade beside its own, so those bars are pale with
an outline, and the text calls them approximate.

**Every amount in the table has the same decimals**, so that the points line up: two, or three
when the area in view holds less than 1 km². The number above has two at most, and keeps them.

**"Half" is said only when it is true**, and only of the area with a year: in some places many
outlines have none, and how much they cover is said beside the table. The year is the first one by which half of the area
stood. If one year holds so much that less than 45 % came after it, the sentence gives the share
built by that year instead.

**During a release** a visitor can have the new data with the old page, or the reverse. If the data
then ends in a later year than the page knows, "Added since" counts to that year, while the chart
ends where the slider does, until the page is loaded again.

**What moves when the map does.** The slider, the number and the legend never do. The chart moves
only when a warning comes or goes above it: the one about a zoomed-out picture, or, in "Added
since", the one about recent buildings, from 2014 to 2023. It also moves down once, the first time that the warning about
rounded years needs its room (§4), and then stays there. The warnings matter more. It has a fixed height,
and on every layer, with a chart or without, the number's caption keeps room for the most lines it
needs: three, or four in Spanish on "Zonas construidas, 2016 →" and the GHSL layer. On a screen up
to 350 px wide or 500 px high only this layer keeps room, four lines, for its chart. With no building in view there is no chart.

Four cases are left, where the names of three islands take more lines and what follows moves by
them. In each, keeping the lines would cost more:

- in English, on a desktop with wide letters, "Added since" on "Buildings, dated": the years of the
  curve would go below the edge at 1440 x 900, on every computer;
- in Spanish, on a phone lower than 700 px, the GHSL layer, and with wide letters the other of
  the two: the GHSL legend would go out of sight at 360 × 640;
- on a screen up to 350 px wide or 500 px high, every layer but "Buildings, dated": the four lines
  would push colours of the legend out of sight at 320 × 568, and at 844 × 340, which is a phone
  on its side with the bars of its browser on show;
- a page enlarged to twice its size, 195 px wide, where a caption can take seven lines.

**For everyone.** The bars are in a real table, with every amount beside its bar, and the curve
has a sentence that says its values. Pale and solid bars differ by their outline, not by colour
alone. With forced colours, everything is drawn in the system's own.

**No library.** The curve is five SVG paths, and `growth.js` is about 70 lines of code, tested
without a browser. Compressed, the bundle grew by 1.6 KB, chart and texts together.

### The other layers have no chart

- **The two settlement layers must never be joined into one curve.** The method changes in 2016,
  and both start from the same places. *To 2015* could have a curve of its own only if it showed
  how much has no year, and that the jumps of 1994 and 2000 on Fuerteventura and Lanzarote are
  late detection. *From 2016* could have one of what was added after its first date, because that
  date holds everything already standing.
- **GHSL** could have one, with its estimated years marked. Its growth after 2010 contradicts the
  register, and a curve would make that the first thing one sees. It would be of whole islands
  only.
- **Built-up gained and lost** has two periods that were mapped separately. The number already
  gives both amounts, and two bars side by side would invite the comparison the legend warns
  against.
- **Greenhouses** and **sealed surface** have one date each, so there is nothing to draw.

### Touching the chart chooses the year
<!-- figures: viewer/app.js; viewer/style.css; measured:the place of the chart at 1950, 1955 and 1995 on panels of 1366, 1280, 1440, 390, 360, 844 and 320 px screens, in both languages, with usual and wide letters, in Chromium, 2026-12-26 (issue #105) @ 2026-12-26 -->

A click or a touch on the chart chooses the nearest year, and dragging along it moves the year, in both
views (issue #105). It moves the slider and lets the slider do the rest (`slideTo` in `app.js`), so there is
one way to change the year, and the map, the number and the address follow as they always did.

- **A mouse chooses when its button goes down.** Before that, a dashed line and a year under the chart
  say which year a click would choose. It takes the place of a year of the axis that it would touch.
- **A finger chooses with a tap, or from when it has moved 8 px sideways.** Until then it may be
  about to scroll the panel, and a scroll must not change the year. The browser says what a tap is, with a
  `click`: a touch that only stops a panel that is still gliding is none. Up and down is left to the browser
  (`touch-action: pan-y`), and so are two fingers, which enlarge the page, also when only one is on the chart. The year stays written under the
  chart after a touch, because on a phone the large one is then above the edge of the panel.
- **There are 54 px to touch**, the height of the chart, so nothing had to grow. On the two sides the place
  that answers is 14 px wider than the picture, or the first and the last year would be hard to touch. In
  Safari on a Mac the scroll bar can take that room on the right after a scroll.
- **The chart stays under the finger, as far as the panel can scroll.** A warning that comes or goes above it would push it away by up
  to 113 px, twice its own height, and the next touch would land on something else. The panel is scrolled by
  as much. It cannot be where the panel is at its top and a warning goes, or on a screen so high that
  nothing scrolls. Then the chart moves once, by up to 113 px, and the next press is somewhere else.
- **Play goes on from the year that is chosen**, as it does after the slider. While the chart is held the years wait,
  so that they do not run away from under a finger that is still. Let go on a round year, it waits there
  the whole 1.5 s.
- **For the keyboard and for a screen reader the chart is still a picture.** The slider beside the year is
  their control, and a second one for the same thing would be one more stop on the way. So the chart takes no focus and
  announces nothing.

What the tests do not see: a real iPhone. In Chromium the finger of the tests is the browser's own and
really scrolls the panel. In the engines of Safari and Firefox the tests send the page what they would send.

## 11. The link to a view
<!-- figures: viewer/link.js; measured:ten views of the published building layer opened again from their address in Chromium, at 1280 × 800 and 390 × 844, 2026-12-26 (issue #67); measured:history.replaceState called until it refused, in WebKit 27.2, 2026-12-26: 100 calls in 10 seconds; measured:the place of the map as it opens at 1280 × 800, on a map of 390 × 338, with the published boxes of the islands, 2026-12-26 @ 2026-12-26 -->

The address follows the map, so that "this town, this layer, this year" can be sent, kept and cited:

```
https://sensisat.org/#layer=buildings-dated&year=1990&lat=28.1235&lon=-15.4363&zoom=13.5&basemap=pnoa
```

| name | what it says | values |
|---|---|---|
| `layer` | the layer | its published id, such as `settlement-era-a` |
| `year` | "State at year" | a year. On `settlement-era-b` a half-year, `2019-01` or `2019-07` |
| `since` | "Added since", instead of `year` | the same |
| `period` | the period of `loss-events` | as the index names it, `2021-2024` |
| `lat`, `lon`, `zoom` | the middle of the map, in degrees, and the zoom as other web maps count it | all three, or none for the whole archipelago |
| `basemap` | the background | `light`, `pnoa`, `pnoaYear`. An old name, `satellite`, opens `pnoa` |

**These names are a promise.** People keep links for years. A name or a value is never given another
meaning, and never refused. If a layer changes its id, `viewer/link.js` goes on reading the old one. If a
background goes, its links open the closest one, without a warning: the number is the same on every
background. The kept links in `viewer/link.test.js` must open for ever; new forms are added to the list,
and no link in it is changed or taken out. Names were chosen over one letter each because a citation is read by people
too, and ids over the words on the buttons because those change and are translated.

**After a "#", not after a "?".** What follows a "#" stays in the browser. So the server sends one page
for every view: nothing to keep in a cache per view, no redirect that could drop it, one copy in a web
archive serves every link, and nobody's place on the map is in a log of ours. The provider of the background
does see which squares it is asked for, also when it is a link that chooses the place and the background. For the same reason the canonical
address and the `hreflang` links (which tell a search engine that the page exists in another language) are right as they are. The price is
that another link opened in the same tab does not load the page again, so the map listens for it, and stops the years if they are playing. A
link to another year or place of the layer on the map keeps its picture and reads the file only for ground
that was not on screen before. The GHSL layer does read it for another year, because each of its years is a part of the file. If anything is wrong with that picture, the link does what "Try again" does. And a
program that keeps the canonical address of a page, instead of the one in the bar, keeps the map without
the view. The button gives the right one.

**The year is always written, also when it is the one the map opens on.** That one is the newest year, and
it moves with the data. A link that left it out would show another number after the next update. So a link
is whole, or there is none: the map as it opens has a clean address, and the button gives the whole link
there too.

**No place means the whole archipelago**, which each screen fits to its own size. With the place of a
laptop 1280 px wide, a phone would show two of the eight.

**The place is as exact as one pixel of the screen**: 2 or 3 decimals of a degree with the archipelago in view
(about 1 km, or 100 m), 4 or 5 in a town (about 10 m, or 1 m), 6 at the closest zoom. More would claim a detail that nobody saw.
But rounding moves the edge of the view, and with it the number. So the number is always counted over the
place as the link gives it (`extentOnScreen`), before anybody copies one. On a screen of the same size the
link then gives the same number, by construction and not by luck. Ten views of the published
layer agreed in every year.

**A map dragged round the world goes back to the first round.** The background repeats and the layers do not, so
the same place one round further has the islands and no buildings, and its longitude, 360 degrees away, cannot be read from a link.

**What a link does not carry.** The size of the screen, because it cannot be given to another one. The
other mode's year, which is not on screen. Whether the note or the decades are open. How far the
squares are faded (§4).

**A wrong link opens a map that works, and says so.** A year outside the layer goes to the nearest one.
Anything else that cannot be read is left out: a place that is not on the Earth, or a layer that does not
exist, and then its year too, because on another layer it would give a number nobody asked for. A line at
the top of the panel says that a part of the link could not be read, until the visitor changes something.
It is one line long, because it pushes down the number and the warning about it. A link in which another program wrote `&amp;`, `&#38;`, `&#038;` or
`%26` for "&", or `%3D` for "=", is read as it was, also when a second one did the same with the "&" or the "%" of those. Names we do not know are ignored without a word: a later version may add some. Every value must be one of ours or
a number, so nothing from an address is written into the page.

**The address is replaced, not added to.** The Back button leaves the map, as before, and coming back
opens the view that was left. The first change is written at once and those after it at most twice a
second, and what is still waiting is written when the page is left: twice a second, because Safari refuses
more than 100 changes in 10 seconds, and one pull of the slider can make that many. The link to the other language changes at once.

**The map moves to the whole archipelago once, when it opens without a place.** It used to do it for every
layer, so comparing two layers of one town meant finding the town again. Now another layer is shown where
the map is. The size of the archipelago comes from the index, so the map is in place before the first
raster is open. When the window changes its size, a map that showed all the islands goes on doing so.
What "all the islands" is depends on the size, so it is worked out again at each change, also when the
map is somewhere else: a phone that is turned would otherwise call a view with islands cut off the whole
archipelago.

**The button** is under the chart and says in words what happened, to a screen reader too. Where the browser
does not let a page copy, the link appears in a field, selected. On the site it gives the canonical address,
without `www.` and without what other sites add after a "?". While the years are playing, it stops them.
While the map still glides or zooms, the button ends the movement at once, where it would come to rest: the
place on the way is one that nobody chose. With the wheel or a double click the map zooms around the pointer.
OpenLayers does not say where such a zoom ends, and `app.js` works it out from the last two frames, to less than
a pixel. Pressed in the very moment in which such a zoom begins, it cannot, and the map ends around its middle. The zoom
buttons always zoom around the middle, so a press of one forgets what was worked out for the zoom before. A zoom on a
trackpad follows the fingers and has no end of its own, so the map stays where it is.

For a moment after a move, or a change of the window's size, the number is still that of the ground before. The
button then puts the number of the whole islands of the new place there at once, with their names, so that nobody
takes a link and the number of another place. A browser can answer late whether it copied; if the view has changed
by then, nothing is said, because it would be about the view before.

### What to cite

The same link shows less ground on a phone than on a laptop. So a number that says "in view" belongs to
one size of screen, and the link alone does not give it back on another. A citation of a number names:

1. the layer, and the year or period;
2. the words under the number, which say what area it is of. The number of whole islands is the same on
   every screen, and is the better one to cite;
3. the version of the data ("How to cite" on the public page), because an update changes the numbers behind
   the same link;
4. the link.

"How to cite" says this to the reader, and the button says the part about the screen.

## 12. The background map
<!-- figures: measured:277 squares of Esri's grey map and 217 of IGN's asked for one at a time, the capabilities document of IGN's service, and the opening view in Chromium at 1280 × 800 and 390 × 844, 2026-12-26 (issue #68); measured:the requests open at once in quick panning and in Play against an invented server, 2026-12-26 (issue #68); external:Esri's own page of World Light Gray Base on arcgis.com, read 2026-12-26; measured:one address asked 12 times and the same square under 20 new ones on 2026-12-27, and one square of each of IGN's three services with and without the parameter on 2026-12-31 (issue #122) @ 2026-12-31 -->

The grey map under the layers is IGN's: layer `IGNBase-gris` of the service `ign-base`, under
CC BY 4.0. It was Esri's World Light Gray. Esri's page calls that one deprecated, says that it
retires in December 2029, and puts it under Esri's own licence agreement (issue #68).

- **It is asked for in degrees**, the projection of our view. IGN cuts the same map for several
  projections. Esri's had to be bent by the browser, which blurred it and left thin lines between
  the squares. IGN's calls the grid EPSG:4258; the difference from ours is less than a metre.
- **It stops at zoom 16, as Esri's did, and is stretched beyond.** IGN offers four more levels.
  But most of their squares are drawn when somebody asks: 4 to 7 s each, against 0.2 s for the
  others, and one did not come in 30 s.
- **It is drawn at 65 % over white.** As IGN draws it, its names, its relief and its blue sea
  compete with the layers. Paler, a layer differs from the land under it as much as it did on
  Esri's map, also in a simulation of the two common kinds of colour blindness.
- **Its names are part of the picture**, so a layer covers them in places. The service has no
  map without names. It has a layer of names to draw above ours (`IGNBaseOrto`). Tried in the
  first view and in a city, it was too heavy: it covers the data, brings orange roads close to our
  amber, and leaves the names of the grey map under it.
- **It has one size of square**, 256 pixels, so on a screen of high density the names are a little
  soft. Esri's was the same.
- **Outside Spain** it has coasts, borders and large roads, enough for Africa's coast in the first
  view.
- **The first view loads less**: 40 squares and 92 KiB on a laptop, where Esri's took 55 and
  145 KiB; on a phone 17 and 47 KiB, against 21 and 59.
- **"Satellite" is gone.** It was Esri's World Imagery, under Esri's licence. Close up, in Las Palmas
  and in Tejeda, it was the same photograph as "Aerial", which is IGN's. Zoomed out, "Aerial" is made of
  Sentinel-2 satellite pictures, and its service adds a world picture by NASA for the sea and
  Africa.
- **When squares do not come**, the grey map has white in their place and a photograph has near-black,
  so the layer is still readable, and the map says so in the place of its other messages (§9), where a
  phone shows it too. A message about the layer comes first. OpenLayers does not ask again for a
  square that failed, so the message is there whenever that square is in the view, and only then.
  What is said stays until the new squares have come or failed, so neither Play nor a move of the map
  repeats it.
- **A square that fails is asked for once more, under another address, before anything is said**
  (`loadSquare` in `viewer/app.js`, issue #122). IGN's server answered some exact addresses with an
  error (520) every time, 12 of 12, while the same square with one more parameter came, 20 of 20. So
  the second address has `again=` and some random letters at its end. The parameter means nothing to
  IGN: its three services answered an address with it as they did without it. The page remembers which
  addresses failed, and does not ask for them again until it is closed.
- **A server that is down gets two requests for each square, and no more by itself.** "Try again" asks
  once for each square that failed and is on the screen, at a new address; one that failed elsewhere is
  asked for when the map comes back to it. The squares that came are not asked for again. Going to
  another year of "Aerial by year" and back asks for that photograph anew. One that has left the map
  gets no second request.
- **A photograph never stands under the name of another year.** Each year is a source of its own
  (`changePhotograph` in `viewer/app.js`). With one source for all, OpenLayers drew the squares of the
  year before where those of the new one had failed. The photograph before stays behind the new one
  until its squares come, so that Play does not flash, but it goes at the first failure, and after 1 s
  at the latest.
- **A server that never answers does not hold the layer back.** OpenLayers lets 16 squares be on
  their way at once, over all the layers, and the background can take every place. The limit is
  1024 here (`maxTilesLoading`), and a screen of 3840 × 2160 can ask for some 250. IGN does not get
  more requests for it, only more at once: 48 in quick panning at 2560 px, and 140 in the worst case,
  Play on "Aerial by year" with answers of 3 s. The map gives no message then, because the layer and
  its numbers are right without a background.

# M3 — Accuracy assessment of the building layer
<!-- figures: scripts/m3_score.py; docs/figures/data/m3_labels.json; docs/figures/data/m3_labels_30m.json @ 2026-09-20 -->

<!--[[[cog cog.outl(f.contract()) ]]]-->
**About the numbers in this document.** Figures fall into two kinds.

*Live figures* are generated from the current build — the same `data/processed/statistics/layers.json` that produced the 7 published layers — by `scripts/sync_docs.py`. They cannot be stale: `scripts/build.py` regenerates them, `pytest` checks them, and `scripts/publish.py` refuses to assemble the site while any disagrees.

*Historical measurements* are recorded as they were when they were taken, and are deliberately NOT updated. They are the evidence for a decision — the number that disqualified a dataset, or justified a threshold — and rewriting them to match a later build would destroy the reasoning they exist to support. Where one is reported, its analysis script is named, so it can be re-run and compared rather than trusted.
<!--[[[end]]]-->

**Status: complete, 2026-09-20.** Two runs were made. The **30 m run is the
result**; the 10 m run that preceded it is kept in §9 because its failure is the
most transferable thing M3 produced.

| | 10 m run (superseded) | **30 m run (the result)** |
|---|---|---|
| assessment unit | one 10 m pixel, judged at its centre | **a 30 m square, judged anywhere inside** |
| drawn / usable | 500 / 448 | **911 / 838** |
| unsure | 10.4 % | **8.0 %** |
| effort | ≈ 2 h (reported) | not stated — see §8 |

Interpreter: Luca, the project's author, and the only interpreter — every square was
judged by him, blind to the map but not to the 10 m run's finding (§7). The two
strong strata were read **once**; only the two weak ones were read a second time
(§7). Reference: IGN PNOA aerial photography (12–25 cm per pixel) at two dates.
Estimator: Olofsson et al. 2014.
Reproduce: `scripts/m3_sample.py`, `scripts/m3_score.py`, `scripts/m3_diagnose.py`. The
last one, and `m3_score.py --tolerance-px`, ask the 10 m map that was assessed, drawn
again from the register (`scripts/m3_old_map.py`), not the published layer. A new run of
`m3_sample.py` draws from the published layer, so it gives another sample.

> **The layer changed on 2026-12-25: its pixels went from 10 m to 5 m (issue #86).**
> Everything before §11, the summary "In plain words" included, is the assessment of the
> 10 m layer and stays as it was: "the map" there is the 10 m one. **§11 scores the same
> judgements against the 5 m layer**, and says which results carry over, which cannot be
> known without judging more squares, and what may be said now.

> **Corrected 2026-12-01** after the pre-launch review (issues #23 and #24). This
> document had said the whole sample was judged twice and blind, that the
> error-adjusted area of 462.65 km² was publishable, and that the register misses
> isolated rural buildings. The first was not so; the other two rest on eleven
> squares, most of which the photographs show as empty land, and are **withdrawn**
> until those squares are judged again by someone blind to the first answers. Each
> correction is marked where it applies; the measurements themselves are left as
> they were taken (CLAUDE.md #24).

---

## In plain words, before any numbers
<!-- figures: scripts/m3_score.py; scripts/m3_recheck.py; docs/figures/data/m3_labels_30m.json; docs/figures/data/m3_labels_30m_pass2.json; scripts/analysis_19_cadastre_placeholder_years.py; docs/figures/data/m0_cadastre_year_histogram.csv; measured:pre-launch review of the eleven omission squares and the disputed new-construction squares against the PNOA photographs and the raw INSPIRE feed (issues #23, #24) @ 2026-12-01 -->

**What we did.** A computer picked 911 spots at random across the Canary Islands.
For each one, Luca looked at two aerial photographs — one from 2015, one from now —
and answered a single question: *is there a building here?* He could not see what
our map said. Afterwards we compared his answers with the map's claims.

**What we learned.** The map makes four different claims, and it is not equally
good at all four.

1. **"There's a building here, from before 2015."** Almost always true — 98 times
   in 100 (98.1 % ± 2.7). Read once.
2. **"There's nothing built here."** Almost always true — 98 times in 100
   (98.0 % ± 1.2). Read once — and probably better than that, see below.
3. **"A building appeared here between 2015 and 2024."** True about **6 times in 10**
   (64.1 % ± 9.9). About a third (32.6 % ± 9.6) of these places already had a
   building in 2015. **This is the weakest thing on the map.**
4. **"There's a building here but we don't know its age."** True about **7 times in
   10** (71.8 % ± 9.6). Most of the rest have nothing on them.

   Every ± is a 95 % confidence interval, in percentage points: how far the figure
   could be off through the luck of the draw alone. The last two claims carry two
   more uncertainties the ± does not cover. Squares the interpreter could not call
   are left out, and counting them all against the map or all for it moves claim 3
   between 51.8 % and 71.1 %, and claim 4 between 53.5 % and 78.9 %. And these two
   classes were read a second time — by the same person, the same day, after the
   first result had been discussed — which gave 73.8 % and 67.1 %. That second
   reading was not blind to the result, so it is reported as a check, not as the
   other end of a range (§7).

**Why claim 3 goes wrong — several reasons, not one.** Our dates come from the
Spanish building register, and we assumed the year in it means *the year the
building went up*. It doesn't, always: the Catastro states in its own methodology
that when a building is comprehensively rebuilt, **the rebuild date becomes the
construction date**, and its own map from this field is called "date of construction
*or comprehensive renovation*". But a later look at the disputed squares (§5) found
that renovation is only one of three reasons: some hold an older registered building
too small for our raster to have drawn, and some are shells left unfinished in the
2008 crash and completed years later. The layer now says "built or comprehensively
rebuilt", and the page says how far to trust a recent year.

**What we do not publish yet: what the map misses.** An earlier version of this
summary said the map is wrong about 2 % of the "nothing here" squares, that roughly
463 km² of the islands therefore holds a building against the 324 km² the map
shows, and that the missing ones are rural buildings the register does not hold.
All three rest on eleven squares, and the pre-launch review found most of them show
no structure on the photographs (§4). They are withdrawn until those squares are
judged again, blind. If the review is right, claim 2 is better than 98 %.

**How much to trust all this.** One person judged every square. The two strong
claims rest on that single reading; the two weak ones were read twice, but not
blind (§7). The honest summary: two of the map's four claims are strong, and two are
genuinely hard to check from photographs at all — the same two the interpreter most
often could not call either way. A second, independent reader is the next step.

**A second limit, and it is the bigger one.** We checked whether buildings are
*there*. We barely checked whether the *dates* are right. The national PNOA
programme photographs the Canaries only from 2005, so 85 % of the layer's dated
footprint area (90 % of its dated buildings) carries a year we have not checked
against a photograph. That is *unchecked*, not uncheckable: the Canary government's
GRAFCAN archive holds orthophotos from the 1950s onwards and the Catastro publishes a
1987–1999 mosaic (§7b). The one date boundary we did test — 2015 — found about a third
(32.6 % ± 9.6) of the new class already standing, and there is separate evidence
(`data-evaluation.md` §10) that the older dates are weaker still. **Trust the map on
where buildings are; treat its years before 2005 as not yet checked.**

**One limit worth stating twice.** All of this is about **30-metre squares**, not
individual buildings. Each check asked whether a square holds a building, not where
inside it the building sits, so nothing here measures placement finer than 30
metres — §9 explains why nobody could, using aerial photographs.

---

## 0. What was measured, and what was not
<!-- figures: scripts/m3_sample.py @ 2026-09-20 -->

This covers **`buildings-dated`** — the building layer derived from the cadastre, the primary
pre-2016 timeline (decision M1.1) and the layer the viewer's time slider is drawn
from. It says nothing about the satellite settlement layers, the density layers or
the loss layer. It is archipelago-wide; no island has enough points for its own
number.

"Built" means **a roofed structure**. The cadastre rasterises `building.gml` and
nothing else — no roads, and its open-air structures are in a file we do not read.
Scoring a road or a paved yard as built would measure the *definition* rather than
the accuracy.

**The unit is a 30 m square, so every number below is about 30 m squares.** The
question put to the interpreter was *"is there a building anywhere inside this
square?"* and the map's claim was read the same way. This is a real limitation: the
assessment says whether a **30 m square holds a building**, and nothing about where
inside the square it sits. §9 explains why a finer unit is not measurable with
aerial photography.

---

## 1. The design
<!-- figures: scripts/m3_sample.py; data/processed/statistics/layers.json @ 2026-09-20 -->

The four strata are the four claims the map makes about a 30 m cell, taking the
oldest claim inside it — which mirrors the paint order the layer was built with:

| stratum | the map's claim about the cell | km² | share |
|---|---|---:|---:|
| `not_built` | no building anywhere in it | 7,115.20 | 95.53 % |
| `built_before_2015` | holds a building that stood by 2015 | 324.41 | 4.36 % |
| `new_2015_2024` | holds a building that appeared 2015–2024, **and nothing before** | 5.90 | 0.08 % |
| `undated` | holds a building, year unknown | 2.89 | 0.04 % |

Note `built_before_2015` reads 324 km² here against 100 km² in the 10 m run. These
are **not the same quantity**: 324 km² is the area of 30 m cells *containing* a
building, 100 km² is building footprint. Extent is not surface — the distinction
that runs through this whole project. Do not quote one against the other.

**Allocation.** 100 usable in each rare class, **500 in `not_built`**. The rare
classes are bounded by their own point count and gain almost nothing beyond 100.
The error-adjusted *area* is decided entirely by `not_built`, which is 95.5 % of
the land: at 557 points each one carries **12.8 km²**. Raising only that stratum is
what made the area figure publishable for the first time.

---

## 2. The confusion matrix
<!-- figures: scripts/m3_score.py; docs/figures/data/m3_labels_30m.json @ 2026-09-20 -->

Rows are what the map says, columns what the photographs show.

| map says | n | photos: built ≤2015 | photos: new 2015–24 | photos: no building |
|---|---:|---:|---:|---:|
| `built_before_2015` | 104 | **102** | 0 | 2 |
| `new_2015_2024` | 92 | 30 | **59** | 3 |
| `not_built` | 557 | 11 | 0 | **546** |
| `undated` | 85 | 60 | 1 | 24 |

`undated` has no diagonal cell: "built, year unknown" is a statement about our
knowledge, not something a photograph can return. It is read separately in §6.

---

## 3. The result
<!-- figures: scripts/m3_score.py; docs/figures/data/m3_labels_30m.json @ 2026-09-20 -->

**Overall accuracy: 98.0 %.** Reported because it is conventional, and close to
meaningless: it is dominated by the 95.5 % of land that is empty and correctly
called empty. Never quote it alone.

| class | user's accuracy | producer's accuracy | mapped km² | error-adjusted km² |
|---|---|---|---:|---:|
| `built_before_2015` | **98.1 % ± 2.7** | 68.8 % ± 12.2 | 324.41 | **462.65 ± 82.74** |
| `new_2015_2024` | **64.1 % ± 9.9** | 99.1 % ± 1.7 | 5.90 | **3.82 ± 0.59** |
| `not_built` | **98.0 % ± 1.2** | 99.9 % ± 0.1 | 7,115.19 | 6,981.93 ± 82.74 |

- **User's accuracy** answers *"of what we call X, how much truly is X?"* — the
  question a reader of the map asks. It comes from that class's own points alone,
  so it is a plain binomial (Olofsson eq. 6).
- **Producer's accuracy** answers *"of what truly is X, how much did we find?"*. It
  mixes every stratum, so it carries the big stratum's rare errors at full area
  weight (eq. 7).

### The error-adjusted area — withdrawn (2026-12-01)

> **Withdrawn pending a blind re-judge (issue #24).** The figure below and the
> producer's accuracy of 68.8 % are decided almost entirely by the eleven
> `not_built` points recorded as holding a building, each carrying 12.8 km² (§1).
> §4 explains why most of those eleven are doubtful. The numbers are kept as they
> were computed; they are not to be quoted, and the public page no longer does.

**462.65 ± 82.74 km²** of 30 m cells hold a building, against **324.41 km²** the
map marks. The interval is 380–545 and does **not** contain the mapped value, so
the omission is real rather than noise — *if* the eleven labels are right.

It also lands where it should on the ladder of definitions: above WSF Evolution's
settlement extent (376.9 km², which misses dispersed rural buildings) and below
CORINE's artificial surface (469.5 km², which includes quarries and sports
grounds). A number that had come out at 200 or at 900 would have been a red flag.

The 10 m run could not produce this: its interval was ±201 km² on 3 points. The
difference is 557 points in `not_built` instead of 123.

---

## 4. The omission finding, withdrawn pending a re-judge
<!-- figures: scripts/m3_diagnose.py; docs/figures/data/m3_labels_30m.json; measured:pre-launch review — nearest registered building to each of the eleven squares in the raw INSPIRE feed, and the PNOA photographs of each square (issue #24) @ 2026-12-01 -->

*Was "Finding: the register misses isolated rural buildings". Withdrawn 2026-12-01
(issue #24); what follows is what the finding rested on, corrected.*

Producer's accuracy of 68.8 % would mean roughly **three in ten (31 %) 30 m cells that
hold a building are not in the map at all**. Eleven sampled points drive it — the
`not_built` points recorded as holding a building in both photographs. The pre-launch
review found three problems with them:

- **Most of the eleven show no structure.** In the tool's own PNOA photographs, 7 of
  the 11 squares show a ravine bed, dunes, scrub, forest or a bare slope, with
  nothing built inside; one more is a bare field beside a shade-net, and three show
  a building. Copernicus Imperviousness reads 0 % sealed at all seven. Four of them
  were keyed in quick succession, on four different islands — the auto-advance
  hazard recorded in issue #7. Read as empty, they would take the error-adjusted
  area and the producer's accuracy with them (§3).
- **The distances were overstated.** This section said 10 of the 11 have no
  cadastral building within 60 m and 7 are more than 200 m from anything mapped.
  Measured against the raw INSPIRE feed, **7 of the 11** are beyond 60 m of a
  registered building and **6** beyond 200 m; two squares contain one. And the
  script cited, `scripts/m3_diagnose.py`, reads our raster, not the raw feed: no
  committed code measured the register directly.
- **The island tally did not add up.** It read "4 on Fuerteventura, 3 on Tenerife, 3
  on Gran Canaria, 1 each on La Palma and La Gomera", which is twelve. The sample
  has **3 on Fuerteventura**, 3 on Tenerife, 3 on Gran Canaria and 1 each on La
  Palma and La Gomera.

**What survives.** The interpreter was asked for *roofed structures*, and the
Catastro registers *buildings for tax purposes*: an animal pen, a water-tank housing,
a tool shed or a ruin can satisfy the first and never appear in the second, so a
building register can be a floor on rural building presence. That remains plausible,
and the dataset roster says so qualitatively. This sample no longer establishes it.
**Next:** re-judge the `not_built` and `built_before_2015` strata blind, by a second
reader, and re-score. The labelling tool's auto-advance, which this waited for, was fixed on
2027-01-01 (issue #7); §12 says how a second reader starts.

---

## 5. Finding: about a third (32.6 %) of "new construction" was already standing
<!-- figures: scripts/m3_score.py; scripts/m3_diagnose.py; docs/figures/data/m3_labels_30m.json; docs/figures/data/m3_labels_30m_pass2.json; measured:pre-launch review — registered buildings inside each disputed square in the raw INSPIRE feed, and their PNOA photographs (issue #23); measured:independent re-reading of the 30 disputed squares, 2026-12-24 @ 2026-12-24 -->

Of the cells the map calls new building 2015–2024 (first reading):

- **64.1 % ± 9.9** truly is new construction in that window,
- **32.6 % ± 9.6** (30 of 92) already had a building in 2015,
- **3.3 %** (3 of 92) shows no building at either date.

The second, non-blind reading (§7) gave 24.3 % ± 8.2 already standing (26 of 107).
The two readings and their intervals together span 16–42 %; the published figure is
the first reading with its interval, and the old "24–33 %" range — the gap between
the two readings — understated the uncertainty, because each reading's own interval
is wider than that gap.

**This survived the redesign.** In the 10 m run the same finding read 29 %, and
there were three ways to explain it away: the point might sit on a roof edge; the
cell might be infill beside an older building; the interpreter might be anchoring.
The 30 m design removes the first two for the *raster*: a `new_2015_2024` cell is one
where our rasterised layer holds **nothing dated before 2015 inside that 30 m
square**. That is a statement about the square only; the layer can hold an older
building just outside it, which is the route measured below. It does not remove
them for the *register* — see the first reason below. The finding got
*larger*, not smaller.

One route was measured on the raster: a tall roof just outside the square leaning
in. Of the 30 disputed cells, **8 have a pre-2015 building within 20 m** in the
layer (against 1 of 59 in the agreeing control). Charging all eight to roof lean
would leave **22 of 92 = 24 %** — a lower bound on dating trouble under that
assumption, not an interval.

**The cause is not one thing (corrected 2026-12-01, issue #23).** This section used
to say the cause was "now established rather than inferred, and it is not an
error": the register's renovation rule. The pre-launch review looked at the 30
disputed squares against the raw register and the photographs and found three
different reasons, whose shares this sample cannot give:

*Corrected 2026-12-24 by an independent re-reading:* in only 3 of the 10 squares of
point 1 is an older building missing from the raster. In the other 7 the raster draws it,
just outside the square, because only its edge enters it. And the three reasons do not
cover the 30 squares: about 11 look unchanged since 2005 or 2009, unexplained.

1. **An older registered building the raster dropped.** 10 of the 30 squares contain
   a building the register dates 2015 or earlier — one a 30 m² building from 1970,
   1 m from the square's centre. The layer marks a pixel built only when a footprint
   covers the pixel's centre point, and a building that small can cover none, so the
   map never drew it. So "nothing dated before 2015 inside the square" is true of the
   raster, not of the register.
2. **Shells finished years later.** Some squares show bare concrete shells in 2015,
   left unfinished in the 2008 crash, and roofed now; the register dates them to
   completion.
3. **Replacement or comprehensive renovation.** Others show an older complex
   demolished and replaced, which is where the Catastro's definition applies.
   Analysis 20 traced that definition to its own published methodology:

> *"En el supuesto de rehabilitación integral de una construcción, la fecha de
> finalización de dicha rehabilitación tiene la consideración de fecha de
> construcción."* — a comprehensive rehabilitation's completion date **is
> considered to be the construction date**.

The Catastro's own thematic map from this field is titled *"Fecha de construcción
**o reforma integral**"*, and a *reforma integral* is defined as works costing more
than 75 % of building new. So a 1970 house rebuilt in 2019 is a 2019 building — and
the register is right, for its purpose. That part of the finding is a definition
this project had misread, and the layer's claim has been corrected from "year first
built" to "year first built or comprehensively rebuilt". The other two parts are
not: the first is our rasterisation, the second a register dating completion rather
than the start of construction.

See `data-evaluation.md` §11 for the full measurement, including why the 21 % of
buildings whose `beginning` and `end` differ confirm that taking `beginning` was
the right choice.

**This is the failure mode no automated gate could have found.** Every gate in M0
and M2 compares our totals against other products' totals, and a building given the
wrong year is still a building in all of them.

**Consequence for the viewer.** The time slider's most eye-catching content —
recent growth — is its least reliable layer, and the "about the data" page says so.

---

## 6. Finding: the undated class is about a quarter (28 %) empty
<!-- figures: scripts/m3_score.py; scripts/m3_diagnose.py; docs/figures/data/m3_labels_30m.json; docs/figures/data/m3_labels_30m_pass2.json; scripts/analysis_12_undated_vs_crops.py; docs/figures/data/m0_undated_vs_crops.csv; measured:pre-launch review — attributes of every undated feature in the 88 raw cadastre GML feeds (issue #23) @ 2026-12-01 -->

`undated` is pixels the map knows are built but cannot date. Decision 15 created a
dedicated stratum because M0 could not explain it: in the satellite settlement layer
that class is

<!--[[[cog cog.outl(f"**{f.undated_share():.0f} % of the 2016 footprint**") ]]]-->
**35 % of the 2016 footprint**
<!--[[[end]]]-->

(M0 measured 43 % on the raw, unmasked Tracker baseline).

That satellite class is why the stratum exists, but it is **not the population
sampled here**. M3 assesses `buildings-dated` (§0), so its `undated` stratum is the
cadastre's own undated class — buildings whose recorded year is malformed, the small
`undated` row of §1 — and every figure below is about that class.

Of 85 usable points: **60 hold a building (70.6 %)**, **24 show nothing at either
date (28.2 % ± 9.6)**, 1 is new construction — so the map's claim, *a building is
here*, holds for 61 (71.8 % ± 9.6). The second, non-blind reading gave 32.9 % empty
and 67.1 % holding a building (§7).

The 10 m run put the empty share at 42.5 %; at 30 m it is 28.2 %. Both are large.
The difference is the boundary problem — at 10 m an undated pixel beside a building
often read as empty.

*What the script reads, 2027-01-01 (issue #7).* `scripts/m3_diagnose.py` looked only at the
10 m pixel in the middle of each square, also for the 30 m run, where the question is
"anywhere in the square". No published figure rests on that. The ones below are of the 10 m run,
where the pixel is the square, and the distances of §4, which were of the 30 m run, are
withdrawn. With `--unit-px 3` the script now reads the whole square; without it, it still reads
the middle, which is how to repeat the runs of September. Repeated on 2027-01-01, the run below
gives 91 % and 0 % where it gave 91 % and 3 %: the Copernicus layer has been drawn again since
then (issue #69).

**An independent product agreed, in the 10 m run where it was tested.** Copernicus
Imperviousness — different sensors, different method, never shown to the
interpreter — read a median **91 %** sealed where the photographs found a building
and **3 %** where they did not.

**M0's greenhouse hypothesis was not tested by this sample, so it is neither
confirmed nor refuted.** Radar reads plastic as structure, so greenhouses were M0's
leading candidate for the *satellite* undated class — on Gran Canaria, 36.5 % of it
lies on greenhouse parcels (`data-evaluation.md` §6b). **Zero of 107 undated points in
the 10 m run fell inside a mapped greenhouse parcel**, on either side of the split, but
those points were cadastral buildings with a malformed year, not Tracker pixels. So
the zero says only that none of these sampled buildings sat inside a *mapped*
greenhouse parcel — not that the cadastral class holds no greenhouses, which a
sample this size cannot rule out. (The public page said until 2026-12-01 that the
hypothesis "was tested and is wrong"; it was not tested, and the page no longer
says so.)

**What the cadastral class mostly is (added 2026-12-01, issue #23).** The pre-launch
review read the raw register: of the 5,103 features with no parseable year, 4,948
(97 %) carry no attributes at all — date "--", condition "-", no current use. 202 of
them, each 1,000 m² or more, hold 56 % of the class's area; the largest, 41,140 m²
and 1.5 km long, is a rustic parcel numbered in the 09000 range the cadastre
reserves for public domain such as roads and watercourses, and 42 such parcels sit
in the class. Of the 53 points in this stratum not seen to hold a building (24 judged
empty, 29 unsure), 51 fall on an attribute-less feature. That explains much of
the empty share this section used to call unexplained. No layer has been changed
yet: excluding or separately classing attribute-less features needs a rebuild, and
the figure would then be restated.

---

## 7. How consistent is the interpreter? A second pass of the two weak classes
<!-- figures: scripts/m3_recheck.py; scripts/m3_score.py; docs/figures/data/m3_labels_30m.json; docs/figures/data/m3_labels_30m_pass2.json @ 2026-12-01 -->

Every figure above treats the interpretation as truth. It is not truth; it is one
person reading photographs. So both weak classes were **re-judged from scratch**:
228 points, shuffled together, unmarked, with the tool's store cleared so no
previous answer was visible. **Only these two classes** — 114 `undated` and 114
`new_2015_2024` points. The two strong classes, `built_before_2015` and
`not_built`, were judged once, and every figure for them is that one reading. The
second pass was made by the same interpreter, later the same day.

**The firm judgements are stable. The instability is at the "unsure" boundary.**

| | count | share |
|---|---:|---:|
| same firm answer both times | 152 | 66.7 % |
| unsure once, decided the other time | 45 | 19.7 % |
| unsure both times | 21 | 9.2 % |
| **flat contradiction** (two different firm answers) | **10** | **4.4 %** |

A 4.4 % contradiction rate is good. The headline "24 % changed" is misleading: four
fifths of the changes are someone declining to commit one time and committing the
other, which is honest rather than inconsistent.

### But the unsure resolutions were lopsided, and that is my fault

In `new_2015_2024`, 17 points that were unsure the first time got decided the
second, and **16 of the 17 landed on the map's side**. That is far from the class's
own base rate, and it moved user's accuracy from 64.1 % to 73.8 % almost on its own.

**The recheck was not blind to the result, because I had already told him it.**
Before asking for the second pass I had reported that this class was "the weak one",
right "6 times in 10", with "a third already standing in 2015" — and the request
itself was framed around finding his own mistakes. The first pass was blind to the
map and to its own result (though not to the 10 m run's dating finding, which was
committed before it began); the second was blind only to the map. That asymmetry is a
design error, and the order should have been recheck first, result second.

The `undated` class did not tilt the same way: its resolutions split 6/4/3 and
agreement moved *down*, 71.8 % → 67.1 %. So this is not a uniform eagerness to
agree; it is specific to the class that had been discussed.

### What to publish, given two passes that disagree

*Rewritten 2026-12-01 (issue #23).* This table used to publish the two weak classes
as ranges spanning the two passes (64–74 %, 67–72 %) and call the two strong ones
"identical across passes — settled". The strong ones were never in pass 2, so
nothing was identical; and each pass's own 95 % interval is wider than the gap
between the passes, so a range spanning them is *narrower* than the uncertainty it
was meant to show. The published form is now pass 1 with its interval, the bound
from the points that could not be called, and pass 2 beside it as a check:

| the map's claim | pass 1 (published), 95 % interval | unsure points all against / all for | pass 2 (check, not blind) |
|---|---:|---:|---:|
| holds a pre-2015 building | **98.1 % ± 2.7** | 89.5 % / 98.2 % | not re-judged |
| holds no building | **98.0 % ± 1.2** | 96.0 % / 98.1 % | not re-judged |
| holds a 2015–2024 building | **64.1 % ± 9.9** | 51.8 % / 71.1 % | 73.8 % ± 8.4 |
| undated, holds a building | **71.8 % ± 9.6** | 53.5 % / 78.9 % | 67.1 % ± 10.1 |

All from `python scripts/m3_score.py --labels docs/figures/data/m3_labels_30m.json --claims data/processed/m3_30m/map_claims.json`,
and the same with `m3_labels_30m_pass2.json` for pass 2; the script's default claims file is the
discarded 10 m run's, and scores these labels wrongly. Pass 2 is not the other
end of a range because it was not blind to the result: 16 of its 17 resolutions in
the new class went the map's way, which is what knowing the result would do.

The substantive finding survives either pass: **the share of "new construction" that
was already standing in 2015 is 32.6 % ± 9.6 in pass 1 and 24.3 % ± 8.2 in pass 2**.
Both are large. They are not all wrong dates: §5 lists the three reasons found.

### What it cost to judge each class

| stratum | unsure rate, pass 1 |
|---|---:|
| `undated` | 25.4 % |
| `new_2015_2024` | 19.3 % |
| `built_before_2015` | 8.8 % |
| `not_built` | 2.1 % |

The two classes that are hardest to see are the two the map is least reliable
about, and they are the same two that moved between passes. That is one fact, not
three: **these classes are genuinely ambiguous on aerial photography**, and no
amount of extra sampling fixes ambiguity — only a better reference would, such as
ground survey or a second independent interpreter.

Worth recording that this went the wrong way with the larger unit: on the rare
classes the 30 m question is *harder* than the 10 m one (undated 10 % → 25 %),
because a bigger square contains more debatable things. The overall rate still fell
from 10.4 % to 8.0 % only because `not_built` dominates the count.

## 7b. Why 2015, and what that leaves unchecked
<!-- figures: measured:IGN PNOA historical WMS GetCapabilities queried 2026-09-20; scripts/analysis_19_cadastre_placeholder_years.py; docs/figures/data/m0_cadastre_spike_years.csv; docs/figures/data/m0_cadastre_year_histogram.csv; scripts/analysis_20_cadastre_date_validity.py; measured:GRAFCAN OrtoExpress_1982 WMS GetCapabilities and the IDECanarias orthophoto list, read in the pre-launch review (issue #23) @ 2026-12-01 -->

**Why 2015 was the boundary.** IGN photographs the Canary Islands about every three
years: verified 2026-09-20 by querying every layer on its historical service, the
archipelago has PNOA imagery for **2005, 2009, 2012, 2015, 2018, 2021 and 2024** and
no other year. The three pre-PNOA national flights (*AMS 1956-1957*,
*Interministerial 1973-1986*, *Nacional 1981-1986*) return blank frames over Las
Palmas, Santa Cruz and Arrecife — they are mainland coverage. So 2015 is a real
flight, it is the project's declared seam year (decision 13), and it splits the long
history from recent growth.

**But IGN is not the only archive (corrected 2026-12-01, issue #23).** This section
said "nothing else is available". That is true of IGN's national programmes only.
The Canary government's GRAFCAN, through IDECanarias, serves historical orthophotos
for 1951–57, 1961, 1964, 1966, 1977, 1979, 1982, 1986, 1987, the 1990s, 1998, 2002
and 2004–06 as public WMS layers — its 1982 layer, covering six islands, answered
with free access on the day of the review — and the Catastro publishes a 1987–1999
mosaic covering the Canaries except La Palma. None of these was used. So the years
before 2005 are **unchecked, not uncheckable**.

The seam reason is weaker than it looks **for this layer**. The cadastre has no
seam: it is one method from 1900 to 2024, which was the whole argument for M1.1. The
2015 split was inherited from the satellite design rather than chosen for the layer
actually under test.

**The limitation this creates, which matters more than the choice of year.**
Presence and date are different claims, and M3 validated them to very different
depths.

| the layer, by date | km² | share of dated area | can a photograph check the date? |
|---|---:|---:|---|
| 1900–2004 | 87.66 | **85.1 %** | **Not with PNOA; yes with GRAFCAN or the Catastro mosaic, not yet done** |
| 2005–2015 | 13.06 | 12.7 % | Yes, and it has not been done |
| 2016–2024 | 2.23 | 2.2 % | **Yes — this is what M3 tested** |

85.1 % is a share of dated **footprint area**. By building count the pre-2005 share
is higher, 90.2 % (423,152 of 469,189 dated buildings, analysis 19's histogram),
because older buildings are smaller on average.

- **Presence** — *is there a building here?* — is validated across the whole layer.
  The 98.1 % figure for `built_before_2015` covers all 97.8 % of the layer dated
  before the boundary.
- **Date** — *was it built when we say?* — is validated at **one boundary only**,
  which touches **2.2 %** of the layer. Everything before 2015 was collapsed into a
  single bucket, so the assessment cannot distinguish a building the map dates 1970
  from one it dates 1990.

**And the unchecked part is the part we already suspect.** `data-evaluation.md` §10
measured the cadastre's pre-1980 years as heavily bucketed: ten round-year buckets
hold 33.8 % of all dated buildings in our layer. 1900 holds 25,971 there, but that
is after our clamp folds every earlier date into it: the register itself dates
20,136 buildings to 1900 (§11 there). After 1980 the rounding weakens rather than
stops — 1990 and 2000 still sit at about twice their neighbours. So the 85 % that
PNOA cannot reach is also the 85 % with independent evidence of weak dates. The one
boundary we could test found 32.6 % ± 9.6 of the new class already standing. It
would be unjustified to extrapolate that rate backwards — and equally unjustified to
assume the earlier years are better.

**The cheap next test.** A 2005 boundary is drawable with the existing tooling and
would roughly double the validated share: `new 2005–2015` covers 13.06 km², six
times the area of the class M3 tested, so 100 points draw easily. About 200 points
including a control. It answers a real question: is the dating trouble specific to
recent re-registration, or general to the register? Before 2005, the GRAFCAN
archive and the Catastro's 1987–1999 mosaic make a boundary test possible too; they
need a viewer layer for each, not a new method.

## 8. Effort
<!-- figures: measured:the interpreter's own report of the 10 m run, whose label file carries no timestamps; scripts/m3_sample.py @ 2026-12-01 -->

**About 2 hours for the 10 m run (500 points)**, as reported by the interpreter; that
run's label file carries no timestamps, so the report is all there is. **The 30 m
run's effort is not stated here.** This section used to give a figure for it, also
as reported; but the 30 m label file does stamp every judgement, and the stamps do
not support that figure. It was removed rather than replaced (issue #23).

**Every estimate this project made was far too high.** The original plan said 650
points and ≈ 4 person-days; the redesign said 500 points and ≈ 12.5 hours; the 10 m
run took ≈ 2 hours — the final estimate was still **6× too pessimistic**. The
estimates priced every point as a hard one. In the 10 m run, 125 of the 500 points
were drawn from `not_built`, open countryside that is quick to dismiss, and the tool
auto-advances — which is also the hazard issue #7 records, and the one §4 now
suspects. That run's label file has no timestamps, so how much of the gap each of
those explains cannot be measured.

Recorded because it changed a decision. The 500-point `not_built` stratum that made
§3 computable had been dismissed as "≈ 50 hours" on the old estimate.

---

## 9. Why the first run was rebuilt — the transferable lesson
<!-- figures: scripts/m3_score.py; scripts/m3_dating_independent.py; scripts/analysis_20_cadastre_date_validity.py; docs/figures/data/m3_labels.json @ 2026-09-20 -->

The 10 m run measured the wrong thing, and the reason generalises to any raster
accuracy assessment.

**The median Canary cadastral building is 121 m². The pixel is 100 m².** 81 % of
buildings are two pixels or smaller, so a built pixel has essentially **no
interior** — it is all edge. Measured on the drawn sample:

| stratum | points sitting directly on a class boundary |
|---|---:|
| `built_before_2015` | 87 % |
| `new_2015_2024` | 78 % |
| `undated` | 64 % |
| `not_built` | 1.6 % (median 410 m from one) |

So for three of four strata the exercise was not testing *presence*. It was testing
**sub-pixel boundary placement** — against a photograph showing a **roof** while the
map stores a **ground footprint**. Orthorectification corrects terrain, not building
height, so a tall roof sits several metres from its own footprint. At that scale the
two sources are not describing the same object and no interpreter can reconcile them.

**The rule: the assessment unit must be larger than the combined geolocation error
of the map and the reference.** With ~5 m roof displacement and 1.2-pixel buildings,
10 m is below that floor; 30 m is above it.

The 10 m run was also scored with a one-pixel tolerance (`--tolerance-px 1`, a point
counts as agreeing if the map holds the reference class within one pixel) to bound
the damage. That gave user's accuracy of 94.7–97.3 % for built-before-2015 and
**58.5–76.4 % for new construction**. The 30 m run's 64.1 % falls inside that band,
which is a small but real check that the two designs are measuring the same world.

**Three checks that failed, kept because a rejected instrument is evidence:**

1. *WSF Evolution, 30 m, unmatched.* Said 33 % of new-class pixels already had
   settlement in 2015 — uninterpretable, because a new infill building sits inside
   an existing cluster regardless.
2. *WSF 2015, 10 m, density-matched* (`scripts/m3_dating_independent.py`). Returned
   a **160 % mixture share, which is impossible**. Conditioning on the density of
   pre-2015 buildings makes the groups non-comparable: an old pixel in a sparse band
   is an isolated rural building, exactly what WSF detects worst.
3. *Cadastral neighbours, 84 % vs 34 %.* Suggestive, but it cannot separate "the
   interpreter read a real old building" from "the interpreter misread a
   neighbouring old building in a dense block" — both produce the same number.

None of these was needed in the end. **The 30 m redesign answered by construction
what the indirect tests could not answer at all**, which is the general lesson:
fix the measurement rather than modelling your way around it.

---

## 10. What this does and does not license
<!-- figures: scripts/m3_score.py; docs/figures/data/m3_labels_30m.json @ 2026-09-20 -->

**This is about the 10 m layer. For the layer published now, see the end of §11.**

**You may say:** of the 30 m cells the 10 m layer marked as holding a building from before
2015, 98.1 % ± 2.7 do; of those it marked new construction 2015–2024, 64.1 % ± 9.9 do;
of those it marked empty, 98.0 % ± 1.2 are — each from one interpreter's first reading,
the ± a 95 % interval for sampling alone.

**You may not say, for now:** how much land the map *misses*, or any error-adjusted
area. The 462.65 ± 82.74 km² of §3 is withdrawn until the omission squares are
re-judged blind (§4, issue #24).

**You may not say:** how much *built surface* the Canary Islands contain. Cells
containing a building is an extent measure and saturates; it is not square metres of
roof. The cadastral footprint total (100.3 km², as published by HISDAC-ES) is the
surface measure, and it was not validated by this exercise.

**Scope:** the building layer derived from the cadastre, archipelago-wide, at 30 m.
Not the satellite settlement layers, not density, not loss, and not per-island.

---

## 11. The 5 m layer, scored with the same judgements
<!-- figures: scripts/m3_rescore.py; docs/figures/data/m3_rescore_areas.csv; docs/figures/data/m3_rescore_counts.csv; docs/figures/data/m3_rescore_reasons.csv; docs/figures/data/m3_labels_30m.json; docs/figures/data/m3_labels_30m_pass2.json; external:Stehman 2014, International Journal of Remote Sensing 35, 4923-4939, through the source of the CRAN package mapaccuracy 0.1.2; measured:an independent recalculation of this section, and the registered outlines of 2015 or earlier that touch each of the 21 squares, 2026-12-25 (issue #86) @ 2026-12-25 -->

Everything above is about the building layer with **10 m** pixels, which was the
published one until 2026-12-25. The layer now has 5 m pixels (issue #86), so many 30 m
squares carry another claim. No photograph was judged again: what a photograph shows does not depend on our map. What had to be done
again is the comparison.

**What moved.** Of the land the sample was drawn from, in km²:

| old map ↓ / new map → | no building | before 2015 | new 2015–24 | undated |
|---|---:|---:|---:|---:|
| no building | 7,027.66 | **84.53** | **1.74** | **1.15** |
| before 2015 | 1.11 | 323.28 | 0.01 | 0.01 |
| new 2015–24 | 0.02 | 0.49 | 5.39 | 0 |
| undated | 0.04 | 0.31 | 0.01 | 2.53 |

Another 0.12 km² now holds only buildings dated 2025 or 2026, after the photographs. The
row that matters is the first: 87.4 km² of squares the old map called empty now hold a
building, because a pixel is drawn where its centre is covered, and a 30 m square has 36
centres instead of 9 (`concepts.md` §2).

**Most of the change is at edges.** Asked of the register's own outlines, 73 % of that land
is squares where only the edge of a building the old map already drew now enters. 23 % is
squares with only buildings the old map had lost, and 4 % has both. Half (49 %) of the
squares hold 1 pixel of 5 m, and 77 % hold 1 or 2.

**The method, and why it is not simply the old one.** Squares were drawn separately from
each class of the *old* map (its strata), so a square stands for as much land as its old
class had per judged square: 12.8 km² for one drawn from `not_built`, 0.03 for one drawn
from `undated`. A square that changes class keeps the weight it was drawn with. Stehman
(2014) gives the estimator for a map scored with a sample drawn from another map. For a
class k of the new map, over the old classes h with area N_h and n_h usable squares:

```text
x = 1 if the new map calls the square k, else 0
y = 1 if the new map calls it k and the photographs agree, else 0

R    = Σ_h N_h ȳ_h / Σ_h N_h x̄_h                              user's accuracy of k
V(R) = 1/X² Σ_h N_h² (s²_y + R² s²_x − 2 R s_xy) / n_h        X = Σ_h N_h x̄_h
±    = 1.96 √V(R)
```

The second formula is his equation 28. The paper was not opened: both were read in the
source of the CRAN package `mapaccuracy`, which reproduces its worked example.

If no square changes class this is the formula of §3, and `m3_rescore.py` stops unless it
gives back §3's figures. It also draws the old map again and stops unless that gives back
all 911 recorded claims and the four areas of §1.

**What the formula cannot do here.** It only knows the land the judged squares stand for.
But we have the whole new map, and can see what it leaves out: 1.74 km² of the new
`new_2015_2024` came from land the old map called empty, and *no* judged square is in it.
The formula takes that quarter (24.4 %) of the class for absent and prints a figure and an
interval all the same. So a part of a class is scored here only if 30 usable squares or
more are in it, the floor `m3_score.py` already used, and a class is scored as a whole
only if such parts make 99 % of it.

| the new map's claim | km² | judged and usable, by where the land came from | formula | can the whole class be scored? |
|---|---:|---|---:|---|
| holds no building | 7,028.83 | 545 right of 554, all from `not_built`; 0 of 2 from `undated` | 98.4 % ± 1.1 | **yes: 98.4 % ± 1.1** |
| holds a pre-2015 building | 408.61 | 102 of 104 from its own old class; 9 of 11 from `new_2015_2024`; 6 of 7 from `undated`; **2 of 3 from `not_built`, for 20.7 % of the class** | 94.7 % ± 7.0 | **no** |
| holds a 2015–24 building | 7.14 | 57 of 81 from its own old class; **none from `not_built`, for 24.4 % of the class** | 70.4 % ± 10.0 | **no** |
| undated, holds a building | 3.69 | 53 of 76 from its own old class; **none from `not_built`, for 31.1 % of the class** | 69.7 % ± 10.4 | **no** |

**What can be said about the three classes that cannot.** Their accuracy where the two maps
agree, how much of the class that is, and the two ends the whole class could reach if the
unjudged rest were all wrong or all right:

| the claim | where both maps make it | share of the class | with its unsure squares all against / all for | the whole class, at worst / at best |
|---|---:|---:|---:|---:|
| holds a pre-2015 building | **98.1 % ± 2.7** (102 of 104) | 79.1 % | 89.5 % / 98.2 % | 77.6 % / 98.5 % |
| holds a 2015–24 building | **70.4 % ± 10.0** (57 of 81) | 75.4 % | 56.4 % / 76.2 % | 53.1 % / 77.6 % |
| undated, holds a building | **69.7 % ± 10.4** (53 of 76) | 68.7 % | 52.5 % / 77.2 % | 47.9 % / 79.2 % |

**The last column is not the limit of what is possible.** It leaves out the luck of the draw
and the unsure squares. With the unsure squares of the judged part also counted all wrong or
all right, the ranges become 70.8–98.6 %, 42.6–82.1 % and 36.0–84.4 %, and those still leave
out the luck of the draw.

For "no building" the unsure squares move the figure between 96.8 % and 98.4 %. That figure
has a caveat of its own: all 9 squares counted as wrong are among the 11 doubtful ones
of issue #24, most of which show no building on a second look (§4). And the step from 98.0
to 98.4 is 2 of those 11 changing class, not a measured improvement.

**Do not quote 94.7 % ± 7.0 for the pre-2015 class.** It is what the standard formula
gives, and it rests on 6 squares, each standing for 12.8 km²: 3 the photographs
could not settle, 2 right, 1 wrong. Its interval assumes many squares. The formula
also takes the class for 363.7 km² when it is 408.6, mostly because 3 of those 6 are
unsure and left out.

**The new class lost squares that were mostly wrong.** Of the 92 usable squares the old map
called new, 11 are dated before 2015 on the new map. The photographs show new construction
in only 2 of those 11, against 57 of the 81 that stayed new; a difference this large would
come from chance about once in a thousand times (Fisher's exact test, p = 0.001). In the
other 9 they show a building in 2015, as the new map now says. In 7 of those 9 the older
building was already on the 10 m map, just outside the square, and the 5 m pixels show that
its edge enters it. In 2 a building the 10 m map had lost appears, in 1 of them together
with an edge. **Whether the whole class is better is not known:** a quarter (24.4 %) of it
is unjudged, and the ranges above contain the old 64.1 %.

Where both maps say new, 21 of 81 squares already held a building in 2015: **25.9 % ± 9.6**.
Only 1 of those 21 has an older registered outline inside it, even barely, so the first
reason of §5 hardly applies to what is left, and the public page no longer gives it.
That is not the old 32.6 % ± 9.6 improved. The two figures describe different sets of
squares.

**The second reading is less sure of this.** It was made after the result was known and leaned
towards the old map (§7), so it is a check and no more. Of the 13 squares that went from
new to before 2015, it saw an older building in only 6 of 13 and new construction in 7. On
the squares with the same claim on both maps it gives 76.6 % ± 8.6 for new and
65.4 % ± 10.6 for undated.

**Still withdrawn.** The error-adjusted area and the producer's accuracies (§3, §4,
issue #24) are not recalculated. By the formula of §3 the area depends on the judgements and
the strata alone, and it is the judgements that are in doubt, which a finer map cannot
repair. For the record: 2 of the 11 squares in question hold a building on the new map, and
9 do not.

**What would settle it: judging new squares, only where the claim is new.** The gap is
87.4 km² of squares the old map called empty and the new one does not. A sample drawn from
them alone, by the class they are in now, would let all three classes be scored whole.
Expect many "unsure": 3 of the 6 such squares already in the sample were, because the
building only just enters them.

**What may be said now** of the layer that is published, each from one interpreter's first
reading, the ± for the luck of the draw alone:

- Of the 30 m squares where it shows nothing, 98.4 % ± 1.1 hold no building.
- On the 79 % of the "before 2015" squares that the 10 m map also showed, 98.1 % ± 2.7 hold a
  building from before 2015. The other 21 % has not been checked, so there is no figure for
  the whole class.
- On the 75 % of the "new 2015–2024" squares that both maps show, 70.4 % ± 10.0 are new. The
  other 25 % has not been checked.
- On the 69 % of the undated squares that both maps show, 69.7 % ± 10.4 hold a building. The
  other 31 % has not been checked.

The share always goes with the figure: a reader of the 5 m map cannot see which squares are
which. And what §10 forbids stays forbidden.

Reproduce with `python scripts/m3_rescore.py`, or the arithmetic alone, without the
layers, with `--from-counts`.

---

## 12. How a second person judges squares
<!-- figures: scripts/m3_recheck.py; docs/figures/data/m3_labels_30m.json; viewer/label.js; measured:IGN's GetFeatureInfo answer for one sampled square on each of the eight islands, 2027-01-01 (issue #7) @ 2027-01-01 -->

For issue #24, and for any later reading by somebody else. The second person, the *reader*,
gets one file, opens it in a browser and looks at photographs. They need neither this project
nor Python, and **should not see this document, the repository or the map first**: here they
would find what the first reader answered and which answers are in doubt.

**The owner prepares the file.** It can only be made where `data/processed/m3_30m` is, the
sample drawn in September 2026, which is not in git:

```bash
python scripts/m3_recheck.py --labels docs/figures/data/m3_labels_30m.json \
    --strata not_built built_before_2015 --reader B
```

It writes `data/interim/judge-B.html`, which git leaves alone, with 683 squares, shuffled: the
569 that the map called empty and the 114 that it said hold a building of before 2015. Inside are
the places of the squares and the labelling tool. What the map says and what the first reader
answered are not in it. Nor are the ids of the sample: those were given class by class, so that a
low number means "the map says built". The reader's squares are numbered from `s0001` in an order
drawn by chance for this file, and the answers come back with those numbers.
`B` stands for the reader: a letter, and never a name, because it goes into a file that is published.

Beside it the script writes `data/interim/judge-B-table.json`, the only way back to the ids of the
sample. **Keep it, and do not send it.** It stays out of git until the reading is finished. Running
the command again gives the same file as long as the table is there.

**What the file cannot prevent.** The repository and the map are public. The places are in the file,
so whoever looks them up in the repository finds the first answers, and on the map what it says.
That the reader does not look is a thing to ask of them, and the text below asks it.

**Then send the file with this text,** and nothing about results, nor how many squares hold a
building. The second pass of §7 was spoiled by exactly that.

> You will look at 683 small pieces of land in the Canary Islands. For each one you see two
> aerial photographs, one from 2015 and a recent one, with a white square in the middle. For
> each photograph, answer: is there a building anywhere inside the square?
>
> 1. Save the file on a computer, in a place where it can stay, and open it with Chrome or
>    Firefox. You need the internet, because the photographs come from the Spanish mapping agency.
> 2. Read the rules under the photographs once. They say what counts as a building.
> 3. Answer with the mouse or the keyboard: 1, 2, 3 for the photograph of 2015 (building, no
>    building, unsure) and Q, W, E for the recent one. The buttons work once both photographs
>    are there. After both answers the next square comes by itself.
> 4. If you really cannot tell, choose "Unsure". It is a good answer. A guess is not.
> 5. To correct an answer, press "Back".
> 6. Stop when you like. At the end of each sitting press "Download answers" and keep that file.
>    To go on, open the page again in the same browser: it starts where you stopped. Do not use
>    a private window, which forgets everything. If the page ever starts from zero, press "Load
>    answers" and choose the last file that you downloaded.
> 7. A photograph that does not come has a button "Try again", after 15 seconds at the latest. If
>    that does not help, press "Next" and go on. "First unanswered" brings you back to it later.
>    If it still does not come on another day, leave it without an answer and tell me.
> 8. When the page says that all squares have both answers, or only such squares are left, press
>    "Download answers" and send me the last file. Each name says how many squares are done and
>    when it was made: `m3-labels-B-683of683-2027-01-31-21h04m09.json`.
>
> Until you have finished, please do not look at the site sensisat.org, at the project's pages on
> GitHub, or for these places on any other map. They would tell you what others have answered.

**How long it takes.** Nobody has measured it. At 5 to 10 seconds a square, which is a guess,
683 squares take 683 × 5 = 3,415 to 683 × 10 = 6,830 seconds: 57 to 114 minutes.

**When the answers come back,** keep them in a file of their own, for example
`docs/figures/data/m3_labels_30m_B.json`, with a line in `manifest.json` there, and now the table
too, so that others can repeat the scoring. The files of the first reader are evidence and do not
change. Then:

```bash
# where the two readers agree
python scripts/m3_recheck.py --compare --sample m3_30m \
    --pass1 docs/figures/data/m3_labels_30m.json --pass2 docs/figures/data/m3_labels_30m_B.json
# the accuracy of the two classes, from the second reader alone
python scripts/m3_score.py --labels docs/figures/data/m3_labels_30m_B.json \
    --claims data/processed/m3_30m/map_claims.json
```

Both find the table in `data/interim` by the reader's letter; `--table` names another place. Without
the table, or with that of another file, they stop.

The accuracy of the two classes can be read from the second command, **for the old map with 10 m
pixels**, the one the sample was drawn from: `m3_score.py` knows no other. The published map has
5 m pixels, and `m3_rescore.py`, which scores that one (§11), does not take a second reader yet. The
areas and the producer's accuracies cannot be read from either: they need all four classes, and this
reader judged two.

**To decide before the answers are opened** (issue #24): how the two readings are combined, above
all which answer counts where they differ. It is the owner's decision, and it belongs here in
writing first. Taken afterwards, it could be the choice that gives the better figure. The script
that combines them comes after it.

**The date of each photograph.** Each answer now carries when its photograph was taken, as IGN
gives it for the middle of the square: `imagery_2015` is a year, and `imagery_2024` a month, such
as `2024-03`. `unknown` means that IGN gave no date, or two, or did not reply for 20 seconds. `null`
means that there is none: nobody asked, or the request was cut off, as when the page is closed. Every answer of September 2026 is without one: for
those, "2024" is the year IGN gives the flight, and was not checked square by square. Asked on 2027-01-01 for one square on each
island, IGN gave months from March to August 2024. The recent photographs are replaced when a
new flight arrives. If `imagery_2024` shows a later year, the question is no longer "by 2024":
stop, and decide what to do with those squares.

**What keeps an answer with its square** (issue #7). The buttons and keys do nothing until both
photographs of a square have been on screen for half a second (0.5 s). The old photographs go
when the next square is called. The step to the next square happens only from the square that was
answered, and until then a late key does not change it. A key that is held down counts once. Two tabs
with the same file add to each other's answers, and a file that is loaded adds to those that are
there. For each answer, and for the note, the newer counts: each has its own time (`changed_2015`,
`changed_2024` and `changed_note` in the file, which the scripts do not read). An answer without a
time is older than any with one. Of two without, the browser's stays, and the page says which squares
to look at again. `viewer/browser/label.browser.js` tests each of these in a
real browser.

# Contributing

Thank you for looking. Two things about this repository are unusual, and a
contributor should know them before running anything.

## The documents execute code

Every number in `docs/*.md`, `CLAUDE.md`, `README.md` and the public page is either
**generated** or **declared** (see `docs/design/figure-provenance.md`). Generated
figures sit inside cog regions — HTML comments holding a line of Python that
`scripts/sync_docs.py` runs to write the number beside it. That Python runs whenever
you run `pytest`, `python scripts/build.py`, `python scripts/publish.py`, or push
with the hook enabled.

So **a change to a Markdown file can be a change to what your machine executes.**
Reviewers: before running the tests on a branch you did not write, read the diff of
every `[[[cog` block. Contributors: keep cog blocks to calls into `sensisat.facts`;
a block that imports anything else, touches the filesystem or the network will be
asked about. The one existing exception is the table in section 3 of
`docs/design/figure-provenance.md`, which imports `sensisat.figures` to count the
gate's own surfaces; that module reads files in the repository and writes nothing.
Nothing mechanical enforces this — `sync_docs.py` pre-imports `sensisat.facts` for
convenience, but cog executes whatever Python a block contains — so reading the diff
is the protection, not the convention.

**Continuous integration** (CI: GitHub running the checks on its own machines) runs
`ruff`, the whole `pytest` suite, the viewer bundle build and the
browser tests on every pull request and every merge to `main`, and checks that the figure review is
current and that the tests run no less of the code than before (`.github/workflows/tests.yml`). Because the tests execute
the branch's code, cog blocks included, the workflow is triggered by `pull_request`,
never `pull_request_target`: a pull request from a fork runs with a read-only token
and **no secrets**, and no deploy credential exists anywhere in the workflow. Within
the test process, Python's sockets refuse any connection or name lookup that would
leave the machine, and the proxy settings are cleared (`tests/conftest.py`); a test
that tries fails even if the code under test catches the error, because a test must
not depend on a third-party service being up, nor quietly download data on every
clean checkout, as one once did. That is all it enforces: child processes and C
libraries (GDAL's own downloads) are not covered, so keep network code out of them in
tests. Every skip is counted by reason at the end of a run, and in CI a skip whose
reason is not on the short allowed list, or not in its recorded number, fails it.

**CI runs the figure gate**, including the checks that the documents match the build
and that no live figure is typed by hand. The documents' size figures are read from
`data/processed/statistics/sizes.json`, which `build.py` writes beside the statistics
and git tracks, so they need no rasters. What CI cannot run are the tests that read
the published rasters, STAC items and runtime index themselves, since those files
are not in git: they skip there with one stated reason, and run where the build is. `publish.py` runs
the whole `pytest` suite before it assembles the site, and `build.py` and the pre-push
hook run the figure gate. All three set `SENSISAT_NO_SKIPS=1`, and so fail, rather than
pass, when a check could not run.

**The pre-push hook runs the figure gate and not the whole suite**, on purpose. GitHub runs
every test on every pull request, and nothing merges until they pass, so a broken test
cannot reach `main` by being pushed. And some tests read `index.json`, which a rebuild
deletes until `publish.py` writes it again: in the hook they would block a push that has
nothing wrong.

**Coverage** is the share of the code the tests ran. CI measures it for Python
(`pytest-cov`, configured under `[tool.coverage]` in `pyproject.toml`) and for the map
(monocart-coverage-reports, configured in `viewer/mcr.config.mjs`), where it adds up what
Node ran and what the browser tests ran. Both count lines of code, so comments and blank
lines are not in either figure. A file left out of the measurement is listed in those
two files with its reason. A line that ran is not a line that was checked: the figure shows
which code no test protects, and a new test must still fail when the code it covers is broken.

**Coverage has a floor**, one for each language, in `coverage-floor.json`. The `tests` check
fails when Python or the map is below its own, and names the files with more lines that no
test runs. The same check runs on your computer: it is the last command of the list below.
- *After adding tests, raise the floor* with `python scripts/coverage_summary.py --set-floor`,
  after the four commands before it, so that nobody can lose them again. Do it in a fresh
  clone: where the map files are, more tests run than on GitHub, and the command refuses.
  The floor stops at 80 % for each language and stays there, however much more is tested.
- *A change that deletes well-tested code* can fail too, because the share falls although no
  test was lost. The message says so. The same command then lowers the floor; say why in the
  pull request.

## What you need, and what a fresh copy can check

- **Python 3.12**, with the packages of `constraints.txt` (the first command below).
- **Node 26**, the version CI uses. Node runs JavaScript outside a browser: it runs the
  map's own tests, some of which `pytest` starts too, and builds the map's one JavaScript
  file. Without it those tests fail; they do not skip.
- **The viewer's packages**: `npm ci` in `viewer/`, once. The map cannot be built, nor a
  licence notice checked, without them.

A fresh copy of the repository has no map files: they are not in git, because they are made
from about 13 GiB of downloads. What that means:

| | in a fresh copy |
|---|---|
| `ruff`, the map's own tests, whether the figure review is current | run in full |
| `pytest` | needs `jq`, which reads JSON on the command line. Runs, except about 20 tests that read the map files or the record of downloads. They skip, and the end of the run says how many and why |
| the browser tests | run, once their browser is downloaded; they draw a small map of their own |
| the map itself (`npm run build` in `viewer/`, then `python viewer/serve.py`) | opens, and draws the **published** layers, from `data.sensisat.org`: a local copy comes first when it has `index.json`, which `scripts/publish.py` writes and a build of the layers deletes, so run that after a build. Without a connection, or on another port than the usual one (`--port`), which that server does not answer, it says that it cannot read them. So it does in a checkout whose data is not uploaded yet |
| `scripts/publish.py`, and a push with the hook enabled | refuse: they must check the map files, so they work only after `scripts/build.py`. `scripts/publish.py --pages` assembles the pages alone, and works |

**The code that reads the sources is tested on a toy archipelago** (`tests/toy`): three
invented islands of 2 km in the real format of every source, and a stand-in for the
producers' servers. A test that asks for the fixture `toy` has the whole package at work on
them, in a temporary folder. `tests/toy/make.py` lists what stands where, so the right answer
can be worked out by hand before the code is run.

## Every number is accounted for

Adding a number to any document makes the figure gate fail until you say where it
came from — the failure message tells you how. In short: a figure from the current
build is generated (`sensisat/facts.py` + a cog region, or a key in
`viewer/facts.generated.js` for the viewer); a historical measurement is declared
(`sensisat/provenance.py` for the page, viewer and README; a
`<!-- figures: … @ date -->` line under the section heading in `docs/`). A quantity
written in words carries its digits: "a quarter (28 %)". Changing a figure also
expires the figure review (`docs/figures-review.json`), so CI stays red until the
owner has read the change and re-attested it with `/verify-figures`.

```bash
pip install -e ".[zarr,dev]" -c constraints.txt   # the exact versions CI tests with
(cd viewer && npm ci)                      # the map's packages; needs Node
python -m pytest -q && ruff check .        # includes the figure gate
python scripts/review_figures.py --list    # what a reviewer still judges by eye
python -m pytest -q --cov                  # the same tests, counting the lines they ran
(cd viewer && npx playwright-core install --only-shell chromium)   # once: the browser of the next line
(cd viewer && npm run test:browser)        # the pages at phone and desktop size (docs/viewer.md §9)
(cd viewer && npm run coverage)            # the map's lines that Node or the browser ran
python scripts/coverage_summary.py         # both languages against their floors
```

## Every change is reviewed twice

`main` accepts changes only through pull requests. CodeRabbit reviews each one
(`.coderabbit.yaml`), and a pull request cannot merge until its review has run and
every review thread is resolved. Resolve a thread only after replying to it: say
what you fixed, or why the comment is wrong. Rejecting a comment with a reason is
fine, but clicking it away is not.

**Merging is publishing.** After a merge GitHub builds the pages, tries them at a test address, and puts them on
sensisat.org if all is right (`docs/viewer.md` §7). So a pull request that must not be online yet is not merged.
New data is uploaded before its pull request is merged.

## Licence

Code is MIT (`LICENSE`); published data, documentation and the page are CC BY 4.0
(`LICENSE-DATA.md`). By contributing you agree your contribution is licensed the
same way.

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
`ruff`, the whole `pytest` suite, the coverage reports, the viewer bundle build and the
browser tests on every pull request and every merge to `main`, and checks that the figure review is
current (`.github/workflows/tests.yml`). Because the tests execute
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
are not in git: they skip there with one stated reason, and run where the build is, in
the pre-push hook and in `build.py` and `publish.py`, which run the gate with
`SENSISAT_NO_SKIPS=1` and so fail, rather than pass, when a check could not run.

**Coverage** is the share of the code the tests executed. CI prints it for Python
(`pytest-cov`, configured under `[tool.coverage]` in `pyproject.toml`), for the viewer
(monocart-coverage-reports, configured in `viewer/mcr.config.mjs`), and combined, for
information: there is no threshold yet. Both count lines of code, so comments and blank
lines are not in either figure. A file left out of the measurement is listed in those
two files with its reason.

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
python -m pytest -q && ruff check .        # includes the figure gate
python scripts/review_figures.py --list    # what a reviewer still judges by eye
python -m pytest -q --cov                  # the same tests, counting the lines they ran
(cd viewer && npm run coverage)            # the viewer's tests, counted the same way
(cd viewer && npx playwright-core install --only-shell chromium)   # once: the browser of the next line
(cd viewer && npm run test:browser)        # the pages at phone and desktop size (docs/viewer.md §9)
python scripts/coverage_summary.py         # both reports summed up, and combined
```

## Every change is reviewed twice

`main` accepts changes only through pull requests. CodeRabbit reviews each one
(`.coderabbit.yaml`), and a pull request cannot merge until its review has run and
every review thread is resolved. Resolve a thread only after replying to it: say
what you fixed, or why the comment is wrong. Rejecting a comment with a reason is
fine, but clicking it away is not.

## Licence

Code is MIT (`LICENSE`); published data, documentation and the page are CC BY 4.0
(`LICENSE-DATA.md`). By contributing you agree your contribution is licensed the
same way.

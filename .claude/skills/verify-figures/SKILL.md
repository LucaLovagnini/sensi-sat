---
name: verify-figures
description: Review every published number the figure gate cannot judge — is each generated figure from the right fact, is anything in the registry a live claim, does each section declaration fit — and attest the review so publish.py and the pre-push hook accept the current state.
---

# /verify-figures — the three judgements, then the attestation

The figure gate (`pytest tests/test_documented_numbers.py`) proves every number a
reader can see is generated, declared or excepted. It cannot prove three things,
and this skill is how a human (or you, named as the reviewer) supplies them.

## Everything, or only the changes

The record says which of the two it was, and the next review can rest on it only if that is true.

**Only the changes is enough** when all of these hold:

- the last review was current for the state before this change, so everything else has been read;
- you read the whole difference of the texts since the last attested commit, also when `--check`
  reports nothing. `--check` compares figures, so it does not see a sentence that changed beside a
  figure that did not: "of buildings" can become "of sealed surface" in silence;
- no function in `sensisat/facts.py` behind an existing figure now computes something else. If one
  does, read every sentence that uses it, changed or not.

This shows the difference. A new file is in it only after `git add`:

```bash
git diff "$(git log -1 --format=%h -- docs/figures-review.json)" -- docs CLAUDE.md README.md \
  'viewer/*.html' viewer/es 'viewer/*.js' ':!viewer/*.test.js' ':!docs/figures' ':!docs/figures-review.json'
```

Then read each new or changed item of `--list`, and each changed sentence that has a figure, in its
whole paragraph and not only its line: a figure can be right and no longer fit the sentence beside it.

**Read everything** when one of these holds:

- there is no earlier review, or it was not current before this change;
- the data was built again from another edition of a source. Every live figure moves, and a word
  such as "most" or "twice" beside one can stop being true;
- `sensisat/figures.py` now finds, or lets pass, other figures than before;
- the owner asks for it, or wants to record a reading of their own.

Many reviews of changes in a row rest on the last full one, so look how old that is. This prints
what each record said, the newest first:

```bash
git log --format='%h %as' -- docs/figures-review.json | while read -r commit day; do
  echo "$day $commit $(git show "$commit:docs/figures-review.json" | grep -E '"(read|by)":' | tr -d '\n')"; done
```

The reviews before 2027-01-01 have no such field; what they say about it is in the text of their
`reviewer`.

## Procedure

1. Run the gate first; do not review a failing state:
   `python -m pytest tests/test_documented_numbers.py -q`
2. `python scripts/review_figures.py --list` and read all of it. For each block:
   - **Generated regions** — read the `code` and the `output` together. Ask: does the
     fact match the sentence? (`area("buildings-dated")` in a sentence about sealed
     surface is the failure this exists to catch.) Check units and the rounding the
     sentence implies.
   - **Registry** — for each entry ask: is this a measurement frozen on purpose
     (the number that disqualified a dataset), or a claim about the layers we
     publish today, which would move with a rebuild? The second kind must become
     a generated figure. This is how `43 %` survived two builds.
   - **Declarations** — for each section, does the named script or data file
     plausibly produce the numbers in that section? Spot-check two or three by
     opening the script's docstring or the CSV's columns.
3. Fix anything found, re-run the gate, and only then attest — with the three
   judgements written out in a sentence each, naming what you checked:
   ```
   python scripts/review_figures.py --attest --reviewer "Name (how)" \
     --read full|changes --by person|automated \
     --generated "…" --registry "…" --declarations "…"
   ```
   `--read full` means the whole of `--list`, and `--by person` means that a person read it
   themselves. A session that attests because the owner told it to is `--by automated`.
4. Commit `docs/figures-review.json` with the change that prompted the review.

## Not to be confused with `scripts/verify_m4c.py`

That script is the milestone's **acceptance** check — 22 criteria proving the
mechanism itself works (the hook blocks a stale state, one perturbed statistics
file moves the page, the viewer module and the STAC description together). It
reads what this skill produced — criterion 21 reports who attested and whether
the attestation is current — but it is not part of this procedure, and this
procedure does not run it. Run it when you want the mechanism re-proved; run the
gate (step 1 above) before a review.

## What the attestation does and does not do

It hashes the SET of figures — tokens, generated regions, registry keys, section
declarations, live values — so rewording prose leaves it valid and changing one
figure expires it. `scripts/publish.py` refuses to assemble `dist/` while it is
stale; `.githooks/pre-push` refuses to push (enable once per clone:
`git config core.hooksPath .githooks`). It records that someone looked, and at
what. It cannot make the looking careful; that is the reviewer's job. How much was read
and by whom (`read`, `by`) are in the record and not in the hash: they say nothing about the
figures, so a record from before they existed stays valid and says "not recorded".

"""Keep the Spanish a translation of the English (issue #80).

    python scripts/translation.py --check
    python scripts/translation.py create
    python scripts/translation.py accept es/about-the-data.html 57 [58 …]
    python scripts/translation.py accept text.es.js layers.loss-events.note
    python scripts/translation.py accept es/about-the-data.html

`--check` names every Spanish text that is outdated, was never translated or says
another number than the English. pytest and scripts/publish.py run the same check.

`create` starts the Spanish files that do not exist: the English, each text under a
comment that holds it. The check fails until they are translated.

`accept` records that the named texts, after you edited them, say what the English says
now. It refuses a text whose English changed and whose Spanish did not, unless you say
--no-change-needed. Without a text it records every Spanish text whose English has not
changed: use it after a first translation, or after someone improved the Spanish.

The step by step is in docs/viewer.md; how it works, in sensisat/translation.py.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from sensisat import translation  # noqa: E402


def check(viewer: Path = translation.VIEWER) -> int:
    report = translation.check(viewer)
    for p in report.problems:
        print(f"  {p}")
    print(f"  {'FAIL: ' if report.problems else ''}translation: {report.summary}")
    return 6 if report.problems else 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--check", action="store_true", help="exit 6 if a Spanish text is not current")
    ap.add_argument("--viewer", type=Path, default=translation.VIEWER, help="another copy of viewer/")
    todo = ap.add_subparsers(dest="todo")
    todo.add_parser("create", help="start the Spanish files that do not exist")
    acc = todo.add_parser("accept", help="record that Spanish texts say what the English says now")
    acc.add_argument("file", help="es/about-the-data.html, es/index.html or text.es.js")
    acc.add_argument("text", nargs="*", help="the texts, as the check names them")
    acc.add_argument("--no-change-needed", action="store_true",
                     help="the English changed, and the Spanish already says it")
    acc.add_argument("--same", action="store_true", help="reads the same in both languages on purpose, as a name")
    acc.add_argument("--order", action="store_true",
                     help="numbers, generated figures or tags come in another order in Spanish, on purpose")
    acc.add_argument("--short", action="store_true",
                     help="shorter than the English, with fewer sentences, and nothing is missing")
    a = ap.parse_args(argv)
    if a.check == bool(a.todo):
        ap.error("say one of --check, create or accept")
    if a.check:
        return check(a.viewer)
    if a.todo == "create":
        for name in translation.create(a.viewer):
            print(f"  started {name}")
        print("  next: python scripts/sync_docs.py, which writes the generated figures the Spanish way")
        return 0
    if not a.text and (a.no_change_needed or a.same or a.order or a.short):
        ap.error("name the texts this is about")
    done, refused = translation.accept(a.file.removeprefix("viewer/"), a.text, viewer=a.viewer,
                                       no_change_needed=a.no_change_needed, same=a.same, order=a.order, short=a.short)
    print("\n".join(f"  {line}" for line in (refused or done or ["nothing to record"])))
    if refused:
        print("  REFUSED: nothing was written")
    return 6 if refused else 0


if __name__ == "__main__":
    raise SystemExit(main())

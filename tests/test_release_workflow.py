"""The release that GitHub makes after a merge (issue #110): who gets the key, and the script.

The workflow itself runs only at GitHub. What can be checked here is read from the file, and
`release.sh` runs with an invented wrangler and an invented gh.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess

import pytest
import yaml

from sensisat.config import ROOT

RELEASE = ROOT / ".github" / "release"
WORKFLOW = yaml.safe_load((ROOT / ".github" / "workflows" / "release.yml").read_text())
JOBS = WORKFLOW["jobs"]
WITH_KEY = {"upload", "live", "back"}
OLD, NEW, OTHER = (f"{n}0000000-0000-4000-8000-000000000000" for n in "123")


def test_the_workflow_never_runs_for_a_pull_request():
    on = WORKFLOW[True]                                  # YAML reads the word "on" as true
    assert set(on) == {"push", "workflow_dispatch"} and on["push"] == {"branches": ["main"]}
    assert "github.ref == 'refs/heads/main'" in JOBS["build"]["if"]
    assert "github.repository == 'LucaLovagnini/sensi-sat'" in JOBS["build"]["if"]
    assert all("build" in _all_needs(job) for job in JOBS if job != "build")


def _all_needs(job: str) -> set[str]:
    needs = JOBS[job].get("needs", [])
    direct = {needs} if isinstance(needs, str) else set(needs)
    return direct.union(*(_all_needs(other) for other in direct))


def test_only_three_jobs_have_the_key_and_they_run_wrangler_alone():
    assert {name for name, job in JOBS.items() if "secrets." in json.dumps(job)} == WITH_KEY
    assert {name for name, job in JOBS.items() if job.get("environment") == "release"} == WITH_KEY
    assert "secrets." not in json.dumps({key: value for key, value in WORKFLOW.items() if key != "jobs"})
    for name in WITH_KEY:
        *before, last = JOBS[name]["steps"]
        assert "secrets." not in json.dumps([before, last["run"]]), f"{name}: the key is there before the step that needs it"
        assert last["run"] == f".github/release/release.sh {name}"
        [install] = [step["run"] for step in before if "run" in step]
        assert install.startswith("npm ci --ignore-scripts\n")
        # Nowhere else in the job either: a key in the env of the job would reach every step.
        assert json.dumps(JOBS[name]).count("secrets.") == json.dumps(last["env"]).count("secrets.") == 2
    assert "build" not in json.loads(re.sub(r"(?m)^\s*//.*$", "", (ROOT / "wrangler.jsonc").read_text())), \
        "wrangler would run that command beside the key"


def test_no_installed_package_is_in_git():
    """`git add -A` on a branch whose .gitignore did not name the folder took 593 files, one over GitHub's limit."""
    tracked = subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, text=True, check=True).stdout.splitlines()
    assert tracked and not [path for path in tracked if "node_modules" in path.split("/")]


def test_everything_that_runs_beside_the_key_is_one_exact_version():
    for job in JOBS.values():
        for step in job["steps"]:
            assert "uses" not in step or re.fullmatch(r"actions/[\w-]+@[0-9a-f]{40}", step["uses"]), step
    wanted = json.loads((RELEASE / "package.json").read_text())["dependencies"]
    assert list(wanted) == ["wrangler"] and re.fullmatch(r"\d+\.\d+\.\d+", wanted["wrangler"])
    packages = json.loads((RELEASE / "package-lock.json").read_text())["packages"]
    assert packages["node_modules/wrangler"]["version"] == wanted["wrangler"]
    assert all(package.get("integrity") for path, package in packages.items() if path)


def test_nothing_goes_live_unless_the_switch_is_on():
    assert WORKFLOW["env"]["GO_LIVE"] in ("on", "off")
    assert "needs.build.outputs.go-live == 'on'" == JOBS["live"]["if"] == JOBS["tests-passed"]["if"]
    assert {"upload", "try", "tests-passed"} <= _all_needs("live")
    script = (RELEASE / "release.sh").read_text() + (ROOT / ".github" / "workflows" / "release.yml").read_text()
    assert "wrangler deploy " not in script and "wrangler deploy\n" not in script     # that one also sets the addresses


@pytest.mark.parametrize("trial, switch, live", [
    ("", "off", "off"), ("", "on", "on"), ("nothing is wrong", "off", "off"),
    ("a broken map at the test address", "on", "off"), ("a failed check of sensisat.org", "off", "on")])
def test_a_trial_decides_for_itself_whether_it_goes_live(trial, switch, live, tmp_path):
    assert trial in ["", *WORKFLOW[True]["workflow_dispatch"]["inputs"]["trial"]["options"]]
    [step] = [step for step in JOBS["build"]["steps"] if step.get("id") == "decide"]
    subprocess.run(["bash", "-e", "-c", step["run"]], check=True,
                   env={"PATH": os.environ["PATH"], "TRIAL": trial, "GO_LIVE": switch, "GITHUB_OUTPUT": str(tmp_path / "out")})
    assert (tmp_path / "out").read_text() == f"go-live={live}\n"


def test_the_trials_are_named_alike_everywhere():
    options = WORKFLOW[True]["workflow_dispatch"]["inputs"]["trial"]["options"]
    named = {name for job in JOBS.values() for step in job["steps"]
             for name in re.findall(r"inputs\.trial == '(.*?)'", step.get("if", ""))}
    assert named == set(options[1:])


# ---------------------------------------------------------------------------
# release.sh
# ---------------------------------------------------------------------------

WRANGLER = """#!/bin/bash
echo "$*" >> "$HERE/asked"
case "$*" in
  "deployments status --json") echo "{\\"versions\\": [$(cat "$HERE/live")]}" ;;
  "versions upload --preview-alias test --message abc")
    echo '{"type": "wrangler-session"}' > "$WRANGLER_OUTPUT_FILE_PATH"
    echo "{\\"type\\": \\"version-upload\\", \\"version_id\\": \\"$UPLOADED\\"}" >> "$WRANGLER_OUTPUT_FILE_PATH"
    if [ -n "$MEANWHILE" ]; then echo "{\\"version_id\\": \\"$MEANWHILE\\"}" > "$HERE/live"; fi ;;
  "versions deploy "*"@100% --yes --message "*)
    if [ -n "$REFUSED" ]; then echo "no permission" >&2; exit 1; fi
    version="${3%@*}"; echo "{\\"version_id\\": \\"$version\\"}" > "$HERE/live" ;;
  *) echo "not expected: $*" >&2; exit 9 ;;
esac
"""
GH = """#!/bin/bash
case "$*" in
  *check-runs*) printf '%s\\n' "$TESTS" ;;
  *commits/main*) echo "$NEWEST" ;;
  *workflows/release.yml/runs*) echo "$RUNS" ;;
  "workflow run release.yml --repo a/b --ref main") echo "$*" >> "$HERE/asked" ;;
  *) exit 9 ;;
esac
"""


@pytest.fixture
def release(tmp_path):
    """Run one step of release.sh, with `live` as what sensisat.org has."""
    if shutil.which("jq") is None:
        pytest.fail("release.sh reads wrangler's answers with jq, and it is not installed here")
    for name, text in (("wrangler", WRANGLER), ("gh", GH)):
        (tmp_path / name).write_text(text)
        (tmp_path / name).chmod(0o755)

    class run:
        def __init__(self, step: str, live: str = OLD, **settings):
            (tmp_path / "live").write_text(json.dumps({"version_id": live}))
            for name in ("out", "asked"):
                (tmp_path / name).write_text("")
            done = subprocess.run([RELEASE / "release.sh", step], capture_output=True, text=True, timeout=20, env={
                "PATH": f"{tmp_path}:{os.environ['PATH']}", "HERE": str(tmp_path), "GITHUB_OUTPUT": str(tmp_path / "out"),
                "GITHUB_SHA": "abc", "GITHUB_RUN_ID": "1", "GITHUB_REPOSITORY": "a/b", "UPLOADED": NEW, "NEWEST": "abc", "MEANWHILE": "", "REFUSED": "",
                "TRIES": "2", "PAUSE": "0", **settings})
            self.code, self.said = done.returncode, done.stdout + done.stderr
            self.output, self.asked = (tmp_path / "out").read_text(), (tmp_path / "asked").read_text()
            self.live = json.loads((tmp_path / "live").read_text())["version_id"]
    return run


def test_an_upload_names_its_version_and_leaves_the_live_one(release):
    done = release("upload")
    assert (done.code, done.output, done.live) == (0, f"version={NEW}\n", OLD), done.said


@pytest.mark.parametrize("settings, why", [
    ({"UPLOADED": "null"}, "does not say which version it uploaded"), ({"MEANWHILE": OTHER}, "sensisat.org changed"),
    ({"MEANWHILE": "?"}, "does not say which one is live")], ids=["no version", "the live one changed", "no answer"])
def test_an_upload_that_is_not_what_it_should_be_stops_the_release(release, settings, why):
    done = release("upload", **settings)
    assert done.code == 1 and why in done.said


def test_going_live_says_first_what_to_go_back_to(release):
    done = release("live", VERSION=NEW)
    assert (done.code, done.output, done.live) == (0, f"before={OLD}\n", NEW), done.said
    refused = release("live", VERSION=NEW, REFUSED="yes")
    assert (refused.code != 0, refused.output, refused.live) == (True, f"before={OLD}\n", OLD)


def test_a_repeated_job_does_not_take_its_own_version_for_the_one_before(release):
    """Going back to it would change nothing, and say that all is well."""
    done = release("live", live=NEW, VERSION=NEW)
    assert (done.code, done.output) == (1, "") and "live already" in done.said


def test_an_older_commit_does_not_go_live(release):
    done = release("live", VERSION=NEW, NEWEST="def")
    assert (done.code, done.output, done.live) == (0, "", OLD) and "newer commit" in done.said


def test_nothing_goes_live_or_back_without_a_version(release):
    for done, why in ((release("live", VERSION=""), "no version to put live"),
                      (release("back", VERSION=NEW, BEFORE=""), "no version to go back to")):
        assert done.code == 1 and why in done.said
    assert release("live", live="", VERSION=NEW).code != 0


@pytest.mark.parametrize("live, code, after", [(NEW, 0, OLD), (OLD, 0, OLD), (OTHER, 1, OTHER)],
                         ids=["ours is live", "it never went live", "somebody else's is live"])
def test_going_back_brings_the_version_before_and_no_other(release, live, code, after):
    done = release("back", live=live, VERSION=NEW, BEFORE=OLD)
    assert (done.code, done.live) == (code, after), done.said
    assert ("versions deploy" in done.asked) == (live == NEW)


@pytest.mark.parametrize("tests, code", [("completed success", 0), ("completed failure", 1), ("completed cancelled", 1),
                                         ("in_progress null", 1), ("", 1)])
def test_a_version_whose_tests_did_not_pass_does_not_go_live(release, tests, code):
    done = release("tests", TESTS=tests)
    assert done.code == code, done.said
    assert ("did not pass" in done.said) == (code and tests.startswith("completed"))   # at once, not after the wait


def _run(number: int, status="completed", conclusion="success", sha="new", title="release of new") -> dict:
    return {"id": number, "status": status, "conclusion": conclusion, "head_sha": sha, "display_title": title}


THIS = _run(1, "in_progress", None, "old", "release of old")
LOST = _run(2, conclusion="cancelled")


@pytest.mark.parametrize("runs, starts", [
    ([_run(1, "in_progress", None)], False),
    ([THIS, LOST], True),
    ([THIS], True),
    ([_run(1, "in_progress", None, title="trial: a broken map"), LOST], True),
    ([THIS, LOST, _run(3, "pending", None, title="trial: a broken map")], False),
    ([THIS, LOST, _run(3, title="trial: a broken map")], True),
    ([THIS, _run(2, conclusion="failure")], False),
], ids=["this is the newest", "the newest was cancelled", "the newest has none", "a trial took its place", "a trial still waits",
        "a trial is no release", "the newest failed"])
def test_a_merge_whose_waiting_release_was_lost_gets_another(release, runs, starts):
    done = release("newest", NEWEST="new", RUNS=json.dumps({"workflow_runs": runs}))
    assert done.code == 0 and ("workflow run" in done.asked) == starts, done.said


def test_the_last_job_waits_for_all_others_and_leaves_a_cancelled_run_alone():
    assert _all_needs("newest") == set(JOBS) - {"newest"} and "!cancelled()" in JOBS["newest"]["if"]
    assert [name for name, job in JOBS.items() if "write" in job.get("permissions", {}).values()] == ["newest"]
    assert "format('trial: {0}', inputs.trial)" in WORKFLOW["run-name"]       # release.sh looks for "trial:"

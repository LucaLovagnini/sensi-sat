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
    assert "github.ref == 'refs/heads/main'" in JOBS["turn"]["if"]
    assert "github.repository == 'LucaLovagnini/sensi-sat'" in JOBS["turn"]["if"]
    assert all("turn" in _all_needs(job) for job in JOBS if job != "turn")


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
if [ -n "$REFUSED" ] && [[ "$*" == "$REFUSED"* ]] && [ "$(grep -c "^$REFUSED" "$HERE/asked")" -le "${TIMES:-99}" ]; then
  cat "$HERE/refusal" >&2; exit 1
fi
echo "logged in to $ACCOUNT" >&2
case "$*" in
  "deployments status --json")
    looks="$(grep -c "^deployments status" "$HERE/asked")"
    if [ "$looks" -gt "${ANSWERS:-99}" ]; then cat "$HERE/refusal" >&2; exit 1; fi
    if [ "$looks" -le "${LATE:-0}" ]; then echo "{\\"versions\\": [{\\"version_id\\": \\"$BEFORE\\"}]}"; exit; fi
    if [ "$(grep -c "^versions deploy" "$HERE/asked")" -gt 0 ] && [ "$(wc -l < "$HERE/pauses")" -lt "${LAG:-0}" ]; then
      echo "{\\"versions\\": [{\\"version_id\\": \\"$VERSION\\"}]}"; exit
    fi
    echo "{\\"annotations\\": {\\"workers/message\\": \\"$MESSAGE\\"}, \\"author_email\\": \\"$ACCOUNT\\", \\"versions\\": [$(cat "$HERE/live")]}" ;;
  "versions upload --preview-alias test --message abc")
    echo '{"type": "wrangler-session"}' > "$WRANGLER_OUTPUT_FILE_PATH"
    echo "{\\"type\\": \\"version-upload\\", \\"version_id\\": \\"$UPLOADED\\"}" >> "$WRANGLER_OUTPUT_FILE_PATH"
    if [ -n "$MEANWHILE" ]; then echo "{\\"version_id\\": \\"$MEANWHILE\\"}" > "$HERE/live"; fi ;;
  "versions deploy "*"@100% --yes --message "*)
    version="${3%@*}"; echo "{\\"version_id\\": \\"$version\\"}" > "$HERE/live"
    if [ -n "$LIES" ]; then cat "$HERE/refusal" >&2; exit 1; fi ;;
  *) echo "not expected: $*" >&2; exit 9 ;;
esac
"""
#: What wrangler said in run 52961459200, with an invented account.
ACCOUNT = "somebody@example.org's Account"
REFUSAL = f"""\x1b[31mX \x1b[41;31m[\x1b[41;97mERROR\x1b[41;31m]\x1b[0m A request to the Cloudflare API (/accounts/{'0123456789abcdef' * 2}/workers/subdomain) failed.

  Authentication error [code: 10000]
  Not allowed for somebody@example.org [code: 10001]

You are logged in with an Account API Token, associated with email somebody@example.org.
| Account Name                   | Account ID                       |
| {ACCOUNT} | {'0123456789abcdef' * 2} |
| A name without an address | {'0123456789abcdef' * 2} |
"""
GH = """#!/bin/bash
echo >> "$HERE/questions"
if [ "$(wc -l < "$HERE/questions")" -le "${SILENT:-0}" ]; then echo "HTTP 502" >&2; exit 1; fi
case "$*" in
  *check-runs*) printf '%s\\n' "$TESTS" ;;
  *commits/main*) echo "$NEWEST" ;;
  *workflows/release.yml/runs*) echo "$RUNS" ;;
  *) exit 9 ;;
esac
"""


@pytest.fixture
def release(tmp_path):
    """Run one step of release.sh, with `live` as what sensisat.org has."""
    if shutil.which("jq") is None:
        pytest.fail("release.sh reads wrangler's answers with jq, and it is not installed here")
    for name, text in (("wrangler", WRANGLER), ("gh", GH), ("sleep", '#!/bin/bash\necho >> "$HERE/pauses"\n')):
        (tmp_path / name).write_text(text)
        (tmp_path / name).chmod(0o755)

    class run:
        def __init__(self, step: str, live: str = OLD, **settings):
            (tmp_path / "live").write_text(json.dumps({"version_id": live}))
            (tmp_path / "refusal").write_text(REFUSAL)
            for name in ("out", "asked", "questions", "pauses"):
                (tmp_path / name).write_text("")
            done = subprocess.run([RELEASE / "release.sh", step], capture_output=True, text=True, timeout=20, env={
                "PATH": f"{tmp_path}:{os.environ['PATH']}", "HERE": str(tmp_path), "GITHUB_OUTPUT": str(tmp_path / "out"),
                "GITHUB_SHA": "abc", "GITHUB_RUN_ID": "1", "ACCOUNT": ACCOUNT, "MESSAGE": "", "LIVE": OLD, "GITHUB_REPOSITORY": "a/b", "UPLOADED": NEW, "NEWEST": "abc", "MEANWHILE": "", "REFUSED": "",
                "TRIES": "2", "PAUSE": "0", **settings})
            self.code, self.said = done.returncode, done.stdout + done.stderr
            assert ACCOUNT not in self.said and "somebody" not in self.said and "A name" not in self.said and "0123456789abcdef" not in self.said
            self.output, self.asked = (tmp_path / "out").read_text(), (tmp_path / "asked").read_text()
            self.live = json.loads((tmp_path / "live").read_text())["version_id"]
            self.pauses = len((tmp_path / "pauses").read_text().splitlines())
    return run


def test_an_upload_names_its_version_and_leaves_the_live_one(release):
    done = release("upload")
    assert (done.code, done.output, done.live) == (0, f"version={NEW}\nlive={OLD}\n", OLD), done.said


@pytest.mark.parametrize("settings, why", [
    ({"UPLOADED": "null"}, "does not say which version it uploaded"), ({"MEANWHILE": OTHER}, "sensisat.org changed"),
    ({"MEANWHILE": "?"}, "does not say which one is live")], ids=["no version", "the live one changed", "no answer"])
def test_an_upload_that_is_not_what_it_should_be_stops_the_release(release, settings, why):
    done = release("upload", **settings)
    assert done.code == 1 and why in done.said


def test_going_live_says_first_what_to_go_back_to(release):
    done = release("live", VERSION=NEW)
    assert (done.code, done.output, done.live) == (0, f"before={OLD}\n", NEW), done.said
    refused = release("live", VERSION=NEW, REFUSED="versions deploy")
    assert (refused.code != 0, refused.output, refused.live) == (True, f"before={OLD}\n", OLD)


def test_a_repeated_job_does_not_take_its_own_version_for_the_one_before(release):
    """Going back to it would change nothing, and say that all is well."""
    for settings, why in (({"live": NEW}, f"had {OLD} when this release started"),
                          ({"live": OTHER, "LIVE": OTHER, "MESSAGE": "abc", "GITHUB_RUN_ATTEMPT": "2", "RUNS": _runs()}, "go back by hand")):
        done = release("live", VERSION=NEW, **settings)
        assert (done.code, done.output) == (1, "") and why in done.said and "versions deploy" not in done.asked


@pytest.mark.parametrize("settings", [{"live": NEW}, {"live": OTHER, "LIVE": OTHER, "MESSAGE": "abc"}],
                         ids=["its version is live", "its commit is live"])
def test_a_repeated_job_says_that_the_site_is_wrong_also_while_a_trial_runs(release, settings):
    """"Try again later" would hide that visitors have a version that failed its check."""
    done = release("live", VERSION=NEW, GITHUB_RUN_ATTEMPT="2", RUNS=_runs(("in_progress", "trial: a")), **settings)
    assert (done.code, done.output) == (1, "") and "go back by hand" in done.said and "versions deploy" not in done.asked
    assert "wait for its end" not in done.said
    assert ("It is this release's own version" in done.said) == (settings["live"] == NEW)      # the words of docs/viewer.md


def test_a_repeated_job_that_finds_a_version_it_does_not_know_speaks_of_the_trial(release):
    """The version of a trial goes away by itself, and going back by hand meanwhile would disturb it."""
    done = release("live", VERSION=NEW, GITHUB_RUN_ATTEMPT="2", live=OTHER, RUNS=_runs(("in_progress", "trial: a")))
    assert (done.code, done.output) == (1, "") and "versions deploy" not in done.asked
    assert "wait for its end" in done.said and "If not: look at the site, and go back by hand if it is wrong." in done.said


def test_a_release_of_what_is_live_already_ends_in_green_and_changes_nothing(release):
    done = release("live", VERSION=NEW, MESSAGE="abc")
    assert (done.code, done.output, done.live) == (0, "", OLD) and "Nothing to do" in done.said
    assert "versions deploy" not in done.asked


def test_the_trial_of_the_way_back_works_with_the_commit_that_is_live(release):
    """After every good merge that is the newest one, and `back` runs only if `live` says what was there before."""
    done = release("live", VERSION=NEW, MESSAGE="abc", TRIAL="a failed check of sensisat.org")
    assert (done.code, done.output, done.live) == (0, f"before={OLD}\n", NEW), done.said
    [step] = [step for step in JOBS["live"]["steps"] if step.get("id") == "live"]
    assert step["env"]["TRIAL"] == "${{ inputs.trial }}"


@pytest.mark.parametrize("silent, code", [(4, 0), (5, 1)])
def test_github_is_asked_again_when_it_does_not_answer(release, silent, code):
    done = release("turn", RUNS=_runs(), SILENT=str(silent))
    assert done.code == code and ("GitHub does not answer" in done.said) == bool(code)


def test_an_older_commit_does_not_go_live(release):
    done = release("live", VERSION=NEW, NEWEST="def")
    assert (done.code, done.output, done.live) == (0, "", OLD) and "newer commit" in done.said
    assert release("live", VERSION=NEW, NEWEST="def", GITHUB_RUN_ATTEMPT="2", RUNS=_runs()).code == 1       # "Re-run failed jobs" skips "turn"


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


def test_a_failed_version_that_arrives_a_moment_later_is_taken_back_too(release):
    """The first look finds the version before, because Cloudflare is still putting the failed one online."""
    done = release("back", live=NEW, VERSION=NEW, BEFORE=OLD, LATE="1")
    assert (done.code, done.live) == (0, OLD), done.said
    assert f"Went back: sensisat.org has version {OLD} again" in done.said and "Nothing to do" not in done.said


@pytest.mark.parametrize("answers", ["99", "1"], ids=["the same answer", "no answer"])
def test_the_second_look_is_one_pause_and_makes_no_failure_of_a_good_ending(release, answers):
    done = release("back", live=OLD, VERSION=NEW, BEFORE=OLD, ANSWERS=answers)
    assert (done.code, done.live, done.pauses) == (0, OLD, 1) and "Nothing to do" in done.said, done.said
    assert "versions deploy" not in done.asked


@pytest.mark.parametrize("tests, code", [("completed success", 0), ("completed failure", 1), ("completed cancelled", 1),
                                         ("in_progress null", 1), ("", 1)])
def test_a_version_whose_tests_did_not_pass_does_not_go_live(release, tests, code):
    done = release("tests", TESTS=tests)
    assert done.code == code, done.said
    assert ("did not pass" in done.said) == (code and tests.startswith("completed"))   # at once, not after the wait


@pytest.mark.parametrize("step", ["deployments status", "versions upload", "versions deploy"])
def test_an_error_of_wrangler_says_what_was_refused_and_not_whose_account_it_is(release, step):
    """The log is public. `release` looks for the account in everything that any step prints."""
    done = release("live" if step == "versions deploy" else "upload", VERSION=NEW, REFUSED=step)
    assert done.code != 0 and f"wrangler {step} failed" in done.said
    assert "/workers/subdomain) failed" in done.said and "Authentication error [code: 10000]" in done.said
    assert "Not allowed for (address) [code: 10001]" in done.said


def test_wrangler_is_only_called_where_its_answer_is_hidden():
    lines = [line.strip() for line in (RELEASE / "release.sh").read_text().splitlines()]
    assert [line for line in lines if re.search(r"(^|[(|;] *)wrangler ", line)] == []
    assert [line for line in lines if "if wrangler" in line] == ['if wrangler "$@" > "$answer" 2> "$log"; then cat "$answer"; return; fi']


def _runs(*others: tuple[str, str]) -> str:
    me = {"id": 1, "status": "in_progress", "display_title": "trial: me"}
    return json.dumps({"workflow_runs": [me, *({"id": n, "status": status, "display_title": title}
                                               for n, (status, title) in enumerate(others, 2))]})


@pytest.mark.parametrize("trial, others, goes", [
    ("a broken map at the test address", [("completed", "release of a"), ("completed", "trial: a")], True),
    ("a broken map at the test address", [("in_progress", "release of a")], False),
    ("a broken map at the test address", [("pending", "release of a")], False),
    ("a broken map at the test address", [("queued", "trial: a")], False),
    ("", [("completed", "trial: a")], True),
    ("nothing is wrong", [("pending", "release of a")], True),
    ("", [("in_progress", "trial: a")], False),
])
def test_a_trial_and_a_release_never_run_together(release, trial, others, goes):
    done = release("turn", TRIAL=trial, RUNS=_runs(*others))
    assert (done.code == 0) == goes, done.said
    assert ("Waiting" in done.said) == (not goes and not trial)          # a release waits for a trial, and a trial for nothing


@pytest.mark.parametrize("attempt, newest, code", [("1", "def", 0), ("2", "abc", 0), ("2", "def", 1)])
def test_a_repeated_run_of_an_old_commit_stops_in_red(release, attempt, newest, code):
    """GitHub can have cancelled the waiting release of the newer one for it, and green would hide that."""
    done = release("turn", GITHUB_RUN_ATTEMPT=attempt, NEWEST=newest, RUNS=_runs())
    assert done.code == code and ('start "Run workflow" on main' in done.said) == bool(code)


def test_a_trial_takes_the_place_of_no_release():
    trial = "inputs.trial && inputs.trial != 'nothing is wrong' && "
    assert f"{trial}'release-trial' || 'release'" in WORKFLOW["concurrency"]["group"]
    assert f"{trial}format('trial: {{0}}', inputs.trial)" in WORKFLOW["run-name"]        # release.sh looks for "trial:"
    assert not WORKFLOW["concurrency"]["cancel-in-progress"]
    assert not [name for name, job in JOBS.items() if "write" in job.get("permissions", {}).values()]


@pytest.mark.parametrize("step", ["deployments status", "versions deploy"])
def test_going_back_is_tried_more_than_once(release, step):
    done = release("back", live=NEW, VERSION=NEW, BEFORE=OLD, REFUSED=step, TIMES="2")
    assert (done.code, done.live) == (0, OLD) and f"Went back: sensisat.org has version {OLD} again" in done.said, done.said


@pytest.mark.parametrize("step, live", [("deployments status", "a version that Cloudflare does not name"), ("versions deploy", NEW)])
def test_a_way_back_that_never_works_says_what_is_live_and_what_to_type(release, step, live):
    done = release("back", live=NEW, VERSION=NEW, BEFORE=OLD, REFUSED=step)
    assert (done.code, done.live) == (1, NEW) and "Went back" not in done.said
    assert f"COULD NOT GO BACK. sensisat.org has {live}; the version that failed is {NEW}." in done.said
    assert f"npx wrangler versions deploy {OLD}@100% --yes" in done.said


@pytest.mark.parametrize("settings", [{"LIES": "yes"}, {"REFUSED": "versions deploy", "TIMES": "5"}, {"LAG": "3"}],
                         ids=["an error, though it worked", "only the sixth try works", "Cloudflare says so only after three pauses"])
def test_whoever_went_back_says_so(release, settings):
    done = release("back", live=NEW, VERSION=NEW, BEFORE=OLD, **settings)
    assert (done.code, done.live) == (0, OLD), done.said
    assert f"Went back: sensisat.org has version {OLD} again" in done.said and "Nothing to do" not in done.said


@pytest.mark.parametrize("step", ["upload", "live"])
@pytest.mark.parametrize("trial, attempt, others, goes", [
    ("a failed check of sensisat.org", "1", [("in_progress", "release of a")], True),       # "turn" has looked
    ("a failed check of sensisat.org", "2", [("in_progress", "release of a")], False),
    ("a failed check of sensisat.org", "2", [("completed", "release of a")], True),
    ("", "2", [("in_progress", "trial: a")], False),
    ("", "2", [("pending", "release of a")], True),                                         # that one waits for this run
])
def test_a_repeated_job_looks_for_other_runs_by_itself(release, step, trial, attempt, others, goes):
    """"Re-run failed jobs" does not run "turn" again."""
    done = release(step, VERSION=NEW, TRIAL=trial, GITHUB_RUN_ATTEMPT=attempt, RUNS=_runs(*others))
    assert (done.code == 0) == goes, done.said
    if not goes:
        assert not re.search("versions (upload|deploy)", done.asked) and 'start "Run workflow" on main' in done.said
        assert (f'choose the trial "{trial}"' in done.said) == bool(trial)      # the first choice there is a real release
        # Somebody who goes back by hand during a trial would change the site under it.
        assert ("brings the version before back by itself: do not go back by hand" in done.said) == (not trial)
    assert JOBS[step]["permissions"] == {"contents": "read", "actions": "read"}
    assert {"TRIAL", "GH_TOKEN"} <= set(JOBS[step]["steps"][-1]["env"])

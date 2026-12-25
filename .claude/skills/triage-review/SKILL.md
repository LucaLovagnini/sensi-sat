---
name: triage-review
description: Triage the second reviewer's (CodeRabbit's) comments on a SensiSat pull request — verify each claim against the code, then fix, reject with a reason, or park as an issue, reply on the thread and resolve it — so branch protection's "all conversations resolved" means every comment was answered, not dismissed.
---

# /triage-review <PR number> — answer every review thread

Branch protection on `main` requires CodeRabbit's status to have run and every
review thread to be resolved (CLAUDE.md, "Review lifecycle"). GitHub cannot tell a
thread that was answered from one that was clicked away. This skill is the answer.

## 0. Identity first — never a work account

```bash
GH_TOKEN=$(gh auth token --user LucaLovagnini) gh api user --jq .login   # must print LucaLovagnini
```

The machine's active `gh` login is a work account; the personal one is in the same
keyring and is used per command through `GH_TOKEN`, never by `gh auth switch`. Put
the prefix on **each** `gh` command that writes, and never `export` it: verifying a
finding means running a branch's tests or scripts, and an exported token would be
readable by that code. If the
check prints anything else, **stop writing to GitHub**. Reading still works without auth because the repository is
public:

```bash
curl -s "https://api.github.com/repos/LucaLovagnini/sensi-sat/pulls/<N>/comments?per_page=100&page=1"
# ...and page=2, 3, … until a page returns []
```

In that case write every reply into `<scratchpad>/pr-<N>-replies.md` (thread URL,
verdict, reply text) and hand it to Luca to post.

On Luca's machine `ghp` is the same prefix as a command (`~/.local/bin/ghp`):
`ghp api user --jq .login` is the check above. Where `ghp` is not installed, spell
the prefix out.

## 0b. Make sure the review ran — trigger it, every time

**CodeRabbit does not review this repository on its own any more.** Since
2026-11-24 it skips automatic reviews because the repository has too few stars,
and its check then concludes **skipped**. GitHub counts a skipped required check
as passed, so branch protection lets the pull request merge with no review at all
(CLAUDE.md #11: a skipped check is not a passed check). A paused review is the
same trap in another form: it posts **success** with "Review paused".

So, for every pull request, and again after every push that adds commits:

```bash
# what CodeRabbit recorded on the head commit; it uses a check run or a commit status
head=$(gh pr view <N> --json headRefOid --jq .headRefOid)
gh api repos/LucaLovagnini/sensi-sat/commits/$head/check-runs \
  --jq '.check_runs[]|select(.name=="CodeRabbit")|"\(.status) \(.conclusion) \(.output.title) | \((.output.summary//"")|split("\n")[0])"'
gh api repos/LucaLovagnini/sensi-sat/commits/$head/status \
  --jq '.statuses[]|select(.context=="CodeRabbit")|"\(.state) \(.description)"'

# anything other than a completed review: ask for one (prefix the token, as in step 0)
gh pr comment <N> --body "@coderabbitai review"
```

The two forms say "done" in different places, both seen on 2026-11-24:

| form | a real, finished review | not a review |
|---|---|---|
| check run (#16) | `completed success Finished \| Result: Success - Review completed` | conclusion `skipped`; `neutral` with "Review rate limited"; still `in_progress` |
| commit status (#15) | `success Review completed` | description "Review paused", or no status at all |

**Reviews are rationed.** On the free plan for public repositories CodeRabbit allowed
about one review an hour (observed 2026-11-24: #16 reviewed at 19:44, #17 refused at
19:46 with "next included review available in 57 minutes"). A refused review
concludes `neutral`, which GitHub also counts as passed. So: push all the fixes for
a round before re-triggering, review one pull request at a time, and when the
result says rate limited, trigger again once the time it names has passed.

The phrase to look for is **"Review completed"**: in a check run it is in the
summary's first line (the title just says "Finished"), and in a commit status it
is the description. CodeRabbit's "Review triggered" reply to the comment is only
an acknowledgement. Wait for the phrase, which takes a few minutes, then continue
to step 1. Skipped, paused or missing means not reviewed, whatever
GitHub's merge button says. The same rule holds at the end: **merge only when the
commit being merged carries "Review completed"** and every thread is answered. A
review of an earlier commit does not cover fixes pushed after it.

**One exception: a commit CodeRabbit is told to ignore.** When a push changes only
files that `path_filters` in `.coderabbit.yaml` leaves out (the figure-review record,
`data/**`, `docs/figures/**`, lock files), the trigger answers "Path filters excluded"
and the check stays *skipped* for good. Do not wait for it. Look back to the
last reviewed commit instead: if it carries "Review completed" and **every** commit
after it changes only such files, say so in the pull request and go on. If the whole
pull request is such files, no review is possible, and the owner decides the merge.

## 1. Read everything before answering anything

**Read every page.** A read that stops at the first page silently drops findings, and
then "every thread answered" is false. Fetch the review threads with their resolution
state (GraphQL, authenticated; `--paginate` follows `endCursor` for you):

```bash
gh api graphql -f query='query($n:Int!, $endCursor:String){repository(owner:"LucaLovagnini",name:"sensi-sat"){
  pullRequest(number:$n){reviewThreads(first:100, after:$endCursor){nodes{id isResolved path line
  comments(first:100){nodes{author{login} body url} pageInfo{hasNextPage}}} pageInfo{hasNextPage endCursor}}}}}' \
  --paginate -F n=<N>
```

`--paginate` follows the outer cursor only. For any thread whose `comments.pageInfo.hasNextPage`
is true, read the rest of that thread before judging it:

```bash
gh api graphql -f query='query($id:ID!, $endCursor:String){node(id:$id){... on PullRequestReviewThread{
  comments(first:100, after:$endCursor){nodes{author{login} body url} pageInfo{hasNextPage endCursor}}}}}' \
  --paginate -F id=<thread id>
```

CodeRabbit also puts findings on lines outside the diff and "nitpicks" in the review
body itself; read the review bodies (`gh api --paginate repos/LucaLovagnini/sensi-sat/pulls/<N>/reviews`) too.

**Fetch once, then work from the files.** Save the threads and review bodies to JSON
in the scratchpad with the token above, and give helpers (subagents, verification
passes) those files instead of GitHub. Unauthenticated GitHub API calls are capped at
a few dozen an hour; every helper of a sweep stalled on that cap, with no error beyond
"no progress". Helpers never need the network to judge a finding.

## 2. For each finding: verify, then one of three verdicts

Verify the claim against the code — reproduce it with a test or a one-off script
where it is cheap. A reviewer's claim is a hypothesis, not a fact.

| verdict | when | reply says |
|---|---|---|
| **fixed** | the defect is real | what was wrong, the commit that fixes it, the test that now guards it |
| **rejected** | the claim is wrong, or the change would make things worse | *why*, with the evidence — the number, the file, the CLAUDE.md item |
| **parked** | real but out of scope | the issue number it now lives in |

Rules specific to this repository:
- **Never "correct" a historical number** to match another (CLAUDE.md #24). A comment
  saying two figures disagree is answered by saying which is live and which is frozen.
- A suggestion to write a number as a word is always rejected (#23).
- A fix that changes a figure goes through the figure gate like any other: `pytest`,
  and `/verify-figures` if the review goes stale.
- Explain the domain in the reply when the finding touches it — the reply is read by
  Luca, who is learning the domain from exactly these exchanges.

## 3. Reply, then resolve

```bash
gh api repos/LucaLovagnini/sensi-sat/pulls/<N>/comments/<comment_id>/replies -f body='…'
gh api graphql -f query='mutation($t:ID!){resolveReviewThread(input:{threadId:$t}){thread{isResolved}}}' -f t=<thread id>
```

Resolve only after the reply is posted. Push fixes first, so the reply can name the commit.

**Before that push, if the fixes change code, run `/code-review` and wait for its result**
(CLAUDE.md, "Review lifecycle"). Fix what it finds, and run it again if those fixes change
code. Only then push and trigger CodeRabbit again: its reviews are rationed, so they are not
for problems that our own review finds.

## 4. Teach the reviewer

When the same wrong finding appears a second time, add a sentence to the matching
`path_instructions` entry in `.coderabbit.yaml` saying why it is wrong here. The
reviewer's false positives are a property of our instructions, and fixable there.

## Sweep pull requests

A `sweep/<part>` pull request (`scripts/review_sweep.py`) is never merged. Fixes go
on an ordinary branch with a pull request against `main`; the sweep thread's reply
links that pull request. Close the sweep pull request once every thread is
resolved, then `python scripts/review_sweep.py --delete --push --part <part>`.

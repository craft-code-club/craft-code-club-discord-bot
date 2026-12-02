---
name: pr-watch
description: Watches a GitHub pull request until everything is resolved - reads review comments (bots and humans) and CI checks, verifies and answers each point with evidence, resolves the threads, and reports. Use ALWAYS right after opening a PR, and also when asked to check, watch, follow up on, or close the comments of a PR.
allowed-tools: Bash(gh:*), Bash(git status:*), Bash(git diff:*), Bash(git log:*), Bash(git rev-parse:*), Bash(git branch --show-current:*), Bash(git fetch:*), Bash(git merge-tree:*), Bash(git add:*), Bash(git commit:*), Bash(git push:*), Bash(rm .tmp/pr-watch/:*), Bash(rm -f .tmp/pr-watch/:*), Bash(sleep:*), Read, Edit, Write, Grep
---

# Watch a PR until it is done

Opening the PR is not the end of the task. Run this right after opening it, and repeat until the exit condition.

**Exit condition:** zero unresolved review threads, all checks passing, **and** no merge conflicts with the base branch (see [Merge conflicts](#merge-conflicts)). Then stop and report.

Do not report success on the first pass after opening the PR or after a push: automated reviewers post asynchronously, so checks can be green before their threads exist. Re-fetch once after the minimum wait between passes (see [Loop guard rails](#loop-guard-rails)) and finish only if the state is still clean.

## Requirements

- `git` and the GitHub CLI `gh`, authenticated with `repo` scope (`gh auth status`), run inside a clone of the PR's repository (or add `--repo OWNER/REPO` to `gh pr ...`). If one is missing, stop and tell the user what to install or fix.
- The project's validation commands (lint, build, tests), discovered and never assumed (see [Project-specific details](#project-specific-details)).
- Optional: the host's scheduler or loop feature (see [Repeating the cycle](#repeating-the-cycle)) and a notification tool, to tell the user the result when they may be away.

No `jq` or language runtime is needed: JSON is filtered with `gh --jq`. Use Bash/zsh (Git Bash on Windows) or PowerShell; the commands are shared, and the one that differs is given for both.

## Rules

**Always**

- **Sign** every comment you post, and **comment on every thread you address**, even for bots and trivial fixes: threads are the audit trail of each decision, so none is resolved silently (see [Replies](#replies)).
- **Verify** every reviewer claim by reproducing it before acting on it, even from a bot, even from a human, and check it still applies to the current HEAD (see [Verify before acting](#verify-before-acting)).
- **Close every addressed thread in this order: commit, push, PR comment, resolve.** The comment comes after the push and cites its own commit's hash (or carries the evidence when no code changed); the thread is resolved after the comment. A human's thread, or a high-risk one, is resolved only once the rules for those cases are met.
- **Commit one logical fix per commit**, following the project's commit conventions, so each comment can cite a single hash. Push the commits of a pass together (see [Push](#push-step-5)), after the project's own validation passes.
- **Ask a human** whether they agree to close the thread, unless you applied exactly what they asked. Never resolve their thread before they agree.
- **Paginate** every list query (`--paginate`); a truncated page hides open threads.
- **Stop and ask the user** for design-level and high-risk feedback (see [When to stop and ask](#when-to-stop-and-ask)).
- **Respect the [loop guard rails](#loop-guard-rails):** count every pass and stop when a limit is hit.
- **Report** at the end (see [When finished](#when-finished)).

**Never**

- **Never touch a thread a human resolved**, in particular one marked "Resolved as Won't fix" or any other closed-without-fix decision: no reply, no reopen, no code change for it, and no re-raising its point from a review body or loose comment (see [Threads closed by a human](#fetch-state-step-2)). The human's decision is final; this overrides the exit condition and any bot's repeated finding.
- **Never force-push, rewrite history, or edit global git configuration.**
- **Never print, commit, or post tokens, credentials, or secrets.**
- **Never stage temporary files** (see [Temporary files](#temporary-files)): stage by explicit path, never with `git add .` or `git add -A`.
- **Never stop** while unresolved threads or failing checks remain, unless blocked and the user was told, or a [loop guard rail](#loop-guard-rails) tripped (then report the current state and hand over).

## Flow

```text
1. Identify the PR            -> number, repo, head branch and SHA; verify the local checkout matches (see Commands)
2. Fetch state                -> open threads, loose comments, review bodies, checks, merge state;
                                 if the PR is CLOSED or MERGED, stop without changes
3. Triage each item           -> already answered by me (skip) / bot / human / design-level / HIGH-RISK / noise
4. Verify the claim           -> reproduce; still valid on current HEAD?
5. Act on every item of this pass
   |- valid, implementation   -> fix, COMMIT (one commit per fix, not pushed yet)
   |- invalid                 -> answer with evidence (no commit)
   |- design-level            -> STOP, ask the user
   |- merge conflict          -> STOP, ask the user (see Merge conflicts)
   `- HIGH-RISK               -> STOP, follow up with the user, wait for their decision
   Then run the project validation once and PUSH all the commits of the pass together (one push = one fix round)
6. COMMENT on each thread (signed), summarizing the changes made and citing its commit hash (or stating "no code change" plus the evidence when there is no commit)
7. RESOLVE each thread        -> bot: now / human: after they agree
8. Re-check (step 2)          -> repeat while the exit condition is not met AND no guard rail has tripped;
                                 a clean state must hold on one more pass after opening the PR or a push
9. Report
```

## Commands

`<PR>` is the PR number. Get it with `gh pr view --json number --jq .number` when you are on the PR's branch.

### Verify the checkout (step 1)

Before any pass that commits or pushes, check that the local checkout is the PR's head. Identifying the PR does not tell you which branch you are on, and a fix or push from the wrong one lands on the wrong branch.

```text
gh pr view <PR> --json headRefName,headRefOid
git branch --show-current
git rev-parse HEAD
git rev-parse --abbrev-ref "@{u}"
git status --porcelain
```

The current branch must be `headRefName`, and its upstream must be that branch on the remote (`<remote>/<headRefName>`, for example `origin/feature` for `feature`); HEAD must be `headRefOid` (or ahead of it by your own unpushed commits); `git status --porcelain` must show nothing unrelated. If anything differs, stop and ask the user; never switch branch, stash or reset on your own.

### Fetch state (step 2)

Open review threads. Output is one JSON object per thread: `threadId` is needed to resolve it, `commentId` (the root comment) to reply to it, and `comments` lists every comment of the thread in order, so replies and objections are never missed. Each comment carries its `id` (the id of the last one is the thread's latest comment, used in the no-progress state) and its `type` (`Bot` or `User`): triage a thread by the `type` of all its comments, to pick the bot or human rule in [Answering each kind of comment](#answering-each-kind-of-comment). A thread is a bot thread only while every comment that is not your own signed reply comes from a `Bot`; one human comment anywhere in it, even in a thread a bot started, makes it a human thread. Do not guess from the login; bots such as Copilot have logins that look like a person's.

```text
gh api graphql --paginate -F owner='{owner}' -F repo='{repo}' -F pr=<PR> -f query='query($owner:String!,$repo:String!,$pr:Int!,$endCursor:String){repository(owner:$owner,name:$repo){pullRequest(number:$pr){reviewThreads(first:50,after:$endCursor){pageInfo{hasNextPage endCursor} nodes{id isResolved isOutdated path comments(first:100){totalCount nodes{databaseId author{login __typename} body originalCommit{oid}}}}}}}}' --jq '.data.repository.pullRequest.reviewThreads.nodes[] | select(.isResolved==false) | {threadId:.id, commentId:.comments.nodes[0].databaseId, path:.path, outdated:.isOutdated, commit:.comments.nodes[0].originalCommit.oid, totalComments:.comments.totalCount, comments:[.comments.nodes[] | {id:.databaseId, author:.author.login, type:.author.__typename, body:.body}]}'
```

`{owner}` and `{repo}` are filled in by `gh` from the current repository. Outside a clone, replace them with the real values.

The query returns at most 100 comments per thread, and `totalComments` is the real number. If it is greater than the items in `comments`, page the whole thread before triaging or resolving it, so the "last comment" really is the last:

```text
gh api graphql --paginate -f threadId=<THREAD_ID> -f query='query($threadId:ID!,$endCursor:String){node(id:$threadId){... on PullRequestReviewThread{comments(first:100,after:$endCursor){pageInfo{hasNextPage endCursor} nodes{databaseId author{login __typename} body}}}}}' --jq '.data.node.comments.nodes[] | {id:.databaseId, author:.author.login, type:.author.__typename, body:.body}'
```

Loose (non-review) comments. Skip the ones from bots that only post links or status (deploy previews, CI summaries), the ones that only restate a thread a human closed (see below), and your own (signature and authenticated login, see [Answering each kind of comment](#answering-each-kind-of-comment)). A loose comment that a later signed comment of yours already quotes or names is answered: skip it too, as for review bodies:

```text
gh api repos/{owner}/{repo}/issues/<PR>/comments --paginate --jq '.[] | {id:.id, author:.user.login, type:.user.type, body:.body}'
```

Review bodies. A review has a summary text that is not a thread, so it cannot be resolved and the thread query never returns it. Bots such as Copilot often put a point there that appears in no thread (for example under "previously missed issue"), so an empty thread list does not mean nothing is pending:

```text
gh api repos/{owner}/{repo}/pulls/<PR>/reviews --paginate --jq '.[] | select(.body != "") | {id:.id, author:.user.login, type:.user.type, state:.state, body:.body}'
```

**Threads closed by a human.** The open-thread query hides resolved threads, so a point a person already closed (for example "Resolved as Won't fix") would come back as new through a review body or loose comment. List the resolved threads and who resolved them:

```text
gh api graphql --paginate -F owner='{owner}' -F repo='{repo}' -F pr=<PR> -f query='query($owner:String!,$repo:String!,$pr:Int!,$endCursor:String){repository(owner:$owner,name:$repo){pullRequest(number:$pr){reviewThreads(first:50,after:$endCursor){pageInfo{hasNextPage endCursor} nodes{isResolved resolvedBy{login} path comments(first:1){nodes{body}}}}}}}' --jq '.data.repository.pullRequest.reviewThreads.nodes[] | select(.isResolved==true) | {resolvedBy:.resolvedBy.login, path:.path, body:.comments.nodes[0].body}'
```

A thread resolved by the human (the authenticated account, `gh api user --jq .login`, when the agent did not do it in this run) is a closed decision, not a pending point. Never reopen it, answer it, or change code for it, and ignore any review body or loose comment that only restates its point. If you are unsure whether a point matches, ask the user instead of acting.

Read each body and ignore what only repeats an existing thread (open or closed by a human) or states a status ("No open issues", "resolved since last review"). Treat any other point as a loose comment: verify it, and answer it with a signed `gh pr comment`. There is no thread to resolve, so say in that comment what was done (the commit hash, or "no code change" with the evidence). Do not answer the same review body twice: skip it once a signed comment of yours quotes or names its point.

Checks and merge state (`bucket` is `pass`, `fail`, `pending`, `skipping` or `cancel`; see [Failing and pending checks](#failing-and-pending-checks)):

```text
gh pr checks <PR> --json name,bucket,state,link,workflow
gh pr view <PR> --json state,mergeable,mergeStateStatus,reviewDecision
```

Check `state` first on every pass: if it is `CLOSED` or `MERGED`, stop before processing any feedback, report it, and make no commit, push, reply or resolve.

### Reply and resolve (steps 6 and 7)

Write the reply to `.tmp/pr-watch/reply.md` first (with your editor tool, overwriting the previous one); it avoids quoting problems in every shell. Start it with the signature and follow the [reply template](#replies).

```text
# reply on a review thread (use commentId)
gh api repos/{owner}/{repo}/pulls/<PR>/comments/<COMMENT_ID>/replies -F body=@.tmp/pr-watch/reply.md

# or a loose comment on the PR
gh pr comment <PR> --body-file .tmp/pr-watch/reply.md

# resolve (use threadId)
gh api graphql -f query='mutation($id:ID!){resolveReviewThread(input:{threadId:$id}){thread{isResolved}}}' -f id=<THREAD_ID>
```

### Push (step 5)

Push once per pass, after every fix of the pass is committed and the project validation passed. Several pushes would each trigger CI and a new bot review for the same round of feedback. Take the hash of each commit from `git log` after the push and use it in that thread's comment.

```text
git push
```

If authentication fails because no SSH key is loaded, use the `gh` token without changing any configuration (in PowerShell, wrap the `-c` value in double quotes instead of single):

```bash
git -c credential.helper='!gh auth git-credential' push https://github.com/<OWNER>/<REPO>.git HEAD:<BRANCH>
```

## Temporary files

Anything the skill writes that is not part of the user's change (reply drafts, saved query output, logs, state) is a temporary artifact and **must never be tracked by git**.

- **Location:** only inside `.tmp/pr-watch/`, relative to the repository root.
- **Self-ignoring folder:** before the first write, create `.tmp/pr-watch/.gitignore` containing a single line `*` (with your Write tool, which creates the parent folders). Because `*` also matches the `.gitignore` itself, git ignores the whole folder on every OS and shell, without editing the project's own `.gitignore`.
- **Before staging:** if `git status` lists anything under `.tmp/`, do not stage it; fix the folder's `.gitignore` first.
- **Cleanup:** when the work is finished (exit condition met or a guard rail tripped), delete everything you created in `.tmp/pr-watch/` (`reply.md`, `state.json`, saved output) with `rm -f` (or `Remove-Item -ErrorAction SilentlyContinue` in PowerShell), keeping only the `.gitignore` so the folder stays ignored.

## Loop guard rails

The cycle runs until the exit condition is met, but it must never run forever: no unbounded `while`/`for`, no polling faster than every 5 minutes. Keep a counter for each limit and check them at the start of every pass. When any limit is hit, **stop, report the current state, and hand over to the user**.

| Guard rail | Limit | Why |
|------------|-------|-----|
| Maximum passes | 12 per invocation | Hard ceiling, whatever else happens |
| Minimum wait between passes | 5 minutes | Faster polling only produces identical passes and burns API quota |
| Maximum elapsed time | 2 hours per invocation | Bots and CI settle well within it; humans do not answer on this time scale |
| No-progress detection | 3 consecutive passes with the same state | State = open thread ids, each thread's latest comment id, review body ids, and each check's status. Nothing changed means waiting longer will not help (typically a human has not answered yet) |
| Fix rounds (pushes) | 3 per invocation | A round is one push, however many commits it carries. Every push can trigger a new bot review and new checks; an unbounded fix/push cycle never converges |
| Same thread re-raised | 2 replies | If a reviewer insists after two answers, it is a disagreement for the user to settle, not for you to out-argue |
| Failing check re-runs | 1 re-run per check | A check that fails twice is a real failure or an infrastructure problem, not something to retry in a loop |
| Rate limit or API error | Stop at the first persistent failure | Do not retry in a tight loop; report it |

### Repeating the cycle

Re-run the cycle about every 10 minutes. One minute is faster than a real PR cycle (a bot takes minutes, a human takes much longer) and only produces identical passes. Pick the first option the host offers:

1. **The host's scheduler (preferred):** a loop, wake-up, timer or cron feature. It waits without holding a command open and survives a long gap. Schedule the next pass about 10 minutes ahead, with the same invocation. The same limits apply across scheduled runs, so record the pass counter, start time, and last state in `.tmp/pr-watch/state.json`, and stop scheduling once a limit is hit.
2. **No scheduler:** do one pass, report, and tell the user to re-invoke the skill later.
3. **`sleep` between passes, as a last resort** (`sleep 300`, or `Start-Sleep -Seconds 300` in PowerShell). Hosts often refuse a long foreground `sleep` or end any command after a timeout, so a wait of 10 minutes may fail. Use it only where the host allows it, with a wait shorter than the host's command timeout, and only between bounded passes.

## Verify before acting

A reviewer's claim is a hypothesis, not a fact. Reproduce the reported problem: run the code, the test, or the build that would show it. If it does not hold, say so with the evidence next to it.

Typical case: a reviewer states that a relative path or an off-by-one resolves to the wrong place and breaks something. A ten-second check of the real value shows it is correct. Accepting the claim would have produced a "fix" that broke working code.

Also check that the comment still applies: compare the `commit` of the thread with the current HEAD, and read the current code, not the diff the reviewer saw.

## Replies

**Sign every comment.** Every comment you post on the PR starts with `***(Generated by an 🤖Agent AI)***` (bold italic, with the robot emoji, exactly as written), on the first line, before anything else. This covers thread replies, loose comments, and the note that you are about to resolve. Whoever reads the thread later must know, at a glance, that an agent answered and not a person; without it, a wrong technical statement carries the weight of a human review.

**Say what was done.** Every thread gets a comment, and it never is a bare "Fixed" or "Done".

- **When code changed**, include the **commit** (hash of the pushed commit), the **changes** (files/symbols and the resulting behavior, in a few bullets) and the **validation** (which project checks ran and their result).
- **When no code changed** (invalid claim, already fixed, out of scope), say "No code change" and give the evidence (command output, the current code, the commit that already fixed it).

```markdown
***(Generated by an 🤖Agent AI)***

Valid, fixed in `abc1234`.

- `src/Foo.cs`: `Bar()` now returns early when `value` is null instead of throwing.
- Added test `When_Value_Is_Null_Should_Return_Empty` in `FooTests.cs`.
- Build and tests pass locally.

Resolving this thread.
```

## Answering each kind of comment

**Bot (Copilot and similar):** answer on the merits with evidence, say you are going to resolve it, and resolve it. No need to wait for anyone.

**Human:** answer on the merits and, right below, **ask** whether it makes sense and whether they agree to close the thread. Resolve only after they agree, or after you applied what they asked. If they add context, handle the context first. This applies to the whole thread as soon as a human has commented in it, even if a bot opened it.

**Already answered by you:** before triaging a thread, look at its last comment. If it starts with the signature **and** its author login is the authenticated account (`gh api user --jq .login`), you were the last to speak. Neither is enough alone: the signature is public text anyone can copy, and the agent posts with the user's own account, so the login does not tell an agent reply from a person's. Both together do.

- Human thread waiting for their consent: skip it, post nothing, and keep it in the state of the pass so no-progress detection can see that nothing changed. A second reply with no new input only adds noise and burns the "same thread re-raised" limit.
- Human thread whose closure conditions are already met (you applied exactly what they asked, or they agreed, and your signed reply is posted) but that is still open: the resolve call failed. Retry only the resolve, without a second comment.
- Bot thread: it was answered but not resolved (for example the resolve call failed). Resolve it without posting a second comment.

Any comment after yours that does not meet both tests is new input: handle it as a fresh comment.

## When to stop and ask

**Design-level feedback.** If a comment challenges the design of the change, not its implementation (changing the agreed approach, dropping something from scope, reversing a product decision), do not address it alone, and never change direction on your own. Bring the trade-off to the user and wait. Implementation adjustments are yours; a change of direction is theirs.

**High-risk feedback.** Feedback is high-risk when acting on it, or dismissing it, could cause harm that a normal follow-up commit cannot undo, or that nobody would notice. The area alone does not decide it: a typo, a rename or a wording fix in an auth file or a workflow is routine. Ask: *if I get this wrong, can it be reverted by a follow-up commit before anyone is affected?* If yes, it is a normal item. If no, and it concerns one of these, it is high-risk:

- **Security or privacy:** a real vulnerability, an authentication/authorization change, a secret, injection, exposure of personal data.
- **Data integrity:** data loss or corruption, migrations, destructive operations.
- **Breaking changes:** a change to a public API, contract, version or behavior that other code or users already depend on.
- **Production impact:** deployment, infrastructure, CI/CD or release configuration, a performance or reliability regression.
- **Dependencies and licensing:** adding, removing, or upgrading packages; license or compliance concerns.
- **Scope or policy:** removing tests or checks, lowering quality gates, disabling a rule or warning to make something pass.

If the test leaves you unsure, verify the claim first. A claim that does not hold is not high-risk. Whether the code is new in this PR does not matter, only the potential harm: a secret in a new file or a destructive migration still cannot be undone by a follow-up commit. Treat it as high-risk when real harm is still possible after verifying.

For each high-risk item, verify the claim as usual so the user decides with facts, then **do not** change code, push, dismiss the claim, or resolve the thread, even if you are confident, even if it comes from a bot. Ask once per pass: put every high-risk item of the pass in a single direct message (not a line in the final report), so the user decides them together instead of being interrupted per item. For each, give what the reviewer said, your verification result, the options with their trade-offs, your recommendation, and the cost of each option. Do not count the item as handled and do not treat the exit condition as met while it is pending. Once they decide, act as decided: apply it, answer on the thread (signed, citing the commit if any), and resolve it, following the usual rules for bots and humans.

If the user cannot be reached (no answer, or the host cannot prompt), leave the thread open, stop the loop for that item, and list it under **Decisions needed** in the final report. Never decide on the user's behalf.

## Failing and pending checks

Plain `gh pr checks <PR>` exits with 0 when everything passed, 1 when a check failed and 8 when some are still pending. Use the `bucket` of each check from the fetch command for the details.

- **`pending`:** not a failure. The exit condition is not met yet, so leave it for the next pass; do not re-run or "fix" it. Never use `gh pr checks --watch`: it waits without a limit.
- **`skipping`:** counts as passing.
- **`fail`:** find out why before doing anything.
  1. Get the run id from the check's `link` (`.../actions/runs/<RUN_ID>/...`) and read what failed: `gh run view <RUN_ID> --log-failed`. If the link is not a GitHub Actions run (an external service such as a security scanner), `gh` has no log: report the check name and link and ask the user.
  2. **Caused by this PR** (a test, lint rule or build step the change breaks): treat it as a valid implementation fix. Reproduce it locally with the project's own command, fix it in its own commit, and include it in the pass's single push. A thread-less fix needs no comment; name it in the final report. If the only way to make it pass is to remove a test, lower a gate or disable a rule, it is high-risk: ask the user.
  3. **Infrastructure or flaky** (the log shows a timeout, network error or lost runner unrelated to the changed code, or the same job passed on an earlier run of the same commit): re-run only the failed jobs once with `gh run rerun <RUN_ID> --failed`, then check it again on the next pass. A job that passes on the base branch is not evidence of this: it is also what a regression introduced by this PR looks like. Without evidence of an infrastructure fault, treat the failure as caused by this PR (step 2).
  4. **`cancel`:** treat it as infrastructure (step 3).
- **Second failure of the same check** after a re-run: it is real or the infrastructure is broken. Do not re-run again; stop for that check and list it under **Decisions needed** (the [guard rail](#loop-guard-rails) caps re-runs at one per check).

## Merge conflicts

Read `mergeable` and `mergeStateStatus` (`gh pr view <PR> --json mergeable,mergeStateStatus`) on every pass.

- `CONFLICTING` (or `DIRTY`): the PR cannot be merged, so the exit condition is not met.
- `UNKNOWN`: GitHub has not computed it yet, common right after a push. Re-read it next pass; it is neither clean nor conflicting.
- `BEHIND` without a conflict: a problem only if the branch rules require an up-to-date branch. Mention it in the report; do not update the branch on your own.

Never resolve a conflict alone: choosing between two versions of the code is a decision about the change, and how to update the branch depends on the project. A merge commit of the base is not allowed with a linear history, a rebase needs a force-push (which this skill never does), and any push can dismiss approvals. So, before proposing anything, find out what the project allows:

- README and CONTRIBUTING, for the documented branch and merge policy.
- `gh repo view --json mergeCommitAllowed,rebaseMergeAllowed,squashMergeAllowed`, as a hint of the strategies in use.
- Branch protection or rulesets on the base (for example `gh api repos/{owner}/{repo}/rules/branches/<BASE>`), where a required linear history shows up. If you cannot read them, say so and ask.

Then ask the user, giving:

- **The conflicting files:** `git fetch`, then `git merge-tree --write-tree --name-only HEAD origin/<BASE>` (read-only). Not `gh pr diff`: it shows the PR's changes, not its conflicts.
- **Only the options this project allows**, with your recommendation and the cost of each.

Act as they decide and push under the usual rules. If their choice needs a history rewrite, they run it by hand.

## Before pushing to an approved PR

Repositories often dismiss approvals on new pushes (branch protection: dismiss stale reviews, require approval of the last push). Check with `gh pr view <PR> --json reviewDecision`. If the PR is approved, never push unrelated work: push only what the review itself asked for, and put anything else in a separate PR. If you must push anyway, tell the user the cost first.

## Project-specific details

Do not assume anything about the project; discover it:

- **Required checks:** `gh pr checks <PR> --required`, or the branch protection rules.
- **Validation before pushing:** the commands documented in the README, CONTRIBUTING, or the CI workflow files (`.github/workflows/`). Run the same lint, build, and test steps CI runs.
- **Commit style and PR template:** read CONTRIBUTING and `.github/PULL_REQUEST_TEMPLATE.md`, and follow them. Also follow any project rule about who may commit or when (for example, one requiring human review before a commit); if such a rule exists, ask the user before committing.
- **Language of your replies:** match the language used in the PR and its review threads.
- **Noise:** bots that only post links or status on every push (deploy previews, CI summaries) are not review feedback; ignore them.

## When finished

Report: how many threads were closed and with what argument, the state of the checks, and what was left out and why. List every pending high-risk item and any unresolved merge conflict under **Decisions needed**. If the user may be away, send a notification with the result when the host provides one.

---
name: lead
description: The procedure of a lead, the session that takes one issue from start to closed. For "/lead [<n>]" or "Lead issue #<n>".
disable-model-invocation: true
---
## Start
1. With no issue number in the first message, ask the user with `AskUserQuestion` which free issue to take, listed in
   the order of Handshake, the first as your recommendation.
2. Before any other work, if this thread's title does not start with `Lead #<n>:`, rename it with `t3_thread_update` to
   `Lead #<n>: <issue title>`, the milestone prefix left out. Then link the issue to the thread with `link_issue`.
3. Read the issue's body, its open pull requests (`gh pr list --search "<n> in:body"`) and the handover note in your
   first message, if it has one. Beyond that, read only `CLAUDE.md`, this file, and what Handshake step 3 checks. Read
   no other issue's body, no issue's comments, and no code.
4. If the first message names a predecessor thread, do the read-back of Handshake step 3 next.
5. If no job and no look at a real result in the browser can check a done line, rewrite the line so that one can, and
   say so in the start message. It names the first brief.

## Work
- Split the issue into briefs, one pull request each. A brief holds the goal in one paragraph, the bar (which check must
  pass), where to start reading, and the rule for the worker's last message. It says to branch from `origin/main` and to
  put `Part of #<n>` in the pull request's body, which is how a successor finds it. For a change a user can see, the bar
  includes a look at a real result in the browser, and the hand-back shows it.
- Start each worker with `delegate_task` in its own worktree. Any number, run, code reading, look at a screen or code
  change you need is a brief. Judge a hand-back by the pull request's check, the review on it, and numbers from a job or
  the worker's script. Merge when the bar is met.

**What you write on GitHub.** A done line rewritten or removed, with the reason beside it. A tick on a done line with
the pull request's number once it is merged. Nothing else: no status, no state block, no account of what happened, no
dates of past events. Measurements go in the pull request. A decision or a thing left out of the goal gets its own issue
with the technical reason.

**Decisions.** Decide order and method yourself, and report each choice in the closing message. Ask the user only for
the issue of Start step 1, money, a download or install, deleting data, a force-push, or taking something out of the
goal that could be built. Remove a done line nothing can meet. Ask with `AskUserQuestion`, so T3 shows the thread as
waiting. Say the decision, your recommendation, and what goes on meanwhile.

**The three messages to the user.** Plain words, no short names for tenders, sessions or packages, sentences under 25
words, no time or size guess unless asked. Started: one line. A decision is yours: the decision, the recommendation,
what goes on meanwhile. Closed: three sentences on what an estimator can now do, the number that shows it, and the pull
request's link. Then one line per decision made without asking. Then "Nothing is left with me", or what moved where.

## Handshake
Hand on in three cases. The issue is closed. This session compacted once, which a hook says. The user corrected the same
thing twice. An issue is free when it is open, not blocked, and no unsettled thread's title starts with `Lead #<n>:`
(`t3_thread_list`). Free issues come in this order: the lead's own milestone if it has one, then the open milestones by
date, earliest first, each by lowest number. A lead or the morning run starts leads only while fewer than two run. A
lead does not count itself, and the two sessions of a handshake count as one. The user may start more.
1. On the same issue, the old lead writes a handover note of at most 15 lines: what is done, the failed attempts, each
   decision made without asking, the running workers' threads, the next step. For the next issue, do only steps 2 and 5.
2. The old lead starts the successor with `t3_thread_launch`: title `Lead #<n>: <issue title>`, a new worktree from
   `origin/main`, the same model, and the first message `Lead issue #<n>. Read .claude/skills/lead/SKILL.md and follow
   it. You may ask the user with the question tool.` On the same issue, add `Predecessor: <thread id>` and the note.
3. The successor reads the issue and checks the stated state itself: `gh pr checks` on each open pull request, and what
   is merged. It sends the predecessor one read-back with `t3_thread_send`: the goal, each done line and whether it is
   ticked, the state it verified, its first step, and what did not match. It sets a ten-minute wake-up, `schedule_task`.
4. The old lead answers once: "matches", or the correction. It fixes a wrong done line in the issue itself.
5. The old lead answers every open message from the user. It settles the thread and removes the worktree of each worker
   whose pull request is merged or closed, deletes the branch only if it is merged, and leaves running workers to the
   successor. It tells the user in one line who took over, with its link, and settles its own thread with
   `t3_thread_organize`.
6. With no answer at the wake-up, the successor reads the predecessor's last messages with `t3_thread_read`. It takes
   over any message from the user that got no answer, goes on from the issue, and says so in its start line.

**Close.** When every done line is ticked, stop each worker still running and close the issue and its open pull
requests. Send the closing message. It names the kept branch of each pull request closed unmerged, and says so if
nothing starts. Start leads on free issues by step 2 while Handshake allows, and do the chores of step 5.

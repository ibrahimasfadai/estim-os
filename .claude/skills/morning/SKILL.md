---
name: morning
description: The procedure of the run each morning at 07:00. It writes one goal update for each open milestone and asks the user which goal to start. For "Morning run".
disable-model-invocation: true
---
The run's checkout may be behind `origin/main`, so it reads every file with `git show origin/main:<path>`, after
`git fetch origin`. It writes nothing on GitHub and changes no file.

## Gather
1. Pin this thread with `t3_thread_organize`. `t3_thread_list` gives this thread's id and the unsettled lead threads.
2. Read this thread's previous update with `t3_thread_read`. "Since" starts at its time, or a day ago if there is none.
3. List the open milestones with `gh api 'repos/{owner}/{repo}/milestones'`. Order them by date, earliest first. Those
   without a date follow, by number.
4. For each, `gh issue list --milestone "<title>" --state open --json number,title,body,blockedBy`. Count the ticked and
   the open done lines in the bodies' `## Done` sections.
5. `gh pr list --state merged --search "merged:>=<since>" --json number,title,body`. A pull request belongs to the
   milestone of the issue its body names, open or closed: `gh issue view <n> --json milestone`.
6. What waits for the user: a question in a lead's thread, from `t3_pending_request` with `list`.

## The update
The update comes first. One block for each milestone, in the order above:

```
### <milestone title>
- Goal: <the milestone's description, in one sentence>
- Done lines: <ticked> of <all> in <n> open issues
- Merged since <since>: #<n> <title>, or nothing
- Waits for the user: <the question, with its thread's link>, or nothing
- Next issue: #<n> <title>, or none
```

The next issue is the milestone's lowest-numbered open issue that no open issue blocks, where no unsettled thread's
title starts with `Lead #<n>:`. Then one line: the lead threads that run, with their links. Sentences stay under 25
words. Give no time or size guess, and no short names for tenders, sessions or packages.

## The question
The run ends with one `AskUserQuestion`: which goal to start. It has one option for each milestone's next issue, at
most four, in the order above. An option's label is `#<n>` and a few words. Its description is a one-line reason from
the issue's body. With one next issue, add the option "Start nothing". With none, ask nothing.

On the user's answer, check that the issue is still open and has no unsettled `Lead #<n>:` thread. Then start one
session with `t3_thread_launch`: title `Lead #<n>: <issue title>`, a new worktree from `origin/main`, and the first
message `Lead issue #<n>. Read .claude/skills/lead/SKILL.md and follow it. You may ask the user with the question
tool.` Give its link in one line. Without an answer, start nothing.

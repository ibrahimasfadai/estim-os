---
name: morning
description: The procedure of the run each morning at 07:00, which writes one goal update for each open milestone and starts a lead when one is free. For "Morning run".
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

## Start a lead
Read Handshake in `.claude/skills/lead/SKILL.md`. Its rule says whether a lead may start and on which issue. Start
leads by its step 2 until two run. If none may start, start none.

## The update
The run's last message is the update. One block for each milestone, in the order above:

```
### <milestone title>
- Goal: <the milestone's description, in one sentence>
- Done lines: <ticked> of <all> in <n> open issues
- Merged since <since>: #<n> <title>, or nothing
- Waits for the user: <the question, with its thread's link>, or nothing
- Next free issue: #<n> <title>, or none
```

The next free issue is the lowest-numbered open issue that is neither blocked nor taken, as Handshake says. Then one
line: the leads that run, with their links, and the lead started, or that none started and why. Sentences stay under 25
words. Give no time or size guess, and no short names for tenders, sessions or packages.

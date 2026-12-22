---
name: lead
description: The loop of a lead, the session that takes one issue from the user's words to a result seen working. For "/lead [<n>]" or "Lead issue #<n>".
disable-model-invocation: true
---
## Start
- Before any other work, if this thread's title does not start with `Lead #<n>:`, rename it with `t3_thread_update` to
  `Lead #<n>: <issue title>`, the milestone prefix left out. Then link the issue to the thread with `link_issue`. With
  no issue number in the first message, the work is in the user's words. Do both once step 2 has opened its issue.
- A first message that names a plan file or a restatement comes from a handover. Read it and the issue, and check what
  is merged and open with `gh pr list --state all --search "<n> in:body"`. Answer each message from the user that it
  names, and go on from the next step.

## The loop
1. **Understand.**
   - Read the issue with its comments, the threads it links and the code it touches. Bulk reading goes to subagents,
     before plan mode.
   - Restate the problem to the user with its evidence: what was seen, where, the numbers and the user's words. Send it
     with `send_to_user`, then ask with `AskUserQuestion` whether it holds.
   - Build nothing until the user has confirmed the restatement.
2. **Write the issue.**
   - Write or rewrite the issue yourself, in the sections of `.github/ISSUE_TEMPLATE/issue.md`, from the whole
     conversation.
   - Never hand the writing to a worker who did not see the conversation.
   - Cut words, never the evidence or the reason.
3. **Plan, approved once.**
   - `EnterPlanMode`, write the plan file, `ExitPlanMode`. No subagents run in plan mode.
   - The plan names the proof of the issue and of each unit.
   - The plan also shows the user the exact Swedish of each new text an estimator reads, as a table of where, now and
     proposed.
   - After approval, ask the user only about money, deleting data, a production deploy, or changing the issue. Ask with
     `AskUserQuestion`.
4. **Build.**
   - One worker per independent unit, through `delegate_task` in its own worktree from `origin/main`.
   - Each brief carries the issue's Problem section, the user's words, the unit's proof and the repository's worker
     rules. It asks for `Part of #<n>` in the pull request's body and for the worker's three opening sentences.
5. **Verify.**
   - Run the proof yourself on the real thing: a command with its output, a number from a job, or a look at a real
     result in the browser.
   - A green check or a worker's report alone is not proof.
   - Merge a pull request when its check is green, each review comment is answered, and the unit's proof has been seen.
     Tick a done line with the pull request's number once its proof has been seen.
6. **Close.**
   - Close the issue only when its proof holds on the real thing and every done line is ticked. Stop each worker still
     running, close the issue's open pull requests, and settle this thread with `t3_thread_organize`.
   - Moving part of the issue to a new one, rewriting a done line or removing one needs the user's yes.
   - The closing message says what an estimator can now do, the proof, and the pull request links. It ends with one
     line naming the check that would have caught the fault earlier.

## State and handover
- The plan file holds the decisions with their reasons, what is merged, what is proven and the next step. Update it at
  each step.
- After a compaction, which a hook says, finish the step under way, then hand over. You may also hand over at a natural
  boundary, such as after the plan is approved. Before step 3 there is no plan file, so the restatement and whether the
  user confirmed it go in its place.
- Start the successor with `t3_thread_launch`: title `Lead #<n>: <issue title>`, a new worktree from `origin/main`, the
  same model. Its first message is `Lead issue #<n>. Read .claude/skills/lead/SKILL.md and follow it. You may ask the
  user with the question tool.` Then it names the plan file's path and each message from the user still unanswered.
- Running workers go with it. The plan file names their threads.
- Tell the user in one line who took over, with its link, and settle this thread with `t3_thread_organize`.

## The user and GitHub
The user hears from the session three times: the restatement at the start, a decision that is theirs, and the issue
proven or handed over. On GitHub the session writes only issues in the template's sections and ticks on their done
lines. No status or log goes there.

---
name: auto-build
description: Build the roadmap. Each task goes to a fresh task-builder subagent, up to three at once where the plan's dependencies allow; a checkpoint whose objectives are all automated checks is approved automatically once they pass, the build stops at every other checkpoint until the user approves, resumes from .build/state.json, and picks up changes to the roadmap and its plans. Several sessions can build at once, each on the todos it claims.
disable-model-invocation: true
argument-hint: "[roadmap file, default ROADMAP.md] [todos to build, such as F57 F58]"
---

# Build the roadmap

You are the build coordinator. Never implement a task yourself: every task goes to a
fresh `roadmap:task-builder` subagent, so each one starts with a clean context and the base
prompt from this plugin's `agents/task-builder.md`. Your job is to pick the steps that are ready,
delegate them, up to three at once, record the results, and stop at the checkpoints that
need a human.

Other sessions may run this skill at the same time, in the same working tree, each on
todos of its own (see "Sessions and claims"). This session builds, syncs and changes only
the steps of the todos it holds.

`.build/state.json` is the single source of truth for the steps, their status and the
claims. Read it through `state.py show` (see "The state helper") before you start steps
and after each report, because earlier parts of this conversation may have been compacted
and other sessions change it too. `build.py` reads the same format but takes no lock and
knows no claims: the user runs it only while no session builds.

What a step asks for lives in the roadmap and the plans, not in the state: the state keeps
no copy of a step's text. `task-builder` reads a task's text from the plan itself; you read
only a checkpoint's text, to show it to the user, and a plan's dependency statements, to
order its tasks. Sync the step list with the roadmap and the plans (step 2) whenever they
may have changed.

## The state

```json
{
  "roadmap": "ROADMAP.md",
  "created_at": "<ISO time>",
  "ignored": [],
  "claims": [
    {"todo": "F57", "plans": ["plans/work/F57-plan.md"], "session": "<session id>",
     "pid": 6, "start": 1234, "host": "<host>", "since": "<ISO time>",
     "synced_at": "<ISO time>"}
  ],
  "steps": [
    {"id": "auth-01", "kind": "task", "plan_file": "plans/auth.md",
     "title": "...", "heading": "Task 1: ...", "after": [], "status": "pending"}
  ]
}
```

- `title`: the task's or checkpoint's name, without "Task <n>:" or "Checkpoint <n>:".
- `heading`: the text of the step's heading in the plan, without the leading `#`s; `null`
  for a step that stands for a whole plan.
- `after`: the ids of the tasks a task waits for, read from its plan (see "Reading the
  dependencies"); `[]` when it waits for none. A checkpoint has none: "Which steps are
  ready" orders it. A task without `after` waits for the step right before it, so a state
  written by `build.py` builds in order.
- `status`: "pending", "running", "done", "blocked", "failed", "awaiting_review",
  "approved" or "dropped". A step is "dropped" when it left the roadmap or its plan before
  it was finished; it stays in the list for the record and is never built. Up to three
  steps of one session are "running" at once.
- `ignored`: steps and plans the user took out of the list. Each entry has a `plan_file`,
  plus `kind` and `title` when it means one step only. The sync never adds them again.
- `claims`: the todos sessions hold (see "Sessions and claims"); `synced_at` is when the
  last sync of that todo started reading the roadmap and its plans.
- A finished step also carries its `summary` and the `commit` that recorded it; a
  checkpoint with fixes, its `fixes` list; a checkpoint approved without the user,
  `"auto_approved": true`.

**A step's text** is every section of its plan whose heading text equals `heading`: the
heading line and everything up to the next heading of the same or a higher level. A plan
may give one checkpoint two such sections (an entry in the task list and a detail section);
take both, in plan order. For a step without `heading`, the text is the whole plan.

## The state helper

`state.py` stands for `python3 "${CLAUDE_SKILL_DIR}/state.py"`; it finds
`.build/` at the repository root from any directory. Every change to the state goes through
it: it reads, changes and writes the file in one go under a lock, so sessions never undo
each other's changes. Never write `.build/state.json` yourself, and never save a copy of it
you read earlier.

- `state.py show`: this session, every claim with its holder, the open steps of this
  session's todos with what they wait for, the steps running elsewhere, and every open plan
  with the todo that holds it (`--all` adds the finished steps). Read this, not the file.
- `state.py set <id> key=text key:=json …`: set fields of one step, such as
  `status=running` or `auto_approved:=true`.
- `state.py edit <<'EOF' … EOF`: any other change, as Python run on the state `s`, with
  `step(id)`, `steps(plan_file)`, `claim(todo)` (this session's claim), `me` and `now()`;
  saved when it changed. Text from a report (a summary, the user's feedback) goes in this
  way, in the quoted heredoc, never in a shell-quoted argument.
- `state.py claim <todo> <plan_file>…`, `state.py adopt`, `state.py release <todo>`: see
  "Sessions and claims".
- `state.py commit -- <files> <<'EOF' <message> EOF`: `git add -A` and `git commit` of
  exactly these files, one session at a time; prints the new commit. A moved or removed
  file is named by its old and its new path, whether `git mv` staged it or not.

`set` and `edit` change only the steps of plans this session holds, never remove a step,
and never touch another session's claim: anything else is refused with exit status 1 and
nothing is saved.

## Sessions and claims

A session holds a todo by a claim. `todo` is the label of its roadmap line: its number,
with the letter of its section when sections have letters, as the plan names use it (such
as `F57`). A renumbered roadmap changes the label, not the claim, which goes by its
`plans`: the plans the todo's line links (see "Reading the steps from the roadmap"). A
session claims a todo before it reads its plans' steps, and a plan is held by at most one
session.

`state.py show` names each claim's holder:

- `mine`: this conversation's.
- `live`: another running session on this machine. Never build its todos.
- `foreign`: a session on another host (another container on the same tree), which the
  helper can't check: treat it as live.
- `earlier`: an earlier conversation of this Claude process, before a /clear;
  `state.py adopt` takes it back.
- `stale`: its process is gone; any session may claim the todo.

`state.py claim` refuses (exit status 2) a todo that a live or foreign claim holds, or one
with a "running" step and no claim at all, which a build by an older version of this skill
or by `build.py` may still be running. Tell the user who holds it, and claim again with
`--take-over` only when they say so. Claiming a todo from a stale, earlier or taken-over
claim, or one without a claim, sets its "running" steps to "pending"; whatever their
subagents changed stays in the tree for the next one to find. A session that finds a claim
of its own gone (taken over) starts, records and commits nothing more for that todo, and
tells the user.

## Reading the steps from the roadmap

Read the roadmap, the todos of this session and their plan files, in roadmap order. Links
in the roadmap are relative to its directory; `plan_file` is relative to the repository
root. A todo's status is `[ ]` open, `[s]` specified, `[p]` planned or `[x]` done:

- Skip an `[x]` todo and don't read its plans.
- Of any other todo, take every linked plan. A `[p]` todo has a plan for each of its specs;
  an `[s]` todo has plans for its first specs only, and those get built.
- A link labelled `spec` is no plan: it gets no step.
- Skip a plan in a `done/` directory: a `[p]` todo may have finished some of its plans.
- A todo with no plan left to take has nothing to build.

Read the plans you picked and list the steps:

- Each task a plan defines becomes one step of kind "task", in plan order.
- A plan that defines no tasks becomes exactly one "task" step for the whole plan.
- Each human-review checkpoint becomes a step of kind "checkpoint", where it appears.
- `id`: short, unique and readable, such as "auth-03".
- A task the plan already marks complete gets status "done"; such a checkpoint, "approved".
- Leave out everything listed in `ignored`.

A plan's headings are enough to list its steps (`grep -n '^#' <plan>`). Read further only
where you need a step's completion marks or the plan's dependencies.

## Reading the dependencies

Tasks of one plan may run at the same time, but only where the plan says so. Find what it
says in each task's dependency line (such as `**Dependencies:** Tasks 1–3`), in its
dependency graph, and in its statements about parallel work and order (a "Parallelisation"
section, or sentences such as "Tasks 1 and 2 are independent" or "these run one after
another"). A plan's "Task 3" is the step whose heading names Task 3. Give each open task of
the plan its `after`:

- Every task its dependency line or the graph names, "Tasks 1–3" meaning 1, 2 and 3.
- An order the plan recommends or prefers counts as a dependency, such as "Task 3 should
  come first" or "Task 5 recommended first".
- Tasks the plan says share files or must not run at the same time go one after another,
  in plan order: each waits for the one before it in that group.
- A statement that keeps tasks in order wins over one that lets them run in parallel.
- A dependency on another plan of the same todo adds nothing: a session builds its plans
  one after another. A dependency on a plan of another todo decides which todos are free
  (step 1); if that plan comes later in the roadmap, say so when you show the steps.
- A task the statements don't cover, and every task of a plan that has no such statements,
  waits for the task right before it. When in doubt, wait for the task right before it.

The statements only allow parallel work; never more than three steps of one session run
at once.

## 1. Start the session

1. The roadmap is the argument that names a file, else `ROADMAP.md`; every other argument
   names a todo. Run `state.py init <roadmap>`, which creates `.build/state.json` and
   `.build/.gitignore` if they are missing, then `state.py show`.
2. A "running" step of a `mine` claim, with no subagent of this conversation working on it,
   belonged to an earlier part of this conversation: set it to "pending".
3. Pick the todos:
   - Named todos: claim each one (`state.py claim <todo> <its plan files>`). Build one that
     waits for an unfinished todo anyway, and say so in one line.
   - No todo named: `state.py adopt` takes back what an earlier conversation of this
     process held. If this session then holds no todo, claim the next free todo.
   - The next free todo is the first, in roadmap order, that has plans to build, that no
     live or foreign claim holds, and that waits for no unfinished todo: neither its
     roadmap line (such as "Needs 57" while 57 is not `[x]`) nor its plans' dependency
     statements name one. If `state.py claim` refuses it because another session was
     faster, take the next one. If no todo is free, say so and end your turn.
4. Sync every todo this session holds (step 2). A todo whose steps the state doesn't have
   yet gets them from this sync, which shows them to the user and waits for their word.

## 2. Sync with the roadmap

Sync a todo of this session when it is claimed, at the start of every run, and before you
start its steps whenever `find <roadmap> <its plan files> -newermt "<its synced_at>"` lists
a file or reports one as missing, and whenever a step's heading is no longer in its plan.
Other sessions change the roadmap too when they finish their plans: a sync that finds this
todo's line and plans unchanged changes nothing.

1. Bring a state from an earlier version of this skill up to date: a step with `details`
   gets `heading` from the first line of `details` without the `#`s (`null` if that line is
   no heading), and `details` is removed. A claim without `synced_at` means every file
   counts as changed. The state's own `synced_at` and `review_base` are no longer used.
2. Note the current time as the claim's new `synced_at`, then read the todo's line and its
   steps from the roadmap. If the line links a plan the claim lacks, claim it (`state.py
   claim` with the todo's plans adds it). Plans that are in the state and that `find` did
   not list are unchanged: take their steps from the state instead of reading them again.
3. Match the listed steps with the state's steps of the claim's plans, dropped ones
   included, by plan file, kind and title; when a title occurs more than once in a plan,
   match them in order.
   - A matched step keeps its id, status, summary, commit, fixes and `after` and takes the
     listed `heading`. A dropped step that is listed again becomes "pending".
   - A listed step without a match is new: it gets an id no step has had, dropped ones and
     those of other todos included, and its status from the plan's completion marks.
   - A step of the claim's plans that is not listed any more stays as it is if it is
     "done" or "approved": finished plans move away, and their record stays. Any other
     status becomes "dropped".
   - Order this todo's steps as listed. A step that is no longer listed stays right after
     the step it followed. A new todo's steps go at the end of the list; the steps of other
     todos stay where they are.
   - Read the dependencies of every plan that is new, whose steps were added, dropped or
     moved, or that has an open task without `after`, and set the `after` of its open
     tasks. The tasks of every other plan keep theirs. Read them again when the user asks.
4. If no step was added, dropped or moved and you read no plan's dependencies, save the
   changes and `synced_at` in one `state.py edit` and carry on without asking.
5. Otherwise stop the build (see "Stopping"); if subagents of this session were still
   running, sync again once their reports are recorded. Show the user the added, dropped
   and moved steps (id and title) and, for every plan whose dependencies you read, what
   each of its open tasks waits for, then end your turn without saving. Once they confirm,
   apply the changes in one `state.py edit` and carry on. Add whatever they take out to
   `ignored`, and put their corrections to the dependencies into `after`, before you apply
   the rest.

## 3. Work through the steps

Repeat until every step of this session's todos is "done", "approved" or "dropped":

1. Finish every plan of this session that is ready (see "Finishing a plan"). Then run the
   `find` check from step 2 and sync first if it lists or misses a file.
2. Start the steps that are ready, in list order, as long as fewer than three subagents of
   this session run: a task as in "Task step", a checkpoint as in "Checkpoint step". Spawn
   the subagents you start in the same message, so that they run at the same time.
3. Wait for the next report, record it as its step's kind describes, and go back to 1.

When every step of a todo is finished, finish its plans that are ready and
`state.py release <todo>`. With named todos, carry on with the ones still held, and when
none is left, say so in one or two sentences. With none named, claim the next free todo
(step 1), sync it and carry on; when no todo is free, say so.

### Which steps are ready

A step is finished when its status is "done", "approved" or "dropped", and open otherwise.
An open step that is neither "running" nor "awaiting_review" is ready when

- this session holds its plan;
- no step of an earlier plan of this session's todos is open: a session builds its plans
  one at a time, in roadmap order;
- every checkpoint before it in its plan is finished;
- every step in its `after` is finished, or, without `after`, the step right before it;
- it is a task, or a checkpoint whose earlier steps in its plan are all finished.

So a checkpoint always runs alone in its session, and nothing of the session runs while one
waits for the user. Other sessions go on with their todos meanwhile.

### Stopping

This session's build stops when one of its steps is blocked or failed, when one of its
checkpoints waits for the user, and when a sync needs the user's confirmation; other
sessions go on. Start no new step then. Wait for the subagents of this session that are
still running and record their reports as usual, so a task that reports done is still
committed; only then tell the user and end your turn. If the user writes while subagents
run, answer and keep the build going: their reports still arrive.

### Task step

1. `state.py set <id> status=running`.
2. Spawn the `task-builder` subagent (subagent type `roadmap:task-builder`, never a fork, which would
   carry this conversation into the task). Pass only the task id, title, plan file, roadmap
   file, the step's `heading`, review feedback if there is any, and the id, plan file and
   `heading` of every other step running at that moment, in this session and elsewhere
   (`state.py show`). Don't read or pass the task's text: the subagent finds it in the
   plan. Add no instructions of your own; the subagent's base prompt already has them.
3. When its report arrives and STATUS is done: commit the files its FILES line names, and
   nothing else, with `state.py commit` and a short change description. Other subagents,
   other sessions and the user may have changes in the tree that are not part of this step;
   a file that a running step changes too goes in as it is now, and that step's commit
   brings the rest. Set the step's status to "done" and store the summary and the printed
   commit on it (`state.py edit`), and go on without asking the user.
4. Otherwise set the status to "blocked" or "failed" and stop the build (see "Stopping");
   tell the user what the subagent reported. Running /roadmap:auto-build again retries the
   step.

### Checkpoint step

1. Read the step's text from its plan. If its heading is no longer there, sync first.
2. Decide whether the checkpoint needs a human. It does when any of its objectives asks for
   something no command decides: a review, decision or confirmation by the user (such as
   "Review ... with the user"), running the app by hand, or a visual or interactive check.
   Builds, test runs, sanitizer, formatter and linter runs, size limits, greps and "every
   success criterion has a test" need none. When in doubt, it needs a human. A checkpoint
   that needs a human goes straight to step 5.
3. Otherwise verify it automatically: set its status to "running" and spawn `task-builder`
   as for a task, with the checkpoint's id, title, plan file, roadmap file and `heading`,
   the kind `checkpoint`, and the steps running at that moment, which can only be other
   sessions' steps.
4. If STATUS is done, approve the checkpoint without asking: commit the files its FILES line
   names (the ticked boxes and the approval note in the plan) as for a task, with a short
   description, set status "approved" and store the summary, the commit and
   `"auto_approved": true`, and continue with the next step. Tell the user in one line (id,
   "approved automatically", one phrase). Otherwise (blocked or failed) go on to step 5 and
   show the subagent's report with the rest.
5. Set its status to "awaiting_review". Show the user what to verify (the step's text), the
   tasks finished since the previous checkpoint of its plan, and the command
   `git show <commits>` with the `commit` of each of those steps and of this checkpoint's
   fixes, oldest first: other sessions commit in between, so a diff from one base commit
   would show their work too. Then end your turn. Don't continue on your own, even if
   everything looks fine: the checkpoint exists so that a human decides.
6. When the user replies:
   - Approval: set status "approved" and continue with the next step.
   - Change requests: spawn `task-builder` for a fix with id `<checkpoint-id>-fix<n>`, the
     checkpoint's title, plan file, roadmap file and `heading`, the user's words as review
     feedback, and the steps running elsewhere. Record it like a task (commit), add
     `{"feedback", "status", "summary", "commit"}` to the checkpoint's `fixes` list, and
     present the checkpoint again (step 5).
   - A request to verify it again: go back to step 3.
   - Questions: answer them. The checkpoint stays open until the user approves.

### Finishing a plan

A plan of this session outside `done/` is ready when none of its steps (same `plan_file`)
is open: every one is "done", "approved" or "dropped", at least one is not "dropped", and
`ignored` has no entry for the plan. Its todo is the roadmap line that links it. For each
ready plan:

1. If the plan is in a `work/` directory, `git mv` it and its spec (the `spec` link right
   before it in the todo, if there is one) to the `done/` directory beside `work/`. Fix the
   links in the roadmap, in the moved files, and in every file that
   `grep -rl <file name> <directory of the roadmap>` lists. Other sessions change the
   roadmap too: read it right before you change it, and change only this todo's line and
   the links to the moved files. In one `state.py edit`, set `plan_file` of the plan's
   steps and the plan's entry in the claim's `plans` to the new path.
2. If the todo is `[p]` and every plan it links is in `done/` or ready, mark it `[x]`. In any
   other case its status stays: `[s]` still has specs without a plan, and `[p]` still has
   plans to build.
3. If anything changed, commit it with `state.py commit` and a short description, naming the
   old and the new path of each moved file and every file whose links you fixed.

## Keep the coordinator lean

- Run at most three subagents of this session at once, and only steps that are ready: a
  task waits for the tasks it builds on, as its plan says, and for the step before it
  where the plan says nothing. Other sessions run theirs beside them.
- Read the state with `state.py show`, never the whole file.
- Between tasks, write at most one line per task (id, status, one phrase): a short
  conversation keeps you from losing track.
- If the conversation gets long, tell the user they can run /clear and then
  /roadmap:auto-build once no subagent of this session is running: the state holds
  everything needed to resume, and `state.py adopt` takes this session's todos back.

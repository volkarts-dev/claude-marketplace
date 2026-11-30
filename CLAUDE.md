# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this repository is

A local Claude Code plugin marketplace (`.claude-plugin/marketplace.json`) holding one plugin,
`roadmap` (`plugins/roadmap/`). The plugin is mostly prose: three skills, one subagent and a hook.
The only code is two stdlib-only Python 3 scripts. There is no build, no test suite and no linter.

The skills are user-invoked only (`disable-model-invocation: true`): `/roadmap:create-spec`,
`/roadmap:create-plan`, `/roadmap:auto-build`. They depend on the `agent-skills@addy-agent-skills`
plugin (declared in `plugin.json`) for `interview-me`, `planning-and-task-breakdown`,
`incremental-implementation` and `test-driven-development`.

## Commands

```sh
claude plugin validate plugins/roadmap                # manifest/frontmatter check
claude --plugin-dir plugins/roadmap                   # try a change in one session without touching the install
claude plugin tag plugins/roadmap                     # tag roadmap--v<version> after a release commit
```

A marketplace added from a local folder is read in place: edits take effect in the next session
or after `/reload-plugins`, without `claude plugin update`.

Smoke-testing the scripts (they need a git repo, and `state.py` needs a Claude process or
`CLAUDE_PID`):

```sh
T=$(mktemp -d) && git -C "$T" init -q && cd "$T"
export CLAUDE_PID=$$ CLAUDE_CODE_SESSION_ID=test-session
S=/path/to/plugins/roadmap/skills/auto-build/state.py
python3 $S init ROADMAP.md && python3 $S claim F1 plans/work/F1-plan.md && python3 $S show
echo '{"session_id":"test-session","cwd":"'"$T"'"}' | python3 /path/to/plugins/roadmap/scripts/session_label.py title
```

The hooks wrap `session_label.py` in `2>/dev/null || true`, so errors there are silent: test it by
piping JSON in as above.

## Releasing

Bump `version` in `plugins/roadmap/.claude-plugin/plugin.json`, add a `CHANGELOG.md` entry,
validate, commit, `claude plugin tag plugins/roadmap` (INSTALL.md section 4).

## Architecture

Workflow on a user's repository: a roadmap (default `ROADMAP.md`) lists todos marked `[ ]` open,
`[s]` specified, `[p]` planned, `[x]` done. `create-spec` writes a spec under `plans/work/` and marks
the todo `[s]`; `create-plan` writes a plan of tasks and checkpoints and marks it `[p]`;
`auto-build` builds the plans and moves finished ones to `plans/done/`.

`auto-build` (`skills/auto-build/SKILL.md`) is a coordinator that never implements anything
itself. It hands each task to a fresh `roadmap:task-builder` subagent (`agents/task-builder.md`),
up to three at once. It commits the files each one reports and stops at checkpoints that need a
human. Several sessions, also on other hosts sharing the tree, can build the same repository at
once, each on the todos it has claimed.

Contracts that span files. Changing one side means changing the other:

- **Coordinator ↔ task-builder.** SKILL.md passes exactly: id, title, plan file, roadmap file,
  `heading`, optional review feedback, optional kind `checkpoint`, and the steps running at the
  same time. task-builder ends with exactly four lines, `STATUS` / `SUMMARY` / `NOTES` / `FILES`,
  and never commits. The coordinator commits only the files in `FILES`. Both files define a
  step's text the same way: every plan section whose heading equals `heading`.
- **`.build/state.json` format.** Written only by `state.py`. Documented in SKILL.md ("The
  state"). Read by `scripts/session_label.py` (claims, step statuses). Also read by an external
  `build.py` that is not in this repo and takes no lock. INSTALL.md promises the format stays
  compatible with builds started by the earlier personal-skill version, and SKILL.md sync step 2.1
  migrates older states.
- **Status vocabulary.** `pending`, `running`, `done`, `blocked`, `failed`, `awaiting_review`,
  `approved`, `dropped`. `FINISHED = {done, approved, dropped}` is duplicated in `state.py` and
  `session_label.py`.

`state.py` (invoked as `python3 "${CLAUDE_SKILL_DIR}/state.py"`):

- Every change is one locked read-modify-write (`fcntl.flock` on `.build/state.lock`, atomic
  replace). `commit` uses a separate `git.lock` and retries while git's `index.lock` is held.
- `check()` refuses, with exit 1 and nothing saved, any `set`/`edit` that touches steps of plans
  the session doesn't hold, removes a step, or changes another session's claim. Exit 2 means a
  claim was refused.
- Claim holders (`mine`/`live`/`foreign`/`earlier`/`stale`) are decided from the session id plus
  pid, `/proc/<pid>/stat` start time and hostname. This is Linux-only by design.

`session_label.py` serves the `SessionStart`/`UserPromptSubmit` hooks (`title` mode, which sets
the session title). It is display only: nothing else reads it.

## Editing the prose

SKILL.md and task-builder.md are precise specifications, not loose guidance. They define terms
("ready", "finished", "open", a step's text) and refer to their own sections by quoted title
(for example "Sessions and claims", "Working beside other tasks"). Renaming a section or a term
means updating every reference to it. Keep the existing terse, plain style.

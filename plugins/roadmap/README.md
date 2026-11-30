# roadmap

Roadmap-driven development for Claude Code. A roadmap file lists todos; each todo gets a
spec, then a plan of tasks and checkpoints, and the build runs every task in a fresh
subagent, up to three at once where the plan allows, stopping at the checkpoints that need
a human. Several sessions can build the same repository at once, each on the todos it
claims.

## Commands

| Command | What it does |
|---|---|
| `/roadmap:create-spec [roadmap]` | Interviews you about the next open todo (`[ ]`), writes its spec under `plans/work/` beside the roadmap, links it and marks the todo `[s]`. |
| `/roadmap:create-plan [roadmap]` | Breaks the next unplanned spec of an `[s]` todo into tasks and checkpoints, writes the plan under `plans/work/`, links it and marks the todo `[p]` once every spec has a plan. |
| `/roadmap:auto-build [roadmap] [todos…]` | Builds the planned todos: claims a todo, delegates each task to `roadmap:task-builder`, commits each result, approves checkpoints that are only automated checks, stops at the others for your review, and moves finished plans to `plans/done/`. |

The roadmap defaults to `ROADMAP.md`. Todo marks: `[ ]` open, `[s]` specified, `[p]`
planned, `[x]` done.

## Parts

- `skills/auto-build/`: the build coordinator and `state.py`, the helper that keeps the
  build state in `.build/state.json` at the repository root (locked read-modify-write,
  claims per session, commits one session at a time).
- `skills/create-spec/`, `skills/create-plan/`: writing the specs and plans.
- `agents/task-builder.md`: the subagent that implements one task or verifies one
  checkpoint and reports `STATUS`, `SUMMARY`, `NOTES` and `FILES`.
- `hooks/hooks.json` and `scripts/session_label.py`: on session start and on every
  prompt, a session that holds a claim gets a title such as
  `myrepo build F58 · f58t-02 Poll and slot`. Sessions without a claim are left alone.
  The same script also prints a status line segment (see INSTALL.md).

## Requirements

- Claude Code with plugin support (tested with 2.1.330), `python3` and `git`.
- The `agent-skills` plugin from the `addy-agent-skills` marketplace
  (`addyosmani/agent-skills`): the skills use its `interview-me`,
  `planning-and-task-breakdown`, `incremental-implementation` and
  `test-driven-development` skills. It is declared as a dependency.

## Install

```sh
claude plugin marketplace add ~/claude-plugins/roadmap-marketplace
claude plugin install roadmap@roadmap-marketplace
```

The full steps, the status line, moving from personal copies, updates and versioning: see
`INSTALL.md` at the root of the marketplace.

---
name: create-spec
description: Create a spec of next item on the roadmap
disable-model-invocation: true
argument-hint: "[roadmap file, default ROADMAP.md]"
---

The roadmap is `$ARGUMENTS`, or `ROADMAP.md` if that is empty. Links in it are relative to its directory.

Find the next unmarked todo in the roadmap (you don't need to read the whole file, grep for `[ ]`).
Use the interview-me skill to gather all required information to cover:
1. The objective and target users
2. Core features and acceptance criteria
3. Tech stack preferences and constraints
4. Known boundaries (what to always do, ask first about, and never do)
Then generate a structured spec covering all six core areas: objective, commands, project structure, code style,
testing strategy, and boundaries. If the request bundles several independently testable capabilities, first propose a
capability map (module ids, dependency direction, build order) per the skill's Phase 0 and get it approved, then spec
each module in dependency order. Once approved, write the spec to file under `plans/work/` beside the roadmap (Derive
the file name from the TODO description). In the same turn, add the link to the spec file to the TODO and mark it with
`[s]` in the roadmap. With several specs, link each one when you write it. The roadmap update is part of writing the
file. It is never a separate step waiting for another approval, and no turn ends with a spec file the roadmap does not
link. If a written draft still awaits review, link it anyway: the review changes the file, and a rejected draft loses
its file and its link.

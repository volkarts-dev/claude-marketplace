---
name: create-plan
description: Create a plan of the next spec on the roadmap
disable-model-invocation: true
argument-hint: "[roadmap file, default ROADMAP.md]"
---

The roadmap is `$ARGUMENTS`, or `ROADMAP.md` if that is empty. Links in it are relative to its directory.

Find the next TODO marked `[s]` in the roadmap (you don't need to read the whole file, grep for `[s]`),
then pick the first linked spec file of the TODO that has no plan link yet, read it, find the relevant code sections
and use the planning-and-task-breakdown skill to:
1. Identify the dependency graph between components
2. Slice work vertically (one complete path per task, not horizontal layers)
3. Write tasks with acceptance criteria and verification steps
4. Add checkpoints between phases
5. Present the plan for human review
Once approved, write the plan to file under `plans/work/` beside the roadmap (Derive the file name from the spec file
name). In the same turn, add the link to the plan file to the TODO right after the link to its spec. Mark the TODO with `[p]` in
the roadmap only when every spec linked to it has a plan; otherwise it stays `[s]`. The roadmap update is part of writing
the file. It is never a separate step waiting for another approval, and no turn ends with a plan file the roadmap does
not link.

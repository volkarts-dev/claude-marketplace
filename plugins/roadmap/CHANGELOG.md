# Changelog

## 1.1.0 (2026-11-30)

- The status line segment is gone: `session_label.py` only sets session titles, has no
  `statusline` mode and no longer keeps a copy in the plugin's data folder. Remove a
  `statusLine` that calls it from `~/.claude/settings.json`.

## 1.0.0 (2026-11-30)

- First plugin release, from the personal skills `roadmap-auto-build`,
  `roadmap-create-plan`, `roadmap-create-spec` and the agent `task-builder`.
- Commands are now `/roadmap:auto-build`, `/roadmap:create-plan` and
  `/roadmap:create-spec`; the subagent type is `roadmap:task-builder`.
- `state.py` is found through `${CLAUDE_SKILL_DIR}`, so the skill no longer names a path
  under `~/.claude`.
- `state.py commit` takes moved and removed files (old and new path).
- Session titles and the status line segment from `scripts/session_label.py`; the hooks
  come with the plugin, the status line is set up by hand (INSTALL.md).

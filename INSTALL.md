# Installing the roadmap plugin

This folder is a local Claude Code marketplace, `roadmap-marketplace`, holding one plugin,
`roadmap` (in `plugins/roadmap/`; what it does: its `README.md`).

```
roadmap-marketplace/
├── .claude-plugin/marketplace.json
├── INSTALL.md
└── plugins/roadmap/
    ├── .claude-plugin/plugin.json      name, version, dependencies
    ├── README.md, CHANGELOG.md
    ├── agents/task-builder.md
    ├── hooks/hooks.json
    ├── scripts/session_label.py
    └── skills/{auto-build,create-plan,create-spec}/
```

## 1. Requirements

- Claude Code with plugins (tested with 2.1.330), `python3`, `git`.
- The `agent-skills` plugin, which `roadmap` depends on:

  ```sh
  claude plugin marketplace add addyosmani/agent-skills   # skip if `claude plugin marketplace list` shows addy-agent-skills
  claude plugin install agent-skills@addy-agent-skills
  ```

## 2. Install

Unzip to a folder you keep: Claude Code reads the marketplace from there, also for later
updates.

```sh
mkdir -p ~/claude-plugins
unzip roadmap-marketplace-1.0.0.zip -d ~/claude-plugins
claude plugin validate ~/claude-plugins/roadmap-marketplace          # optional check
claude plugin marketplace add ~/claude-plugins/roadmap-marketplace
claude plugin install roadmap@roadmap-marketplace                    # user scope: every project
```

Start a new session (or run `/reload-plugins` in a running one) and check with
`claude plugin list` or `/plugin`. The commands are `/roadmap:create-spec`,
`/roadmap:create-plan` and `/roadmap:auto-build`.

Do this on every machine or container whose Claude Code should build; sessions on other
hosts share only the repository's `.build/state.json`, not the plugin.

## 3. Status line (optional)

A plugin cannot set the status line, so add it to `~/.claude/settings.json` yourself. The
plugin's hook keeps a copy of `session_label.py` in the plugin's data folder
(`~/.claude/plugins/data/<…roadmap…>/`, created at the first session start with the plugin),
whose path stays the same across versions.

Without a status line of your own:

```json
"statusLine": {
  "type": "command",
  "command": "python3 \"$(ls -1 \"$HOME\"/.claude/plugins/data/*roadmap*/session_label.py 2>/dev/null | head -1)\" statusline 2>/dev/null",
  "refreshInterval": 10
}
```

With one: read its JSON input once (`input=$(cat)`) and append

```sh
b=$(echo "$input" | python3 "$(ls -1 "$HOME"/.claude/plugins/data/*roadmap*/session_label.py 2>/dev/null | head -1)" statusline 2>/dev/null); [ -n "$b" ] && printf ' · %s' "$b"
```

and set `"refreshInterval": 10`. A session that holds a claim then shows
`F58 ▶ f58t-02 Poll and slot`, `F57 ⏸ review f57-cpa` while a checkpoint waits for you,
or `F57 ■ 2 open` when its build stopped; other sessions show nothing extra.

## 4. Moving from the personal copies

If the skills were installed by hand before:

1. Install the plugin as above and try it in a new session.
2. In `~/.claude/settings.json`, remove the `SessionStart` and `UserPromptSubmit` hooks that
   run `~/.claude/skills/roadmap-auto-build/session_label.py` (the plugin brings its own),
   and point the status line at the plugin's copy (section 3).
3. Delete the old copies, so that no session sees each skill twice:

   ```sh
   rm -r ~/.claude/skills/roadmap-auto-build ~/.claude/skills/roadmap-create-plan ~/.claude/skills/roadmap-create-spec
   rm ~/.claude/agents/task-builder.md
   ```

4. Use the new names: `/roadmap-auto-build` is now `/roadmap:auto-build` (likewise
   `create-plan`, `create-spec`), and the subagent type is `roadmap:task-builder`.

`.build/state.json` keeps its format: a build stopped with the old skill resumes with
`/roadmap:auto-build`, which takes back this session's claims as before. Let a running
build stop before you switch, since its coordinator still names the old subagent.

## 5. Versioning and updates

The version is `version` in `plugins/roadmap/.claude-plugin/plugin.json`; `claude plugin
list` shows it. A marketplace added from a local folder is read in place
(`claude plugin list` shows `Read from: …/roadmap-marketplace/plugins/roadmap`), so what is
in the folder is what runs: a change takes effect in the next session, or after
`/reload-plugins` in a running one, without `claude plugin update`.

Keep the folder in git to version it:

```sh
cd ~/claude-plugins/roadmap-marketplace
git init && git add -A && git commit -m "roadmap 1.0.0"
claude plugin tag plugins/roadmap          # tags roadmap--v1.0.0, checks plugin.json against marketplace.json
```

To release a change:

1. Edit the files, bump `version` (for example `1.0.0` → `1.1.0`) and add a `CHANGELOG.md`
   entry.
2. `claude plugin validate plugins/roadmap`, commit, `claude plugin tag plugins/roadmap`.
3. Start new sessions, or run `/reload-plugins` in the running ones.

A zip of a later version goes in the same way: unzip it over the same folder
(`unzip -o …`). To go back to a version, `git checkout roadmap--v1.0.0`.

If you later push the folder to a git host and add the marketplace from there
(`claude plugin marketplace add <owner>/<repo>`), installs become copies of a version
instead: then the version bump is what makes `claude plugin marketplace update
roadmap-marketplace` and `claude plugin update roadmap@roadmap-marketplace` pick up a
release.

To try a change in one session without touching the install:
`claude --plugin-dir ~/claude-plugins/roadmap-marketplace/plugins/roadmap`.

## 6. Uninstall

```sh
claude plugin uninstall roadmap@roadmap-marketplace
claude plugin marketplace remove roadmap-marketplace
```

and remove the status line part from `~/.claude/settings.json`.

#!/usr/bin/env python3
"""What this Claude session builds, for its title.

Reads the hook's JSON on stdin and looks up the claims of its session_id in
.build/state.json (found from the JSON's working directory upwards).

  session_label.py title        hook output that sets the session title (SessionStart,
                                UserPromptSubmit); prints nothing when nothing changes

A title this script sets starts with "<repo> build "; a title the user gave is
overwritten only while the session holds a claim.
"""

import json
import os
import sys

FINISHED = {"done", "approved", "dropped"}


def find_state(start):
    d = os.path.abspath(start or os.getcwd())
    while True:
        p = os.path.join(d, ".build", "state.json")
        if os.path.isfile(p):
            return d, p
        parent = os.path.dirname(d)
        if parent == d:
            return None, None
        d = parent


def describe(data):
    """(repo, [(todo, running steps, steps awaiting review, open steps)]) of this session."""
    root, path = find_state(data.get("cwd"))
    session = data.get("session_id")
    if not path or not session:
        return None, []
    try:
        with open(path, encoding="utf-8") as f:
            s = json.load(f)
    except (OSError, ValueError):
        return None, []
    out = []
    for c in s.get("claims", []):
        if c.get("session") != session:
            continue
        plans = set(c.get("plans", []))
        mine = [x for x in s.get("steps", []) if x.get("plan_file") in plans]
        running = [x for x in mine if x.get("status") == "running"]
        review = [x for x in mine if x.get("status") == "awaiting_review"]
        open_ = [x for x in mine if x.get("status") not in FINISHED]
        out.append((c.get("todo", "?"), running, review, open_))
    return os.path.basename(root), out


def step_text(x, with_title):
    return f"{x['id']} {x.get('title', '')}".strip() if with_title else x["id"]


def title(data):
    repo, claims = describe(data)
    if repo is None:
        return None
    if not claims:
        old = data.get("session_title") or ""
        return f"{repo} build idle" if old.startswith(f"{repo} build ") else None
    parts = []
    for todo, running, review, open_ in claims:
        if review:
            parts.append(f"{todo} · review {review[0]['id']}")
        elif running:
            one = len(running) == 1
            parts.append(f"{todo} · " + ", ".join(step_text(x, one) for x in running))
        elif open_:
            parts.append(f"{todo} · stopped")
        else:
            parts.append(f"{todo} · done")
    return f"{repo} build " + "; ".join(parts)


def main():
    mode = sys.argv[1] if len(sys.argv) > 1 else ""
    try:
        data = json.load(sys.stdin)
    except ValueError:
        return
    if mode == "title":
        t = title(data)
        if t and t != data.get("session_title"):
            event = data.get("hook_event_name") or "UserPromptSubmit"
            print(json.dumps({"hookSpecificOutput": {"hookEventName": event, "sessionTitle": t}},
                             ensure_ascii=False))


if __name__ == "__main__":
    main()

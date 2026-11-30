#!/usr/bin/env python3
"""The state of /roadmap:auto-build, shared by every build session of a repository.

Every change is one locked read-modify-write of .build/state.json, so sessions never
undo each other's changes. A session holds its todos by claims; `set` and `edit` change
only the steps of the plans the calling session holds.

  state.py whoami                         this session: id, Claude process, host
  state.py init ROADMAP                   create the state and .build/.gitignore if missing
  state.py show [--all]                   claims, this session's steps, steps running elsewhere
  state.py claim TODO PLAN... [--take-over]
  state.py adopt                          take back the claims of this process's earlier conversations
  state.py release TODO
  state.py set ID KEY=TEXT KEY:=JSON ...  change fields of one step
  state.py edit <<'EOF' ... EOF           run Python on the state `s` (see cmd_edit)
  state.py commit [-m MESSAGE] -- FILE... git add -A + git commit of exactly FILE..., one
                                          session at a time; message from stdin without -m;
                                          a moved or removed file: name its old path too

Exit status: 0 done, 1 error (nothing saved), 2 a claim is refused.
"""

import argparse
import collections
import contextlib
import copy
import datetime
import fcntl
import json
import os
import socket
import subprocess
import sys
import time

FINISHED = {"done", "approved", "dropped"}
HELD = {"mine", "live", "foreign"}
PROCESS_FIELDS = ("pid", "start", "host")


def fail(message, status=1):
    print(message, file=sys.stderr)
    sys.exit(status)


def now():
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")


# --- the session ----------------------------------------------------------------------


def proc_stat(pid):
    """The fields of /proc/<pid>/stat after the command name, or None."""
    try:
        with open(f"/proc/{pid}/stat") as f:
            data = f.read()
    except OSError:
        return None
    return data[data.rindex(")") + 2 :].split()


def proc_start(pid):
    fields = proc_stat(pid)
    return int(fields[19]) if fields else None  # field 22: start time


def proc_name(pid):
    try:
        with open(f"/proc/{pid}/comm") as f:
            return f.read().strip()
    except OSError:
        return ""


def claude_pid():
    env = os.environ.get("CLAUDE_PID", "")
    if env.isdigit() and proc_start(int(env)) is not None:
        return int(env)
    pid = os.getppid()
    while pid > 1:
        if proc_name(pid) == "claude":
            return pid
        fields = proc_stat(pid)
        pid = int(fields[1]) if fields else 0
    fail("can't find the Claude Code process: set CLAUDE_PID")


def whoami():
    pid = claude_pid()
    start = proc_start(pid)
    session = os.environ.get("CLAUDE_CODE_SESSION_ID") or f"process-{pid}-{start}"
    return {"session": session, "pid": pid, "start": start, "host": socket.gethostname()}


def holder(claim, me):
    """mine; live (another running session here); foreign (another host: can't be
    checked); earlier (an earlier conversation of this process); stale (process gone)."""
    if claim.get("session") == me["session"]:
        return "mine"
    if claim.get("host") != me["host"]:
        return "foreign"
    if claim.get("pid") == me["pid"] and claim.get("start") == me["start"]:
        return "earlier"
    start = claim.get("start")
    if start is not None and claim.get("pid") and proc_start(claim["pid"]) == start:
        return "live"
    return "stale"


# --- the file -------------------------------------------------------------------------


class Store:
    def __init__(self, build_dir):
        self.dir = build_dir
        self.root = os.path.dirname(build_dir)
        self.path = os.path.join(build_dir, "state.json")

    @contextlib.contextmanager
    def lock(self, name="state.lock"):
        fd = os.open(os.path.join(self.dir, name), os.O_RDWR | os.O_CREAT, 0o644)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX)
            yield
        finally:
            os.close(fd)

    def load(self):
        try:
            with open(self.path, encoding="utf-8") as f:
                s = json.load(f)
        except FileNotFoundError:
            fail(f"{self.path} does not exist: run `state.py init ROADMAP` first")
        s.setdefault("ignored", [])
        s.setdefault("claims", [])
        s.setdefault("steps", [])
        return s

    def save(self, s):
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(s, f, indent=2, ensure_ascii=False)
            f.write("\n")
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, self.path)


def find_build_dir(arg):
    if arg:
        return os.path.abspath(arg)
    r = subprocess.run(["git", "rev-parse", "--show-toplevel"], capture_output=True, text=True)
    if r.returncode != 0:
        fail("not inside a git repository")
    return os.path.join(r.stdout.strip(), ".build")


# --- helpers on a loaded state --------------------------------------------------------


def my_plans(s, me):
    return [p for c in s["claims"] if c.get("session") == me["session"] for p in c.get("plans", [])]


def refresh_mine(s, me):
    """A resumed conversation runs in a new process: keep its claims' process current."""
    for c in s["claims"]:
        if c.get("session") == me["session"]:
            for k in PROCESS_FIELDS:
                c[k] = me[k]


def reset_running(s, plans):
    reset = []
    for st in s["steps"]:
        if st.get("plan_file") in plans and st.get("status") == "running":
            st["status"] = "pending"
            reset.append(st["id"])
    return reset


def check(before, after, me):
    """What a `set` or `edit` must not do; [] when the change is allowed."""
    errors = []
    ids = collections.Counter(st.get("id") for st in after["steps"])
    errors += [f"step id {i} occurs {n} times" for i, n in ids.items() if n > 1]
    mine_before, mine_after = set(my_plans(before, me)), set(my_plans(after, me))
    allowed = mine_before | mine_after
    old = {st["id"]: st for st in before["steps"]}
    new = {st.get("id"): st for st in after["steps"]}
    errors += [f"step {i} was removed: set it to dropped instead" for i in old.keys() - new.keys()]
    for i, st in new.items():
        prev = old.get(i)
        if prev == st:
            continue
        for plan in {st.get("plan_file"), (prev or {}).get("plan_file")}:
            if plan not in allowed:
                errors.append(f"step {i}: {plan} is not held by this session")
    others = [c for c in before["claims"] if c.get("session") != me["session"]]
    if others != [c for c in after["claims"] if c.get("session") != me["session"]]:
        errors.append("the claims of other sessions changed: use `claim --take-over`")
    gained = mine_after - mine_before
    for c in others:
        taken = gained & set(c.get("plans", []))
        if taken:
            errors.append(f"{', '.join(sorted(taken))} is in the claim {c.get('todo')}: use `claim`")
    return errors


def locked_change(store, me, change):
    """Run change(s) under the lock, check it, save it when it changed anything."""
    with store.lock():
        s = store.load()
        before = copy.deepcopy(s)
        change(s)
        errors = check(before, s, me)
        if errors:
            fail("nothing saved:\n  " + "\n  ".join(errors))
        refresh_mine(s, me)
        if s != before:
            store.save(s)
            return True
    return False


# --- commands -------------------------------------------------------------------------


def cmd_whoami(store, me, args):
    print(f"session {me['session']} pid {me['pid']} start {me['start']} host {me['host']}")


def cmd_init(store, me, args):
    os.makedirs(store.dir, exist_ok=True)
    ignore = os.path.join(store.dir, ".gitignore")
    have = []
    if os.path.exists(ignore):
        with open(ignore) as f:
            have = f.read().splitlines()
    missing = [x for x in ("state.json", "*.lock", "*.tmp", "logs/") if x not in have]
    if missing:
        with open(ignore, "a") as f:
            f.write("".join(x + "\n" for x in missing))
        print(f"{ignore}: added {' '.join(missing)}")
    with store.lock():
        if os.path.exists(store.path):
            s = store.load()
            if s.get("roadmap") != args.roadmap:
                print(f"note: the state was made for {s.get('roadmap')}, not {args.roadmap}")
            print(f"{store.path} exists")
            return
        store.save({"roadmap": args.roadmap, "created_at": now(), "ignored": [], "claims": [], "steps": []})
        print(f"{store.path} created")


def cmd_show(store, me, args):
    s = store.load()
    print(f"me: session {me['session']} pid {me['pid']} host {me['host']}")
    claims = [(c, holder(c, me)) for c in s["claims"]]
    held_by = {}
    for c, h in claims:
        for p in c.get("plans", []):
            if p not in held_by or (h in HELD and held_by[p][1] not in HELD):
                held_by[p] = (c, h)
    print("claims:" if claims else "claims: none")
    for c, h in claims:
        who = "" if h == "mine" else f"  session {c.get('session')} pid {c.get('pid')} host {c.get('host')}"
        print(f"  {c.get('todo')}  {h}  since {c.get('since')}  synced {c.get('synced_at')}{who}")
        for p in c.get("plans", []):
            print(f"    {p}")

    by_plan = collections.defaultdict(list)
    for st in s["steps"]:
        by_plan[st.get("plan_file")].append(st)
    mine = list(dict.fromkeys(my_plans(s, me)))
    print("this session's steps:" if mine else "this session's steps: none")
    for p in mine:
        steps = by_plan.get(p, [])
        done = sum(st.get("status") in FINISHED for st in steps)
        print(f"  {p}: {done} of {len(steps)} finished")
        for st in steps:
            if args.all or st.get("status") not in FINISHED:
                after = st.get("after")
                waits = "" if after is None else f"  after {','.join(after) or '-'}"
                print(f"    {st['id']}  {st.get('kind')}  {st.get('status')}{waits}  {st.get('title')}")

    elsewhere, orphans = [], []
    for st in s["steps"]:
        if st.get("status") != "running" or st.get("plan_file") in mine:
            continue
        c, h = held_by.get(st.get("plan_file"), (None, None))
        if h in HELD:
            heading = json.dumps(st.get("heading"), ensure_ascii=False)
            elsewhere.append(f"  {st['id']}  {st.get('plan_file')}  heading {heading}  ({c.get('todo')}, {h})")
        else:
            why = f"{h} claim {c.get('todo')}" if c else "no claim: an older build or build.py"
            orphans.append(f"  {st['id']}  {st.get('plan_file')}  ({why})")
    print("running elsewhere:" if elsewhere else "running elsewhere: none")
    for line in elsewhere:
        print(line)
    if orphans:
        print("running without a live claim:")
        print("\n".join(orphans))

    open_plans = [p for p, steps in by_plan.items() if any(st.get("status") not in FINISHED for st in steps)]
    print("open plans:" if open_plans else "open plans: none")
    for p in open_plans:
        n = sum(st.get("status") not in FINISHED for st in by_plan[p])
        c, h = held_by.get(p, (None, None))
        who = f"{c.get('todo')} ({h})" if h in HELD else "free"
        print(f"  {p}: {n} open, {who}")


def cmd_claim(store, me, args):
    plans = list(dict.fromkeys(args.plans))
    wanted = set(plans)
    with store.lock():
        s = store.load()
        mine_before = set(my_plans(s, me))
        errors, released = [], []
        for c in s["claims"]:
            if c.get("session") == me["session"] or not wanted & set(c.get("plans", [])):
                continue
            h = holder(c, me)
            if h in HELD and not args.take_over:
                errors.append(f"{c.get('todo')} ({h}) holds {', '.join(sorted(wanted & set(c['plans'])))}:"
                              f" session {c.get('session')} pid {c.get('pid')} host {c.get('host')}")
            else:
                released.append((c, h))
        claimed = {p for c in s["claims"] for p in c.get("plans", [])}
        orphans = [st["id"] for st in s["steps"] if st.get("status") == "running"
                   and st.get("plan_file") in wanted - claimed]
        if orphans and not args.take_over:
            errors.append(f"running without a claim (an older build or build.py may still run them): {', '.join(orphans)}")
        if errors:
            fail("not claimed:\n  " + "\n  ".join(errors)
                 + "\nAsk the user; claim with --take-over only when they say so.", 2)

        reset_plans = (wanted - mine_before) | {p for c, _ in released for p in c.get("plans", [])}
        for c, h in released:
            s["claims"].remove(c)
            print(f"released {c.get('todo')} ({'taken over from a ' + h + ' session' if h in HELD else h})")
        reset = reset_running(s, reset_plans - mine_before)
        own = next((c for c in s["claims"] if c.get("session") == me["session"]
                    and (c.get("todo") == args.todo or wanted & set(c.get("plans", [])))), None)
        if own:
            own["todo"] = args.todo
            own["plans"] = plans + [p for p in own.get("plans", []) if p not in wanted]
        else:
            s["claims"].append({"todo": args.todo, "plans": plans, "session": me["session"],
                                "pid": me["pid"], "start": me["start"], "host": me["host"],
                                "since": now(), "synced_at": None})
        refresh_mine(s, me)
        store.save(s)
    print(f"claimed {args.todo}: {', '.join(plans)}")
    if reset:
        print(f"set to pending (their subagents are gone): {', '.join(reset)}")


def cmd_adopt(store, me, args):
    with store.lock():
        s = store.load()
        adopted, reset = [], []
        for c in s["claims"]:
            if holder(c, me) == "earlier":
                reset += reset_running(s, set(c.get("plans", [])))
                c["session"] = me["session"]
                adopted.append(c.get("todo"))
        refresh_mine(s, me)
        store.save(s)
    print(f"adopted: {', '.join(adopted) or 'none'}")
    if reset:
        print(f"set to pending (their subagents are gone): {', '.join(reset)}")


def cmd_release(store, me, args):
    with store.lock():
        s = store.load()
        own = next((c for c in s["claims"] if c.get("session") == me["session"]
                    and c.get("todo") == args.todo), None)
        if not own:
            fail(f"this session holds no claim {args.todo}")
        running = [st["id"] for st in s["steps"]
                   if st.get("plan_file") in own.get("plans", []) and st.get("status") == "running"]
        if running:
            fail(f"still running: {', '.join(running)}; record their reports first")
        s["claims"].remove(own)
        store.save(s)
    print(f"released {args.todo}")


def cmd_set(store, me, args):
    fields = {}
    for item in args.fields:
        eq = item.find("=")
        if eq <= 0:
            fail(f"not KEY=TEXT or KEY:=JSON: {item}")
        if item[eq - 1] == ":":
            key = item[: eq - 1]
            try:
                fields[key] = json.loads(item[eq + 1 :])
            except json.JSONDecodeError as e:
                fail(f"{key}: no JSON: {e}")
        else:
            key = item[:eq]
            fields[key] = item[eq + 1 :]
        if not key or key == "id":
            fail(f"can't set {key or 'an empty key'}")

    def change(s):
        st = next((x for x in s["steps"] if x.get("id") == args.id), None)
        if st is None:
            fail(f"no step {args.id}")
        st.update(fields)

    print("saved" if locked_change(store, me, change) else "unchanged")


def cmd_edit(store, me, args):
    """stdin is Python run with: s (the state), me, now(), json, step(id) (KeyError if
    missing), steps(plan_file=None), claim(todo=None) (this session's claim; the only one
    when todo is None). Saved when s changed and `check` allows it."""
    code = sys.stdin.read()

    def change(s):
        def step(i):
            for st in s["steps"]:
                if st.get("id") == i:
                    return st
            raise KeyError(f"no step {i}")

        def steps(plan_file=None):
            return [st for st in s["steps"] if plan_file is None or st.get("plan_file") == plan_file]

        def claim(todo=None):
            own = [c for c in s["claims"] if c.get("session") == me["session"]]
            if todo is not None:
                own = [c for c in own if c.get("todo") == todo]
            if len(own) != 1:
                raise KeyError(f"this session holds {len(own)} claims matching {todo!r}")
            return own[0]

        ns = {"s": s, "me": me, "now": now, "json": json, "step": step, "steps": steps, "claim": claim}
        try:
            exec(compile(code, "<edit>", "exec"), ns)
        except SystemExit:
            raise
        except BaseException as e:  # nothing is saved
            fail(f"nothing saved: {type(e).__name__}: {e}")
        if ns["s"] is not s:
            s.clear()
            s.update(ns["s"])

    print("saved" if locked_change(store, me, change) else "unchanged")


def addable(store, files):
    """The files `git add` can take: those on disk or in the index. A file gone from both
    (moved by `git mv`, removed by `git rm`) is already staged; its pathspec would make
    `git add` fail, and `git commit -- FILE` takes it from HEAD."""
    keep = []
    for f in files:
        if os.path.lexists(os.path.join(store.root, f)):
            keep.append(f)
            continue
        r = subprocess.run(["git", "ls-files", "--error-unmatch", "--", f], cwd=store.root,
                           capture_output=True, text=True)
        if r.returncode == 0:  # in the index, gone from disk: add -A stages its removal
            keep.append(f)
    return keep


def cmd_commit(store, me, args):
    message = args.message if args.message is not None else sys.stdin.read().strip()
    if not message:
        fail("no commit message")
    if not args.files:
        fail("no files")
    error = ""
    with store.lock("git.lock"):
        for _ in range(20):
            error = ""
            add = addable(store, args.files)
            cmds = [["git", "add", "-A", "--", *add]] if add else []
            cmds.append(["git", "commit", "-q", "-m", message, "--", *args.files])
            for cmd in cmds:
                r = subprocess.run(cmd, cwd=store.root, capture_output=True, text=True)
                if r.returncode != 0:
                    error = (r.stderr + r.stdout).strip()
                    break
            if not error:
                break
            if "index.lock" not in error:
                fail(error)
            time.sleep(3)  # the user's own git holds the index
        else:
            fail(f"git kept its index locked for a minute: {error}")
        r = subprocess.run(["git", "rev-parse", "--short=10", "HEAD"], cwd=store.root,
                           capture_output=True, text=True)
    print(r.stdout.strip())


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--dir", help="the build state directory (default: .build at the repository root)")
    sub = p.add_subparsers(dest="command", required=True)
    sub.add_parser("whoami")
    sub.add_parser("init").add_argument("roadmap")
    sub.add_parser("show").add_argument("--all", action="store_true")
    c = sub.add_parser("claim")
    c.add_argument("todo")
    c.add_argument("plans", nargs="+")
    c.add_argument("--take-over", action="store_true")
    sub.add_parser("adopt")
    sub.add_parser("release").add_argument("todo")
    c = sub.add_parser("set")
    c.add_argument("id")
    c.add_argument("fields", nargs="+")
    sub.add_parser("edit")
    c = sub.add_parser("commit")
    c.add_argument("-m", "--message")
    c.add_argument("files", nargs="*")
    args = p.parse_args()

    store = Store(find_build_dir(args.dir))
    if args.command != "init" and not os.path.isdir(store.dir):
        fail(f"{store.dir} does not exist: run `state.py init ROADMAP` first")
    globals()["cmd_" + args.command](store, whoami(), args)


if __name__ == "__main__":
    main()

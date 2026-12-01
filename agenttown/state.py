"""Save a build's end state, and make fresh copies of it for the experiments.

Every experiment item (a question, an incoming email, a group-chat task, a usefulness task) runs on its own fresh
copy of a build's saved end state, so no item can change what the next one sees. A copy can be rolled back to the
item's simulated time: the workspace goes back to the last memory snapshot at or before that time, and the
connector log keeps only calls made up to then (the read state is rebuilt from it).

  save(run_dir)                     -> <run_dir>/saved/ (workspace with its git history, OpenClaw state, logs, configs)
  restore(saved_dir, dest, port)    -> a fresh run folder at dest, with paths and the gateway port rewritten
  rollback(run_dir, at)             -> memory as it was at simulated time `at`
"""
from __future__ import annotations

import json
import re
import shutil
from pathlib import Path

from agenttown.runfolder import git

SKIP = {"saved"}                           # never copied into a saved state
TEXT = {".json", ".jsonl", ".md", ".txt", ".log", ""}


def _is_text(p: Path) -> bool:
    return p.suffix in TEXT and ".git" not in p.parts


def save(run_dir: Path) -> Path:
    """Copy the whole run (minus earlier saves) to <run_dir>/saved/, with a note of the original folder and port."""
    run_dir = Path(run_dir).resolve()
    dest = run_dir / "saved"
    if dest.exists():
        shutil.rmtree(dest)
    shutil.copytree(run_dir, dest / "files", ignore=lambda d, names: [n for n in names if Path(d) == run_dir and n in SKIP],
                    symlinks=True)
    meta = json.loads((run_dir / "run.json").read_text())
    (dest / "origin.json").write_text(json.dumps({"run_dir": str(run_dir), "port": meta["port"]}))
    return dest


def restore(saved_dir: Path, dest: Path, port: int) -> Path:
    """A fresh run folder from a saved state. Text files get the new folder's path and port; git objects and other
    binary files are copied as they are."""
    saved_dir, dest = Path(saved_dir).resolve(), Path(dest).resolve()
    origin = json.loads((saved_dir / "origin.json").read_text())
    if dest.exists():
        shutil.rmtree(dest)
    src = saved_dir / "files"
    for p in src.rglob("*"):
        q = dest / p.relative_to(src)
        if p.is_dir():
            q.mkdir(parents=True, exist_ok=True)
            continue
        q.parent.mkdir(parents=True, exist_ok=True)
        if _is_text(p):
            text = p.read_text(encoding="utf-8", errors="surrogateescape").replace(origin["run_dir"], str(dest))
            if port != origin["port"]:
                text = text.replace(f'"port": {origin["port"]}', f'"port": {port}').replace(f":{origin['port']}", f":{port}")
            q.write_text(text, encoding="utf-8", errors="surrogateescape")
        else:
            shutil.copy2(p, q)
    return dest


def rollback(run_dir: Path, at: str) -> dict:
    """Memory as it was at simulated time `at`: reset the workspace to the last snapshot at or before `at` (snapshot
    messages end in 'sim_now YYYY-MM-DD HH:MM'; 'init' counts as before everything) and keep only connector calls
    made up to then."""
    run_dir = Path(run_dir)
    ws = run_dir / "workspace"
    target = None
    for line in git(ws, "log", "--reverse", "--format=%H %s").stdout.splitlines():
        h, subject = line.split(" ", 1)
        m = re.search(r"sim_now (\d{4}-\d\d-\d\d \d\d:\d\d)", subject)
        if subject == "init" or (m and m.group(1) <= at):
            target = (h, subject)
    if target is None:
        raise RuntimeError(f"no snapshot at or before {at} in {ws}")
    git(ws, "reset", "-q", "--hard", target[0])
    git(ws, "clean", "-qfd")
    drop_later_history(ws)
    clear_sessions(run_dir)
    log = run_dir / "logs" / "tool_calls.jsonl"
    if log.exists():
        keep = [l for l in log.read_text().splitlines(keepends=True) if json.loads(l).get("sim_now", "") <= at]
        log.write_text("".join(keep))
    return {"commit": target[0], "snapshot": target[1]}


def drop_later_history(ws: Path) -> None:
    """Remove every trace of the snapshots after the one the workspace was reset to: other refs, ORIG_HEAD, the last
    commit message, the reflog, and the objects only they reached. The history up to the current commit stays (the
    judges read it), and new snapshot commits work as before. The agent can read the workspace, so nothing from its
    future may stay there."""
    head = git(ws, "symbolic-ref", "-q", "--short", "HEAD").stdout.strip()
    for ref in git(ws, "for-each-ref", "--format=%(refname)").stdout.split():
        if ref != f"refs/heads/{head}":
            git(ws, "update-ref", "-d", ref)
    for name in ("ORIG_HEAD", "FETCH_HEAD", "MERGE_HEAD", "COMMIT_EDITMSG"):
        (ws / ".git" / name).unlink(missing_ok=True)
    git(ws, "reflog", "expire", "--expire=now", "--expire-unreachable=now", "--all")
    git(ws, "gc", "-q", "--prune=now")


def clear_sessions(run_dir: Path) -> None:
    """Delete the build's session transcripts and trajectory files from a copy, and empty the session index. A
    fresh session never loads them, and the agent's tools cannot reach state/, but a copy should hold nothing from
    after its simulated time."""
    for sdir in (Path(run_dir) / "state" / "agents").glob("*/sessions"):
        for p in sdir.iterdir():
            if p.is_file() and p.name != "sessions.json":
                p.unlink()
        idx = sdir / "sessions.json"
        if idx.exists():
            idx.write_text("{}\n")

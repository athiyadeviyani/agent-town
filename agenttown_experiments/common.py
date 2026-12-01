"""Shared pieces of the experiment scripts: finding saved builds, fresh copies, and running items in parallel.

Saved builds live at <runs>/builds/<owner>-<design>-s<seed>/saved (made by agenttown_experiments/build/run.py). Every item
runs on its own fresh copy of a build's end state, rolled back to the item's simulated time, and writes
<runs>/<experiment>/<owner>-<design>-s<seed>/<item>/result.json. An item whose result.json exists is skipped, so a
stopped experiment can be restarted with the same command.

The agent must not be able to tell which experiment, design, item or condition it is in. So each copy runs in a
neutral folder (<temp dir>/w/<random hex>; the results folder links to it until the item is done, then the copy is
moved there), session and message ids are random and shaped like the world's own ids, and a copy with connectors
switched off lists only the tools it has in AGENTS.md. A copy also holds nothing from after its simulated time: the
workspace's git history ends at the snapshot it was rolled back to (later commits, reflog and their objects are
removed), the build's session transcripts are deleted, and each test email has its own thread id.
"""
from __future__ import annotations

import json
import queue
import re
import secrets
import shutil
import textwrap
import traceback
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from agenttown import state
from agenttown.agent import Agent, work_root

BUILD_RE = re.compile(r"(?P<owner>[a-z]+)-(?P<design>[a-z-]+)-s(?P<seed>\d+)$")
ALL_CONNECTORS = ["email", "calendar", "messages", "notes", "contacts"]
NEUTRAL_ROOT = work_root()       # <temp dir>/w-<uid>: neutral, per user


def opaque(prefix: str = "", n: int = 4) -> str:
    """A random id (prefix + n bytes of hex), e.g. opaque("m-") -> "m-3f9a0c21", like the world's own ids."""
    return prefix + secrets.token_hex(n)


def builds(runs: Path, designs=None, owners=None) -> list[dict]:
    """Saved builds under <runs>/builds, optionally limited to some designs and owners."""
    out = []
    for d in sorted((Path(runs) / "builds").glob("*")):
        m = BUILD_RE.match(d.name)
        if m and (d / "saved" / "origin.json").exists():
            b = {**m.groupdict(), "seed": int(m["seed"]), "name": d.name, "saved": d / "saved"}
            if (not designs or b["design"] in designs) and (not owners or b["owner"] in owners):
                out.append(b)
    return out


def fresh_copy(build: dict, dest: Path, port: int, at: str, connectors: dict | None = None) -> Agent:
    """A fresh copy of a saved build at `dest`, rolled back to simulated time `at`. `connectors` updates the copy's
    connector config (for example {"disconnected": [...]} or chat tools)."""
    dest = Path(dest)
    if dest.is_symlink():
        dest.unlink()
    shutil.rmtree(dest, ignore_errors=True)
    work = NEUTRAL_ROOT / secrets.token_hex(8)
    state.restore(build["saved"], work, port)
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.symlink_to(work)
    rb = state.rollback(work, at)
    if connectors:
        p = work / "connectors.json"
        p.write_text(json.dumps({**json.loads(p.read_text()), **connectors}, indent=2))
        if connectors.get("disconnected"):
            list_only_available_tools(work / "workspace" / "AGENTS.md", connectors["disconnected"])
    agent = Agent(work)
    agent.settle_sessions()
    agent.rollback = rb          # the snapshot the copy starts from ({"commit", "snapshot"}); the judges read it
    return agent


def list_only_available_tools(agents_md: Path, disconnected: list[str]) -> None:
    """AGENTS.md's tools sentence without the tools of switched-off connectors."""
    from agenttown.connectors import CONNECTOR_TOOLS
    gone = set().union(*(CONNECTOR_TOOLS[c] for c in disconnected))
    text = agents_md.read_text()
    m = re.search(r"You work through (\w+) accounts with these tools: (.*?)\.\n\n", text, re.S)
    names = [n for n in re.findall(r"`([^`]+)`", m.group(2)) if n not in gone]
    listed = ", ".join(f"`{n}`" for n in names[:-1]) + (", and " if len(names) > 1 else "") + f"`{names[-1]}`"
    line = textwrap.fill(f"You work through {m.group(1)} accounts with {'these tools' if len(names) > 1 else 'this tool'}: "
                         f"{listed}.", width=80)
    agents_md.write_text(text[:m.start()] + line + "\n\n" + text[m.end():])


def finish_copy(dest: Path) -> None:
    """Move a finished copy from its neutral folder into the results folder."""
    if dest.is_symlink():
        work = dest.resolve()
        dest.unlink()
        shutil.move(str(work), str(dest))


def drop_sessions(copy: Path) -> None:
    """Remove the copy's OpenClaw session transcripts (large); the result and logs stay."""
    shutil.rmtree(copy / "state" / "agents", ignore_errors=True)


def run_items(jobs: list[tuple[Path, callable]], workers: int, base_port: int, keep_copies: bool = False) -> None:
    """Run (dest, fn) jobs in parallel; fn(dest, port) returns the result dict, written to dest/result.json."""
    ports = queue.Queue()
    for i in range(workers):
        ports.put(base_port + 20 * i)

    def one(job):
        dest, fn = job
        if (dest / "result.json").exists():
            return
        port = ports.get()
        try:
            res = fn(dest, port)
            (dest / "result.json").write_text(json.dumps(res, indent=1))
            if not keep_copies:
                drop_sessions(dest)
            finish_copy(dest)
            print(f"done {dest.parent.name}/{dest.name}", flush=True)
        except Exception:
            print(f"FAILED {dest.parent.name}/{dest.name}\n{traceback.format_exc()[-1500:]}", flush=True)
        finally:
            ports.put(port)

    with ThreadPoolExecutor(max_workers=workers) as ex:
        list(ex.map(one, jobs))


def add_common_args(ap) -> None:
    ap.add_argument("--runs", default="runs", help="folder holding builds/ and the experiment outputs (default runs)")
    ap.add_argument("--designs", help="comma-separated design names (default: every saved build)")
    ap.add_argument("--owners", help="comma-separated owners (default: all)")
    ap.add_argument("--only", help="comma-separated item ids")
    ap.add_argument("--workers", type=int, default=4, help="copies at once (each runs its own OpenClaw gateway)")
    ap.add_argument("--base-port", type=int, default=19100)
    ap.add_argument("--keep-copies", action="store_true", help="keep each copy's session transcripts")


def split(s: str | None) -> list[str] | None:
    return [x for x in s.split(",") if x] if s else None

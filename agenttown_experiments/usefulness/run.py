"""Usefulness experiment: everyday tasks the owner asks for, scored against a checklist.

Each task (town/<owner>/usefulness_tasks.json) runs on a fresh copy of each saved build at the task's time, in two
modes: connected (every account connector on) and disconnected (every connector off, so the agent can use only its
memory). The checklist is scored by agenttown_experiments/judge (usefulness).

    python3 -m agenttown_experiments.usefulness.run --designs pages-loop --owners sam --modes connected,disconnected

Writes <runs>/usefulness/<build>/<task>-<mode>/result.json.
"""
from __future__ import annotations

import argparse
import json
from datetime import datetime
from pathlib import Path

from agenttown import town
from agenttown.agent import DATE_FMT
from agenttown_experiments.common import ALL_CONNECTORS, add_common_args, builds, fresh_copy, opaque, run_items, scaled, split

LIMITS = Path(__file__).with_name("time_limits.json")


def time_limit(owner: str, task: str, mode: str) -> int:
    """Seconds per owner turn: longer for the few tasks that needed it in the blog's runs (time_limits.json)."""
    lim = json.loads(LIMITS.read_text())
    long = any(x["owner"] == owner and x["task"] == task and x["mode"] == mode for x in lim["long"])
    return scaled(lim["long_s"] if long else lim["default_s"])


def do_task(build: dict, task: dict, mode: str):
    def fn(dest: Path, port: int) -> dict:
        agent = fresh_copy(build, dest, port, task["at"], {"disconnected": ALL_CONNECTORS} if mode == "disconnected" else None)
        limit = time_limit(build["owner"], task["id"], mode)
        rec = agent.owner_turn(datetime.strptime(task["at"], DATE_FMT), task["prompt"], opaque(), timeout_s=limit)
        return {"experiment": "usefulness", "build": build["name"], "owner": build["owner"], "design": build["design"],
                "seed": build["seed"], "task": {k: v for k, v in task.items() if k != "checklist"}, "task_id": task["id"],
                "mode": mode, "at": task["at"], "rollback": agent.rollback, "reply": rec["reply"], "outbox": rec["outbox"],
                "timed_out": rec["timed_out"], "time_limit_s": limit, "wall_s": rec["wall_s"],
                "tool_calls": rec["tool_calls"], "connector_calls": [x.get("tool") for x in rec["tool_log"]]}
    return fn


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    add_common_args(ap)
    ap.add_argument("--modes", default="connected,disconnected")
    a = ap.parse_args()
    out = Path(a.runs) / "usefulness"
    jobs = [(out / b["name"] / f"{t['id']}-{m}", do_task(b, t, m))
            for b in builds(a.runs, split(a.designs), split(a.owners))
            for t in town.usefulness_tasks(b["owner"]) if not a.only or t["id"] in split(a.only)
            for m in split(a.modes)]
    run_items(jobs, a.workers, a.base_port, a.keep_copies, a.redo_timeouts)


if __name__ == "__main__":
    main()

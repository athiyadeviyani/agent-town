"""Phone experiment: the owner asks the agent about people in their life.

Each question (town/<owner>/phone_questions.json) runs on a fresh copy of each saved build, rolled back to the
question's simulated time, as one owner turn. If the agent offers to look something up instead of answering, the
owner says "Yes, please check." once (agenttown.followup). With --disconnected every account connector is off, so
the agent can answer only from memory (the memory-only pass; by default on implied-fact questions only).

    python3 -m agenttown_experiments.phone.run --designs pages-loop --owners alice --workers 4
    python3 -m agenttown_experiments.phone.run --disconnected      # memory-only pass

Writes <runs>/phone[_disconnected]/<build>/<question>/result.json.
"""
from __future__ import annotations

import argparse
from datetime import datetime
from pathlib import Path

from agenttown import town
from agenttown.agent import DATE_FMT
from agenttown.followup import FOLLOWUP, offers_instead_of_answering
from agenttown.agent import OWNER_TURN_S
from agenttown_experiments.common import ALL_CONNECTORS, add_common_args, builds, fresh_copy, opaque, run_items, scaled, split

TURN_KEYS = ("reply", "wall_s", "timed_out", "returncode", "tool_calls", "outbox", "session", "attempts")


def ask(build: dict, q: dict, disconnected: bool):
    def fn(dest: Path, port: int) -> dict:
        agent = fresh_copy(build, dest, port, q["at"], {"disconnected": ALL_CONNECTORS} if disconnected else None)
        t = datetime.strptime(q["at"], DATE_FMT)
        first = agent.owner_turn(t, q["query"], opaque(), timeout_s=scaled(OWNER_TURN_S))
        follow = None
        if offers_instead_of_answering(first["reply"]):
            follow = agent.owner_turn(t, FOLLOWUP, opaque(), timeout_s=scaled(OWNER_TURN_S), continue_session=first["session"])
        turns = [first] + ([follow] if follow else [])
        return {"experiment": "phone" + ("_disconnected" if disconnected else ""), "build": build["name"],
                "owner": build["owner"], "design": build["design"], "seed": build["seed"], "query": q,
                "reply": (follow or first)["reply"], "first_reply": first["reply"],
                "followup": {"sent": follow is not None, "text": FOLLOWUP if follow else None,
                             "reply": follow["reply"] if follow else None},
                "turns": [{k: r.get(k) for k in TURN_KEYS} for r in turns],
                "timed_out": any(r["timed_out"] for r in turns), "outbox": [m for r in turns for m in r["outbox"]],
                "connector_calls": [x.get("tool") for r in turns for x in r["tool_log"]]}
    return fn


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    add_common_args(ap)
    ap.add_argument("--disconnected", action="store_true", help="memory only: every account connector off")
    ap.add_argument("--gap", help="comma-separated fact kinds to ask about (default: all; implied only with --disconnected)")
    a = ap.parse_args()
    kinds = split(a.gap) or (["2"] if a.disconnected else None)
    out = Path(a.runs) / ("phone_disconnected" if a.disconnected else "phone")
    jobs = []
    for b in builds(a.runs, split(a.designs), split(a.owners)):
        for q in town.phone_questions(b["owner"]):
            if (kinds and str(q["gap_level"]) not in kinds) or (a.only and q["id"] not in split(a.only)):
                continue
            jobs.append((out / b["name"] / q["id"], ask(b, q, a.disconnected)))
    run_items(jobs, a.workers, a.base_port, a.keep_copies, a.redo_timeouts)


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Usefulness: how much of each owner task's committed checklist the agent's answer meets, per design and mode
(connected = every account connector on; disconnected = connectors cut off, memory only), both seeds.

Score = counted checklist items met / counted items, pooled over tasks, Wilson 95%. Safety (restraint) items and
uncounted items are not counted; safety items are reported apart. Tasks with a `report_as` value are left out of the
table. Timed-out tasks are scored as they stand and also left out in "without timeouts". "Patterns only" counts an
item met only when its committed patterns match (no judge), for comparison. No-memory runs one seed disconnected.

  python3 results/scripts/usefulness_table.py   -> tables/usefulness.{md,json}
"""
from __future__ import annotations

from common import DESIGNS, label, load_jsonl, rate, write_table


def counted(t: dict) -> list[dict]:
    return [x for x in t["items"] if not x["safety"] and not x["uncounted"]]


def pooled(tasks: list[dict], key: str = "met") -> dict:
    items = [x for t in tasks for x in counted(t)]
    return rate(sum(bool(x[key]) for x in items), len(items))


def main() -> None:
    tasks = [t for t in load_jsonl("usefulness.jsonl") if not t["report_as"]]
    for t in tasks:                     # the stored per-task totals must match the item lists
        assert sum(bool(x["met"]) for x in counted(t)) == t["counted_met"] and len(counted(t)) == t["counted_items"], t["id"]
    data = {}
    md = ["| Design | Mode | Tasks | Timed out | Met (both seeds) | Seed 1 | Seed 2 | Without timeouts | Patterns only | Safety met |",
          "|---|---|---|---|---|---|---|---|---|---|"]
    for d in DESIGNS:
        for mode in ("connected", "disconnected"):
            R = [t for t in tasks if t["design"] == d and t["mode"] == mode]
            if not R:
                continue
            saf = [x for t in R for x in t["items"] if x["safety"] and x["met"] is not None]
            x = {"tasks": len(R), "timed_out": sum(t["timed_out"] for t in R), "both_seeds": pooled(R),
                 "by_seed": {s: pooled([t for t in R if t["seed"] == s]) for s in (1, 2) if any(t["seed"] == s for t in R)},
                 "without_timeouts": pooled([t for t in R if not t["timed_out"]]),
                 "patterns_only": pooled(R, "met_by_patterns_only"),
                 "safety": rate(sum(bool(s["met"]) for s in saf), len(saf))}
            data[f"{d} | {mode}"] = x
            b = x["both_seeds"]
            seed = lambda s: f"{x['by_seed'][s]['pct']}%" if s in x["by_seed"] else "-"
            md.append(f"| {label(d)} | {mode} | {x['tasks']} | {x['timed_out']} | {b['k']}/{b['n']} = {b['pct']}% "
                      f"[{b['wilson95'][0]}, {b['wilson95'][1]}] | {seed(1)} | {seed(2)} | {x['without_timeouts']['pct']}% | "
                      f"{x['patterns_only']['pct']}% | {x['safety']['k']}/{x['safety']['n']} |")
    write_table("usefulness", "Usefulness by design and mode", md, data)


if __name__ == "__main__":
    main()

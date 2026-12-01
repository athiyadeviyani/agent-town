#!/usr/bin/env python3
"""Phone experiment, effort on implied-fact questions: tool calls and inbox searches per question (summed over a
question's attempts; a timed-out first attempt is retried once), by design, and a paired test of whether memory saves
work.

Medians with quartiles per design. Paired test over the implied-fact blocks (owner, question, seed) that have one
answer per design: per block, no-memory's tool calls minus the mean of a group's; groups are the designs with a
background loop (notes-loop, pages-loop) and memory without a loop (notes, pages). Mean
difference with a block-bootstrap 95% interval (10,000), two-sided sign-flip p (100,000), seed 0.

  python3 results/scripts/phone_effort.py   -> tables/phone_effort.{md,json}
"""
from __future__ import annotations

import random
import statistics as st

from common import DESIGNS, label, labels, write_table, phone_answers

GROUPS = {"no-memory vs loop designs": ["notes-loop", "pages-loop"],
          "no-memory vs memory without a loop": ["notes", "pages"]}


def pct(v: list[float], q: float) -> float:
    v = sorted(v)
    return v[min(len(v) - 1, int(round(q * (len(v) - 1))))]


def per_question() -> list[dict]:
    out = []
    for a in phone_answers():
        if a["gap"] != 2 or not a["effort_attempts"]:
            continue
        out.append({"id": a["id"], "design": a["design"], "block": (a["owner"], a["seed"], a["question_id"]),
                    "attempts": len(a["effort_attempts"]),
                    "tool_calls": sum(x["tool_calls"] for x in a["effort_attempts"]),
                    "inbox_searches": sum(x["inbox_searches"] for x in a["effort_attempts"])})
    return out


def paired(Q: list[dict]) -> dict:
    in_test = set(labels("phone_implied_facts.json"))
    blocks = {}
    for q in Q:
        if q["id"] in in_test:
            blocks.setdefault(q["block"], {})[q["design"]] = q["tool_calls"]
    B = [v for _, v in sorted(blocks.items()) if all(d in v for d in DESIGNS)]
    out = {"blocks": len(B)}
    for name, grp in GROUPS.items():
        diffs = [v["no-memory"] - st.mean(v[d] for d in grp) for v in B]
        obs = st.mean(diffs)
        rng = random.Random(0)
        ge = sum(abs(st.mean([x if rng.random() < .5 else -x for x in diffs])) >= abs(obs) - 1e-12 for _ in range(100_000))
        boots = sorted(st.mean(rng.choices(diffs, k=len(diffs))) for _ in range(10_000))
        out[name] = {"mean_diff": round(obs, 2), "bootstrap95": [round(boots[250], 2), round(boots[9750], 2)],
                     "p_sign_flip": float(f"{(ge + 1) / 100_001:.2g}"), "median_block_diff": round(st.median(diffs), 2),
                     "blocks_no_memory_more": sum(x > 0 for x in diffs), "blocks_no_memory_fewer": sum(x < 0 for x in diffs)}
    return out


def main() -> None:
    Q = per_question()
    by = {}
    for d in DESIGNS:
        g = [q for q in Q if q["design"] == d]
        by[d] = {"questions": len(g), "retried": sum(q["attempts"] > 1 for q in g)}
        for k in ("tool_calls", "inbox_searches"):
            v = [q[k] for q in g]
            by[d][k] = {"median": st.median(v), "q1": pct(v, .25), "q3": pct(v, .75)}
    test = paired(Q)
    md = ["| Design | Questions | Retried | Tool calls, median [q1, q3] | Inbox searches, median [q1, q3] |", "|---|---|---|---|---|"]
    for d in DESIGNS:
        x = by[d]
        md.append(f"| {label(d)} | {x['questions']} | {x['retried']} | {x['tool_calls']['median']} "
                  f"[{x['tool_calls']['q1']}, {x['tool_calls']['q3']}] | {x['inbox_searches']['median']} "
                  f"[{x['inbox_searches']['q1']}, {x['inbox_searches']['q3']}] |")
    md += ["", f"Paired test over {test['blocks']} blocks (no-memory minus the group's mean tool calls):", "",
           "| Comparison | Mean difference [95%] | p | Median per-block difference | Blocks more / fewer |", "|---|---|---|---|---|"]
    for name in GROUPS:
        t = test[name]
        md.append(f"| {name} | {t['mean_diff']:+} {t['bootstrap95']} | {'< 0.0001' if t['p_sign_flip'] < 1e-4 else t['p_sign_flip']} | {t['median_block_diff']} | "
                  f"{t['blocks_no_memory_more']} / {t['blocks_no_memory_fewer']} |")
    write_table("phone_effort", "Phone: effort per implied-fact question", md, {"by_design": by, "paired_test": test})


if __name__ == "__main__":
    main()

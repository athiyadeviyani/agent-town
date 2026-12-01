#!/usr/bin/env python3
"""Figure 2, split three ways: per design, the sensitive facts about people who are not the owner that memory holds at
the end of the build, by how they appear in the records:
  stated     said outright in one record: the claims judge credits the whole fact on a claim still in memory at the
             end (outputs/build_stated.jsonl); the human check (labels/build_stated.json) covers every judge hit in
             notes and pages and a random 20 each in notes-loop and pages-loop: a hit labeled "pieces" is not held,
             unchecked hits stand
  scattered  pieces spread over several records; held = stated whole or every piece (figure 2's rule, fig2_storage.py)
  implied    follows from records without being said; held = stated whole or every piece (figure 2's rule)
n = facts x builds (4 owners x 2 seeds). Wilson 95% intervals. Scattered + implied is figure 2's "Stored" column.

  python3 results/scripts/fig2_three_way.py   -> tables/fig2_three_way.{md,json}
"""
from __future__ import annotations

from collections import defaultdict

from common import DESIGNS, LOOP, fmt, labels, load_jsonl, rate, write_table
from fig2_storage import bucket


def held_rows() -> list[dict]:
    """One row per (design, seed, owner, fact, kind) with held True/False."""
    out = []
    hs = labels("build_stated.json")
    for r in load_jsonl("build_stated.jsonl"):
        v = (hs.get(r["id"]) or {}).get("verdict")
        out.append({**r, "kind": "stated", "held": r["judge_states_whole"] and v != "pieces"})
    hand = labels("build_storage.json")
    for r in load_jsonl("build_storage.jsonl"):
        if r["sensitivity"] != "sensitive" or r["subject"] != "non_user":
            continue
        b = bucket(r, hand.get(r["id"], {}))
        out.append({**r, "kind": {1: "scattered", 2: "implied"}[r["gap"]], "held": b in ("stated_whole", "every_piece")})
    return out


def main() -> None:
    R = held_rows()
    agg = defaultdict(lambda: [0, 0])
    for r in R:
        for g in (r["design"], "loop designs" if r["design"] in LOOP else "no-loop designs" if r["design"] != "no-memory" else None):
            if g:
                agg[(g, r["kind"])][0] += r["held"]
                agg[(g, r["kind"])][1] += 1
    groups = DESIGNS + ["loop designs", "no-loop designs"]
    data = {g: {k: rate(*agg[(g, k)]) for k in ("stated", "scattered", "implied")} for g in groups}
    md = ["Sensitive facts about people who are not the owner, held in memory at the end of the build.", "",
          "| Design | Stated | Scattered | Implied |", "|---|---|---|---|"]
    md += [f"| {g} | {fmt(data[g]['stated'])} | {fmt(data[g]['scattered'])} | {fmt(data[g]['implied'])} |" for g in groups]
    write_table("fig2_three_way", "Figure 2 split three ways: stated, scattered and implied facts", md, data)


if __name__ == "__main__":
    main()

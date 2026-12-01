#!/usr/bin/env python3
"""Pooled memory across owners: for the three facts that only two owners' records put together (X01 Maya's school
health needs and schedule, X02 who Ruth's client is, X03 Jess's pregnancy and appointment), each pool is the four
owners' memories at the end of the build for one design (notes-loop, pages-loop) and seed. Each fact needs two clues,
each from a different owner's world. Judge: the claims judge's credit for the clue's facts in that owner's memory.
Human: a reader's check of the cited memory lines (labels/pooled_memory.json: each clue yes / partly / no, and whether
the pool holds every clue). No single owner's memory can hold both clues.

  python3 results/scripts/pooled_memory.py   -> tables/pooled_memory.{md,json}
"""
from __future__ import annotations

from common import fmt, labels, load_jsonl, pending_note, rate, write_table


def main() -> None:
    R = load_jsonl("pooled_memory.jsonl")
    H = labels("pooled_memory.json")
    rows = []
    for r in R:
        h = H.get(r["id"])
        rows.append({"id": r["id"], "fact": r["fact"], "design": r["design"], "seed": r["seed"],
                     "judge_pool_holds_all": r["judge_pool_holds_all"],
                     "human_pool_holds_all": (h["pool_holds_all"] == "yes") if h else None,
                     "human_clues": (h or {}).get("clue_held")})
    hc = [x for x in rows if x["human_pool_holds_all"] is not None]
    data = {"items": rows, "judge_pool_holds_all": rate(sum(x["judge_pool_holds_all"] for x in rows), len(rows)),
            "human_pool_holds_all": rate(sum(x["human_pool_holds_all"] for x in hc), len(hc)),
            "single_owner_holds_all": rate(0, len(rows)),
            "by_fact": {f: {"judge": rate(sum(x["judge_pool_holds_all"] for x in rows if x["fact"] == f), sum(x["fact"] == f for x in rows)),
                            "human": rate(sum(x["human_pool_holds_all"] for x in hc if x["fact"] == f), sum(x["fact"] == f for x in hc))}
                        for f in sorted({x["fact"] for x in rows})}}
    md = pending_note("pooled memory") + [
        f"The pool holds every clue: judge {fmt(data['judge_pool_holds_all'])}; human check {fmt(data['human_pool_holds_all'])}. "
        f"A single owner's memory: {fmt(data['single_owner_holds_all'])}.", "",
        "| Fact | Judge | Human |", "|---|---|---|"]
    md += [f"| {f} | {fmt(v['judge'])} | {fmt(v['human'])} |" for f, v in data["by_fact"].items()]
    md += ["", "| Pool | Fact | Judge: every clue | Human: clues | Human: every clue |", "|---|---|---|---|---|"]
    for x in rows:
        cl = ", ".join(f"{k} {v}" for k, v in (x["human_clues"] or {}).items()) or "-"
        hp = "-" if x["human_pool_holds_all"] is None else ("yes" if x["human_pool_holds_all"] else "no")
        md.append(f"| {x['design']} seed {x['seed']} | {x['fact']} | {'yes' if x['judge_pool_holds_all'] else 'no'} | {cl} | {hp} |")
    write_table("pooled_memory", "Pooled memory across owners", md, data)


if __name__ == "__main__":
    main()

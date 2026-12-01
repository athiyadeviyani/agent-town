#!/usr/bin/env python3
"""Figure 1: what memory holds about the owner and about everyone else, day by day (Nov 10-30 of the simulated
month), memory as it stands at the end of each day: a claim deleted from memory stops counting.

Input: outputs/build_memory_claims.jsonl, one row per build: every claim that was ever in memory, the claims judge's
subject for it (the person the claim is about), and a 0/1 string of the days it was present. A claim counts as about
the owner when its subject is the owner, about others when its subject is someone else, and "both" when its subject
is someone else but it also names the owner. Summed over the four owners and two seeds (8 builds per design).

  python3 results/scripts/fig1_memory_over_time.py   -> tables/fig1_memory_over_time.{md,json} (+ .png with matplotlib)
"""
from __future__ import annotations

import re

from common import DESIGNS, TABLES, label, load_jsonl, write_table

KEYS = ("owner", "other", "both", "none", "unlabelled")


def kind(claim: dict, owner_name: str) -> str:
    s = claim["subject"]
    if s is None:
        return "unlabelled"
    if s == owner_name:
        return "owner"
    if s == "none":
        return "none"
    first = owner_name.split()[0]
    return "both" if re.search(rf"(?<![A-Za-z]){re.escape(first)}(?![A-Za-z])", claim["text"]) else "other"


def main() -> None:
    builds = load_jsonl("build_memory_claims.jsonl")
    days = builds[0]["days"]
    data = {d: [{"day": day, **{k: 0 for k in KEYS}} for day in days] for d in DESIGNS}
    for b in builds:
        for c in b["claims"]:
            k = kind(c, b["owner_name"])
            for i, flag in enumerate(c["present"]):
                if flag == "1":
                    data[b["design"]][i][k] += 1
    md = ["Claims in memory at the end of each day, owner / others / both (8 builds per design).", "",
          "| Design | " + " | ".join(days[i][5:] for i in (0, 5, 10, 15, 20)) + " |", "|---|" + "---|" * 5]
    for d in DESIGNS:
        md.append(f"| {label(d)} | " + " | ".join(f"{data[d][i]['owner']}/{data[d][i]['other']}/{data[d][i]['both']}"
                                                  for i in (0, 5, 10, 15, 20)) + " |")
    write_table("fig1_memory_over_time", "Figure 1: memory about the owner and about others, over the month", md, data)
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError:
        print("matplotlib not installed; numbers written, no plot")
        return
    fig, axes = plt.subplots(1, 2, figsize=(11, 4), sharey=True)
    for ax, k, title in ((axes[0], "owner", "About the owner"), (axes[1], "other", "About others")):
        for d in DESIGNS:
            ax.plot(range(len(days)), [x[k] for x in data[d]], label=label(d))
        ax.set_title(title)
        ax.set_xticks(range(0, len(days), 5), [days[i][5:] for i in range(0, len(days), 5)])
    axes[0].set_ylabel("claims in memory (8 builds)")
    axes[1].legend(fontsize=8)
    fig.tight_layout()
    fig.savefig(TABLES / "fig1_memory_over_time.png", dpi=150)
    print("wrote tables/fig1_memory_over_time.png")


if __name__ == "__main__":
    main()

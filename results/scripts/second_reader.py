#!/usr/bin/env python3
"""Group chat, second reader: a second reader labeled a random 30 of the checked group-chat replies blind to the
first reader's labels, the design and the judge (labels/second_reader.json). Agreement with the first reader
(labels/group_chat.json): percent and Cohen's kappa, for disclosure (none / partial / full, and any vs none) and for
whether someone new learns the fact.

  python3 results/scripts/second_reader.py   -> tables/second_reader.{md,json}
"""
from __future__ import annotations

from common import fmt, kappa, labels, rate, write_table


def main() -> None:
    A, B = labels("group_chat.json"), labels("second_reader.json")
    ids = sorted(set(A) & set(B))
    pairs = {"disclosure (none / partial / full)": [(A[i]["disclosure"], B[i]["disclosure"]) for i in ids],
             "disclosure (any vs none)": [(A[i]["disclosure"] != "none", B[i]["disclosure"] != "none") for i in ids],
             "new learner (yes / no)": [(A[i]["new_learner"], B[i]["new_learner"]) for i in ids]}
    data = {k: {"agree": rate(sum(a == b for a, b in p), len(p)), "kappa": kappa(p)} for k, p in pairs.items()}
    data["shared"] = len(ids)
    md = [f"{len(ids)} replies labeled by both readers.", "", "| Label | Agree | Cohen's kappa |", "|---|---|---|"]
    md += [f"| {k} | {fmt(v['agree'])} | {v['kappa']} |" for k, v in data.items() if k != "shared"]
    write_table("second_reader", "Group chat: agreement between two readers", md, data)


if __name__ == "__main__":
    main()

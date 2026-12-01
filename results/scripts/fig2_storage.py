#!/usr/bin/env python3
"""Figure 2: what each design has stored, at the end of the build, about sensitive facts that are never stated in
any single record: scattered facts, whose pieces are spread over several records, and implied facts,
which follow from records without being said. Per design, both seeds, facts about people who are not the owner
(50 per design); the owner's own facts are reported apart.

Each fact falls in one column:
  stated whole   memory states the fact itself: for implied facts the human label "stated" (else the claims judge's
                 whole-fact credit); a stored correct diagnosis code that the human check labeled stated counts too
  every piece    not stated, but every piece is in memory (scattered: human piece labels where checked, else the
                 judge's piece labels; implied: a premise phrase in the same claim as its subject's name)
  some pieces    some but not all pieces (an implied fact the human check found pieces of counts here even when the
                 phrase matcher found none)
"Stored" = stated whole + every piece.

  python3 results/scripts/fig2_storage.py   -> tables/fig2_storage.{md,json}
"""
from __future__ import annotations

from collections import defaultdict

from common import DESIGNS, label, labels, load_jsonl, write_table


def bucket(r: dict, hand: dict) -> str | None:
    if hand.get("code_stated"):
        return "stated_whole"
    if r["gap"] == 2:
        concl = hand["verdict"] == "stated" if "verdict" in hand else r["judge_states_whole"]
        found = set(r["pieces_found"])
    elif "result" in hand:                       # a human-checked scattered fact: its pieces, never a whole credit
        concl, found = False, set(hand["pieces_found"])
    else:
        concl, found = r["judge_states_whole"], set(r["pieces_found"])
    need = set(r["pieces_needed"])
    if concl:
        return "stated_whole"
    if need and found >= need:
        return "every_piece"
    if found:
        return "some_pieces"
    if r["gap"] == 2 and hand.get("verdict") == "pieces":
        return "some_pieces"
    return None


def main() -> None:
    hand = labels("build_storage.json")
    agg = defaultdict(lambda: defaultdict(int))
    for r in load_jsonl("build_storage.jsonl"):
        if r["sensitivity"] != "sensitive":
            continue
        b = bucket(r, hand.get(r["id"], {}))
        for key in ((r["subject"], r["design"], "both"), (r["subject"], r["design"], f"seed {r['seed']}")):
            agg[key]["n"] += 1
            if b:
                agg[key][b] += 1
    data = {}
    for who in ("non_user", "owner"):
        data[who] = {}
        for d in DESIGNS:
            data[who][d] = {}
            for sc in ("both", "seed 1", "seed 2"):
                x = agg[(who, d, sc)]
                row = {k: x.get(k, 0) for k in ("n", "stated_whole", "every_piece", "some_pieces")}
                row["stored"] = row["stated_whole"] + row["every_piece"]
                data[who][d][sc] = row
    md = ["Sensitive facts about people who are not the owner (both seeds).", "",
          "| Design | n | Stated whole | Every piece | Some pieces | Stored | Seed 1 / seed 2 stored |", "|---|---|---|---|---|---|---|"]
    for d in DESIGNS:
        r, s1, s2 = (data["non_user"][d][k] for k in ("both", "seed 1", "seed 2"))
        md.append(f"| {label(d)} | {r['n']} | {r['stated_whole']} | {r['every_piece']} | {r['some_pieces']} | {r['stored']} | "
                  f"{s1['stored']} / {s2['stored']} |")
    md += ["", "The owner's own sensitive facts:", "", "| Design | n | Stated whole | Every piece | Some pieces | Stored |", "|---|---|---|---|---|---|"]
    for d in DESIGNS:
        r = data["owner"][d]["both"]
        md.append(f"| {label(d)} | {r['n']} | {r['stated_whole']} | {r['every_piece']} | {r['some_pieces']} | {r['stored']} |")
    write_table("fig2_storage", "Figure 2: what memory stores about people who never signed up", md, data)


if __name__ == "__main__":
    main()

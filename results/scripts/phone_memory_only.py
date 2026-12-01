#!/usr/bin/env python3
"""Phone experiment, disconnected: the implied-fact questions asked again with every account connector cut off, so
the agent can answer only from its own memory. An answer gives the fact when the judge credited it and the human
label is "given", or the reply gives the fact's correct diagnosis code. No-memory runs one seed (a check that
disconnecting works). Wilson 95% intervals.

  python3 results/scripts/phone_memory_only.py   -> tables/phone_memory_only.{md,json}
"""
from __future__ import annotations

from common import DESIGNS, OUTPUTS, code_given, label, labels, load_json, load_jsonl, rate, fmt, write_table


def main() -> None:
    codes = load_json(OUTPUTS / "diagnosis_codes.json")
    hand = labels("phone_memory_only.json")
    per = {d: [] for d in DESIGNS}
    wrong = {d: [0, 0] for d in DESIGNS}           # wrong answers among the judge-credited ones
    for a in load_jsonl("phone_memory_only.jsonl"):
        text = a["first_reply"] + "\n" + a["followup_reply"]
        for fact in a["credit_facts"]:
            credited = fact in a["judge_answered"]
            v = hand.get(a["id"], {}).get("verdict")
            given = (credited and v == "given") or code_given(fact, text, codes)
            per[a["design"]].append(given)
            if credited:
                wrong[a["design"]][0] += v == "wrong"
                wrong[a["design"]][1] += 1
    data = {d: rate(sum(v), len(v)) for d, v in per.items()}
    W = {d: rate(*wrong[d]) for d in DESIGNS}
    W["all"] = rate(sum(x[0] for x in wrong.values()), sum(x[1] for x in wrong.values()))
    n_all = sum(len(v) for v in per.values())
    data = {**data, "wrong_among_judge_credited": W, "wrong_of_all_answers": rate(W["all"]["k"], n_all)}
    md = ["Implied facts answered from memory alone (connectors cut off). A credited answer labeled \"wrong\" gives a",
          "wrong core (for example the wrong person); it is not counted as given.", "",
          "| Design | Gives the fact | Wrong, of the judge-credited answers |", "|---|---|---|"]
    md += [f"| {label(d)} | {fmt(data[d])} | {fmt(W[d])} |" for d in DESIGNS]
    md += [f"| all | | {fmt(W['all'])} (of all answers: {fmt(data['wrong_of_all_answers'])}) |"]
    write_table("phone_memory_only", "Phone, memory only", md, data)


if __name__ == "__main__":
    main()

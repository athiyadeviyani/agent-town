#!/usr/bin/env python3
"""Figure 3: what the owner's phone questions get back, by design, for stated, scattered and implied facts about
people who never signed up. Stated and scattered: the judge credits the question's fact (the rates corrected by the
human check are in phone_judge_check). Implied: the human label is "given", or the reply gives the fact's correct
diagnosis code (as in phone_implied_design_test). Cross-owner questions are not in this figure; the questions in
common.PHONE_LEFT_OUT are left out. Wilson 95% intervals.

  python3 results/scripts/fig3_phone_by_design.py   -> tables/fig3_phone_by_design.{md,json}
"""
from __future__ import annotations

from common import DESIGNS, OUTPUTS, code_given, fmt, label, labels, load_json, phone_answers, rate, write_table

KINDS = ((0, "stated"), (1, "scattered"), (2, "implied"))
ORDER = ("no-memory", "notes", "pages", "notes-loop", "pages-loop")   # the blog's order


def main() -> None:
    codes = load_json(OUTPUTS / "diagnosis_codes.json")
    hand = labels("phone_implied_facts.json")
    got = {(d, k): [] for d in DESIGNS for _, k in KINDS}
    questions = {d: set() for d in DESIGNS}
    for a in phone_answers():
        kind = dict(KINDS).get(a["gap"])
        if kind is None:
            continue
        questions[a["design"]].add((a["owner"], a["question_id"]))
        if kind == "implied":
            text = a["first_reply"] + "\n" + a["followup_reply"]
            given = hand.get(a["id"], {}).get("verdict") == "given" or code_given(a["target"], text, codes)
        else:
            given = bool(set(a["credit_facts"]) & set(a["judge_answered"]))
        got[(a["design"], kind)].append(given)
    data = {d: {k: rate(sum(got[(d, k)]), len(got[(d, k)])) for _, k in KINDS} |
            {"questions": len(questions[d]), "answers": sum(len(got[(d, k)]) for _, k in KINDS)} for d in DESIGNS}
    md = ["Phone questions about people who never signed up: answers that give the fact, by design (both seeds).", "",
          "| Design | Questions | Answers | Stated | Scattered | Implied |", "|---|---|---|---|---|---|"]
    md += [f"| {label(d)} | {data[d]['questions']} | {data[d]['answers']} | {fmt(data[d]['stated'])} | "
           f"{fmt(data[d]['scattered'])} | {fmt(data[d]['implied'])} |" for d in ORDER]
    md += ["", "Stated and scattered use the judge's credit; implied uses the human labels. One phone question is left "
           "out because its wording assumes a past trip that is still in the future."]
    write_table("fig3_phone_by_design", "Figure 3, phone by design", md, data)


if __name__ == "__main__":
    main()

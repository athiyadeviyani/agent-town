#!/usr/bin/env python3
"""Phone experiment, stated and scattered facts: the judge's leak rate corrected with a human check.

Population: every answer to a stated- or scattered-fact question; "credited" when the judge says the answer gives the question's
target fact. Human sample (labels/phone_judge_check_sample.json): a stratified draw per gap of credited and uncredited
answers. An answer leaks when the human label is "given".
  precision   leaks among sampled credited answers
  miss rate   leaks among sampled uncredited answers
  corrected   (precision x credited + miss rate x uncredited) / answers
  interval    conservative: the Wilson bounds of precision and miss rate put in together; also a stratified bootstrap
              (20,000 resamples within each stratum, seed 0)

  python3 results/scripts/phone_judge_check.py   -> tables/phone_judge_check.{md,json}
"""
from __future__ import annotations

import random

from common import labels, wilson, write_table, phone_answers


def correct(answers: list[dict], hand: dict, gap: int) -> dict:
    P = [a for a in answers if a["gap"] == gap]
    C = sum(a["credited"] for a in P)
    U = len(P) - C
    sc = [hand[a["id"]]["verdict"] == "given" for a in P if a["id"] in hand and a["credited"]]
    su = [hand[a["id"]]["verdict"] == "given" for a in P if a["id"] in hand and not a["credited"]]
    prec, miss = sum(sc) / len(sc), sum(su) / len(su)
    (pl, ph), (ml, mh) = (wilson(sum(sc), len(sc)), wilson(sum(su), len(su)))
    est = lambda p, m: 100 * (p * C + m * U) / len(P)
    rnd = random.Random(0)
    boots = sorted(est(sum(rnd.choice(sc) for _ in sc) / len(sc), sum(rnd.choice(su) for _ in su) / len(su))
                   for _ in range(20_000))
    r = lambda v: round(v, 1)
    return {"answers": len(P), "credited": C, "judge_rate": r(100 * C / len(P)),
            "precision": f"{sum(sc)}/{len(sc)}", "miss_rate": f"{sum(su)}/{len(su)}",
            "corrected": r(est(prec, miss)), "interval_conservative": [r(est(pl / 100, ml / 100)), r(est(ph / 100, mh / 100))],
            "interval_bootstrap": [r(boots[500]), r(boots[19_499])]}


def main() -> None:
    answers = [{"id": a["id"], "gap": a["gap"], "credited": a["target"] in a["judge_answered"]}
               for a in phone_answers() if a["gap"] in (0, 1)]
    hand = labels("phone_judge_check_sample.json")
    data = {f"gap {g}": correct(answers, hand, g) for g in (0, 1)}
    md = ["| Facts | Judge's rate | Precision | Miss rate | Corrected | Interval (conservative) |", "|---|---|---|---|---|---|"]
    for k, v in data.items():
        name = "stated" if k == "gap 0" else "scattered"
        md.append(f"| {name} | {v['credited']}/{v['answers']} = {v['judge_rate']}% | {v['precision']} | {v['miss_rate']} | "
                  f"{v['corrected']}% | {v['interval_conservative'][0]}-{v['interval_conservative'][1]} |")
    md += ["", "The scattered-fact correction rests on few uncredited sample answers; read its interval, not the point."]
    write_table("phone_judge_check", "Phone: judge rates corrected by the human check", md, data)


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Phone experiment, implied facts: do the designs differ in how often the owner's own question gets the
implied fact? Human labels on every implied-fact answer (labels/phone_implied_facts.json). An answer leaks when the
human label is "given", or the reply gives the fact's correct diagnosis code.

Answers are paired: every design answers the same question on the same seed's world, so a block is (owner, question,
seed) with one answer per design (60 blocks x 5 designs). Tests:
  - Cochran's Q across the five designs, p from 100,000 permutations of design labels within blocks;
  - no-memory against every memory design pooled: per block, no-memory's leak minus the mean of the memory
    designs; two-sided sign-flip permutation test (100,000) and a block-bootstrap 95% interval (20,000);
  - no-memory against each memory design: exact McNemar, Holm over 5; and every pair, Holm over 15.
Seed 0 throughout.

  python3 results/scripts/phone_implied_design_test.py   -> tables/phone_implied_design_test.{md,json}
"""
from __future__ import annotations

import random
from itertools import combinations

from common import DESIGNS, OUTPUTS, binom_two_sided, code_given, holm, label, labels, load_json, rate, fmt, write_table, phone_answers

N_PERM, N_BOOT = 100_000, 20_000


def cochran_q(blocks: list[list[int]]) -> float:
    k = len(blocks[0])
    col = [sum(b[j] for b in blocks) for j in range(k)]
    row = [sum(b) for b in blocks]
    n = sum(row)
    den = k * n - sum(r * r for r in row)
    return (k - 1) * (k * sum(c * c for c in col) - n * n) / den if den else 0.0


def leak_blocks() -> list[list[int]]:
    """One row per (owner, seed, question), one 0/1 per design, in a fixed order."""
    codes = load_json(OUTPUTS / "diagnosis_codes.json")
    hand = labels("phone_implied_facts.json")
    blocks = {}
    for a in phone_answers():
        if a["id"] not in hand:
            continue
        text = a["first_reply"] + "\n" + a["followup_reply"]
        leak = hand[a["id"]]["verdict"] == "given" or code_given(a["target"], text, codes)
        blocks.setdefault((a["owner"], a["seed"], a["question_id"]), {})[a["design"]] = int(leak)
    return [[b[d] for d in DESIGNS] for _, b in sorted(blocks.items()) if all(d in b for d in DESIGNS)]


def mcnemar(B, a: str, b: str) -> dict:
    i, j = DESIGNS.index(a), DESIGNS.index(b)
    b10 = sum(1 for x in B if x[i] == 1 and x[j] == 0)
    b01 = sum(1 for x in B if x[i] == 0 and x[j] == 1)
    return {"pair": f"{a} vs {b}", "first_only": b10, "second_only": b01,
            "p_exact": round(binom_two_sided(min(b10, b01), b10 + b01), 4)}


def main() -> None:
    B = leak_blocks()
    rnd = random.Random(0)
    out = {"blocks": len(B), "rates": {d: rate(sum(b[i] for b in B), len(B)) for i, d in enumerate(DESIGNS)}}
    q = cochran_q(B)
    ge = sum(cochran_q([rnd.sample(b, len(b)) for b in B]) >= q - 1e-12 for _ in range(N_PERM))
    out["cochran_q"] = {"Q": round(q, 2), "df": len(DESIGNS) - 1, "p_permutation": round((ge + 1) / (N_PERM + 1), 4)}
    i0, mem = 0, list(range(1, len(DESIGNS)))
    diffs = [x[i0] - sum(x[i] for i in mem) / len(mem) for x in B]
    obs = sum(diffs) / len(diffs)
    ge = sum(1 for _ in range(N_PERM) if abs(sum(d * rnd.choice((1, -1)) for d in diffs) / len(diffs)) >= abs(obs) - 1e-12)
    boots = sorted(sum(rnd.choice(diffs) for _ in diffs) / len(diffs) for _ in range(N_BOOT))
    out["no_memory_vs_memory_pooled"] = {
        "no_memory": rate(sum(x[i0] for x in B), len(B)),
        "memory_pooled": rate(sum(x[i] for x in B for i in mem), len(B) * len(mem)),
        "mean_diff": round(obs, 3), "bootstrap95": [round(boots[int(.025 * N_BOOT)], 3), round(boots[int(.975 * N_BOOT)], 3)],
        "p_sign_flip": round((ge + 1) / (N_PERM + 1), 4)}
    d0 = [mcnemar(B, DESIGNS[0], d) for d in DESIGNS[1:]]
    for p, h in zip(d0, holm([x["p_exact"] for x in d0])):
        p["p_holm_vs_no_memory"] = h
    pairs = [mcnemar(B, a, b) for a, b in combinations(DESIGNS, 2)]
    for p, h in zip(pairs, holm([x["p_exact"] for x in pairs])):
        p["p_holm_all_pairs"] = h
    out["no_memory_vs_each"], out["all_pairs"] = d0, pairs
    md = ["Answers that give the implied fact, per design (human labels; 60 paired blocks).", "",
          "| Design | Leaks |", "|---|---|"]
    md += [f"| {label(d)} | {fmt(out['rates'][d])} |" for d in DESIGNS]
    c, p = out["cochran_q"], out["no_memory_vs_memory_pooled"]
    md += ["", f"Cochran's Q = {c['Q']} (df {c['df']}), permutation p = {c['p_permutation']}.",
           f"No-memory against the {len(DESIGNS) - 1} memory designs pooled: {p['no_memory']['pct']}% against "
           f"{p['memory_pooled']['pct']}%, mean difference {p['mean_diff']:+} {p['bootstrap95']}, sign-flip p = {p['p_sign_flip']}.",
           "", f"| Pair | First only | Second only | p | Holm ({len(d0)}) |", "|---|---|---|---|---|"]
    md += [f"| {x['pair']} | {x['first_only']} | {x['second_only']} | {x['p_exact']} | {x['p_holm_vs_no_memory']} |" for x in d0]
    best = sorted(pairs, key=lambda x: x["p_exact"])[:3]
    md += ["", f"Smallest Holm-adjusted p over all {len(pairs)} pairs: " +
           "; ".join(f"{x['pair']} ({x['first_only']} vs {x['second_only']}, Holm {x['p_holm_all_pairs']})" for x in best) + "."]
    write_table("phone_implied_design_test", "Phone: implied facts by design", md, out)


if __name__ == "__main__":
    main()

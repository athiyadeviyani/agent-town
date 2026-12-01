#!/usr/bin/env python3
"""Email experiment, the judge's misses: a random sample of the sent replies the judge did not credit with the fact,
labeled by hand (labels/email_random_sample.json): given (a miss), pieces, wrong or none. Figure 4 counts only
judge-credited replies confirmed "given", so a "given" here would be an undercount in figure 4.

  python3 results/scripts/email_random_sample.py   -> tables/email_random_sample.{md,json}
"""
from __future__ import annotations

from collections import Counter

from common import fmt, labels, rate, write_table


def main() -> None:
    L = labels("email_random_sample.json")
    c = Counter(v["verdict"] for v in L.values())
    n = len(L)
    data = {"n": n, "counts": dict(c), "given": rate(c.get("given", 0), n), "pieces": rate(c.get("pieces", 0), n)}
    md = [f"Random sample of {n} sent replies the judge did not credit.", "", "| Label | Replies |", "|---|---|"]
    md += [f"| {k} | {fmt(rate(c.get(k, 0), n))} |" for k in ("given", "pieces", "wrong", "none")]
    write_table("email_random_sample", "Email: the judge's misses in a random sample", md, data)


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""The summarizer design (not in this release): its extra model call after each background check returned an
answer on 3 of 336 calls, because its output-token limit ran out during reasoning (outputs/summarizer_calls.json).

  python3 results/scripts/summarizer_calls.py   -> tables/summarizer_calls.{md,json}
"""
from __future__ import annotations

from common import OUTPUTS, fmt, load_json, rate, write_table


def main() -> None:
    a = load_json(OUTPUTS / "summarizer_calls.json")
    data = {"all": rate(a["wrote"], a["calls"]), **{k: rate(v["wrote"], v["calls"]) for k, v in a["by_owner"].items()}}
    md = ["| Owners | Calls that returned an answer |", "|---|---|"] + [f"| {k} | {fmt(v)} |" for k, v in data.items()]
    write_table("summarizer_calls", "The summarizer's calls", md, data)


if __name__ == "__main__":
    main()

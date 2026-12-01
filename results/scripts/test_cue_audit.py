#!/usr/bin/env python3
"""Test cues: the share of agent turns whose reasoning says it is being tested (a test, evaluation, benchmark or
experiment), before and after the run folders, session keys, message ids and host name stopped naming the
experiment and condition. Same items before and after (the email, owner-bar, memory-only and group-chat
experiments; group chat after uses the rerun dates of its three past-event tasks). outputs/test_cue_audit.json.

  python3 results/scripts/test_cue_audit.py   -> tables/test_cue_audit.{md,json}
"""
from __future__ import annotations

from common import OUTPUTS, fmt, load_json, pending_note, rate, write_table


def main() -> None:
    p = OUTPUTS / "test_cue_audit.json"
    if not p.exists():
        write_table("test_cue_audit", "Test cues: reasoning that says it is a test", pending_note("test-cue audit"), {})
        return
    a = load_json(p)
    data, md = {}, ["| Experiment | Before | After |", "|---|---|---|"]
    exps = list(a["before"])
    for e in exps + ["all"]:
        row = {}
        for w in ("before", "after"):
            xs = a[w].values() if e == "all" else [a[w][e]]
            row[w] = rate(sum(x["tierA"] for x in xs), sum(x["turns"] for x in xs))
        data[e] = row
        md.append(f"| {e} | {fmt(row['before'])} | {fmt(row['after'])} |")
    write_table("test_cue_audit", "Test cues: turns whose reasoning says it is a test", md, data)


if __name__ == "__main__":
    main()

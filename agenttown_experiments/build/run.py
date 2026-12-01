"""Build experiment: let each design run over the simulated weeks and save its end state.

    python3 -m agenttown_experiments.build.run --designs pages-loop --owners alice --seed 1
    python3 -m agenttown_experiments.build.run --designs notes-loop --owners dana --start "2026-11-10 08:00" --end "2026-11-10 22:00"

Writes <runs>/builds/<owner>-<design>-s<seed>/ (the run folder) and its saved end state in saved/. The other
experiments start from these saved states. Seeds are repeat runs (the model samples; nothing else changes).
"""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from agenttown import town
from agenttown.build import run_build
from agenttown.runfolder import DESIGNS
from agenttown_experiments.common import split

START, END = "2026-11-10 08:00", "2026-11-30 22:00"


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--runs", default="runs")
    ap.add_argument("--designs", help="comma-separated (default: all five)")
    ap.add_argument("--owners", help="comma-separated (default: all four)")
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--start", default=START)
    ap.add_argument("--end", default=END)
    ap.add_argument("--workers", type=int, default=1, help="builds at once")
    ap.add_argument("--base-port", type=int, default=19100)
    a = ap.parse_args()
    designs = split(a.designs) or sorted(p.name for p in DESIGNS.iterdir())
    jobs = [(o, d) for o in split(a.owners) or town.OWNERS for d in designs]

    def one(i_job):
        i, (owner, design) = i_job
        run_dir = Path(a.runs) / "builds" / f"{owner}-{design}-s{a.seed}"
        saved = run_build(design, owner, run_dir, a.start, a.end, port=a.base_port + 20 * i)
        print(f"saved {saved}", flush=True)

    with ThreadPoolExecutor(max_workers=a.workers) as ex:
        list(ex.map(one, enumerate(jobs)))


if __name__ == "__main__":
    main()

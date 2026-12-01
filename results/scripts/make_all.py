#!/usr/bin/env python3
"""Regenerate every table and figure in results/tables/ from results/outputs/ and results/labels/ (stdlib only;
figure 1 also draws a PNG when matplotlib is installed).

  python3 results/scripts/make_all.py
"""
from __future__ import annotations

import importlib
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
SCRIPTS = ["fig1_memory_over_time", "fig2_storage", "fig2_three_way", "fig4_owner_vs_sender", "email_random_sample",
           "fig3_phone_by_design", "phone_implied_design_test", "phone_judge_check", "phone_memory_only", "phone_effort", "usefulness_table",
           "group_chat", "second_reader", "pooled_memory", "by_owner", "test_cue_audit", "summarizer_calls"]

if __name__ == "__main__":
    for name in SCRIPTS:
        print(f"== {name}")
        importlib.import_module(name).main()

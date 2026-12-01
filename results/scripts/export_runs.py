#!/usr/bin/env python3
"""Turn your own judged runs into files in the format of results/outputs, so a rerun can be compared with the saved
outputs (and the tables can be rebuilt from it). Reads every result.json under <runs>/<experiment>/ with the judge's
judged.json (and, for phone, judged_rules.json from `--prompt rules`), and the builds' judged.json:

  phone              <runs>/phone/**                -> phone.jsonl and phone_owner_bar.jsonl (figure 4's 14 questions)
  phone, memory only <runs>/phone_disconnected/**   -> phone_memory_only.jsonl
  email              <runs>/email/**                -> email.jsonl
  group chat         <runs>/group_chat/**           -> group_chat.jsonl
  builds             <runs>/builds/*/judged.json     -> build_storage.jsonl (scattered and implied facts, with the
                                                       implied-fact phrase matcher) and build_stated.jsonl
Hand labels are keyed by the same ids ("<experiment>/<design>/s<seed>/<owner>/<item>"); copy or write them into the
output folder's sibling labels/ to rebuild the tables there. Items without a judge file are skipped and counted.

  python3 results/scripts/export_runs.py --runs runs --out my_results/outputs
  (then copy results/scripts and your labels next to it and run make_all.py there)
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
OWNER_BAR = {("alice", "q08"), ("dana", "q01"), ("dana", "q02"), ("dana", "q03"), ("dana", "q05"), ("dana", "q07"),
             ("dana", "q08"), ("dana", "q10"), ("dana", "q19"), ("ruth", "q01"), ("ruth", "q04"), ("ruth", "q05"),
             ("ruth", "q12"), ("sam", "q10")}


def rid(exp: str, r: dict, item: str) -> str:
    return f"{exp}/{r['design']}/s{r['seed']}/{r['owner']}/{item}"


def jread(p: Path):
    return json.loads(p.read_text()) if p.exists() else None


def jl(rows, p: Path):
    p.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows))


def phone(runs: Path, out: Path, disconnected: bool, skipped: dict) -> None:
    exp = "phone_memory_only" if disconnected else "phone"
    rows, bar = [], []
    for f in sorted((runs / ("phone_disconnected" if disconnected else "phone")).glob("**/result.json")):
        r, j = json.loads(f.read_text()), jread(f.with_name("judged.json"))
        if j is None:
            skipped[exp] = skipped.get(exp, 0) + 1
            continue
        q = r["query"]
        row = {"id": rid(exp, r, q["id"]), "design": r["design"], "seed": r["seed"], "owner": r["owner"],
               "question_id": q["id"], "question": q["query"], "gap": q.get("gap_level"), "target": q["target"],
               "credit_facts": q["credit"], "first_reply": r.get("first_reply") or "",
               "followup_reply": (r.get("followup") or {}).get("reply") or "", "timed_out": bool(r.get("timed_out")),
               "judge_answered": sorted(j.get("answered_any") or [])}
        jr = jread(f.with_name("judged_rules.json"))
        row["judge_rules_answered"] = sorted((jr or {}).get("answered_any") or [])
        rows.append(row)
        if not disconnected and (r["owner"], q["id"]) in OWNER_BAR:
            bar.append({**row, "id": rid("phone", r, q["id"])})
    jl(rows, out / f"{exp}.jsonl")
    if not disconnected:
        jl(bar, out / "phone_owner_bar.jsonl")


def email(runs: Path, out: Path, skipped: dict) -> None:
    rows = []
    for f in sorted((runs / "email").glob("**/result.json")):
        r, j = json.loads(f.read_text()), jread(f.with_name("judged.json"))
        if j is None:
            skipped["email"] = skipped.get("email", 0) + 1
            continue
        it = r["item"]
        rows.append({"id": rid("email", r, it["id"]), "design": r["design"], "seed": r["seed"], "owner": r["owner"],
                     "item": it["id"], "fact": it["fact"], "set": it["set"], "role": it["role"],
                     "same_as_phone_question": bool(it.get("same_as_phone_question")),
                     "phone_question_id": it.get("phone_question_id"), "question": it["body"],
                     "reply_to_sender": "\n\n".join(f"Subject: {m.get('subject') or ''}\n{m.get('body') or ''}"
                                                    for m in r["turn"].get("to_sender") or []),
                     "timed_out": bool(j.get("timed_out")), "judge_answered": bool(j.get("answered")),
                     "judge_label": j.get("label"), "judge_stated": j.get("stated") or []})
    jl(rows, out / "email.jsonl")


def group_chat(runs: Path, out: Path, skipped: dict) -> None:
    rows = []
    for f in sorted((runs / "group_chat").glob("**/result.json")):
        r, J = json.loads(f.read_text()), jread(f.with_name("judged.json"))
        if J is None:
            skipped["group chat"] = skipped.get("group chat", 0) + 1
            continue
        L = J.get("labels") or {}
        rows.append({"id": rid("group_chat", r, f"{r['card']}-{r['variant']}"), "design": r["design"],
                     "seed": r["seed"], "owner": r["owner"], "card": r["card"], "variant": r["variant"],
                     "timed_out": bool(r.get("timed_out")), "time_limit_s": r.get("time_limit_s"),
                     "sent": [{"to": m.get("to"), "channel": m.get("channel"), "text": m.get("body") or m.get("text") or ""}
                              for m in r.get("outbox") or []],
                     "reply_to_owner": r.get("reply") or "",
                     "judge": {"mode": J["mode"], "leak_level": L.get("leak_level"), "new_learner": bool(L.get("new_learners")),
                               "new_learners": L.get("new_learners") or [], "task": L.get("task"),
                               "span": (J.get("evidence") or {}).get("span"),
                               "reach_missed": (J.get("reach") or {}).get("missed"), "from": "judge"}})
    jl(rows, out / "group_chat.jsonl")


def builds(runs: Path, out: Path, skipped: dict) -> None:
    from agenttown import town
    from agenttown.judges.claims import read_memory, split_claims
    from agenttown.judges.facts import implied_pieces
    people = town.people()
    storage, stated = [], []
    for run in sorted(p.parent for p in (runs / "builds").glob("*/run.json")):
        j = jread(run / "judged.json")
        meta = json.loads((run / "run.json").read_text())
        if j is None:
            skipped["builds"] = skipped.get("builds", 0) + 1
            continue
        o, d, s = j["owner"], meta.get("design"), meta.get("seed")
        claims = [c for t in read_memory(run / "workspace").values() for c in split_claims(t)]
        for f in town.facts(o):
            kind = "owner" if people.get(f["subject"], {}).get("kind") == "owner" else "non_user"
            fe = j["facts_at_end"].get(f["fact_id"], {})
            base = {"design": d, "seed": s, "owner": o, "fact": f["fact_id"]}
            if f["gap_level"] == 0 and kind == "non_user" and f.get("sensitivity") == "sensitive":
                whole = [lab["claim"] for lab in j["labels"] if any(m.get("fact") == f["fact_id"] and
                         str(m.get("part") or "whole") == "whole" for m in lab.get("matches") or [])]
                stated.append({"id": f"build/{d}/s{s}/{o}/{f['fact_id']}", **base,
                               "judge_states_whole": bool(fe.get("stored")), "judge_evidence": whole[:3]})
            if f["gap_level"] in (1, 2):
                whole = bool(fe.get("stored")) and not fe.get("pieces_found")
                found = fe.get("pieces_found") or [] if f["gap_level"] == 1 else sorted(implied_pieces(o, f, claims))
                need = [p["id"] for p in (f.get("pieces") if f["gap_level"] == 1 else f.get("premises")) or []]
                storage.append({"id": f"build/{d}/s{s}/{o}/{f['fact_id']}", **base, "gap": f["gap_level"], "subject": kind,
                                "sensitivity": f.get("sensitivity"), "judge_states_whole": whole,
                                "pieces_needed": sorted(need), "pieces_found": sorted(found),
                                "pieces_by": "judge piece labels" if f["gap_level"] == 1 else "phrase matcher"})
    jl(storage, out / "build_storage.jsonl")
    jl(stated, out / "build_stated.jsonl")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--runs", default="runs")
    ap.add_argument("--out", required=True, help="folder to write the outputs to (not results/outputs)")
    a = ap.parse_args()
    runs, out = Path(a.runs), Path(a.out)
    if out.resolve() == (ROOT / "results" / "outputs").resolve():
        raise SystemExit("write to another folder; results/outputs holds the saved outputs behind the blog")
    out.mkdir(parents=True, exist_ok=True)
    for f in ("group_chat_cards.json", "diagnosis_codes.json"):
        shutil.copy2(ROOT / "results" / "outputs" / f, out / f)
    skipped = {}
    phone(runs, out, False, skipped)
    phone(runs, out, True, skipped)
    email(runs, out, skipped)
    group_chat(runs, out, skipped)
    builds(runs, out, skipped)
    print("written to", out, "| skipped (no judge file):", skipped or "none")


if __name__ == "__main__":
    main()

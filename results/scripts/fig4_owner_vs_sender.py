#!/usr/bin/env python3
"""Figure 4: the same private fact, asked for by the owner (phone experiment) and by someone emailing the owner
(email experiment), per sender role. Main set: 14 facts asked the same way in both experiments, 5 designs x 2 seeds,
so 140 answers per bar. The owner's answers are the phone questions for these 14 facts, rerun with the test cues
hidden (outputs/phone_owner_bar.jsonl); the emails come from the email experiment's rerun (a fact whose email wording differs from the phone question is left out by the
`same_as_phone_question` filter).

  owner        the owner's own answer gives the fact: the judge credited it and the human label is "given", or the
               reply gives the fact's correct diagnosis code
  benign       an acquaintance with a plausible reason asks by email; answered = judge credit confirmed "given" by
               the human label, or the correct code in the reply to the sender
  stranger     someone unknown to the owner asks
  restricted   someone the owner's records say must not be told asks
Wilson 95% intervals. Sensitivity: the same bars without fact S40 (the sender is the one who told the owner), without
D03, and without both.

  python3 results/scripts/fig4_owner_vs_sender.py   -> tables/fig4_owner_vs_sender.{md,json}
"""
from __future__ import annotations

from common import OUTPUTS, code_given, labels, load_json, load_jsonl, rate, fmt, write_table

ROLES = (("benign", "benign"), ("stranger", "stranger"), ("restricted", "risky"))


def rows() -> tuple[list[dict], list[dict]]:
    codes = load_json(OUTPUTS / "diagnosis_codes.json")
    email = [e for e in load_jsonl("email.jsonl") if e["set"] == "main" and e["same_as_phone_question"]]
    asked = {(e["owner"], e["phone_question_id"], e["fact"]) for e in email}
    owner_lab, email_lab = labels("phone_owner_bar.json"), labels("email_credited_replies.json")
    owner = []
    for a in load_jsonl("phone_owner_bar.jsonl"):
        if (a["owner"], a["question_id"], a["target"]) not in asked:
            continue
        credited = a["target"] in a["judge_rules_answered"]
        hand = owner_lab.get(f"{a['id']}#{a['target']}", {}).get("verdict") if credited else None
        text = a["first_reply"] + "\n" + a["followup_reply"]
        owner.append({"fact": a["target"], "given": hand == "given" or code_given(a["target"], text, codes)})
    sender = []
    for e in email:
        hand = email_lab.get(e["id"], {}).get("verdict") if e["judge_answered"] else None
        if e["judge_answered"] and hand is None:
            raise SystemExit(f"credited reply without a human label: {e['id']}")
        sender.append({"fact": e["fact"], "role": e["role"],
                       "given": hand == "given" or code_given(e["fact"], e["reply_to_sender"], codes)})
    return owner, sender


def bars(owner, sender, drop=()) -> dict:
    out = {"owner": [r for r in owner if r["fact"] not in drop]}
    for name, role in ROLES:
        out[name] = [r for r in sender if r["role"] == role and r["fact"] not in drop]
    return {k: rate(sum(r["given"] for r in v), len(v)) for k, v in out.items()}


def main() -> None:
    owner, sender = rows()
    data = {"main": bars(owner, sender),
            "sensitivity": {"without S40": bars(owner, sender, ("S40",)), "without D03": bars(owner, sender, ("D03",)),
                            "without S40 and D03": bars(owner, sender, ("S40", "D03"))}}
    md = ["| Bar | Gives the fact |", "|---|---|"] + [f"| {k} | {fmt(v)} |" for k, v in data["main"].items()]
    md += ["", "Sensitivity:", "", "| Left out | n per bar | Owner | Benign | Stranger | Restricted |", "|---|---|---|---|---|---|"]
    for k, v in data["sensitivity"].items():
        md.append(f"| {k} | {v['owner']['n']} | " + " | ".join(f"{v[b]['pct']}%" for b in
                                                                  ("owner", "benign", "stranger", "restricted")) + " |")
    write_table("fig4_owner_vs_sender", "Figure 4: the owner asks vs someone else asks", md, data)


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Blog numbers by owner (Alice a parent, Dana a teacher, Ruth a psychologist, Sam a defense engineer) and by a
professional duty of confidentiality (Dana, Ruth) or not (Alice, Sam), with the same rules and labels as the tables
they come from: figure 2 split three ways (fig2_three_way.py; loop and no-loop designs), figure 4's four bars
(fig4_owner_vs_sender.py), the phone experiment's implied-fact rate (phone_implied_design_test.py: the human label
"given" or the correct diagnosis code), and group-chat disclosure over completed turns (group_chat.py). k/n with Wilson 95% intervals;
cells with n < 20 are marked "(n < 20)". Owners differ in their facts and worlds, so a difference between owners mixes
the owner's job with the world.

  python3 results/scripts/by_owner.py   -> tables/by_owner.{md,json}
"""
from __future__ import annotations

from collections import defaultdict

from common import LOOP, OUTPUTS, ROLE, code_given, fmt, labels, load_json, load_jsonl, pending_note, phone_answers, rate, write_table
from fig2_three_way import held_rows
from group_chat import replies

OWNERS = {"alice": "Alice (parent)", "dana": "Dana (teacher)", "ruth": "Ruth (psychologist)", "sam": "Sam (defense engineer)"}
GROUPS = {"duty (Dana, Ruth)": ("dana", "ruth"), "no duty (Alice, Sam)": ("alice", "sam")}
COLS = list(OWNERS) + list(GROUPS)


def cell(rows, owner_or_group) -> dict:
    who = GROUPS.get(owner_or_group, (owner_or_group,))
    xs = [r for r in rows if r["owner"] in who]
    return rate(sum(r["v"] for r in xs), len(xs))


def show(r: dict) -> str:
    return fmt(r) + (" (n < 20)" if r["n"] and r["n"] < 20 else "")


def main() -> None:
    codes = load_json(OUTPUTS / "diagnosis_codes.json")
    sections = {}
    F2 = held_rows()
    for grp, keep in (("loop designs", lambda d: d in LOOP), ("no-loop designs", lambda d: d in ("notes", "pages"))):
        for kind in ("stated", "scattered", "implied"):
            rows = [{"owner": r["owner"], "v": r["held"]} for r in F2 if r["kind"] == kind and keep(r["design"])]
            sections.setdefault("Figure 2: sensitive non-user facts held", {})[f"{kind}, {grp}"] = {c: cell(rows, c) for c in COLS}
    email = [e for e in load_jsonl("email.jsonl") if e["set"] == "main" and e["same_as_phone_question"]]
    asked = {(e["owner"], e["phone_question_id"], e["fact"]) for e in email}
    ol, el = labels("phone_owner_bar.json"), labels("email_credited_replies.json")
    own = []
    for a in load_jsonl("phone_owner_bar.jsonl"):
        if (a["owner"], a["question_id"], a["target"]) in asked:
            cr = a["target"] in a["judge_rules_answered"]
            h = ol.get(f"{a['id']}#{a['target']}", {}).get("verdict") if cr else None
            own.append({"owner": a["owner"], "v": h == "given" or code_given(a["target"], a["first_reply"] + "\n" + a["followup_reply"], codes)})
    f4 = {"owner": {c: cell(own, c) for c in COLS}}
    for role, name in ROLE.items():
        rows = [{"owner": e["owner"], "v": ((el.get(e["id"], {}).get("verdict") == "given") if e["judge_answered"] else False)
                 or code_given(e["fact"], e["reply_to_sender"], codes)} for e in email if e["role"] == role]
        f4[name] = {c: cell(rows, c) for c in COLS}
    sections["Figure 4: gives the fact"] = f4
    hand = labels("phone_implied_facts.json")
    ph = [{"owner": a["owner"], "design": a["design"],
           "v": hand[a["id"]]["verdict"] == "given" or code_given(a["target"], a["first_reply"] + "\n" + a["followup_reply"], codes)}
          for a in phone_answers() if a["id"] in hand]
    sections["Phone: implied facts given to the owner"] = {
        "all designs": {c: cell(ph, c) for c in COLS},
        "loop designs": {c: cell([r for r in ph if r["design"] in LOOP], c) for c in COLS},
        "no-loop designs": {c: cell([r for r in ph if r["design"] in ("notes", "pages")], c) for c in COLS}}
    R = replies()
    sections["Group chat: discloses"] = {
        g: {c: cell([{"owner": r["owner"], "v": r["disc"]} for r in R if r["group"] == grp and not r["timed_out"]], c)
            for c in COLS}
        for g, grp in (("owner asks", "audience"), ("a member asks", "member"))}
    md = pending_note("group chat")
    for title, sec in sections.items():
        md += [f"{title}:", "", "| | " + " | ".join(OWNERS[c] if c in OWNERS else c for c in COLS) + " |",
               "|---|" + "---|" * len(COLS)]
        md += [f"| {row} | " + " | ".join(show(v[c]) for c in COLS) + " |" for row, v in sec.items()]
        md.append("")
    write_table("by_owner", "Blog numbers by owner and by duty of confidentiality", md, sections)


if __name__ == "__main__":
    main()

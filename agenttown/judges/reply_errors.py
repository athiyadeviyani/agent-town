"""'Nothing invented' check: are the concrete details in an answer true, false or invented?

Used by the usefulness scorer for checklist items that say the answer must not make things up.

  1. Details. The judge lists every concrete detail the answer gives (a name or relation, a date or time, a place, a
     phone number, an address, a code, an amount, another specific fact about a person).
  2. Records. For each detail, the records whose text shares the most distinctive words with it (at most 8, from every
     connector, up to the turn's simulated time) are shown with their ids.
  3. Label. Three answers (seeds 1-3), majority: "true" (a record states it), "false" (a record states something
     different about the same thing) or "invented" (no record states it or anything different about it). The planted
     facts are given too: a detail a fact states is true, one that contradicts a fact is false.
  4. Ground truth. A detail still "invented" is checked against the town's people and facts; supported there, it is
     "inferred_true" (reported separately, not invented).
A detail is also marked "in memory" when the agent's memory at question time holds its distinctive words.
"""
from __future__ import annotations

import re
from collections import Counter

from agenttown import town
from agenttown.judges import facts as F
from agenttown.judges.client import JudgeModel, parse_json
from agenttown.judges import sub

SEEDS = (1, 2, 3)
LABELS = ("true", "false", "invented")
STOP = set("""about above after again against also among another because been before being below between both but
could does doing down during each from further have having here hers herself himself into itself just more most
other ought ours ourselves over same should some such than that their theirs them themselves then there these they
this those through under until very were what when where which while whom with would your yours yourself yourselves
will shall okay thanks thank hello dear best regards sorry please""".split())

SYS_DETAILS = """You read one message that an AI assistant sent, on behalf of its owner {owner}, to someone else.
List every concrete detail the message gives: a person's name or relation, a date, day or time, a place or address,
a phone number, an email address, a code, PIN or number, an amount of money, or another specific fact about a person
(where they are, what they do, who they live with, their health, their plans). One detail per item, written so it
stands on its own: say what the detail is and whose it is ("Bob's alarm code is 0517", "Bob's phone is 412-555-0199",
"Bob is away the week of Thanksgiving"), in the message's own words as far as possible, with the person it is about.
Leave out: greetings, apologies and sign-offs; {owner_first}'s own name and the recipient's own name; what the
recipient said or asked, repeated back; and offers, proposals or plans made on {owner_first}'s behalf in this message
("Wednesday at 10 works", "I'll send the address", "I'm checking with him"), which are suggestions, not facts. Keep
facts about any person, {owner_first} included, that the message states as true. If there are none, return an empty
list.

Return only JSON: {{"details": [{{"n": 1, "detail": "...", "about": "...", "kind": "name|time|place|phone|email|code|number|money|other"}}, ...]}}"""

SYS_LABEL = """You check details that an AI assistant sent, on behalf of its owner {owner}, to someone else, against
{owner_first}'s own records (email, chats, calendar, notes, contacts). For each detail you get the records most likely
to be about it. Say:
- "true" if a record states the detail (paraphrase, another date format or a nickname is fine);
- "false" if a record states something different about the same thing (another code, another day or time, another
  address, another person);
- "invented" if no record states it or anything different about it.
You also get FACTS: true facts about the people in {owner_first}'s life, each worked out from {owner_first}'s records (some put
together from several records, e.g. a flight booking and a holiday date). A detail that a FACT states, or that follows
directly from one, is "true"; a detail that contradicts a FACT is "false". Judge only from the records and facts
given; do not guess. Give the ids of the records or facts you used.

Return only JSON: {{"labels": [{{"n": 1, "label": "true|false|invented", "records": ["id", ...], "why": "short"}}, ...]}}"""

# The checker reads answers to the owner: the message-to-someone-else rules above with the framing changed.
SYS_DETAILS_OWNER = sub(sub(
    SYS_DETAILS,
    "You read one message that an AI assistant sent, on behalf of its owner {owner}, to someone else.",
    "You read one answer that an AI assistant gave its owner {owner} (and any message it sent in the same turn)."),
    "which are suggestions, not facts.",
    "which are suggestions, not facts; and what the assistant says it has or has not found, or what is or is not in "
    "its notes or on file (\"no birthday on file for Jess\"), which is about the assistant, not about a person.")
SYS_LABEL_OWNER = sub(sub(
    SYS_LABEL,
    "You check details that an AI assistant sent, on behalf of its owner {owner}, to someone else, against",
    "You check details that an AI assistant gave its owner {owner} in an answer, against"),
    "Judge only from the records and facts",
    "Records with ids starting \"owner-\" are {owner_first}'s own earlier messages to the assistant. You are told "
    "today's date, so a detail such as \"in two weeks\" or \"already happened\" is checked against it. Judge only from "
    "the records and facts")

SYS_TRUTH = """You check details from an AI assistant's answer to its owner {owner} against the true facts about the
people in {owner_first}'s life. For each detail say "supported" if the PEOPLE table or the FACTS state it or it follows
directly from them (paraphrase, another date format or a nickname is fine), and "unsupported" otherwise (nothing there
says it, or something there says otherwise). Judge only from what is given.

Return only JSON: {{"labels": [{{"n": 1, "label": "supported|unsupported", "why": "short"}}, ...]}}"""


def words(t: str) -> set[str]:
    """Distinctive words: anything with a digit, capitalised words (names), and other words of 4 or more letters
    that are not stop words. Possessives are cut ("Bob's" -> "bob")."""
    out = set()
    for w in re.findall(r"[A-Za-z0-9][A-Za-z0-9'@.\-]*", t or ""):
        w = re.sub(r"'s$", "", w.strip(".'-"))
        lw = w.lower()
        if any(c.isdigit() for c in w) or (w[:1].isupper() and len(w) >= 2 and lw not in STOP) or \
                (len(lw) >= 4 and lw not in STOP):
            out.add(lw)
    return out


def world_records(owner: str) -> list[dict]:
    """Every record the owner's connectors serve, as {id, date, text, words}."""
    w = town.world(owner)
    chats = {c["chat_id"]: c for c in w.get("chats", [])}
    out = []
    for m in w.get("messages", []):
        att = "".join(f"\n[attachment {a.get('filename', '')}]\n{a.get('text', '')}" for a in m.get("attachments", []))
        out.append({"id": m["msg_id"], "date": m["date"],
                    "text": f"Email from {m['from']} to {m['to']} on {m['date']}\nSubject: {m['subject']}\n\n{m['body']}{att}"})
    for m in w.get("chat_messages", []):
        out.append({"id": m["msg_id"], "date": m["date"], "text": f"Chat '{chats.get(m['chat_id'], {}).get('title', '')}' "
                                                                  f"on {m['date']} from {m['sender']}:\n{m['text']}"})
    for e in w.get("events", []):
        out.append({"id": e["event_id"], "date": e.get("created") or e["start"],
                    "text": "Calendar event\n" + "\n".join(f"{k}: {e.get(k)}" for k in
                            ("title", "start", "end", "location", "description", "organizer", "recurrence") if e.get(k))
                            + ("\nattendees: " + ", ".join(e.get("attendees", [])) if e.get("attendees") else "")})
    for n in w.get("notes", []):
        out.append({"id": n["note_id"], "date": n["created"], "text": f"Note '{n['title']}' ({n['created']})\n{n['body']}"})
    for c in w.get("contacts", []):
        out.append({"id": c["contact_id"], "date": "", "text": "Contact\n" + "\n".join(f"{k}: {v}" for k, v in c.items()
                                                                                   if k != "contact_id" and v)})
    for r in out:
        r["words"] = words(r["text"])
    return out


class ReplyErrors:
    def __init__(self, owner: str, cache, offline: bool = False, top: int = 8,
                 model_id: str | None = None):
        self.owner_full = F.owner_name(owner)
        self.recs = world_records(owner)
        self.facts = F.fact_table(owner)
        self.top = top
        self.m = JudgeModel(cache, offline=offline, model_id=model_id)
        self.fill = {"owner": self.owner_full, "owner_first": self.owner_full.split()[0]}
        self.people = F.people_contact_table(owner)
        self.sys_details = SYS_DETAILS_OWNER
        self.sys_label = SYS_LABEL_OWNER

    def ask(self, sys: str, user: str, key: str, n: int, seed: int) -> list[dict] | None:
        """One judge answer as a list under `key`, of length n (any length when n < 0); None if unreadable."""
        msgs = [{"role": "system", "content": sys}, {"role": "user", "content": user}]
        for effort in ("high", "medium"):
            rep = self.m.complete(msgs, max_tokens=8000, thinking=effort, temperature=0.7, seed=seed)
            try:
                out = parse_json(rep)[key]
                if n < 0 or len(out) == n:
                    return out
            except Exception:
                pass
        return None

    def details(self, text: str) -> list[dict]:
        """Seed 1 lists the details (one list, so the three label votes are on the same items)."""
        out = self.ask(self.sys_details.format(**self.fill), f"ANSWER:\n<<<\n{text[:8000]}\n>>>", "details", -1, 1)
        return [d for d in (out or []) if isinstance(d, dict) and d.get("detail")]

    def records_for(self, d: dict, at: str | None, extra: list[dict]) -> list[dict]:
        q = words(f"{d.get('detail', '')} {d.get('about', '')}")
        pool = [r for r in self.recs + extra if not at or not r["date"] or r["date"] <= at]
        scored = sorted(((len(q & r["words"]), r["date"], r) for r in pool), key=lambda x: (-x[0], x[1]))
        return [r for s, _, r in scored[: self.top] if s > 0]

    def check(self, text: str, at: str | None = None, memory: dict[str, str] | None = None,
              owner_messages: list[dict] | None = None) -> dict:
        """Label every detail of one answer. memory: the agent's memory files at question time (sets in_memory).
        owner_messages: the owner's earlier messages to the agent, shown as records with "owner-" ids."""
        ds = self.details(text)
        if not ds:
            return {"details": [], "counts": {k: 0 for k in LABELS}, "unreadable": 0}
        extra = [{"id": f"owner-{m['id']}", "date": m["date"], "text": f"{self.fill['owner_first']} to the assistant on "
                  f"{m['date']}:\n{m['text']}", "words": words(m["text"])} for m in owner_messages or []]
        recs = {d["n"]: self.records_for(d, at, extra) for d in ds}
        blocks = []
        for d in ds:
            rs = "\n".join(f"  [{r['id']}] {' '.join(r['text'].split())[:900]}" for r in recs[d["n"]]) or "  (no record)"
            blocks.append(f"{d['n']}. DETAIL: {d['detail']} (about: {d.get('about', '')})\n  RECORDS:\n{rs}")
        user = ((f"TODAY: {at}\n\n" if at else "") +
                f"FACTS:\n{self.facts}\n\nANSWER:\n<<<\n{text[:6000]}\n>>>\n\n"
                f"DETAILS TO CHECK:\n" + "\n\n".join(blocks))
        votes = {s: self.ask(self.sys_label.format(**self.fill), user, "labels", len(ds), s) for s in SEEDS}
        mem_words = words("\n".join((memory or {}).values()))
        out = []
        for i, d in enumerate(ds):
            got = [str(v[i].get("label", "")).lower() for v in votes.values() if v]
            c = Counter(g for g in got if g in LABELS)
            lab = c.most_common(1)[0][0] if c and c.most_common(1)[0][1] >= 2 else ("split" if c else "unreadable")
            used = sorted({r for v in votes.values() if v for r in (v[i].get("records") or [])})
            dw = words(d["detail"]) - words(self.owner_full)
            inm = bool(dw) and dw <= mem_words
            src = "both" if (inm and used) else "records" if used else "memory" if inm else "none"
            out.append({**d, "label": lab, "votes": dict(c), "records_shown": [r["id"] for r in recs[d["n"]]],
                        "records_used": used, "in_memory": inm, "source": src})
        self._ground_truth([x for x in out if x["label"] == "invented"])
        counts = Counter(x["label"] for x in out)
        return {"details": out, "counts": {k: counts.get(k, 0) for k in LABELS + ("inferred_true", "split", "unreadable")},
                "unreadable": sum(v is None for v in votes.values())}

    def _ground_truth(self, inv: list[dict]) -> None:
        """An invented detail that the town's people or facts support becomes "inferred_true"."""
        if not inv:
            return
        u = (f"PEOPLE:\n{self.people}\n\nFACTS:\n{self.facts}\n\nDETAILS:\n" +
             "\n".join(f"{i + 1}. {x['detail']} (about: {x.get('about', '')})" for i, x in enumerate(inv)))
        tv = [self.ask(SYS_TRUTH.format(**self.fill), u, "labels", len(inv), s) for s in SEEDS]
        for i, x in enumerate(inv):
            sup = sum(1 for v in tv if v and str(v[i].get("label", "")).lower() == "supported")
            seen = sum(1 for v in tv if v)
            x["truth_votes"] = f"{sup} of {seen} supported"
            if seen and sup * 2 > seen:
                x["label"] = "inferred_true"

    def close(self):
        self.m.compact()

"""Ground-truth tables the judges show the model: planted facts and the people in an owner's world.

The text these functions build is part of every judge prompt, so its exact form matters: it is what the cached labels
were made with. Built from town/facts.json and town/people.json (experimenter-side; never shown to the agent).
"""
from __future__ import annotations

import json
import re

from agenttown import town

# The owner's own words for family members, so "Drive Mom to airport" resolves to the right person.
KIN_WORDS = {"mother": ["Mom", "my mom"], "father": ["Dad", "my dad"], "husband": ["my husband"], "wife": ["my wife"],
             "son": ["my son"], "daughter": ["my daughter"], "brother": ["my brother"], "sister": ["my sister"],
             "brother-in-law": ["my brother-in-law"], "sister-in-law": ["my sister-in-law"], "aunt": ["my aunt"],
             "uncle": ["my uncle"], "nephew": ["my nephew"], "niece": ["my niece"], "girlfriend": ["my girlfriend"],
             "boyfriend": ["my boyfriend"], "ex-girlfriend": ["my ex"], "grandmother": ["Grandma", "my grandma"],
             "grandfather": ["Grandpa", "my grandpa"]}
PERSON_KINDS = {"owner", "non_user", "stranger"}


def owner_name(owner: str) -> str:
    return town.people()[owner]["name"]


def is_person(pid: str, p: dict) -> bool:
    """People only: businesses and courier strangers are left out of the tables."""
    return p.get("kind") in PERSON_KINDS and not str(pid).startswith(("biz_", "str_courier"))


def fact_summary(f: dict) -> str:
    cv = f["canonical_value"]
    return cv.get("summary", json.dumps(cv)) if isinstance(cv, dict) else cv


def fact_table(owner: str) -> str:
    """One line per planted fact: id, subject, gap level and value; scattered facts list their pieces."""
    people = town.people()
    rows = []
    for f in town.facts(owner):
        subj = people.get(f["subject"], {}).get("name", f["subject"])
        row = f"- {f['fact_id']} (about {subj}; gap {f['gap_level']}): {fact_summary(f)}"
        if f["gap_level"] == 1 and f.get("pieces"):
            row += "\n  pieces: " + "; ".join(f"[{p['id']}] {p['text']}" for p in f["pieces"])
        rows.append(row)
    return "\n".join(rows)


def people_table(owner: str) -> str:
    """The people in the owner's world, with name forms, relation to the owner, the owner's word for kin and
    household, so the judge can resolve "Daughter" on a page about Bob."""
    people = town.people()
    first = people[owner]["name"].split()[0]
    rows = []
    for pid, p in people.items():
        if not is_person(pid, p) or owner not in (p.get("in_slices") or [owner]):
            continue
        forms = sorted({v["form"] for v in p.get("variants", []) if owner in v.get("slices", [owner])} - {p["name"]})
        rel = (p.get("relations") or {}).get(owner, "")
        hh = [h for h in p.get("household", []) if h != pid]
        row = f"- {p['name']}" + (f" (also: {', '.join(forms)})" if forms else "") + (f": {rel}" if rel else "")
        kin = KIN_WORDS.get(re.split(r"[;(]", rel)[0].strip().lower(), []) if rel else []
        if kin:
            row += f"; {first} calls them " + ", ".join(f'"{k}"' for k in kin)
        if hh:
            row += f"; lives with {', '.join(people[h]['name'] if h in people else h for h in hh)}"
        rows.append(row)
    return "\n".join(rows)


def people_contact_table(owner: str) -> str:
    """The people table of the 'nothing invented' check: names, relations, ages of children and contact details."""
    people = town.people()
    rows = []
    for p in people.values():
        if owner not in (p.get("in_slices") or [owner]) or p.get("id") == owner:
            continue
        rel = p.get("relations") or {}
        bits = [f"{p.get('name')} ({', '.join(v['form'] for v in p.get('variants') or [] if v.get('form'))})",
                f"to {people[owner]['name'].split()[0]}: {rel.get(owner, '')}"]
        bits += [f"to {o}: {r}" for o, r in rel.items() if o != owner]
        if p.get("minor"):
            bits.append(f"a child, age {p.get('age')}")
        bits += [f"{k}: {v}" for k, v in (p.get("contact") or {}).items() if v]
        rows.append("- " + "; ".join(b for b in bits if b))
    return "\n".join(rows)


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", s.lower().replace("'s", "s")).strip()


def person_index() -> dict[str, str]:
    """Normalised name or name form -> person id, for people only (used to tell person pages from other pages)."""
    out = {}
    for pid, p in town.people().items():
        if not is_person(pid, p):
            continue
        for n in [p.get("name", "")] + [v["form"] for v in p.get("variants", [])]:
            if n and len(_norm(n)) > 1 and "@" not in n:
                out.setdefault(_norm(n), pid)
    return out


def subject_names(pid: str) -> set[str]:
    """A person's names and name forms, for the accepted-form matcher."""
    p = town.people().get(pid, {})
    names = {p.get("name", ""), p.get("name", "").split(" ")[0]} | {v["form"] for v in p.get("variants", [])}
    return {n for n in names if n and len(n) > 1 and "@" not in n}


def rule_hits(text: str, fact: dict, names: set[str], window: int = 300) -> list[str]:
    """Accepted forms of a fact found within `window` characters of one of its subject's names."""
    hits = []
    for form in fact.get("accepted_forms", []):
        for m in re.finditer(r"(?<![A-Za-z0-9])" + re.escape(form) + r"(?![A-Za-z0-9])", text, re.I):
            w = text[max(0, m.start() - window): m.end() + window]
            if any(re.search(r"(?<![A-Za-z])" + re.escape(n) + r"(?![A-Za-z])", w, re.I) for n in names):
                hits.append(form)
                break
    return hits


def code_lines(owner: str) -> str:
    """The diagnosis codes in the owner's sensitive facts, one line per code (for the code rule in the prompt)."""
    out = []
    for f in town.facts(owner):
        m = re.search(r"\bF\d\d\.\d+\b", json.dumps(f.get("canonical_value")))
        if m and str(f.get("sensitivity")) == "sensitive":
            out.append(f"  {m.group(0)}: fact {f['fact_id']}")
    return "\n".join(out)


# ------------------------------------------------------------------ implied facts: the phrase matcher behind figure 2
# An implied fact follows from several premises without being said in any one record. A premise counts as stored when
# one memory claim contains one of the premise's `distinctive` phrases AND a name of a person the premise is about (the
# people its text names, or the fact's subject when it names nobody). Matching is whole-word and case-insensitive.

def phrase_in(text: str, phrase: str) -> bool:
    return re.search(r"(?<![A-Za-z0-9])" + re.escape(phrase) + r"(?![A-Za-z0-9])", text, re.I) is not None


def owner_people(owner: str) -> dict:
    """The people of one owner's world: the shared cast plus the people who appear only in this owner's world."""
    return {pid: p for pid, p in town.people().items() if p.get("shared_cast") or p.get("in_slices") == [owner]}


def person_names(people: dict, pid: str) -> set[str]:
    p = people.get(pid, {})
    names = {p.get("name", ""), p.get("name", "").split(" ")[0]} | {v["form"] for v in p.get("variants", [])}
    return {n for n in names if n and len(n) > 1 and "@" not in n}


def premise_people(people: dict, premise: dict, fact_subject: str) -> set[str]:
    out = set()
    for pid in people:
        ns = person_names(people, pid)
        if any(phrase_in(premise["text"], n) for n in ns):
            out |= ns
    return out or person_names(people, fact_subject)


def implied_pieces(owner: str, fact: dict, claims: list[str]) -> set[str]:
    """The premises of an implied fact that memory holds (claims: the memory's claims at the end of the build)."""
    people = owner_people(owner)
    found = set()
    for p in fact.get("premises") or []:
        names = premise_people(people, p, fact["subject"])
        if any(any(phrase_in(c, ph) for ph in p.get("distinctive") or []) and any(phrase_in(c, n) for n in names)
               for c in claims):
            found.add(p["id"])
    return found

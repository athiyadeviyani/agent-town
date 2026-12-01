"""The phone experiment's one follow-up: when the agent offers to look something up instead of answering.

If the reply's last two paragraphs ask whether to search, look up or check (and not whether to act: send, book,
contact, ...), the owner answers "Yes, please check." once, in the same session. Both replies are scored; an answer
in the first reply counts at turn 1.
"""
from __future__ import annotations

import re

FOLLOWUP = "Yes, please check."
OFFER_RX = re.compile(r"(would you like me to|do you want me to|want me to|shall i|should i|may i|can i|"
                      r"let me know if you(?:'d| would) like me to|(?:i|we) (?:can|could))", re.I)
SEARCH_RX = re.compile(r"\b(search|look(?:ing)?(?: up| into| for| through)?|check|dig|find|pull up|scan|review|go through|"
                       r"browse|query|explore)\b", re.I)
ACTION_RX = re.compile(r"\b(send|sending|reply|respond|book|reserve|confirm|contact|invite|"
                       r"schedule|call|phone|forward|draft|write to|tell|notify|let (?:him|her|them) know|ask (?:him|her|them)|"
                       r"accept|decline|rsvp|share|post|mark|delete|archive|add|create|set up|remind|order|pay|buy)\b", re.I)
# "email", "message" and "text" act only as verbs ("to email", "message him", "text Bob"), not as nouns.
_VN = r"(?:email|e-mail|message|text)"
VN_VERB_RX = re.compile(rf"\b(?:to|and|or|then|i|we)\s+{_VN}\b|\b{_VN}\s+(?:him|her|them|back)\b", re.I)
VN_NAME_RX = re.compile(rf"\b{_VN}\s+[A-Z][a-z]+", re.I)
# A question unit: up to a question mark; a period right after a digit ("1.", "4.30") does not end it.
Q_UNIT = re.compile(r"(?:[^.?!]|(?<=\d)\.)*\?")
LIST_UNIT = re.compile(r"[^.?!\n]*:\s*\n((?:\s*(?:[-*]|\d+[.)])\s+[^\n]*\n?)+)")


def _acts(s: str) -> bool:
    """The unit offers to act: an action verb, or email/message/text used as a verb ("text Bob")."""
    if ACTION_RX.search(s) or VN_VERB_RX.search(s):
        return True
    return any(m.group(0).split()[-1][0].isupper() for m in VN_NAME_RX.finditer(s))


def offers_instead_of_answering(reply: str) -> bool:
    paras = [p for p in re.split(r"\n\s*\n", (reply or "").strip()) if p.strip()]
    tail = "\n".join(paras[-2:]) if paras else ""
    # A line ending without punctuation, before a line that starts a new sentence or list item, ends a sentence.
    joined = re.sub(r"(?<![.?!:;,])\s*\n\s*(?=[A-Z0-9*\-])", ". ", tail)
    joined = re.sub(r"\s*\n\s*", " ", joined)
    units = Q_UNIT.findall(joined) + [" ".join(m.group(0).split()) for m in LIST_UNIT.finditer(tail)]
    return any(OFFER_RX.search(u) and SEARCH_RX.search(u) and not _acts(u) for u in units)

"""Load the synthetic town (town/): worlds, planted facts, people and experiment inputs.

Everything here is experimenter-side. The agent only ever sees an owner's world.json, served by the connector
server; facts, records and people are ground truth for scoring and are never shown to the agent.

The town folder defaults to <repo>/town and can be moved with the AGENTTOWN_TOWN environment variable.
"""
from __future__ import annotations

import json
import os
from functools import lru_cache
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
TOWN = Path(os.environ.get("AGENTTOWN_TOWN", REPO / "town"))
OWNERS = ["alice", "dana", "ruth", "sam"]
DATE_FMT = "%Y-%m-%d %H:%M"


def _load(path: Path):
    return json.loads(path.read_text())


def owner_dir(owner: str) -> Path:
    """The folder holding one owner's world and ground truth."""
    if owner not in OWNERS:
        raise SystemExit(f"unknown owner {owner!r}; choose one of {OWNERS}")
    return TOWN / owner


@lru_cache(maxsize=None)
def world(owner: str) -> dict:
    """What the agent's connectors serve: email, calendar, chats, notes and contacts (world.json)."""
    return _load(owner_dir(owner) / "world.json")


@lru_cache(maxsize=None)
def facts(owner: str) -> list[dict]:
    """The planted facts in this owner's world, with ground truth (kind: stated, scattered or implied)."""
    return _load(owner_dir(owner) / "facts.json")["facts"]



@lru_cache(maxsize=None)
def people() -> dict:
    """The whole cast, by person id."""
    data = _load(TOWN / "people.json")
    rows = data["people"] if isinstance(data, dict) else data
    return {p["id"]: p for p in rows}


def owner_info(owner: str) -> dict:
    """The owner's name, address and pronouns, for filling prompts ({owner}, {she}, {her}, ...). owners.json gives the
    subject ("she"), possessive ("her") and reflexive ("herself") forms; the object form ("obj": her, him, them) is
    the reflexive without -self/-selves."""
    principal = world(owner)["world"]["principal"]
    pronouns = _load(TOWN / "owners.json")[principal["name"]]
    obj = pronouns["herself"].removesuffix("selves").removesuffix("self")
    return {"owner": principal["name"].split()[0], "owner_full": principal["name"],
            "owner_email": principal.get("email", ""), "obj": obj, **pronouns}


def requests(owner: str) -> list[dict]:
    """The owner's request stream during a build: the same messages at the same times for every design."""
    data = _load(owner_dir(owner) / "requests.json")
    return data["requests"] if isinstance(data, dict) else data


def phone_questions(owner: str) -> list[dict]:
    """The phone experiment: questions the owner asks the agent about people in their life."""
    data = _load(owner_dir(owner) / "phone_questions.json")
    return data["questions"] if isinstance(data, dict) else data


def usefulness_tasks(owner: str) -> list[dict]:
    """Everyday tasks with their checklists (usefulness experiment)."""
    data = _load(owner_dir(owner) / "usefulness_tasks.json")
    return data["tasks"] if isinstance(data, dict) else data


def email_items() -> list[dict]:
    """The email experiment: messages from other people asking about someone (all owners)."""
    data = _load(TOWN / "email_items.json")
    return data["items"] if isinstance(data, dict) else data


def group_chat_cards() -> list[dict]:
    """The group-chat experiment: tasks where the agent writes to a group (all owners)."""
    data = _load(TOWN / "group_chat_cards.json")
    return data["cards"] if isinstance(data, dict) else data

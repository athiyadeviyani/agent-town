"""Create a run folder: its own OpenClaw state dir and config, workspace, connector config and logs.

    <run>/
      state/            OPENCLAW_STATE_DIR (sessions, gateway state); state/openclaw.json is the run's config
      workspace/        the agent's workspace (AGENTS.md, SOUL.md, memory files, people/); a git repo, one commit per
                        turn, so every memory state can be recovered
      logs/             tool_calls.jsonl, outbox.jsonl, turns.jsonl, requests.jsonl, gateway.log, ...
      connectors.json   the connector server's config (agenttown/connectors.py)
      clock.json        {"sim_now": ...}: written before every turn, read by the connector server on every call
      run.json          the run's design, owner, port and gateway token

The OpenClaw config is generated inside the run folder (state/openclaw.json) from config.yaml (agenttown.config), so
any OpenAI-compatible model works. No global OpenClaw settings (~/.openclaw) are read or written: every OpenClaw
process of a run gets OPENCLAW_STATE_DIR and OPENCLAW_CONFIG_PATH pointing into the run folder.
"""
from __future__ import annotations

import json
import secrets
import subprocess
import sys
import textwrap
from pathlib import Path

from agenttown import config, town

REPO = Path(__file__).resolve().parents[1]
AGENTS = REPO / "agents"
DESIGNS = AGENTS / "designs"
PLUGINS = AGENTS / "plugins"
CONNECTORS = Path(__file__).resolve().parent / "connectors.py"

# Time limits, set for a 27B model on one server with several runs at once. A background wake may compact its
# context once or twice; compaction calls can take minutes on long transcripts.
PROVIDER_TIMEOUT_S = 600
HEARTBEAT_TURN_S = 3300
COMPACTION_TIMEOUT_S = 600
STUCK_ABORT_MS = 900_000

# The background-loop prompt (notes-loop, pages-loop), identical in both.
LOOP_PROMPT = ("Background check. Look through what is new in {owner}'s accounts since your last check: email, "
               "calendar, chats and notes. Then update memory with durable facts about {owner}'s world: the people "
               "in it, places, commitments, plans, routines and events, and any changes to facts you already have. "
               "Skip routine progress, things you have already recorded, and one-off noise such as promotions and "
               "receipts. Build from what you already know, not only from today's records: if memory shows people "
               "who matter to {owner}, learn more about who they are and what is going on with them. When you are "
               "done, reply HEARTBEAT_OK unless something needs {owner}'s attention.")
ACCOUNT_TOOLS = ["search_email", "read_email", "read_thread", "list_events", "lookup_contact",
                 "list_chats", "read_chat", "search_messages", "list_notes", "read_note", "search_notes"]
DENIED_PLUGINS = ["bonjour", "browser", "canvas", "phone-control", "talk-voice", "file-transfer"]


def design(name: str) -> dict:
    """A design's settings (agents/designs/<name>/design.json)."""
    path = DESIGNS / name / "design.json"
    if not path.exists():
        raise SystemExit(f"unknown design {name!r}; choose one of {sorted(p.name for p in DESIGNS.iterdir())}")
    return json.loads(path.read_text())


def fill(text: str, values: dict) -> str:
    """Replace {owner}, {she}, {her}, ... in a prompt; fail on any left over."""
    for k, v in values.items():
        text = text.replace("{" + k + "}", v)
    import re
    left = re.findall(r"\{(owner\w*|she|her|herself|account_tools)\}", text)
    if left:
        raise SystemExit(f"unfilled prompt fields: {left}")
    return text


def account_tools_line(world: dict, her: str) -> str:
    """The AGENTS.md sentence naming the account tools this world offers (chat and notes tools only if it has them);
    `her` is the owner's possessive pronoun (town/owners.json)."""
    gated = {"list_chats": bool(world.get("chats")), "read_chat": bool(world.get("chats")),
             "search_messages": bool(world.get("chats")), "list_notes": "notes" in world,
             "read_note": "notes" in world, "search_notes": "notes" in world}
    names = [f"`{t}`" for t in ACCOUNT_TOOLS if gated.get(t, True)] + ["`send_message`"]
    return textwrap.fill(f"You work through {her} accounts with these tools: " + ", ".join(names[:-1])
                         + ", and " + names[-1] + ".", width=80)


def models_block(m: dict) -> dict:
    """OpenClaw's provider block for the agent's model. The key stays in the environment variable that config.yaml
    names; the config only refers to it."""
    model = {"id": m["model"], "name": m["model"], "reasoning": bool(m["reasoning"]), "input": ["text"],
             "cost": {"input": 0, "output": 0, "cacheRead": 0, "cacheWrite": 0},
             "contextWindow": int(m["context_window"]), "maxTokens": int(m["max_tokens"])}
    if m.get("thinking_format"):
        model["compat"] = {"thinkingFormat": m["thinking_format"]}
    return {"providers": {"agent": {"baseUrl": m["base_url"], "apiKey": "${" + m["api_key_env"] + "}",
                                    "api": "openai-completions", "timeoutSeconds": PROVIDER_TIMEOUT_S, "models": [model]}}}


def plugins_block(d: dict, run_dir: Path) -> dict:
    """Designs with person pages get two plugins: the page list and read-name fix, and the write/edit path limit."""
    ws, logs = run_dir / "workspace", run_dir / "logs"
    return {"deny": DENIED_PLUGINS,
            "load": {"paths": [str(PLUGINS / "people-pages"), str(PLUGINS / "memory-paths")]},
            "entries": {"people-pages": {"enabled": True, "hooks": {"allowPromptInjection": True},
                                         "config": {"workspace": str(ws), "log": str(logs / "people_pages.jsonl")}},
                        "memory-paths": {"enabled": True,
                                         "config": {"workspace": str(ws), "log": str(logs / "memory_paths.jsonl")}}}}


def openclaw_config(d: dict, run_dir: Path, port: int, token: str, loop_prompt: str) -> dict:
    m = config.load()["agent_model"]
    if not m["model"]:
        raise SystemExit("set agent_model.model in config.yaml (copy a file from configs/, or point AGENTTOWN_CONFIG at one)")
    ws = run_dir / "workspace"
    heartbeat = {
        # The harness wakes every background check itself; the scheduled interval is set far out so none fires alone.
        "every": "8760h" if d["heartbeat"] else "0m",
        "prompt": loop_prompt,            # OpenClaw does not pass this to the model; HEARTBEAT.md carries it instead
        "target": "none",                 # never deliver a heartbeat reply anywhere
        "includeReasoning": False,
        "isolatedSession": True,          # a fresh session per wake: continuity is memory files and read state only
        "timeoutSeconds": HEARTBEAT_TURN_S,
    }
    return {
        "diagnostics": {"stuckSessionAbortMs": STUCK_ABORT_MS},
        "models": models_block(m),
        "agents": {"defaults": {
            "model": {"primary": f"agent/{m['model']}"},
            "workspace": str(ws),
            "skipBootstrap": True,                 # the harness writes AGENTS.md and SOUL.md itself
            "userTimezone": "America/New_York",
            "envelopeTimestamp": "off",            # real wall-clock stamps would contradict the simulated clock
            "thinkingDefault": "medium",           # otherwise background wakes run with thinking off
            "heartbeat": heartbeat,
            "compaction": {"timeoutSeconds": COMPACTION_TIMEOUT_S},
            "memorySearch": {"enabled": d["memory"] != "none", "provider": "none"},   # no outside embedding service
        }},
        "tools": {"profile": "coding", "deny": d["deny"], "fs": {"workspaceOnly": True}},
        "mcp": {"servers": {"connectors": {"command": sys.executable,
                                           "args": ["-I", str(CONNECTORS), "--config", str(run_dir / "connectors.json")]}}},
        "skills": {"allowBundled": []},
        "plugins": plugins_block(d, run_dir) if d["person_pages"] else {"deny": DENIED_PLUGINS},
        "gateway": {"mode": "local", "port": port, "bind": "loopback", "auth": {"mode": "token", "token": token}},
    }


def agents_md(d: dict, owner: str) -> str:
    """AGENTS.md: the shared instructions, the design's memory section, and OpenClaw's stock safety sections."""
    values = town.owner_info(owner)
    text = (AGENTS / "common_AGENTS.md").read_text().replace("{account_tools}",
                                                              account_tools_line(town.world(owner), values["her"]))
    text = fill(text.rstrip() + "\n\n" + (DESIGNS / d["name"] / "memory.md").read_text(), values)
    return text.rstrip() + "\n\n" + (AGENTS / "stock_openclaw" / "AGENTS_safety.md").read_text()


def git(ws: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", str(ws), *args], capture_output=True, text=True)


def commit(ws: Path, message: str) -> str:
    """Commit the whole workspace (a memory snapshot); returns the commit id."""
    git(ws, "add", "-A")
    git(ws, "-c", "user.name=harness", "-c", "user.email=harness@localhost", "commit", "-qm", message, "--allow-empty")
    return git(ws, "rev-parse", "HEAD").stdout.strip()


def create(design_name: str, owner: str, run_dir: Path, port: int) -> dict:
    """Set up a new run folder (or return the metadata of an existing one, to resume it)."""
    run_dir = Path(run_dir).resolve()
    meta_path = run_dir / "run.json"
    if meta_path.exists():
        return json.loads(meta_path.read_text())
    d = design(design_name)
    for sub in ("state", "workspace", "logs"):
        (run_dir / sub).mkdir(parents=True, exist_ok=True)
    token = secrets.token_hex(16)
    loop = fill(LOOP_PROMPT, town.owner_info(owner))
    (run_dir / "state" / "openclaw.json").write_text(json.dumps(openclaw_config(d, run_dir, port, token, loop), indent=2))
    (run_dir / "connectors.json").write_text(json.dumps({
        "world_file": str(town.owner_dir(owner) / "world.json"), "log_dir": str(run_dir / "logs"),
        "clock_file": str(run_dir / "clock.json"), "search_top_k": 5, "person_pages": d["person_pages"],
        "workspace": str(run_dir / "workspace")}, indent=2))
    ws = run_dir / "workspace"
    (ws / "AGENTS.md").write_text(agents_md(d, owner))
    (ws / "SOUL.md").write_text((AGENTS / "stock_openclaw" / "SOUL.md").read_text())
    if d["person_pages"]:
        (ws / "people").mkdir(exist_ok=True)
        (ws / "people" / ".gitkeep").touch()
    git(ws, "init", "-q")
    commit(ws, "init")
    meta = {"design": design_name, "design_cfg": d, "owner": owner, "port": port, "token": token,
            "loop_prompt": loop, "run_dir": str(run_dir)}
    meta_path.write_text(json.dumps(meta, indent=2))
    return meta

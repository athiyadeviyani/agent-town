"""The agent and judge model settings, from config.yaml at the repository root (see configs/).

Two sections, agent_model and judge_model, each with base_url, model and api_key_env: the NAME of the environment
variable that holds the key (keys are never stored in a file). Nothing else in the code holds an endpoint, a model
name or a key. Point AGENTTOWN_CONFIG at another file to use it instead.

load() also exports the settings as AGENT_* and JUDGE_* environment variables, so child processes (OpenClaw, the
judges) see the same values.

  python3 -m agenttown.config --check     # ask each configured endpoint for its models, with the configured key
"""
from __future__ import annotations

import os
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parents[1]
DEFAULTS = {
    # The model and its reasoning settings come from the config file (configs/<model>.yaml); none is assumed here.
    "agent_model": {"base_url": "http://127.0.0.1:8000/v1", "model": "", "api_key_env": "AGENT_API_KEY",
                    "context_window": 65536, "max_tokens": 8192, "reasoning": False, "thinking_format": ""},
    "judge_model": {"base_url": "http://127.0.0.1:8001/v1", "model": "openai/gpt-oss-120b", "api_key_env": "JUDGE_API_KEY",
                    "send_reasoning_effort": True, "send_seed": True},
    "openclaw_bin": "openclaw",
}


def load() -> dict:
    """Settings: the defaults, overridden by config.yaml. A missing key is left empty here; require_key() raises."""
    path = Path(os.environ.get("AGENTTOWN_CONFIG", REPO / "config.yaml"))
    user = yaml.safe_load(path.read_text()) if path.exists() else {}
    cfg = {k: ({**v, **(user.get(k) or {})} if isinstance(v, dict) else user.get(k, v)) for k, v in DEFAULTS.items()}
    for section, prefix in (("agent_model", "AGENT"), ("judge_model", "JUDGE")):
        s = cfg[section]
        s["api_key"] = os.environ.get(s["api_key_env"], "")
        os.environ[f"{prefix}_BASE_URL"] = s["base_url"]
        os.environ[f"{prefix}_MODEL"] = s["model"]
        os.environ[f"{prefix}_API_KEY"] = s["api_key"]
    return cfg


def require_key(section: str) -> str:
    """The key for agent_model or judge_model, or a clear error naming the variable to set."""
    s = load()[section]
    if not s["api_key"]:
        raise SystemExit(f"set the environment variable {s['api_key_env']} (the {section} key; any value for a local server)")
    return s["api_key"]


def check() -> int:
    """List each endpoint's models with the configured URL and key; say whether the configured model is among them."""
    import json
    import urllib.request
    cfg, bad = load(), 0
    for section in ("agent_model", "judge_model"):
        s = cfg[section]
        url = s["base_url"].rstrip("/") + "/models"
        if not s["api_key"]:
            print(f"{section}: {s['api_key_env']} is not set (any value for a local server)")
            bad += 1
            continue
        try:
            req = urllib.request.Request(url, headers={"Authorization": f"Bearer {s['api_key']}"})
            with urllib.request.urlopen(req, timeout=20) as r:
                ids = [m.get("id") for m in json.load(r).get("data", [])]
            ok = s["model"] in ids
            print(f"{section}: {url} answers; model {s['model']!r} {'listed' if ok else 'NOT listed: ' + ', '.join(map(str, ids[:10]))}")
            bad += not ok
        except Exception as e:      # noqa: BLE001
            print(f"{section}: {url} does not answer ({e})")
            bad += 1
    return bad


if __name__ == "__main__":
    import sys
    if sys.argv[1:] == ["--check"]:
        raise SystemExit(1 if check() else 0)
    print(__doc__)

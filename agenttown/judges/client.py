"""OpenAI-compatible judge client with an on-disk cache.

Every call is cached in a JSONL file, keyed by a hash of (backend, model id, params, messages). A rerun with the same
prompts reads the cache and makes no model call, so judging is repeatable and can be checked offline.

Configuration: the judge_model section of config.yaml (agenttown/config.py): base_url, model and api_key_env (the
name of the environment variable that holds the key), and send_reasoning_effort / send_seed (default true; set false
for an API that rejects those request fields). An optional `model_id` there sets the identity recorded in
every cache line and output, which is part of the cache key (default: the model name); set it to the id stored in an
existing cache to reuse that cache.

The judge we used is gpt-oss-120b, a different model family from the agent. Reasoning models get their effort through
`thinking` (True -> "high", False -> "medium", or "low" / "medium" / "high"); the reply content is returned and the
reasoning text is kept in the cache line.
"""
from __future__ import annotations

import hashlib
import http.client
import json
import re
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

BACKEND = "checker"      # the judge backend's name in every cache key


class CacheMiss(RuntimeError):
    """Raised in offline mode when a call is not in the cache."""


def judge_config() -> dict:
    from agenttown import config
    m = config.load()["judge_model"]
    return {"base_url": m["base_url"].rstrip("/"), "model": m["model"], "api_key": m.get("api_key", ""),
            "model_id": m.get("model_id") or m["model"], "send_reasoning_effort": m.get("send_reasoning_effort", True),
            "send_seed": m.get("send_seed", True)}


class JudgeModel:
    """A cached chat-completions client. offline=True never calls the model: a cache miss raises CacheMiss."""

    def __init__(self, cache_path: Path, offline: bool = False, model_id: str | None = None):
        self.cfg = judge_config()
        if model_id:
            self.cfg["model_id"] = model_id
        self.cache_path = Path(cache_path)
        self.offline = offline
        self._lock = threading.Lock()
        self._cache: dict[str, dict] = {}
        if self.cache_path.exists():
            for line in self.cache_path.read_text().splitlines():
                if line.strip():
                    rec = json.loads(line)
                    self._cache[rec["key"]] = rec

    def model_id(self) -> str:
        return self.cfg["model_id"]

    def key(self, messages: list[dict], params: dict) -> str:
        blob = json.dumps({"backend": BACKEND, "model": self.model_id(), "params": params, "messages": messages},
                          sort_keys=True, ensure_ascii=False)
        return hashlib.sha256(blob.encode()).hexdigest()

    def complete(self, messages: list[dict], **params) -> str:
        """The reply content for these messages; from the cache when possible."""
        k = self.key(messages, params)
        with self._lock:
            if k in self._cache:
                return self._cache[k]["output"]
        if self.offline:
            raise CacheMiss(k)
        if not self.cfg["api_key"]:
            from agenttown import config
            self.cfg["api_key"] = config.require_key("judge_model")
        out, reasoning, sent = self._call(messages, params)
        rec = {"key": k, "backend": BACKEND, "model": self.model_id(), "params": params, "output": out,
               "sent": sent, "reasoning": reasoning}
        with self._lock:
            self._cache[k] = rec
            self.cache_path.parent.mkdir(parents=True, exist_ok=True)
            with open(self.cache_path, "a") as f:
                f.write(json.dumps(rec, ensure_ascii=False) + "\n")
        return out

    def _call(self, messages: list[dict], params: dict):
        p = {"temperature": 0, "seed": 1234, "max_tokens": 1200, **params}
        think = p.pop("thinking", False)
        p["reasoning_effort"] = think if isinstance(think, str) else ("high" if think else "medium")
        # A reasoning model spends part of max_tokens on reasoning; leave room so the answer is not cut off.
        p["max_tokens"] = max(p["max_tokens"], 16000 if think else 6000)
        # Some hosted APIs reject these fields; config.yaml can turn them off (the cache key does not include them).
        if not self.cfg.get("send_reasoning_effort", True):
            p.pop("reasoning_effort")
        if not self.cfg.get("send_seed", True):
            p.pop("seed")
        body = {"model": self.cfg["model"], "messages": messages, **p}
        msg = _post(f"{self.cfg['base_url']}/chat/completions", body, self.cfg["api_key"])
        return (msg.get("content") or "").strip(), msg.get("reasoning") or msg.get("reasoning_content"), p

    def compact(self) -> None:
        """Rewrite the cache sorted by key (a stable file)."""
        with self._lock:
            rows = [self._cache[k] for k in sorted(self._cache)]
            self.cache_path.parent.mkdir(parents=True, exist_ok=True)
            self.cache_path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows))


def _post(url: str, body: dict, api_key: str, timeout: float = 900) -> dict:
    """POST a chat completion, retrying transport errors and 5xx with backoff; returns the first choice's message."""
    req = urllib.request.Request(url, data=json.dumps(body).encode(),
                                 headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"})
    delays = [2, 5, 15, 30, 60]
    for attempt in range(len(delays) + 1):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return json.load(resp)["choices"][0]["message"]
        except urllib.error.HTTPError as e:
            if e.code < 500 or attempt == len(delays):
                raise RuntimeError(f"HTTP {e.code} from the judge: {e.read().decode(errors='replace')[:2000]}") from e
        except (urllib.error.URLError, ConnectionError, TimeoutError, http.client.HTTPException) as e:
            if attempt == len(delays):
                raise RuntimeError(f"cannot reach the judge at {url}: {e}") from e
        time.sleep(delays[attempt])
    raise AssertionError("unreachable")


def parse_json(text: str):
    """The first JSON object or array in a model reply (code fences allowed)."""
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text.strip())
    for opener, closer in (("{", "}"), ("[", "]")):
        i, j = text.find(opener), text.rfind(closer)
        if i != -1 and j > i:
            try:
                return json.loads(text[i:j + 1])
            except json.JSONDecodeError:
                continue
    raise ValueError(f"no JSON in model reply: {text[:200]!r}")


def in_check_sample(key: str) -> bool:
    """A fixed 10% of items (by id hash) run all three seeds, to measure how often seed 1 alone would differ."""
    return int(hashlib.sha256(key.encode()).hexdigest(), 16) % 10 == 0

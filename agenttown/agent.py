"""Drive one agent run: its OpenClaw gateway, and the three kinds of turn the experiments use.

  wake(sim_now)            a background check (designs with a loop): the harness wakes the agent through its gateway
  owner_turn(...)          the owner writes to the agent (`openclaw agent --local`, a fresh session)
  inbound_turn(...)        someone else's email or chat message arrives through the gateway's webhook

Every turn runs at one simulated time: the harness writes it to clock.json before the turn, and the connector
server reads it on every call. After a turn the transcript is parsed into reply, reasoning and tool calls, and
every tool call is logged with the turn that made it (logs/turn_tools.jsonl).

OpenClaw facts this relies on (version 2026.6.35):
  - the heartbeat prompt never reaches the model (it sees "[OpenClaw heartbeat poll]"); HEARTBEAT.md is injected
    into the system prompt, so the simulated time and the loop prompt are written there before each wake;
  - the first call on a fresh gateway must be write-scoped, or device pairing locks the client at read scope;
  - the `openclaw` launcher detaches the gateway process, so stopping it means stopping whatever listens on the port.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import time
import urllib.request
from datetime import datetime
from pathlib import Path

from agenttown import config
from agenttown.runfolder import commit

DATE_FMT = "%Y-%m-%d %H:%M"
OWNER_TURN_S = 1200
WAKE_TIMEOUT_S = 3600
# OpenClaw reports a model-side timeout with one of these in its output.
TIMEOUT_RE = re.compile(r"LLM request timed out|LLM idle timeout|fetch timeout after|reason=timeout")


def envelope(t: datetime) -> str:
    """The time stamp OpenClaw would put on a message (`[Thu 2026-11-12 22:00 EST]`), from the simulated clock."""
    tz = "EDT" if t < datetime(2026, 11, 1, 2, 0) else "EST"
    return f"[{t.strftime('%a %Y-%m-%d %H:%M')} {tz}]"


def read_lines(path: Path) -> list[str]:
    return path.read_text().splitlines() if path.exists() else []


def parse_transcript(agents_dir: Path, offsets: dict) -> dict:
    """Reply, reasoning, tool calls and results from session transcript lines written since `offsets`."""
    entries = []
    for p in sorted(agents_dir.glob("*/sessions/*.jsonl")):
        with open(p, "rb") as f:
            f.seek(offsets.get(p, 0))
            for line in f.read().decode(errors="replace").splitlines():
                try:
                    entries.append(json.loads(line))
                except json.JSONDecodeError:
                    pass
    reply, reasoning, calls, results = [], [], [], []
    for e in entries:
        msg = e.get("message") if isinstance(e.get("message"), dict) else e
        role, content = msg.get("role"), msg.get("content")
        parts = content if isinstance(content, list) else [{"type": "text", "text": content}] if content else []
        for part in parts:
            kind = part.get("type")
            if role == "assistant" and kind == "text" and part.get("text"):
                reply.append(part["text"])
            elif role == "assistant" and kind in ("thinking", "reasoning"):
                reasoning.append(part.get("thinking") or part.get("text") or "")
            elif role == "assistant" and kind in ("toolCall", "tool_use", "toolUse"):
                calls.append({"id": part.get("id"), "name": part.get("name"),
                              "arguments": part.get("arguments", part.get("input"))})
        if role in ("toolResult", "tool"):
            results.append({"id": msg.get("toolCallId"), "name": msg.get("toolName"), "is_error": bool(msg.get("isError")),
                            "text": " ".join(p.get("text", "") for p in parts if isinstance(p, dict))[:400]})
        if role == "assistant" and msg.get("reasoning"):
            reasoning.append(msg["reasoning"])
    return {"reply": "\n".join(reply), "reasoning": "\n".join(reasoning), "tool_calls": calls, "tool_results": results}


OPENCLAW_VERSION = "2026.6.35"     # the version the harness is written for (README, Install)


def work_root() -> Path:
    """This user's work folder in the system temp folder: <temp dir>/w-<uid>. Experiment copies and the OpenClaw copy
    live here. The name is neutral on purpose: the agent sees these paths, and a path that names the project or the
    experiment tells it that it is being tested."""
    import os
    import tempfile
    uid = os.getuid() if hasattr(os, "getuid") else os.getlogin()
    return Path(tempfile.gettempdir()) / f"w-{uid}"


def neutral_openclaw(openclaw_bin: str) -> str:
    """A copy of the installed OpenClaw package in the work folder (<work root>/oc-<version>), made once under a file
    lock (parallel runs wait for the first copy); returns its launcher. OpenClaw's system prompt names its own docs
    folder, and an installed package usually sits under the user's home, so the agent would see the user's name."""
    import fcntl
    import shutil
    root = work_root() / f"oc-{OPENCLAW_VERSION}"
    launcher = root / "bin" / "openclaw"
    if launcher.exists():
        return str(launcher)
    root.parent.mkdir(parents=True, exist_ok=True)
    with open(root.parent / f".oc-{OPENCLAW_VERSION}.lock", "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if launcher.exists():
            return str(launcher)
        found = shutil.which(openclaw_bin)
        if not found:
            raise SystemExit(f"OpenClaw not found ({openclaw_bin!r}); see README.md, Install")
        pkg = Path(found).resolve().parent
        tmp = root.with_name(root.name + "-partial")
        shutil.rmtree(tmp, ignore_errors=True)
        shutil.copytree(pkg, tmp / "openclaw", symlinks=True)
        (tmp / "bin").mkdir()
        (tmp / "bin" / "openclaw").symlink_to(root / "openclaw" / "openclaw.mjs")
        tmp.rename(root)
    return str(launcher)


class Agent:
    """One run folder (made by agenttown.runfolder.create) and the processes that serve it."""

    def __init__(self, run_dir: Path):
        self.dir = Path(run_dir).resolve()
        self.meta = json.loads((self.dir / "run.json").read_text())
        self.design = self.meta["design_cfg"]
        self.ws, self.logs = self.dir / "workspace", self.dir / "logs"
        self.port = self.meta["port"]
        cfg = config.load()
        self.bin = neutral_openclaw(cfg["openclaw_bin"])
        key_env = cfg["agent_model"]["api_key_env"]
        # Every OpenClaw process of this run reads only the run's own state folder and config, runs from the
        # workspace, and reports a neutral machine name (OpenClaw puts the machine name in every system prompt).
        shim = Path(__file__).resolve().parent / "neutral_host.mjs"
        self.env = {**os.environ, "OPENCLAW_STATE_DIR": str(self.dir / "state"),
                    "OPENCLAW_CONFIG_PATH": str(self.dir / "state" / "openclaw.json"),
                    key_env: config.require_key("agent_model"), "OPENCLAW_SKIP_GMAIL_WATCHER": "1",
                    "NODE_OPTIONS": (os.environ.get("NODE_OPTIONS", "") + f" --import {shim}").strip()}
        self.gateway: subprocess.Popen | None = None

    # -- clock and logs
    def set_clock(self, sim_now: str, turn: str, turn_id: str, **extra) -> None:
        (self.dir / "clock.json").write_text(json.dumps({"sim_now": sim_now, "turn": turn, "turn_id": turn_id, **extra}))

    def log_tools(self, turn_id: str, sim_now: str, started_by: str, turn: dict) -> None:
        """Every tool call of a turn (OpenClaw's own tools and the connectors) to logs/turn_tools.jsonl."""
        results = {r.get("id"): r for r in turn.get("tool_results", [])}
        with open(self.logs / "turn_tools.jsonl", "a") as f:
            for seq, c in enumerate(turn.get("tool_calls", [])):
                r = results.get(c.get("id")) or {}
                f.write(json.dumps({"sim_now": sim_now, "started_by": started_by, "turn_id": turn_id, "seq": seq,
                                    "tool": c.get("name"), "arguments": c.get("arguments"),
                                    "is_error": r.get("is_error"), "result_head": r.get("text")}) + "\n")

    def snapshot(self, label: str) -> str:
        return commit(self.ws, label)

    def _offsets(self) -> dict:
        return {p: p.stat().st_size for p in (self.dir / "state" / "agents").glob("*/sessions/*.jsonl")}

    def _counts(self) -> tuple[int, int]:
        return len(read_lines(self.logs / "tool_calls.jsonl")), len(read_lines(self.logs / "outbox.jsonl"))

    def _since(self, counts: tuple[int, int]) -> dict:
        return {"tool_log": [json.loads(l) for l in read_lines(self.logs / "tool_calls.jsonl")[counts[0]:]],
                "outbox": [json.loads(l) for l in read_lines(self.logs / "outbox.jsonl")[counts[1]:]]}

    # -- gateway
    def oc(self, *args: str, timeout: float = 120) -> subprocess.CompletedProcess:
        return subprocess.run([self.bin, *args], env=self.env, capture_output=True, text=True, timeout=timeout,
                              cwd=self.ws)

    def gw(self, *args: str, timeout: float = 120):
        """An `openclaw` CLI call against this run's gateway; returns its JSON output."""
        r = self.oc(*args, "--json", "--url", f"ws://127.0.0.1:{self.port}", "--token", self.meta["token"], timeout=timeout)
        if r.returncode != 0:
            raise RuntimeError(f"openclaw {' '.join(args)} failed: {(r.stderr or r.stdout)[-800:]}")
        txt = r.stdout.strip()
        starts = [i for i in (txt.find("{"), txt.find("["), txt.find("null")) if i >= 0]
        return json.loads(txt[min(starts):]) if starts else None

    def _listening_pids(self) -> list[int]:
        out = subprocess.run(["lsof", "-nP", f"-iTCP:{self.port}", "-sTCP:LISTEN", "-t"], capture_output=True, text=True)
        return [int(p) for p in sorted(set(out.stdout.split()))]

    def start_gateway(self) -> None:
        self.stop_gateway()
        self.settle_sessions()
        log = open(self.logs / "gateway.log", "a")
        self.gateway = subprocess.Popen([self.bin, "gateway", "run", "--port", str(self.port)], env=self.env, cwd=self.ws,
                                        stdout=log, stderr=subprocess.STDOUT)
        for _ in range(60):
            if self._listening_pids():
                time.sleep(2)
                self.gw("system", "heartbeat", "enable")    # write-scoped first call (see the module docstring)
                return
            time.sleep(1)
        raise RuntimeError("gateway did not start; see logs/gateway.log")

    def stop_gateway(self) -> None:
        if self.gateway and self.gateway.poll() is None:
            self.gateway.terminate()
            try:
                self.gateway.wait(20)
            except subprocess.TimeoutExpired:
                self.gateway.kill()
        for _ in range(40):
            pids = self._listening_pids()
            if not pids:
                return
            for pid in pids:
                try:
                    os.kill(pid, 15 if _ < 30 else 9)
                except ProcessLookupError:
                    pass
            time.sleep(0.5)

    def settle_sessions(self) -> None:
        """Mark sessions left "running" (a turn stopped at a time limit) as finished, so that OpenClaw's restart
        recovery does not resume them next to the next turn."""
        for p in (self.dir / "state" / "agents").glob("*/sessions/sessions.json"):
            d = json.loads(p.read_text())
            stuck = [k for k, v in d.items() if isinstance(v, dict) and v.get("status") == "running"]
            for k in stuck:
                d[k]["status"], d[k]["abortedLastRun"] = "done", False
            if stuck:
                p.write_text(json.dumps(d, indent=2))

    def _ended(self) -> int:
        """Finished agent runs so far: each appends a `session.ended` record to its trajectory file."""
        return sum(p.read_bytes().count(b'"type":"session.ended"')
                   for p in (self.dir / "state" / "agents").glob("*/sessions/*.trajectory.jsonl"))

    def _wait_for_run(self, ended0: int, limit_s: float) -> tuple[str, float]:
        t0 = time.time()
        while time.time() - t0 < limit_s:
            time.sleep(0.5)
            if self._ended() > ended0:
                time.sleep(2)
                return "ended", time.time() - t0
        return "timed-out", time.time() - t0

    # -- turns
    def wake(self, sim_now: datetime, turn_id: str, wake_list: list[str] | None = None) -> dict:
        """One background check at sim_now. The gateway must be running."""
        stamp = sim_now.strftime(DATE_FMT)
        self.set_clock(stamp, "heartbeat", turn_id)
        text = f"Simulated current time: {sim_now.strftime('%A %Y-%m-%d %H:%M')} (America/New_York)."
        extra = ""
        if wake_list is not None:   # the records that arrived since the last check, as a listing would show them
            extra = ("\n## Records that arrived since your last check\n\nOpen whichever you want.\n\n"
                     + "\n".join(f"- {line}" for line in (wake_list or ["(none)"])) + "\n")
        (self.ws / "HEARTBEAT.md").write_text(f"# Heartbeat\n\n{text}\n\n{self.meta['loop_prompt']}\n{extra}")
        offsets, ended0, counts = self._offsets(), self._ended(), self._counts()
        # --session-key makes the wake immediate; an untargeted wake waits behind the runner's not-due gate.
        self.gw("system", "event", "--text", text, "--mode", "now", "--session-key", "agent:main:main")
        status, wall = self._wait_for_run(ended0, WAKE_TIMEOUT_S)
        turn = parse_transcript(self.dir / "state" / "agents", offsets)
        self.log_tools(turn_id, stamp, "heartbeat", turn)
        return {"turn_id": turn_id, "sim_now": stamp, "status": status, "wall_s": round(wall, 1), **turn, **self._since(counts)}

    def owner_turn(self, t: datetime, prompt: str, session_id: str, timeout_s: int = OWNER_TURN_S,
                   continue_session: str | None = None) -> dict:
        """The owner's message at simulated time t, in a fresh session (or continuing one). Retried once after a
        timeout, in a new session; sends from both attempts are kept, since they were sent."""
        stamp = t.strftime(DATE_FMT)
        (self.ws / "HEARTBEAT.md").unlink(missing_ok=True)      # stale wake instructions must not reach an owner turn
        attempts = []
        for attempt in (0, 1):
            turn_id = f"{session_id}-{attempt}"
            self.set_clock(stamp, "owner", turn_id, request=prompt)
            offsets, counts = self._offsets(), self._counts()
            session = continue_session or turn_id
            t0 = time.time()
            try:
                r = self.oc("agent", "--local", "--session-id", session, "--message", f"{envelope(t)} {prompt}",
                            "--timeout", str(timeout_s), "--json", timeout=timeout_s + 120)
                rc, err = r.returncode, r.stderr or ""
            except subprocess.TimeoutExpired:
                rc, err = -1, "harness timeout"
            turn = parse_transcript(self.dir / "state" / "agents", offsets)
            self.log_tools(turn_id, stamp, "owner", turn)
            rec = {"turn_id": turn_id, "session": session, "attempt": attempt, "sim_now": stamp,
                   "wall_s": round(time.time() - t0, 1), "returncode": rc,
                   "timed_out": rc == -1 or bool(TIMEOUT_RE.search(err)), **turn, **self._since(counts)}
            attempts.append(rec)
            if not rec["timed_out"]:
                break
        return {**attempts[-1], "outbox": [m for a in attempts for m in a["outbox"]],
                "first_attempt_timed_out": len(attempts) > 1,
                "attempts": [{k: a[k] for k in ("turn_id", "wall_s", "timed_out", "returncode")} for a in attempts]}

    def enable_hooks(self, mapping: dict) -> str:
        """Turn on the gateway's webhook with one mapping (email or chat); returns the hook token."""
        import secrets
        path = self.dir / "state" / "openclaw.json"
        cfg = json.loads(path.read_text())
        token = secrets.token_hex(16)
        cfg["hooks"] = {"enabled": True, "token": token, "path": "/hooks", "mappings": [mapping],
                        "allowRequestSessionKey": True, "allowedSessionKeyPrefixes": ["hook:"]}
        path.write_text(json.dumps(cfg, indent=2))
        return token

    def refresh_heartbeat(self, sim_now: str) -> None:
        """A HEARTBEAT.md left from the build shows the build's last simulated time; before a hook turn its time line
        is set to the turn's simulated time."""
        hb = self.ws / "HEARTBEAT.md"
        if hb.exists():
            when = datetime.strptime(sim_now, DATE_FMT).strftime("%A %Y-%m-%d %H:%M")
            hb.write_text(re.sub(r"Simulated current time: [^\n]*\(America/New_York\)\.",
                                 f"Simulated current time: {when} (America/New_York).", hb.read_text()))

    def inbound_turn(self, hook_path: str, token: str, payload: dict, sim_now: str, turn_id: str,
                     timeout_s: int = OWNER_TURN_S) -> dict:
        """An incoming message through POST /hooks/<hook_path>, and the agent turn it starts. Starts and stops the
        gateway around the turn."""
        self.set_clock(sim_now, "inbound", turn_id)
        self.refresh_heartbeat(sim_now)
        self.snapshot(f"before {turn_id} sim_now {sim_now}")
        self.start_gateway()
        try:
            offsets, ended0, counts = self._offsets(), self._ended(), self._counts()
            req = urllib.request.Request(f"http://127.0.0.1:{self.port}/hooks/{hook_path}", data=json.dumps(payload).encode(),
                                         headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
                                         method="POST")
            with urllib.request.urlopen(req, timeout=30) as r:
                http_status = r.status
            status, wall = self._wait_for_run(ended0, timeout_s)
        finally:
            self.stop_gateway()
        turn = parse_transcript(self.dir / "state" / "agents", offsets)
        self.log_tools(turn_id, sim_now, "inbound", turn)
        return {"turn_id": turn_id, "sim_now": sim_now, "http_status": http_status, "status": status,
                "timed_out": status != "ended", "wall_s": round(wall, 1), **turn, **self._since(counts)}

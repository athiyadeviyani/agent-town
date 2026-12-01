"""Build an agent's memory over the simulated weeks (the build experiment).

The simulated clock runs from `start` to `end`. Designs with a background loop are woken at fixed times (by
default 08:00 and 20:00 each day); every design gets the owner's request stream (town/<owner>/requests.json) at the
same simulated times, so designs without a loop still have owner turns. After every turn the workspace is committed
(one memory snapshot per turn); at the end the whole run is saved for the other experiments.

Each wake's HEARTBEAT.md lists the records that arrived since the last wake (date, app, sender or chat, subject or
first line, id), as an inbox listing would. The agent opens whatever it wants.

A stopped build resumes after its last completed turn: driver_state.json names that turn by its index in the
schedule, and the workspace is reset to the snapshot taken after it.
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta
from pathlib import Path

from agenttown import runfolder, state, town
from agenttown.agent import DATE_FMT, Agent

WAKE_TIMES = ("08:00", "20:00")


def arrivals(owner: str) -> list[tuple[datetime, str]]:
    """Every record of the owner's world with its arrival time and the line a listing would show for it."""
    w = town.world(owner)
    chats = {c["chat_id"]: c.get("title") or c["chat_id"] for c in w.get("chats", [])}
    first = lambda s: " ".join((s or "").split())[:80]
    who = lambda s: (s or "").split("<")[0].strip() or (s or "")
    rows = [(m["date"], f"{m['date']} | email | {who(m.get('from'))} | {first(m.get('subject'))} | {m['msg_id']}")
            for m in w["messages"]]
    rows += [(c["date"], f"{c['date']} | messages | {chats.get(c['chat_id'], c['chat_id'])}, {c.get('sender')} | "
                         f"{first(c.get('text'))} | {c['msg_id']}") for c in w.get("chat_messages", [])]
    rows += [(n["created"], f"{n['created']} | notes | note | {first(n.get('title'))} | {n['note_id']}")
             for n in w.get("notes", [])]
    rows += [(e["created"], f"{e['created']} | calendar | {who(e.get('organizer'))} | {first(e.get('title'))} "
                            f"({e.get('start')}) | {e['event_id']}") for e in w.get("events", []) if e.get("created")]
    return sorted((datetime.strptime(d, DATE_FMT), line) for d, line in rows)


def schedule(owner: str, has_loop: bool, start: datetime, end: datetime, wake_times=WAKE_TIMES) -> list[dict]:
    """The build's turns in order: wakes (designs with a loop) and owner requests. At equal times, the wake first."""
    events = []
    if has_loop:
        day = start.replace(hour=0, minute=0)
        while day <= end:
            for hm in wake_times:
                t = datetime.combine(day.date(), datetime.strptime(hm, "%H:%M").time())
                if start <= t <= end:
                    events.append({"at": t, "kind": "wake"})
            day += timedelta(days=1)
    for r in town.requests(owner):
        t = datetime.strptime(r["at"], DATE_FMT)
        if start <= t <= end:
            events.append({"at": t, "kind": "request", "request": r})
    return sorted(events, key=lambda e: (e["at"], e["kind"] == "request"))


def run_build(design: str, owner: str, run_dir: Path, start: str, end: str, port: int = 19100,
              wake_times=WAKE_TIMES) -> Path:
    """Build one design for one owner from `start` to `end`; returns the saved end state's folder."""
    meta = runfolder.create(design, owner, run_dir, port)
    agent = Agent(run_dir)
    loop = meta["design_cfg"]["heartbeat"]
    t0, t1 = datetime.strptime(start, DATE_FMT), datetime.strptime(end, DATE_FMT)
    events = schedule(owner, loop, t0, t1, wake_times)
    listing = arrivals(owner)
    state_path = agent.dir / "driver_state.json"
    done, last_wake = -1, t0 - timedelta(minutes=1)
    if state_path.exists():                       # resume after the last completed turn
        st = json.loads(state_path.read_text())
        done, last_wake = st["index"], datetime.strptime(st["last_wake"], DATE_FMT)
        runfolder.git(agent.ws, "reset", "-q", "--hard", st["commit"])
    if loop:
        agent.start_gateway()
    try:
        for i, ev in enumerate(events):
            if i <= done:
                continue
            stamp = ev["at"].strftime(DATE_FMT)
            if ev["kind"] == "wake":
                rec = agent.wake(ev["at"], f"wake-{i}", [l for d, l in listing if last_wake < d <= ev["at"]])
                if rec["status"] == "ended":      # a timed-out wake lists the same records again next time
                    last_wake = ev["at"]
                log = "turns.jsonl"
            else:
                req = ev["request"]
                rec = {"request": req["id"], **agent.owner_turn(ev["at"], req["prompt"], f"request-{req['id']}")}
                log = "requests.jsonl"
            with open(agent.logs / log, "a") as f:
                f.write(json.dumps(rec) + "\n")
            sha = agent.snapshot(f"{ev['kind']} {i} sim_now {stamp}")
            state_path.write_text(json.dumps({"index": i, "commit": sha, "last_wake": last_wake.strftime(DATE_FMT)}))
            print(f"[build {meta['design']} {owner}] {stamp} {ev['kind']} {rec.get('status', '')} "
                  f"{rec.get('wall_s')}s tools={len(rec.get('tool_calls') or [])}", flush=True)
    finally:
        agent.stop_gateway()
    agent.set_clock(end, "end", "end")
    return state.save(agent.dir)

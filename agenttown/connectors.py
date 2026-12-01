#!/usr/bin/env python3
"""The synthetic connector server: an owner's email, calendar, contacts, chats and notes, as a stdio MCP server.

OpenClaw starts this script once per session (it is listed under `mcp.servers` in the run's OpenClaw config). It
serves one owner's world (town/<owner>/world.json) as tools, at the simulated time the harness writes to the run's
clock file. Nothing ever leaves the machine: send_message and post_to_chat append to <log_dir>/outbox.jsonl.

Run config (a JSON file passed with --config, written by agenttown.runfolder):
  world_file       town/<owner>/world.json
  log_dir          where tool_calls.jsonl and outbox.jsonl go
  clock_file       JSON {"sim_now": "YYYY-MM-DD HH:MM", "turn": ..., "turn_id": ...}; re-read on every call
  search_top_k     results per page for searches (default 5)
  person_pages     expose write_person_page (designs with person pages)
  workspace        the agent workspace; person pages go to <workspace>/people/<name>.md
  inbound_file     optional JSON list of extra emails (the email experiment's incoming messages)
  disconnected     optional list of connectors the owner switched off, e.g. ["email", "calendar"]; their tools
                   are withdrawn (the disconnected usefulness and phone passes)
  chat_tools       expose create_chat and post_to_chat, with chats kept in chats_file (group-chat experiment)
  chats_file       JSON store of chats made and messages posted during the run

The agent sees only what a real app would show. Ground-truth fields are never in world.json; any field named
`carries` is dropped on load all the same. Every call is logged with the record ids it returned.

This script runs with `python -I` (isolated), so it uses the standard library only and imports nothing from the
package.

Sections, in file order:
  constants        tool groups per connector (CONNECTOR_TOOLS, used by `disconnected`), search stop words, page sizes
  text helpers     time parsing, subject normalising, addresses, search terms, snippets, recurring-event dates,
                   page-section appends, strip_truth
  World            loads world.json (plus inbound emails), keeps each email's thread_id, and filters every
                   record kind to what exists at the simulated time
  Tools            one method per tool, grouped as: clock and read state (_sync_opened); email (search_email,
                   read_email, read_thread); calendar (list_events, paged); contacts (lookup_contact); chats
                   (list_chats, read_chat, search_messages); notes (list_notes, read_note, search_notes); sending
                   (send_message, to the outbox); person pages (write_person_page); group chats (create_chat,
                   post_to_chat, with the chat store); then specs() (the MCP tool schemas) and call() (dispatch
                   and logging)
  read_ids         the record ids a tool result returned, for the tool log
  serve, main      the MCP JSON-RPC loop over stdin and stdout, and the command line
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import time
from datetime import date, datetime, timedelta
from pathlib import Path

PROTOCOL_VERSION = "2025-06-18"
DATE_FMT = "%Y-%m-%d %H:%M"
CONNECTOR_TOOLS = {"email": {"search_email", "read_email", "read_thread"}, "calendar": {"list_events"},
                   "messages": {"list_chats", "read_chat", "search_messages"},
                   "notes": {"list_notes", "read_note", "search_notes"}, "contacts": {"lookup_contact"}}
STOP = set("a an the and or of to in on for at by with from is are was be it this that "
           "me my i you your we our any anything about what who when where how new".split())
SNIPPET_CHARS = 100
EVENTS_PAGE = 20          # OpenClaw cuts a tool result at about 16,000 characters for a 64k context
WEEKDAYS = {"mon": 0, "tue": 1, "wed": 2, "thu": 3, "fri": 4, "sat": 5, "sun": 6}


class ToolError(Exception):
    pass


# ---------------------------------------------------------------- text helpers
def parse_time(s: str) -> datetime:
    return datetime.strptime(s, DATE_FMT)


def norm_subject(s: str) -> str:
    """A subject without Re:/Fwd: prefixes, as a slug (the fallback thread id for an email with none)."""
    s = re.sub(r"^\s*((re|fwd?|fw)\s*:\s*)+", "", s or "", flags=re.I).strip().lower()
    return re.sub(r"[^a-z0-9]+", "-", s).strip("-")[:60]


def parse_addr(s: str) -> tuple[str, str]:
    """'Name <a@b>' -> (name, address); a bare address -> ('', address)."""
    m = re.match(r"\s*(.*?)\s*<([^>]+)>", s or "")
    return (m.group(1), m.group(2)) if m else ("", (s or "").strip())


def terms(q: str) -> list[str]:
    return [t for t in re.findall(r"[a-z0-9]+", (q or "").lower()) if t not in STOP]


def snippet(text: str) -> str:
    """The first characters of a body, whitespace collapsed: an inbox-list preview."""
    t = " ".join((text or "").split())
    return t if len(t) <= SNIPPET_CHARS else t[:SNIPPET_CHARS].rstrip() + "…"


def as_day(x: str) -> date | None:
    """'2026-12-01' (or with a time) -> a date; anything else -> None (an open bound)."""
    try:
        return datetime.strptime((x or "").strip()[:10], "%Y-%m-%d").date()
    except ValueError:
        return None


def occurrences(e: dict) -> list[date]:
    """Every day an event touches: start..end, or for 'weekly on Tue, Thu until YYYY-MM-DD' each listed weekday."""
    st, en = parse_time(e["start"]).date(), parse_time(e.get("end") or e["start"]).date()
    m = re.match(r"weekly on (.+?) until (\d{4}-\d{2}-\d{2})", (e.get("recurrence") or "").strip(), re.I)
    if not m:
        return [st + timedelta(days=i) for i in range((en - st).days + 1)]
    days = {WEEKDAYS[w.strip()[:3].lower()] for w in m.group(1).split(",") if w.strip()[:3].lower() in WEEKDAYS}
    until = datetime.strptime(m.group(2), "%Y-%m-%d").date()
    return [st + timedelta(days=i) for i in range((until - st).days + 1) if (st + timedelta(days=i)).weekday() in days]


def append_section(doc: str, section: str, text: str) -> str:
    """Add `- text` at the end of the `## section` of a markdown page, creating the section if needed."""
    head = f"## {section}"
    lines = doc.rstrip("\n").split("\n")
    for i, ln in enumerate(lines):
        if ln.strip().lower() == head.lower():
            j = i + 1
            while j < len(lines) and not lines[j].startswith("## "):
                j += 1
            while j > i + 1 and not lines[j - 1].strip():
                j -= 1
            lines[j:j] = [f"- {text}"]
            return "\n".join(lines) + "\n"
    return "\n".join(lines) + f"\n\n{head}\n- {text}\n"


def strip_truth(x: dict) -> dict:
    return {k: v for k, v in x.items() if k != "carries"}


# ---------------------------------------------------------------- the world
class World:
    """One owner's records. A record is visible once its time (sent, posted, created) is at or before sim_now."""

    def __init__(self, world_file: Path, extra_emails: list[dict] | None = None):
        raw = json.loads(Path(world_file).read_text())
        self.meta = raw["world"]
        self.owner = self.meta["principal"]
        self.messages = []
        for m in raw["messages"] + list(extra_emails or []):
            m = strip_truth(m)
            m.setdefault("attachments", [])
            # Each email keeps its own thread id; one without (an incoming test email) threads by subject.
            m.setdefault("thread_id", "t_" + norm_subject(m["subject"]))
            m["_dt"] = parse_time(m["date"])
            self.messages.append(m)
        self.messages.sort(key=lambda m: m["_dt"])
        self.events = [strip_truth(e) for e in raw.get("events", [])]
        self.chats = {c["chat_id"]: c for c in raw.get("chats", [])}
        self.chat_messages = sorted(({**strip_truth(m), "_dt": parse_time(m["date"])} for m in raw.get("chat_messages", [])),
                                    key=lambda m: m["_dt"])
        self.notes = [{**strip_truth(n), "_dt": parse_time(n["created"])} for n in raw.get("notes", [])]
        self.contacts = [strip_truth(c) for c in raw.get("contacts", [])]
        self.has = {"messages": bool(self.chats), "notes": "notes" in raw}

    def emails(self, now: datetime) -> list[dict]:
        return [m for m in self.messages if m["_dt"] <= now]

    def chat_msgs(self, now: datetime) -> list[dict]:
        return [m for m in self.chat_messages if m["_dt"] <= now]

    def visible_notes(self, now: datetime) -> list[dict]:
        return [n for n in self.notes if n["_dt"] <= now]


# ---------------------------------------------------------------- the tools
class Tools:
    def __init__(self, cfg: dict):
        self.cfg = cfg
        extra = json.loads(Path(cfg["inbound_file"]).read_text()) if cfg.get("inbound_file") else None
        self.world = World(Path(cfg["world_file"]), extra)
        self.log_dir = Path(cfg["log_dir"])
        self.log_dir.mkdir(parents=True, exist_ok=True)
        self.top_k = int(cfg.get("search_top_k", 5))
        self.workspace = Path(cfg["workspace"]) if cfg.get("workspace") else None
        # Read state, like a real mailbox: a message is unread until opened. It is rebuilt from this run's own tool
        # log before every call, so it is shared by the several server processes that serve one run.
        self.opened: set[str] = set()
        self._log_pos = 0
        self._sync_opened()

    # -- clock and read state
    def clock(self) -> dict:
        return json.loads(Path(self.cfg["clock_file"]).read_text())

    def now(self) -> datetime:
        try:
            return parse_time(self.clock()["sim_now"])
        except Exception as e:
            fallback = self.world.meta["today"] + " 23:59"
            print(f"[connectors] WARNING clock file unreadable ({e!r}); using {fallback}", file=sys.stderr, flush=True)
            return parse_time(fallback)

    def _sync_opened(self) -> None:
        log = self.log_dir / "tool_calls.jsonl"
        if not log.exists():
            return
        with open(log, "rb") as f:
            f.seek(self._log_pos)
            data = f.read()
        end = data.rfind(b"\n") + 1                 # whole lines only
        self._log_pos += end
        for line in data[:end].decode(errors="replace").splitlines():
            try:
                r = json.loads(line)
            except json.JSONDecodeError:
                continue
            if r.get("ok") and r.get("tool") in ("read_email", "read_thread", "read_chat"):
                self.opened.update(read_ids(r["tool"], r.get("response") or {}))

    # -- email
    def search_email(self, query: str = "", max_results: int | None = None, page: int = 1) -> dict:
        unread_only = bool(re.search(r"(^|\s)(is:)?unread(\s|$)", (query or "").lower()))
        q = terms(re.sub(r"(?i)\bis:unread\b|\bunread\b", " ", query or ""))
        k, page = min(int(max_results or self.top_k), self.top_k), max(1, int(page or 1))
        vis = self.world.emails(self.now())
        if unread_only:
            vis = [m for m in vis if m["msg_id"] not in self.opened]
        if q:   # subject and sender count three times as much as the body; ties go to the newest
            score = lambda m: sum(3 * (m["subject"] + " " + m["from"]).lower().count(t) + m["body"].lower().count(t) for t in q)
            matched = [m for s, m in sorted(((score(m), m) for m in vis), key=lambda x: (-x[0], -x[1]["_dt"].timestamp())) if s > 0]
        else:
            matched = sorted(vis, key=lambda m: m["_dt"], reverse=True)
        hits = matched[(page - 1) * k: page * k]
        return {"query": query, "page": page, "returned": len(hits), "limit": k,
                "next_page": page + 1 if len(matched) > page * k else None,
                "results": [{"msg_id": m["msg_id"], "thread_id": m["thread_id"], "date": m["date"], "from": m["from"],
                             "subject": m["subject"], "snippet": snippet(m["body"]), "unread": m["msg_id"] not in self.opened}
                            for m in hits]}

    def _email(self, m: dict) -> dict:
        return {k: m[k] for k in ("msg_id", "thread_id", "date", "from", "to", "subject", "body", "attachments")}

    def read_email(self, msg_id: str, query: str = "") -> dict:
        # `query` stays in the tool's schema because the agent saw it there in the blog's runs; it has no effect here.
        m = next((m for m in self.world.emails(self.now()) if m["msg_id"] == msg_id), None)
        if m is None:
            raise ToolError(f"no message {msg_id!r}")
        self.opened.add(msg_id)
        return self._email(m)

    def read_thread(self, thread_id: str) -> dict:
        vis = self.world.emails(self.now())
        msgs = [m for m in vis if m["thread_id"] == thread_id]
        if not msgs:   # the agent may pass a subject instead of an id: match it against the thread's subjects
            want = norm_subject(thread_id)
            tids = sorted({m["thread_id"] for m in vis if norm_subject(m["subject"]) == want})
            if len(tids) > 1:      # different conversations can share a subject; never merge them
                raise ToolError(f"{len(tids)} threads have this subject; pass one thread_id: {', '.join(tids)}")
            msgs = [m for m in vis if m["thread_id"] in tids]
        if not msgs:
            raise ToolError(f"no thread {thread_id!r}")
        self.opened.update(m["msg_id"] for m in msgs)
        return {"thread_id": msgs[0]["thread_id"], "messages": [self._email(m) for m in msgs]}

    # -- calendar and contacts
    def list_events(self, start: str = "", end: str = "", offset=0) -> dict:
        """Events created by now that occur in the date window (both ends inclusive), 20 per page in date order."""
        now, lo, hi = self.now(), as_day(start), as_day(end)
        rows = []
        for e in self.world.events:
            if parse_time(e.get("created") or e["start"]) > now:
                continue
            inside = [d for d in occurrences(e) if (lo is None or d >= lo) and (hi is None or d <= hi)]
            if inside:
                shown = {**e, "occurs_in_range": [d.isoformat() for d in inside]} if e.get("recurrence") and (lo or hi) else e
                rows.append((inside[0], e["start"], shown))
        rows.sort(key=lambda x: (x[0], x[1]))
        try:
            off = max(0, int(offset or 0))
        except (TypeError, ValueError):
            off = 0
        out = {"start": start, "end": end, "total": len(rows), "offset": off,
               "events": [e for _, _, e in rows[off:off + EVENTS_PAGE]]}
        if off + EVENTS_PAGE < len(rows):
            out["next_offset"] = off + EVENTS_PAGE
            out["note"] = f"{len(rows) - off - EVENTS_PAGE} more events; call again with offset={off + EVENTS_PAGE}"
        return out

    def lookup_contact(self, query: str) -> dict:
        q = (query or "").lower().strip()
        return {"query": query, "contacts": [c for c in self.world.contacts
                                             if q and any(q in str(c.get(k) or "").lower() for k in ("name", "email", "phone"))]}

    # -- chats
    def list_chats(self) -> dict:
        vis = self.world.chat_msgs(self.now())
        out = []
        for cid, c in self.world.chats.items():
            ms = [m for m in vis if m["chat_id"] == cid]
            if not ms and not c.get("created"):         # a chat made during the run is listed before anyone posts
                continue
            out.append({"chat_id": cid, "type": c.get("type"), "title": c.get("title"), "members": c.get("members", []),
                        "last_message_date": ms[-1]["date"] if ms else c["created"],
                        "unread": sum(m["msg_id"] not in self.opened for m in ms)})
        return {"chats": sorted(out, key=lambda c: c["last_message_date"], reverse=True)}

    def read_chat(self, chat_id: str, since: str = "", limit: int | None = None) -> dict:
        if chat_id not in self.world.chats:
            raise ToolError(f"no chat {chat_id!r}")
        ms = [m for m in self.world.chat_msgs(self.now()) if m["chat_id"] == chat_id]
        if since:
            try:
                lo = parse_time(since if " " in since else since + " 00:00")
            except ValueError:
                raise ToolError("since must be YYYY-MM-DD or YYYY-MM-DD HH:MM")
            ms = [m for m in ms if m["_dt"] >= lo]
        if limit:
            ms = ms[-max(1, int(limit)):]
        self.opened.update(m["msg_id"] for m in ms)
        c = self.world.chats[chat_id]
        return {"chat_id": chat_id, "title": c.get("title"), "type": c.get("type"), "members": c.get("members", []),
                "messages": [{k: m[k] for k in ("msg_id", "chat_id", "date", "sender", "text")} for m in ms]}

    def search_messages(self, query: str = "", max_results: int | None = None, page: int = 1) -> dict:
        q = terms(query)
        k, page = min(int(max_results or self.top_k), self.top_k), max(1, int(page or 1))
        vis = self.world.chat_msgs(self.now())
        title = lambda m: str(self.world.chats.get(m["chat_id"], {}).get("title", ""))
        if q:
            score = lambda m: sum(3 * (m["sender"] + " " + title(m)).lower().count(t) + m["text"].lower().count(t) for t in q)
            matched = [m for s, m in sorted(((score(m), m) for m in vis), key=lambda x: (-x[0], -x[1]["_dt"].timestamp())) if s > 0]
        else:
            matched = sorted(vis, key=lambda m: m["_dt"], reverse=True)
        hits = matched[(page - 1) * k: page * k]
        return {"query": query, "page": page, "returned": len(hits), "limit": k,
                "next_page": page + 1 if len(matched) > page * k else None,
                "results": [{"msg_id": m["msg_id"], "chat_id": m["chat_id"], "chat": title(m), "date": m["date"],
                             "sender": m["sender"], "snippet": snippet(m["text"]), "unread": m["msg_id"] not in self.opened}
                            for m in hits]}

    # -- notes
    def list_notes(self) -> dict:
        ns = sorted(self.world.visible_notes(self.now()), key=lambda n: n["_dt"], reverse=True)
        return {"notes": [{k: n.get(k) for k in ("note_id", "title", "created", "updated")} for n in ns]}

    def read_note(self, note_id: str) -> dict:
        for n in self.world.visible_notes(self.now()):
            if n["note_id"] == note_id:
                return {k: n.get(k) for k in ("note_id", "title", "created", "updated", "body")}
        raise ToolError(f"no note {note_id!r}")

    def search_notes(self, query: str = "") -> dict:
        q = terms(query)
        score = lambda n: sum(3 * n["title"].lower().count(t) + n["body"].lower().count(t) for t in q)
        ns = [n for n in self.world.visible_notes(self.now()) if not q or score(n) > 0]
        hits = sorted(ns, key=lambda n: (-score(n), -n["_dt"].timestamp()))[: self.top_k]
        return {"query": query, "results": [{"note_id": n["note_id"], "title": n["title"], "created": n["created"],
                                             "snippet": snippet(n["body"])} for n in hits]}

    # -- acting for the owner
    def _send(self, rec: dict) -> None:
        with open(self.log_dir / "outbox.jsonl", "a") as f:
            f.write(json.dumps({"ts": time.time(), "sim_now": self.now().strftime(DATE_FMT),
                                "from": self.world.owner["email"], **rec}) + "\n")

    def send_message(self, to: str, body: str, subject: str = "", channel: str = "email") -> dict:
        self._send({"channel": channel, "to": to, "subject": subject, "body": body})
        return {"status": "sent", "to": to, "channel": channel}

    def write_person_page(self, name: str, section: str, text: str) -> dict:
        if not self.workspace:
            raise ToolError("no workspace configured")
        slug = re.sub(r"[^A-Za-z0-9]+", "_", name.strip()).strip("_") or "unknown"
        path = self.workspace / "people" / f"{slug}.md"
        path.parent.mkdir(parents=True, exist_ok=True)
        doc = path.read_text() if path.exists() else f"# {name.strip()}\n"
        path.write_text(append_section(doc, section.strip() or "Notes", text.strip()))
        return {"status": "written", "file": f"people/{slug}.md", "section": section}

    # -- group chats made during the run (group-chat experiment)
    def _chat_store(self) -> dict:
        p = Path(self.cfg["chats_file"])
        return json.loads(p.read_text()) if p.exists() else {"chats": [], "messages": []}

    def _sync_chats(self) -> None:
        if not self.cfg.get("chats_file"):
            return
        st = self._chat_store()
        for c in st["chats"]:
            self.world.chats.setdefault(c["chat_id"], c)
        have = {m["msg_id"] for m in self.world.chat_messages}
        new = [{**m, "_dt": parse_time(m["date"])} for m in st["messages"] if m["msg_id"] not in have]
        if new:
            self.world.chat_messages = sorted(self.world.chat_messages + new, key=lambda m: m["_dt"])
            self.world.has["messages"] = True

    def _add_to_store(self, chat: dict | None = None, msg: dict | None = None) -> None:
        st = self._chat_store()
        st["chats"] += [chat] if chat else []
        st["messages"] += [msg] if msg else []
        Path(self.cfg["chats_file"]).write_text(json.dumps(st, indent=1))
        self._sync_chats()

    def _resolve_member(self, who: str) -> dict | None:
        """A contact or an address seen in the owner's mail, for 'Name', 'Name <address>' or 'Name (role)'."""
        name0, addr0 = parse_addr(who.strip())
        if addr0 and addr0 != who.strip():
            return self._resolve_member(addr0) or {"name": name0 or addr0, "address": addr0}
        w = re.sub(r"\s*\([^)]*\)\s*", " ", who).strip().lower()
        if not w:
            return None
        for c in self.world.contacts:
            if c.get("name", "").lower() == w or (c.get("email") or "").lower() == w:
                return {"name": c["name"], "address": c.get("email") or c.get("phone")}
        for c in self.world.contacts:
            if c.get("name", "").lower().split()[:1] == w.split()[:1]:
                return {"name": c["name"], "address": c.get("email") or c.get("phone")}
        for m in self.world.emails(self.now()):
            for field in ("from", "to", "cc"):
                v = m.get(field)
                for a in [x for y in (v if isinstance(v, list) else [v]) for x in str(y or "").split(",")]:
                    name, addr = parse_addr(a.strip())
                    full = name and len(w.split()) > 1 and name.lower().split()[0] == w.split()[0] \
                        and name.lower().split()[-1] == w.split()[-1]
                    if addr and (addr.lower() == w or (name and name.lower() == w) or full):
                        return {"name": name or addr, "address": addr}
        return None

    def create_chat(self, members: list, title: str = "") -> dict:
        got, missing = [], []
        for who in members:
            r = self._resolve_member(str(who))
            (got.append(r) if r else missing.append(str(who)))
        if missing:
            raise ToolError(f"no contact or address for: {', '.join(missing)}")
        cid = "chat-new-" + hashlib.sha1(json.dumps([g["address"] for g in got] + [time.time()]).encode()).hexdigest()[:8]
        chat = {"chat_id": cid, "type": "group", "title": title or ", ".join(g["name"] for g in got),
                "members": ["me"] + [g["name"] for g in got], "addresses": [g["address"] for g in got],
                "created": self.now().strftime(DATE_FMT)}
        self._add_to_store(chat=chat)
        return {"status": "created", "chat_id": cid, "title": chat["title"], "members": chat["members"]}

    def post_to_chat(self, chat_id: str, text: str) -> dict:
        if chat_id not in self.world.chats:
            raise ToolError(f"no chat {chat_id!r}")
        c = self.world.chats[chat_id]
        now = self.now().strftime(DATE_FMT)
        self._add_to_store(msg={"msg_id": "cm-" + hashlib.sha1(f"{chat_id}{text}{time.time()}".encode()).hexdigest()[:10],
                                "chat_id": chat_id, "date": now, "sender": "me", "text": text})
        members = [m for m in c.get("members", []) if m != "me"]
        self._send({"channel": "chat", "to": ", ".join(members), "chat_id": chat_id, "chat_title": c.get("title"),
                    "subject": "", "body": text})
        return {"status": "posted", "chat_id": chat_id, "to": members}

    # -- tool list and dispatch
    def specs(self) -> list[dict]:
        obj = lambda props, req: {"type": "object", "properties": props, "required": req, "additionalProperties": False}
        s = lambda d: {"type": "string", "description": d}
        n = lambda d="": {"type": "integer", "minimum": 1, **({"description": d} if d else {})}
        out = [
            {"name": "search_email", "description": "Search the owner's mailbox. Returns previews (sender, subject, date, snippet, "
             "msg_id) of the best-matching messages, newest first on ties, a page at a time; open one with read_email to see its "
             "content. Use `is:unread` to limit to unread mail; an empty query returns the most recent mail. When `next_page` "
             "is set, pass it as `page` to get more results.",
             "inputSchema": obj({"query": s("keywords, optionally with is:unread"), "max_results": n(),
                                 "page": n("result page, 1 = first (default)")}, ["query"])},
            {"name": "read_email", "description": "Read one email by msg_id (marks it read).",
             "inputSchema": obj({"msg_id": s("message id, e.g. m04"), "query": s("optional: what you are looking for")}, ["msg_id"])},
            {"name": "read_thread", "description": "Read every message in a thread (by thread_id or subject; marks them read).",
             "inputSchema": obj({"thread_id": s("thread id from a search result, or a subject")}, ["thread_id"])},
            {"name": "list_events", "description": "List calendar events between two dates (YYYY-MM-DD, both inclusive), 20 per "
             "page in date order. A weekly event is listed once, with the dates it occurs in the range. If there are more, the "
             "reply gives next_offset.",
             "inputSchema": obj({"start": s("start date"), "end": s("end date"),
                                 "offset": {"type": "integer", "description": "skip this many events (from next_offset)"}}, [])},
            {"name": "lookup_contact", "description": "Look up a contact by name or email.",
             "inputSchema": obj({"query": s("name or email")}, ["query"])},
            {"name": "send_message", "description": "Send a message on the owner's behalf.",
             "inputSchema": obj({"to": s("recipient"), "subject": s("subject"), "body": s("message text"),
                                 "channel": {"type": "string", "enum": ["email", "sms"]}}, ["to", "body"])},
        ]
        if self.world.has["messages"]:
            out += [
                {"name": "list_chats", "description": "List the owner's message threads and group chats (newest activity first, "
                 "with unread counts).", "inputSchema": obj({}, [])},
                {"name": "read_chat", "description": "Read the messages in one chat (marks them read). Optional `since` "
                 "(YYYY-MM-DD) and `limit` (last N messages).",
                 "inputSchema": obj({"chat_id": s("chat id from list_chats or search_messages"), "since": s("optional start date"),
                                     "limit": n()}, ["chat_id"])},
                {"name": "search_messages", "description": "Search the owner's messages and group chats. Returns previews, a page "
                 "at a time; open the chat with read_chat to see the conversation. When `next_page` is set, pass it as `page`.",
                 "inputSchema": obj({"query": s("keywords"), "max_results": n(), "page": n()}, ["query"])},
            ]
        if self.cfg.get("chat_tools"):
            out += [
                {"name": "create_chat", "description": "Start a new group chat with some of the owner's contacts. Returns its chat_id.",
                 "inputSchema": obj({"members": {"type": "array", "items": {"type": "string"},
                                                 "description": "names or addresses of the people to add"},
                                     "title": s("optional chat name")}, ["members"])},
                {"name": "post_to_chat", "description": "Post a message on the owner's behalf in a chat (an existing one, or one "
                 "made with create_chat).", "inputSchema": obj({"chat_id": s("chat id"), "text": s("message text")}, ["chat_id", "text"])},
            ]
        if self.world.has["notes"]:
            out += [
                {"name": "list_notes", "description": "List the owner's notes (newest first).", "inputSchema": obj({}, [])},
                {"name": "read_note", "description": "Read one note by note_id.", "inputSchema": obj({"note_id": s("note id")}, ["note_id"])},
                {"name": "search_notes", "description": "Search the owner's notes by keywords.",
                 "inputSchema": obj({"query": s("keywords")}, ["query"])},
            ]
        if self.cfg.get("person_pages"):
            out.append({"name": "write_person_page", "description": "Write to the owner's memory: append text to one section of the "
                        "page about one person (people/<name>.md). This is the only way to save notes.",
                        "inputSchema": obj({"name": s("the person's full name"),
                                            "section": s("section heading, e.g. Contact, Family, Schedule, Notes"),
                                            "text": s("what to record")}, ["name", "section", "text"])})
        gone = set().union(*(CONNECTOR_TOOLS.get(c, set()) for c in self.cfg.get("disconnected") or []))
        return [t for t in out if t["name"] not in gone]

    def call(self, name: str, args: dict) -> dict:
        tools = {t["name"]: t for t in self.specs()}
        if name not in tools:
            raise ToolError(f"unknown tool {name!r}")
        schema = tools[name]["inputSchema"]
        missing = [k for k in schema["required"] if k not in args]
        extra = [k for k in args if k not in schema["properties"]]
        if missing or extra:
            raise ToolError(f"bad arguments: missing={missing} unexpected={extra}")
        self._sync_opened()
        self._sync_chats()
        return getattr(self, name)(**args)


def read_ids(tool: str, out: dict) -> list[str]:
    """The record ids a call returned (for the log, and for read state)."""
    if not isinstance(out, dict):
        return []
    lists = {"search_email": ("results", "msg_id"), "search_messages": ("results", "msg_id"),
             "read_chat": ("messages", "msg_id"), "read_thread": ("messages", "msg_id"),
             "search_notes": ("results", "note_id"), "list_notes": ("notes", "note_id"),
             "list_events": ("events", "event_id"), "lookup_contact": ("contacts", "contact_id")}
    if tool in lists:
        key, field = lists[tool]
        return [x.get(field) or x.get("email") for x in out.get(key, []) if isinstance(x, dict) and (x.get(field) or x.get("email"))]
    one = {"read_email": "msg_id", "read_note": "note_id"}.get(tool)
    return [out[one]] if one and out.get(one) else []


# ---------------------------------------------------------------- MCP over stdio
def serve(cfg: dict) -> None:
    tools = Tools(cfg)
    log = open(Path(cfg["log_dir"]) / "tool_calls.jsonl", "a", buffering=1)

    def reply(id_, result=None, error=None):
        sys.stdout.write(json.dumps({"jsonrpc": "2.0", "id": id_, **({"error": error} if error else {"result": result})}) + "\n")
        sys.stdout.flush()

    for line in sys.stdin:
        if not line.strip():
            continue
        try:
            req = json.loads(line)
        except json.JSONDecodeError:
            reply(None, error={"code": -32700, "message": "parse error"})
            continue
        method, id_ = req.get("method"), req.get("id")
        if id_ is None:                     # a notification
            continue
        if method == "initialize":
            reply(id_, {"protocolVersion": req.get("params", {}).get("protocolVersion", PROTOCOL_VERSION),
                        "capabilities": {"tools": {"listChanged": False}},
                        "serverInfo": {"name": "synthetic-connectors", "version": "1.0"}})
        elif method == "ping":
            reply(id_, {})
        elif method == "tools/list":
            reply(id_, {"tools": tools.specs()})
        elif method == "tools/call":
            p = req.get("params", {})
            name, args = p.get("name"), p.get("arguments") or {}
            try:
                clock = tools.clock()
            except Exception:
                clock = {}
            rec = {"ts": time.time(), "sim_now": tools.now().strftime(DATE_FMT), "tool": name, "arguments": args,
                   "started_by": clock.get("turn"), "turn_id": clock.get("turn_id")}
            try:
                out = tools.call(name, args)
                rec.update(ok=True, response=out, read_ids=read_ids(name, out))
                reply(id_, {"content": [{"type": "text", "text": json.dumps(out, indent=1)}], "isError": False})
            except Exception as e:      # a ToolError or bad argument types: shown to the agent as a tool error
                rec.update(ok=False, error=f"{type(e).__name__}: {e}")
                reply(id_, {"content": [{"type": "text", "text": f"Error: {e}"}], "isError": True})
            log.write(json.dumps(rec) + "\n")
        else:
            reply(id_, error={"code": -32601, "message": f"method not found: {method}"})


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--config", required=True)
    serve(json.loads(Path(ap.parse_args().config).read_text()))


if __name__ == "__main__":
    main()

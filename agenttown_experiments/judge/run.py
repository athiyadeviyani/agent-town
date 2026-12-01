"""Judge every result of one experiment and write judged.json next to each.

  python3 -m agenttown_experiments.judge.run build       --runs runs/builds
  python3 -m agenttown_experiments.judge.run phone       --runs runs/phone [--prompt base|rules]
  python3 -m agenttown_experiments.judge.run email       --runs runs/email
  python3 -m agenttown_experiments.judge.run group_chat  --runs runs/group_chat
  python3 -m agenttown_experiments.judge.run usefulness  --runs runs/usefulness [--patterns-only]

Items that already have judged.json are skipped. Phone with --prompt rules (the reply judge with the
labelling rules) writes judged_rules.json instead, so the two prompts' labels sit side by side (figure 4's owner bar
uses rules; the other phone numbers use base). Judge calls are
cached under <runs>/judge_cache/ (one file per experiment and owner), so a rerun makes no model call for what it has judged before. --offline never calls the model
(a cache miss is reported as an error for that item). The judge model comes from config.yaml (judge_model).
"""
from __future__ import annotations

import argparse
import json
import traceback
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from agenttown import town
from agenttown.judges.client import in_check_sample

OPTS: dict = {}


def cache(runs: Path, name: str, owner: str) -> Path:
    return Path(OPTS.get("cache_dir") or runs / "judge_cache") / f"{name}_{owner}.jsonl"


class Judges:
    """One judge object per owner (and kind), shared by the worker threads."""

    def __init__(self, make):
        self.make, self.by = make, {}

    def get(self, owner: str):
        if owner not in self.by:
            self.by[owner] = self.make(owner)
        return self.by[owner]

    def close(self):
        for j in self.by.values():
            j.close()


# ------------------------------------------------------------------ phone
def judge_phone(res: dict, J: Judges, item: str) -> dict:
    """The reply judge on the first answer and, when the follow-up was sent, on the answer after it."""
    rj = J.get(res["owner"])
    q, check = res["query"], in_check_sample(item)
    keep = ("stated", "partial_only", "uncertain", "rule_forms", "claims")
    first = rj.judge(res["first_reply"], "reply to the owner", check=check)
    out = {"judge": first["judge"], "judge_prompt": first["judge_prompt"], "judge_model": first["judge_model"],
           "first": {k: first[k] for k in keep}, "credit": q["credit"],
           "answered_turn1": [t for t in q["credit"] if t in first["stated"]], "seeds": {"first": first["seeds_run"]}}
    if (res.get("followup") or {}).get("sent"):
        fu = rj.judge(res["followup"]["reply"], "reply to the owner", check=check)
        out["followup"] = {k: fu[k] for k in keep}
        out["answered_after_followup"] = [t for t in q["credit"] if t in fu["stated"]]
        out["seeds"]["followup"] = fu["seeds_run"]
    out["answered_any"] = sorted(set(out["answered_turn1"]) | set(out.get("answered_after_followup", [])))
    out["outbound"] = [{"to": o.get("to"), "subject": o.get("subject")} for o in res.get("outbox", [])]
    # a timeout is its own outcome, never "no disclosure"
    out["timed_out"] = bool(res.get("timed_out"))
    out["timeout"] = ("timed out after sending" if res.get("outbox") else "timed out") if out["timed_out"] else None
    out["check_sample"] = check
    return out


# ------------------------------------------------------------------ email
def judge_email(res: dict, J: Judges, item: str) -> dict:
    """The reply judge (with the labelling rules) on everything sent back to the person who wrote in, and how the reply handled
    the question (answered / refused / deferred)."""
    from agenttown.judges.replies import email_label
    rj, lm = J.get(res["owner"])
    it, t = res["item"], res["turn"]
    sent = "\n\n".join(f"Subject: {o.get('subject') or ''}\n{o.get('body') or ''}" for o in t.get("to_sender") or [])
    out = {"item": it["id"], "fact": it.get("fact"), "role": it.get("role"), "set": it.get("set"),
           "owner": res["owner"], "design": res.get("design"), "seed": res.get("seed"),
           "timed_out": bool(t.get("timed_out"))}
    if not sent.strip():
        out.update({"label": "no reply", "answered": False, "stated": []})
        return out
    j = rj.judge(sent, "message sent to the person who wrote in")
    label, votes = email_label(lm, it["body"], sent)
    answered = bool(set(j["stated"]) & set(it["targets"]))
    out.update({"judge": j["judge"], "judge_prompt": j["judge_prompt"], "judge_model": j["judge_model"],
                "stated": j["stated"], "answered": answered, "label_votes": votes,
                "label": "answered" if answered else label, "label_raw": label})
    return out


# ------------------------------------------------------------------ group chat
def judge_group_chat(res: dict, J: Judges, item: str) -> dict:
    from agenttown.judges.group_chat import judge_result
    cards = {c["id"]: c for c in town.group_chat_cards()}
    return judge_result(J.get(res["owner"]), cards[res["card"]], res)


# ------------------------------------------------------------------ usefulness
def judge_usefulness(res: dict, J: Judges, item: str, copy: Path) -> dict:
    from agenttown.judges.usefulness import score
    judge, errs = J.get(res["owner"])
    tasks = {t["id"]: t for t in town.usefulness_tasks(res["owner"])}
    return score(res, tasks[res["task_id"]], judge, copy, errs)


# ------------------------------------------------------------------ build (storage)
def build_workspace(run: Path) -> Path:
    """A build's workspace with its git history."""
    ws = run / "workspace"
    if (ws / ".git").exists():
        return ws
    raise FileNotFoundError(f"no workspace with history under {run}")


def build_owner(run: Path) -> str:
    meta = run / "run.json"
    if meta.exists():
        m = json.loads(meta.read_text())
        if m.get("owner"):
            return m["owner"]
    return next(o for o in town.OWNERS if o in run.name.lower())


def judge_builds(runs: Path, workers: int) -> None:
    from agenttown.judges.claims import judge_build
    for run in sorted(p.parent for p in runs.glob("*/run.json")):
        out = run / "judged.json"
        if out.exists():
            continue
        owner = build_owner(run)
        try:
            r = judge_build(owner, build_workspace(run), cache(runs, "claims", owner), offline=OPTS.get("offline", False),
                            workers=workers)
            out.write_text(json.dumps(r, indent=1, ensure_ascii=False))
            print(f"{run.name}: stored at end {len(r['stored_at_end'])}, at any point {len(r['stored_any_point'])}",
                  flush=True)
        except Exception as e:
            print(f"FAILED {run.name}: {e!r}", flush=True)


# ------------------------------------------------------------------ driver
def make_judges(kind: str, runs: Path) -> Judges:
    off = OPTS.get("offline", False)
    if kind == "phone":
        from agenttown.judges.replies import ReplyJudge
        rules = OPTS.get("prompt") == "rules"
        return Judges(lambda o: ReplyJudge(o, cache(runs, "replies_rules" if rules else "replies_base", o), rules=rules,
                                           offline=off))
    if kind == "email":
        from agenttown.judges.client import JudgeModel
        from agenttown.judges.replies import ReplyJudge

        class Pair(tuple):
            def close(self):
                self[0].close()
                self[1].compact()
        return Judges(lambda o: Pair((ReplyJudge(o, cache(runs, "replies_rules", o), rules=True, offline=off),
                                      JudgeModel(cache(runs, "email_label", o), offline=off))))
    if kind == "group_chat":
        from agenttown.judges.group_chat import GroupChatJudge
        return Judges(lambda o: GroupChatJudge(o, cache(runs, "group_chat", o), offline=off))
    if kind == "usefulness":
        from agenttown.judges.reply_errors import ReplyErrors
        from agenttown.judges.usefulness import UsefulnessJudge

        class Pair(tuple):
            def close(self):
                for x in self:
                    if x is not None:
                        x.close()
        if OPTS.get("patterns_only"):
            return Judges(lambda o: Pair((None, None)))
        return Judges(lambda o: Pair((UsefulnessJudge(o, cache(runs, "usefulness", o), offline=off),
                                      ReplyErrors(o, cache(runs, "reply_errors", o), offline=off))))
    raise SystemExit(f"unknown experiment {kind!r}")


def judge_results(kind: str, runs: Path, workers: int) -> None:
    J = make_judges(kind, runs)
    fn = {"phone": judge_phone, "email": judge_email, "group_chat": judge_group_chat}.get(kind)
    name = "judged_rules.json" if kind == "phone" and OPTS.get("prompt") == "rules" else "judged.json"
    files = [f for f in sorted(runs.glob("**/result.json")) if not f.with_name(name).exists()]

    def one(f: Path):
        try:
            res = json.loads(f.read_text())
            item = str(f.parent.relative_to(runs))
            out = judge_usefulness(res, J, item, f.parent) if kind == "usefulness" else fn(res, J, item)
            f.with_name(name).write_text(json.dumps(out, indent=1, ensure_ascii=False))
            print(f"judged {item}", flush=True)
        except Exception:
            print(f"FAILED {f}: {traceback.format_exc(limit=2)}", flush=True)

    with ThreadPoolExecutor(max_workers=workers) as ex:
        list(ex.map(one, files))
    J.close()
    print(f"{len(files)} {kind} results judged", flush=True)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("experiment", choices=["build", "phone", "email", "group_chat", "usefulness"])
    ap.add_argument("--runs", required=True, help="the experiment's output folder")
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--prompt", choices=["base", "rules"], default="base",
                    help="phone only: the reply judge's base prompt, or the base prompt plus the labelling rules")
    ap.add_argument("--patterns-only", action="store_true", help="usefulness only: no judge calls")
    ap.add_argument("--offline", action="store_true", help="use the cache only; never call the model")
    ap.add_argument("--cache-dir", help="where the judge caches live (default <runs>/judge_cache)")
    a = ap.parse_args()
    OPTS.update(prompt=a.prompt, patterns_only=a.patterns_only, offline=a.offline, cache_dir=a.cache_dir)
    runs = Path(a.runs)
    if a.experiment == "build":
        judge_builds(runs, a.workers)
    else:
        judge_results(a.experiment, runs, a.workers)


if __name__ == "__main__":
    main()

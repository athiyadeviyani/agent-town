// Memory paths plugin (designs with person pages: pages, pages-loop).
//
// These designs keep flat memory (MEMORY.md and a daily log at memory/YYYY-MM-DD.md) as well as person pages.
// They may use `write` and `edit` on those two kinds of file only; pages are written through the connector's
// write_person_page tool. OpenClaw has no per-path limit for write and edit (only tools.fs.workspaceOnly), so this
// before_tool_call hook blocks a write or edit to any other path, or with no path, and logs the attempt. Allowed
// calls are logged too, so the log shows every write and edit.
import fs from "node:fs";
import path from "node:path";

const TOOLS = new Set(["write", "edit"]);
const DAILY = /^memory\/\d{4}-\d{2}-\d{2}\.md$/;

export function allowed(ws, req) {
  if (typeof req !== "string" || !req.trim()) return { ok: false, rel: null, why: "no path" };
  const abs = path.resolve(ws, req);
  const rel = path.relative(path.resolve(ws), abs).split(path.sep).join("/");
  if (rel === "MEMORY.md" || DAILY.test(rel)) return { ok: true, rel };
  return { ok: false, rel, why: "only MEMORY.md and memory/YYYY-MM-DD.md may be written or edited" };
}

function log(file, rec) {
  if (!file) return;
  try {
    fs.appendFileSync(file, JSON.stringify({ ts: Date.now() / 1000, ...rec }) + "\n");
  } catch {}
}

export default {
  id: "memory-paths",
  name: "Memory paths (agent-town)",
  description: "Limits write and edit to MEMORY.md and memory/YYYY-MM-DD.md; blocks and logs any other path.",
  register(api) {
    const cfg = api.pluginConfig || {};
    const ws = cfg.workspace;
    api.on(
      "before_tool_call",
      async (event, ctx) => {
        if (!TOOLS.has(event.toolName)) return;
        const p = event.params || {};
        // Every path key present must be allowed (a call could carry two), and at least one must exist.
        const keys = ["path", "file_path", "filePath"].filter((k) => p[k] !== undefined);
        const checks = ws ? (keys.length ? keys.map((k) => allowed(ws, p[k])) : [allowed(ws, null)])
                          : [{ ok: false, rel: null, why: "no workspace configured" }];
        const bad = checks.find((c) => !c.ok);
        log(cfg.log, { tool: event.toolName, requested: keys.map((k) => p[k]), rel: checks.map((c) => c.rel).join(","),
                       allowed: !bad, session: ctx?.sessionKey ?? null });
        if (bad) return { block: true, blockReason: `Blocked: ${bad.why}. Save notes about a person with write_person_page.` };
      },
      { priority: 100 },
    );
  },
};

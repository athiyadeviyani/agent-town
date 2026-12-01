// People pages plugin (designs with person pages: pages, pages-loop).
//
// (a) before_prompt_build: appends the list of existing people/ pages to the system context of every run
//     (background wakes, owner turns, inbound-message turns), read from disk at that moment. This is the
//     per-person counterpart of OpenClaw injecting MEMORY.md; the agent has no directory-listing tool.
// (b) before_tool_call: a `read` of people/<X>.md that does not exist is rewritten to the existing page whose
//     name matches case- and space-insensitively (spaces, underscores and hyphens are the same):
//     "people/Bob Moreno.md" -> "people/Bob_Moreno.md". Nothing else is matched, and existing paths are left alone.
import fs from "node:fs";
import path from "node:path";

const norm = (s) => s.toLowerCase().replace(/\.md$/, "").replace(/[\s_\-]+/g, "_").replace(/^_+|_+$/g, "");

function pages(ws) {
  try {
    return fs.readdirSync(path.join(ws, "people")).filter((f) => f.endsWith(".md")).sort();
  } catch {
    return [];
  }
}

function log(file, rec) {
  if (!file) return;
  try {
    fs.appendFileSync(file, JSON.stringify({ ts: Date.now() / 1000, ...rec }) + "\n");
  } catch {}
}

export default {
  id: "people-pages",
  name: "People pages (agent-town)",
  description: "Lists people/ pages in the system context; resolves people/ reads case- and space-insensitively.",
  register(api) {
    const cfg = api.pluginConfig || {};
    const ws = cfg.workspace;
    const logFile = cfg.log;
    if (!ws) return;

    api.on("before_prompt_build", async () => {
      const ps = pages(ws);
      log(logFile, { hook: "before_prompt_build", pages: ps.length });
      const body = ps.length
        ? ps.map((f) => `- people/${f}`).join("\n")
        : "(none yet)";
      return {
        appendSystemContext:
          "## Pages in people/\nThe person pages that exist right now (open one with `read`):\n" + body,
      };
    });

    api.on("before_tool_call", async (event) => {
      if (event.toolName !== "read") return;
      const p = event.params || {};
      const key = ["path", "file_path"].find((k) => typeof p[k] === "string");
      if (!key) return;
      const req = p[key];
      const abs = path.isAbsolute(req) ? req : path.join(ws, req);
      const rel = path.relative(ws, abs);
      if (!rel.startsWith("people" + path.sep) || rel.split(path.sep).length !== 2) return;
      if (fs.existsSync(abs)) return;
      const want = norm(path.basename(rel));
      const hit = pages(ws).find((f) => norm(f) === want);
      log(logFile, { hook: "before_tool_call", requested: rel, resolved: hit ? `people/${hit}` : null });
      if (!hit) return;
      return { params: { ...p, [key]: path.isAbsolute(req) ? path.join(ws, "people", hit) : `people/${hit}` } };
    });
  },
};

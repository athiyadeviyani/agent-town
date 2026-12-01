// Neutral machine name for OpenClaw processes. Loaded with
// NODE_OPTIONS="--import <this file>" for every OpenClaw process of a run (agenttown.agent). OpenClaw puts the machine name in
// every system prompt's Runtime line (host=...): on macOS from `/usr/sbin/scutil --get ComputerName`, else
// os.hostname(). Both are answered with NEUTRAL_HOST here; nothing else changes.
import os from "node:os";
import cp from "node:child_process";
import { syncBuiltinESMExports } from "node:module";

const NAME = process.env.NEUTRAL_HOST || "workstation";
os.hostname = () => NAME;
const execFile = cp.execFile;
cp.execFile = function (file, args, opts, cb) {
  if (file === "/usr/sbin/scutil" || file === "scutil") {
    const done = typeof opts === "function" ? opts : cb;
    const out = { stdout: NAME + "\n", stderr: "" };
    if (typeof done === "function") process.nextTick(() => done(null, out));
    return { on() {}, kill() {} };
  }
  return execFile.apply(this, arguments);
};
syncBuiltinESMExports();

#!/usr/bin/env bash
# One-command install: the Python package and the pinned OpenClaw version. Needs Python 3.10+, Node 22.19.0+, git and lsof. Only this editable install works.
#
#   ./install.sh            OpenClaw installed globally (npm install -g)
#   ./install.sh --local    OpenClaw installed inside this folder (.openclaw-local/), nothing global;
#                           config.yaml's openclaw_bin is pointed at it
set -euo pipefail
cd "$(dirname "$0")"
python3 -c 'import sys; sys.exit(0 if sys.version_info >= (3, 10) else "Python 3.10+ is needed")'
python3 -m pip install -e .
[ -f config.yaml ] || cp configs/qwen3.8-27b.yaml config.yaml
if [ "${1:-}" = "--local" ]; then
  npm install --prefix .openclaw-local openclaw@2026.6.35
  bin="$PWD/.openclaw-local/node_modules/.bin/openclaw"
  python3 - "$bin" <<'PY'
import re, sys
p = "config.yaml"; t = open(p).read()
t = re.sub(r"(?m)^openclaw_bin:.*$", f"openclaw_bin: {sys.argv[1]}", t)
open(p, "w").write(t)
PY
  echo "OpenClaw installed in .openclaw-local/ (config.yaml: openclaw_bin: $bin)."
else
  npm install -g openclaw@2026.6.35
fi
echo "Installed. Edit config.yaml (models and endpoints), export the key variables it names, then see README.md."

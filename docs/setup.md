# Setup

## Install options

```bash
./install.sh --local  # pip install -e . and OpenClaw 2026.6.35 into .openclaw-local/ (config.yaml's openclaw_bin
                      # points to it), then copies config.example.yaml to config.yaml
./install.sh          # the same, but installs OpenClaw globally with npm install -g openclaw@2026.6.35
```

`lsof` is preinstalled on macOS. On Debian or Ubuntu, run `apt install lsof`. The harness uses it to find and stop
each run's gateway.

Only an editable install works. The code finds `town/`, `agents/` and `config.yaml` relative to this folder, so run
it from a clone installed with `pip install -e .` (which `install.sh` does), not from a built wheel.

The harness is written for OpenClaw 2026.6.35. Other versions may differ in hooks and session files. Each run gets
its own OpenClaw config and state folder inside the run folder. Nothing reads or writes `~/.openclaw` or any global
OpenClaw setting. Experiment copies, and a one-time copy of the OpenClaw package, live in a per-user work folder
(`<temp>/w-<uid>/`). Its name is neutral on purpose, since the agent sees these paths.

## Models

All code reads the models from `config.yaml`, a copy of `config.example.yaml` that is not committed. It has two
sections, `agent_model` and `judge_model`. Each has `base_url`, `model` and `api_key_env`, which names the
environment variable that holds the key. Keys never go in the file. Any OpenAI-compatible endpoint works.

The agent model needs tool calling. The blog used Qwen3.8-27B as the agent and gpt-oss-120b as the judge, with 64k
tokens of agent context. Long background checks compact their context when they run out.

**A local vLLM server.** Run one command per model on a machine with enough GPU memory:

```bash
vllm serve Qwen/Qwen3.8-27B --max-model-len 65536 --enable-auto-tool-choice --tool-call-parser qwen3_coder \
    --reasoning-parser qwen3 --port 8000 --api-key "$AGENT_API_KEY"
vllm serve openai/gpt-oss-120b --max-model-len 131072 --reasoning-parser openai_gptoss --port 8001
```

```yaml
agent_model: {base_url: http://127.0.0.1:8000/v1, model: Qwen/Qwen3.8-27B, api_key_env: AGENT_API_KEY}
```

**A hosted API** (OpenAI, OpenRouter, Together and others):

```yaml
agent_model: {base_url: https://openrouter.ai/api/v1, model: <provider's id for the agent model>, api_key_env: OPENROUTER_API_KEY}
judge_model: {base_url: https://api.together.xyz/v1, model: openai/gpt-oss-120b, api_key_env: TOGETHER_API_KEY}
```

Use the model id your provider lists. The provider must support tool calling for the agent model.

For a model without separate reasoning output, set `reasoning: false` and `thinking_format: ""` under
`agent_model`. If the judge's API rejects the `reasoning_effort` or `seed` fields, set `send_reasoning_effort: false`
or `send_seed: false` under `judge_model`. `config.example.yaml` ends with a complete hosted-API example.

## Keys

Both key variables must be set, even for local servers. A run stops at start, and a judge at its first model call,
when the variable named by `api_key_env` is empty. For a local server started without `--api-key`, any value works:

```bash
export AGENT_API_KEY=local JUDGE_API_KEY=local
```

The harness reads keys from the environment at run time and never writes them to disk.

## Check the endpoints

This asks each configured URL for its models and says whether the model in `config.yaml` is listed:

```bash
python3 -m agenttown.config --check
```

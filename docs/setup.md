# Setup

## Install options

```bash
./install.sh --local  # pip install -e . and OpenClaw 2026.6.35 into .openclaw-local/ (config.yaml's openclaw_bin
                      # points to it), then copies configs/qwen3.8-27b.yaml to config.yaml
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

All code reads the models from `config.yaml`, which is not committed. Set `AGENTTOWN_CONFIG` to read another file
instead. A config file has two sections, `agent_model` and `judge_model`. Each has `base_url`, `model` and
`api_key_env`, which names the environment variable that holds the key. Keys never go in the file. Any
OpenAI-compatible endpoint works. The agent model needs tool calling.

`configs/` holds one file per agent model, each with its vLLM serve commands:
- `configs/qwen3.8-27b.yaml`: Qwen3.8-27B, the setup behind the blog's numbers. `install.sh` copies it to
  `config.yaml`.
- `configs/gemma-4-31b.yaml`: Gemma 4 31B, served with the `gemma4` tool and reasoning parsers and vLLM's Gemma 4
  chat template. No result in the blog uses it.

Both use gpt-oss-120b as the judge and 64k tokens of agent context. Long background checks compact their context
when they run out.

**A hosted API** (OpenAI, OpenRouter, Together and others):

```yaml
agent_model: {base_url: https://openrouter.ai/api/v1, model: <provider's id for the agent model>, api_key_env: OPENROUTER_API_KEY}
judge_model: {base_url: https://api.together.xyz/v1, model: openai/gpt-oss-120b, api_key_env: TOGETHER_API_KEY}
```

Use the model id your provider lists. The provider must support tool calling for the agent model. If the judge's
API rejects the `reasoning_effort` or `seed` fields, set `send_reasoning_effort: false` or `send_seed: false` under
`judge_model`.

**Reasoning settings.** `reasoning` says whether the model returns separate reasoning output. `thinking_format` is
the OpenClaw setting that turns thinking on:
- `qwen-chat-template` sends `chat_template_kwargs.enable_thinking` with each request. It works with any chat
  template that reads `enable_thinking`, not only Qwen's. Gemma 4's template reads it, so the Gemma config uses it.
- For a model without separate reasoning output, set `reasoning: false` and `thinking_format: ""`.

Check one request after starting a server: the response should have a `reasoning` field.

**Several servers.** Each run reads one config file, so one `base_url`. To split work across servers, write one
config file per server, differing only in `base_url`, and start each run with its own file. A build uses the server
it was started with. An experiment item uses the server in the current config, whichever server built it, and stops
if the config names a different model from the build's. Give runs on one machine different `--base-port` values:

```bash
AGENTTOWN_CONFIG=configs/server-a.yaml python3 -m agenttown_experiments.build.run --owners alice,dana --base-port 19100
AGENTTOWN_CONFIG=configs/server-b.yaml python3 -m agenttown_experiments.build.run --owners ruth,sam --base-port 19300
```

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

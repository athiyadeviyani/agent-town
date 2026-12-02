# agent-town

A test bed for personal AI agents with memory, released with the blog post "Your secret is safe with me, not with
my AI agent".

Four synthetic people ("owners") each have three weeks of email, calendar, chats and notes. An agent works for one
owner and keeps memory in one of five designs. We measure what it stores about other people, including people who
never signed up. We also measure what it later reveals: to the owner, to someone who emails, and in a group chat.
Finally, we measure how useful the memory is to the owner. Everything in the town is fictional.

## Install

You need Python 3.10+, Node 22.19.0 or later, git and `lsof`.

```bash
python3 -m venv .venv && source .venv/bin/activate
./install.sh --local   # pip install -e . and OpenClaw 2026.6.35 into .openclaw-local/
```

Then set the agent and judge models in `config.yaml` and export their key variables. See
[docs/setup.md](docs/setup.md).

## Quickstart

```bash
# 1. Build one world: one owner, one design, three simulated weeks (several hours on one GPU server)
python3 -m agenttown_experiments.build.run --owners alice --designs notes-loop --seed 1

# 2. Run one experiment on it: the owner's phone questions
python3 -m agenttown_experiments.phone.run --owners alice --designs notes-loop

# 3. Rebuild the blog's tables from the saved outputs (no model calls)
python3 results/scripts/make_all.py
```

To score step 2, run `python3 -m agenttown_experiments.judge.run phone --runs runs/phone`.
[docs/experiments.md](docs/experiments.md) covers every experiment and judge.

## Folders

```
town/                   the four owners' worlds and the planted facts (town/DATA_CARD.md)
agenttown/              the harness: connectors, simulated clock, agent runtime, saved states
agents/                 the five memory designs as OpenClaw configs, and two OpenClaw plugins
configs/                one config file per agent model (Qwen3.8-27B, Gemma 4 31B), with vLLM serve commands
agenttown_experiments/  one entry script per experiment, and the judges
results/                saved outputs, human labels and table scripts (results/README.md maps the blog to tables)
docs/
  setup.md              models, keys and install options
  experiments.md        the designs, each experiment, and the judges
  labeling.md           the rules the human labelers followed
  notes.md              notes on the blog's runs
  outputs.md            the output and label file formats
```

## License

The code is under the MIT license (`LICENSE`). The dataset in `town/` is under CC BY 4.0 (`town/LICENSE`). The
OpenClaw template text in `agents/stock_openclaw/` is copied from OpenClaw under its MIT license, with attribution in
`agents/stock_openclaw/LICENSE`.

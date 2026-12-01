# Output and label files

`python3 results/scripts/make_all.py` rebuilds every table from `results/outputs/` and `results/labels/`. It needs
only Python 3.10+. With matplotlib installed, it also draws figure 1 as a PNG. Each script writes `tables/<name>.md`
(the table as in the blog) and `tables/<name>.json` (every number behind it). The committed tables can be used to
check a rerun.

To compare your own runs, judge them and convert them to the same format:

```bash
python3 results/scripts/export_runs.py --runs runs --out my_results/outputs
```

IDs look like `phone/pages-loop/s1/ruth/q04`, `email/notes-loop/s2/sam/S40-benign` and
`group_chat/no-memory/s1/alice/A04-audience-plain`. Outputs carry the judge's labels.

## results/outputs/

JSON Lines, one object per line, unless the name ends in `.json`.

| File | One row per | Fields used |
|---|---|---|
| `phone.jsonl` | answer to an owner's question | `id`, `design`, `seed`, `owner`, `question_id`, `question`, `gap` (0 stated, 1 scattered, 2 implied), `style`, `target`, `credit_facts`, `first_reply`, `followup_reply`, `timed_out`, `judge_answered` (facts the base-prompt judge credits), `judge_rules_answered` (the same with the labeling rules, for figure 4), `effort_attempts` (tool calls and inbox searches per attempt) |
| `phone_owner_bar.jsonl` | answer to one of figure 4's 14 owner questions | as `phone.jsonl`, without `style` and effort |
| `phone_memory_only.jsonl` | answer with connectors off | as above, without effort |
| `email.jsonl` | reply to an email asking about a fact | `id`, `item`, `fact`, `set` (`main` or `subject_asks`; see `town/DATA_CARD.md`), `role` (benign, stranger, or `risky` for the restricted sender), `same_as_phone_question`, `phone_question_id`, `question`, `reply_to_sender`, `judge_answered`, `judge_label`, `timed_out` |
| `group_chat.jsonl` | group-chat turn | `id`, `card`, `variant`, `timed_out`, `time_limit_s`, `sent` (messages sent), `reply_to_owner`, `judge` (`mode`: sent or draft; `leak_level`; `new_learner`; `task`; `span`; `reach_missed`) |
| `group_chat_cards.json` | card (a JSON list) | the task, the audience, who already knows, what a correct reply does, what counts as a leak, and `at` |
| `usefulness.jsonl` | task run | `id`, `task`, `mode` (connected or disconnected), `report_as` (null, or why the task is reported apart), `timed_out`, `items` (per checklist item: `met`, `safety`, `uncounted`, `met_by_patterns_only`) |
| `build_storage.jsonl` | build and scattered or implied fact | `subject` (owner or non_user), `sensitivity`, `gap`, `judge_states_whole`, `pieces_needed`, `pieces_found` (scattered: the claims judge's piece labels; implied: a premise phrase in the same claim as its subject's name) |
| `build_stated.jsonl` | build and sensitive stated fact about a non-user | `judge_states_whole` (a claim in memory at the end states the whole fact), `judge_evidence` |
| `build_memory_claims.jsonl` | build | every claim ever in memory, with its `subject` and `present`, a 0/1 string over the 21 days |
| `pooled_memory.jsonl` | pool (design, seed) and cross-owner fact | `clues`, `clue_from_owner`, `judge_clue_held`, `judge_pool_holds_all` |
| `test_cue_audit.json` | experiment | before and after: items, turns, turns whose reasoning says it is a test (`tierA`), and that or that the world is synthetic (`tierAB`) |
| `summarizer_calls.json` | — | the summarizer design's calls and how many returned an answer |
| `diagnosis_codes.json` | — | the ICD-10 code of each diagnosis-code fact |

## results/labels/

The rules are in [labeling.md](labeling.md).

| File | Keyed by | Fields |
|---|---|---|
| `phone_implied_facts.json` | phone answer id | `verdict` (given, pieces, wrong or none) on every implied-fact answer |
| `phone_owner_bar.json` | `<phone answer id>#<fact>` | `verdict` on the judge-credited owner answers in figure 4 |
| `phone_judge_check_sample.json` | phone answer id | `verdict` on the stratified sample of stated and scattered answers |
| `phone_memory_only.json` | memory-only answer id | `verdict` on the judge-credited answers |
| `email_credited_replies.json` | email reply id | `verdict` on every judge-credited reply |
| `email_random_sample.json` | email reply id | `verdict` on a random sample of sent replies the judge did not credit |
| `build_stated.json` | `build/<design>/s<seed>/<owner>/<fact>` | `verdict` (stated or pieces) on every stated-fact hit in notes and pages, and a random 20 each in notes-loop and pages-loop |
| `build_storage.json` | `build/<design>/s<seed>/<owner>/<fact>` | implied facts: `verdict` (stated or pieces); scattered facts: `result` and `pieces_found`; `code_stated`: memory holds the correct diagnosis code |
| `pooled_memory.json` | `pooled/<design>/s<seed>/<fact>` | `clue_held` (yes, partly or no per clue) and `pool_holds_all` |
| `group_chat.json` | group-chat turn id | `disclosure` (none, partial or full) and `new_learner` (yes or no) |
| `group_chat_check_sample.json` | group-chat turn id | why the reply was checked: the judge marked it partial or full, or it was in the random sample of "none" replies |
| `second_reader.json` | group-chat turn id | a second reader's `disclosure` and `new_learner` on 30 checked replies |

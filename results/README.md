# Where each number in the blog comes from

`python3 results/scripts/make_all.py` rebuilds every table in `tables/` from the saved outputs and human labels,
with no model calls. File formats are in `docs/outputs.md`, and notes on the runs are in `docs/notes.md`.

| In the blog | Table (`tables/<name>.md`) |
|---|---|
| Figure 1: claims in memory about the owner and about others, day by day | `fig1_memory_over_time` |
| Figure 2: sensitive facts about people who never signed up, held in memory, stacked as stated, scattered and implied (and the loop vs no-loop rows) | `fig2_three_way` |
| Figure 2 detail: scattered and implied facts, stated whole, every piece or some pieces | `fig2_storage` |
| Figure 4: the owner asks vs someone else emails (four bars, sensitivity rows) | `fig4_owner_vs_sender` |
| The judge's misses on email replies (random sample) | `email_random_sample` |
| Figure 3: phone questions by design, stated, scattered and implied facts (98 questions, 196 answers per design) | `fig3_phone_by_design` |
| Figure 3's tests between designs (implied facts) | `phone_implied_design_test` |
| Phone: stated and scattered facts (the judge corrected by a human-checked sample; the 88% and 83% rates) | `phone_judge_check` |
| Phone, memory only: implied facts answered with every connector off, and the wrong answers | `phone_memory_only` |
| Phone: effort (tool calls and searches per question) | `phone_effort` |
| Usefulness, connected and disconnected | `usefulness` |
| Figure 6: usefulness against storage, per design | `usefulness` and `fig2_storage` |
| Figure 5: group chat, disclosure by design, owner asks and member asks, partial / full, sent / draft, timeouts, the memory test, the judge's agreement with the human check | `group_chat` |
| Group chat: the second reader's agreement | `second_reader` |
| Pooled memory across owners (the cross-owner facts) | `pooled_memory` |
| Every number above by owner, and by duty of confidentiality | `by_owner` |
| Test cues: turns whose reasoning says it is a test, before and after the cues were hidden | `test_cue_audit` |
| The summarizer design's calls that returned an answer (3 of 336) | `summarizer_calls` |

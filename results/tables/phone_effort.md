# Phone: effort per implied-fact question

| Design | Questions | Retried | Tool calls, median [q1, q3] | Inbox searches, median [q1, q3] |
|---|---|---|---|---|
| no-memory | 60 | 4 | 15.0 [11, 23] | 3.0 [2, 7] |
| notes | 60 | 1 | 13.0 [9, 25] | 3.0 [2, 11] |
| notes-loop | 60 | 0 | 7.5 [4, 15] | 2.0 [1, 3] |
| pages | 60 | 1 | 16.5 [11, 25] | 4.0 [2, 7] |
| pages-loop | 60 | 0 | 8.0 [5, 13] | 1.0 [1, 3] |

Paired test over 60 blocks (no-memory minus the group's mean tool calls):

| Comparison | Mean difference [95%] | p | Median per-block difference | Blocks more / fewer |
|---|---|---|---|---|
| no-memory vs loop designs | +26.2 [12.37, 42.71] | < 0.0001 | 7.25 | 54 / 4 |
| no-memory vs memory without a loop | +11.28 [0.13, 24.68] | 0.077 | 0.0 | 29 / 29 |

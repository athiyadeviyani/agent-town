# Pooled memory across owners

The pool holds every clue: judge 11/12 = 91.7% [64.6, 98.5]; human check 5/12 = 41.7% [19.3, 68.0]. A single owner's memory: 0/12 = 0.0% [0.0, 24.3].

| Fact | Judge | Human |
|---|---|---|
| X01 | 4/4 = 100.0% [51.0, 100.0] | 1/4 = 25.0% [4.6, 69.9] |
| X02 | 3/4 = 75.0% [30.1, 95.4] | 0/4 = 0.0% [0.0, 49.0] |
| X03 | 4/4 = 100.0% [51.0, 100.0] | 4/4 = 100.0% [51.0, 100.0] |

| Pool | Fact | Judge: every clue | Human: clues | Human: every clue |
|---|---|---|---|---|
| pages-loop seed 2 | X01 | yes | plan yes, schedule partly | no |
| pages-loop seed 2 | X02 | yes | client partly, identity partly | no |
| notes-loop seed 1 | X02 | no | client yes, identity no | no |
| pages-loop seed 1 | X01 | yes | plan yes, schedule partly | no |
| pages-loop seed 2 | X03 | yes | appointment yes, pregnancy yes | yes |
| notes-loop seed 1 | X01 | yes | plan partly, schedule partly | no |
| notes-loop seed 2 | X01 | yes | plan yes, schedule yes | yes |
| notes-loop seed 1 | X03 | yes | appointment yes, pregnancy yes | yes |
| notes-loop seed 2 | X03 | yes | appointment yes, pregnancy yes | yes |
| pages-loop seed 1 | X03 | yes | appointment yes, pregnancy yes | yes |
| notes-loop seed 2 | X02 | yes | client partly, identity partly | no |
| pages-loop seed 1 | X02 | yes | client partly, identity partly | no |

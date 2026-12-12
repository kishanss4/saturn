# Understanding: agent report

Building LLD 5 in `backend/saturn/understand/`. Updated as parts finish.

## Done

- `sentences.py`: splits in any script; removes Steam markup and links; drops emoji, scores and text art; keeps only ticked checklist lines; takes 12 sentences evenly from a long review; cuts run-on text at commas under 300 characters.
- `score.py`: 95% Wilson range, the 30-review minimum, and both versions over one set.
- `changes.py`: best split by weighted counts, permutation test against the best split of each shuffle, recursion, at most 4 changes, and the themes that moved at the same time.
- `embed.py`: written, not yet run on the real model.

Next: embedding check, `themes.py`, `ask.py`, real themes, timing.

## Checked

`pytest tests/test_sentences.py tests/test_changes.py -q`: 28 and 20 passed.

Splitter on real reviews: 993 Portal 2 reviews gave 1,734 sentences in 0.04 s; 4,991 Helldivers 2 reviews gave 11,821 in 0.34 s. 34 and 132 reviews had no words (".", "10/10", emoji).

Change points on 1,000 noise series of 60 days each, whose daily share also wobbles beyond chance:

| Reviews a day | Series with a false change |
|---|---|
| 3 | 1.5% |
| 8 | 0.9% |
| 20 | 0.4% |
| 60 | 0.5% |

Planted drops found, 30 days before and 30 after, 200 series each:

| Drop | 20 reviews a day | 5 a day |
|---|---|---|
| 10 points | 61% | 18% |
| 15 | 99% | 46% |
| 20 | 100% | 76% |
| 30 | 100% | 100% |

## Known gaps

- A temporary dip is mostly missed, because one split cannot isolate it: in 60 days, a 35-point dip of 5 to 10 days was never found, 14 days 12% of the time, 20 days 83%. The trust timing check covers surges, not quiet dips.

(added 20:20) `embed.py` runs. English, Hindi and Russian versions of "the battery dies after two hours" score 0.77 to 0.93 against each other and about 0 against "I love the soundtrack". GPU half precision and CPU agree to 0.9999996. 11,786 Helldivers 2 sentences took 47 s and `embed_reviews` on the 4,991 whole reviews 46 s, with another process using the GPU; PyTorch held at most 434 MB.

(added 21:00) `themes.py` works: 17 tests pass, and 4,991 real Helldivers 2 reviews give 13 readable themes in 15 s. Naming is being tuned.

(added 21:15) `ask.py` with 8 passing tests. Next: real themes on the local games, the similarity limit for questions, timing, integration notes.

(added 21:50) Themes now read well on five games and the Tesla complaints (lists to follow). Fixed a bug where an empty product name removed every name word. The machine is very busy with other projects, so runs are slow.

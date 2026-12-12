# Understanding: agent report

LLD 5 in `backend/saturn/understand/`. Stopped 2026-12-12 at the session limit. **All modules are written. The theme tests have not been confirmed passing since the last edit, and the 3-minute acceptance time has not been measured.**

## Next steps, in order

1. Run `cd backend && ../.venv/Scripts/python -m pytest tests/test_themes.py tests/test_ask.py tests/test_changes.py tests/test_sentences.py -q`. See "Unconfirmed" below.
2. In `ask.py`, raise `NEAR` from 0.5 to 0.55 (reason under "Questions").
3. Measure the whole stage on about 5,000 reviews, and run `changes.report` on real data. Neither has been done.
4. Connect it: see "Integration needed".

The scratch scripts and review dumps are in `C:/Users/kisha/AppData/Local/Temp/claude/s/081846305110/scratchpad/understand/`: `e2e.py hd2 "HELLDIVERS 2"` does step 3, `ask2.py` compares question scores with and without the corpus mean removed. This is a temporary folder and may be cleared.

## Done

| File | What it does |
|---|---|
| `sentences.py` | Splits in any script; removes Steam markup and links; drops emoji, scores and text art; keeps only ticked checklist lines; takes 12 sentences evenly from a long review; cuts run-on text under 300 characters |
| `embed.py` | `embed(texts, on=None)`, `embed_reviews(bodies)` for one normalised vector per whole review (for reworded copies), `pack` and `unpack` for storage. Batches hold `model_lock` |
| `themes.py` | `find(sentences, vectors, product)`, `usable(tier, cluster)` |
| `changes.py` | `daily`, `find`, `report`, `moved` |
| `score.py` | 95% Wilson range, 30-review minimum, `both` for the two scores over one set |
| `ask.py` | `answer(question_vector, sentences, vectors)` |

Choices that differ from or add to the design:

- **Theme count.** Silhouettes on real reviews are nearly flat from 6 to 24. The code takes the largest count within 0.04 of the best, then merges groups with close centres or matching names.
- **Unnamed groups go to "other".** A group is kept only if at least 20% of its accounts use one of its name words. This removes groups of mixed or empty praise.
- **Names compare within one language**, so a mostly Russian theme is not named after common Russian words. English is used when at least 8 of the theme's accounts wrote in it. There are also short function-word lists for seven languages besides English.
- **Many themes, stricter test.** When looking for changes in N themes, each must pass p < 0.01 / N, with N times more shuffles.
- A change needs at least 3 days and 30 reviews on each side.

## Checked

| Tests | Last result |
|---|---|
| `test_sentences.py` | 28 passed. `plain()` was split out afterwards; the rerun's output was cut off |
| `test_changes.py` | 20 passed |
| `test_ask.py` | 8 passed |
| `test_themes.py` | **Unconfirmed.** Last completed run: 4 failed, 15 passed |

**Unconfirmed:** the 4 failures came from a bug where an empty product name removed every name word. I fixed it with `_of_product` and turned the product-name test into two cases, but the rerun hit the 2-minute limit on a busy machine, with no result. `ruff check` passes on the fixed files. The theme lists below come from before this fix, which only affects words that match the product name or its initials.

Embeddings: "the battery dies after two hours" in English, Hindi and Russian score 0.77 to 0.93 against each other, and about 0 against "I love the soundtrack". GPU half precision and CPU agree to 0.9999996.

False changes on 1,000 noise series of 60 days, whose daily share also wobbles beyond chance: 1.5% at 3 reviews a day, 0.9% at 8, 0.4% at 20, 0.5% at 60.

Planted lasting drops found (30 days before, 30 after, 200 series each):

| Drop | 20 reviews a day | 5 a day |
|---|---|---|
| 10 points | 61% | 18% |
| 15 | 99% | 46% |
| 20 | 100% | 76% |
| 30 | 100% | 100% |

## Real themes found

Accounts in brackets. Read by me, not by a second person.

- **Helldivers 2** (2,994 reviews): Arrowhead (420); Update, fix, patch (297); Launch, update, error (291); Buy, currency, live (269); Democracy, managed, liberty (238); Bugs, robots, dogs (218); Enemies, weapons, fight (217); Players, devs, care (188); Money, credits, currency (185); Missions, weapons, armor (180); Earth (170); Warbonds (153).
- **Stardew Valley** (2,991): Farming (277); Cozy, relaxing (265); Hours, switch (138); Dreams, life, discover (123); Haley, wife, marry (115); Update, price, dev (108); Mods, modding, pace (104); Characters, creative, soundtrack (89); 就好了, 人生, 是星露 (60).
- **No Man's Sky** (2,993): Updates, free, content (454); Hours (368); Planets, universe, quintillion (320); Space, exploration (267); Release, history, comeback (207); Beautiful, open, expeditions (198); Explore, building, missions (190); Developers, studio, job (144); Labor (132); Ship, build, vehicles (129); Community, delivering, work (119).
- **Portal 2** (994): Puzzles (131); Potato, cake, moron (98); Writing, environments, mode (89); Story, voice, classic (64); Ending, story (47); Brain (43); Community, workshop, test (40); Steam, code, run (37); Valve (30).
- **GTA V** (996): Жизнь (33); 需多言, 无需 (30); Rockstar (26); Часов (17); Online, story (15).
- **Tesla Model 3 complaints** (783, older settings, part of the list): Autopilot (109); Dealership, charge, company (104); Repaired, manufacturer, diagnosed (97); Wheel, suffered, tires (89); Mileage, failure, approximately (58).

Poor or meaningless:

- Stardew "就好了, 人生, 是星露" and GTA "需多言, 无需" are fragments of set phrases, because Chinese is cut into character pairs.
- Helldivers "Bugs, robots, dogs" mixes enemy insects with software faults.
- Helldivers "Buy, currency, live" and "Money, credits, currency" overlap, and anti-cheat is hidden inside "Launch, update, error". On the separate 4,991-review set with older settings it was its own theme (178 accounts).
- Tesla "Mileage, failure" and "Owns, contact" are official form wording.
- Portal "Brain" and No Man's Sky "Hours" are vague. GTA V reviews are mostly one-liners, and only 12% of sentences fall in a theme. Elsewhere it was 31% to 46%.

## Questions

28 real and off-topic questions on three products. Off-topic ones peaked at 0.34 to 0.54 ("What is the capital of France?" 0.41, "Does it arrive quickly?" 0.52), on-topic ones at 0.57 to 0.89. That is why 0.55 is a better limit than the present 0.5. It was picked by looking at these same questions, so it is not independently tested.

One clear failure: "Does the game crash?" on Stardew Valley returns "Awsome game" at 0.66, because the word "game" dominates. Removing the corpus mean first might fix it; `ask2.py` was written to check and has not run.

## Timing

**The 3-minute target is not confirmed.** The end-to-end run was stopped after splitting. Parts measured on a GTX 1650 and CPU shared with other heavy jobs:

| Part | Size | Time |
|---|---|---|
| Split | 4,991 reviews, 11,786 sentences | 0.5 s |
| Embed sentences | 11,786 | 47 s |
| Embed whole reviews | 4,991 | 46 s |
| Themes | 11,786 sentences, older settings | 15 s |
| Sentiment per sentence | 11,786 | not measured |
| Changes | real data | not measured |

PyTorch held at most 434 MB of GPU memory for embedding. Loading the model on the CPU once took 156 s while the machine was overloaded; a question then took 21 to 1,141 ms, usually under 120.

## Integration needed

**Tables**

```
themes(id pk, subject_id fk subjects cascade index, name text, words jsonb,
       accounts int, sentiment float null, examples jsonb)   -- [[review_id, position], ...]
sentences(review_id fk reviews cascade, position int, text text, sentiment float null,
          theme_id fk themes set null, vector bytea, pk(review_id, position))
subjects.changes jsonb   -- the /changes reply, computed by the worker
```

**Pipeline**, after trust, because themes need `tier` and `cluster`:

1. `split(review.body)` for each review without stored sentences.
2. `sentiment.analyse(texts)`, then `embed.embed(texts)`. Store `pack(vector)`.
3. Take all sentences of reviews where `usable(tier, cluster)`. Build `themes.Sentence(review_id, position, text, author_hash, language, score)` and call `themes.find(sentences, vectors, subject.name)`.
4. Replace the subject's themes. `found.labels[i]` is an index into `found.themes`, or -1, stored as a null `theme_id`.
5. Count by UTC day, covered days only. `positive = daily([(day, rating >= 0.5), ...], covered)`. For each theme, `daily([(day, review mentions theme), ...], covered)` over usable reviews. Leave out the oldest covered day, which is usually partly collected. Then `changes.report(positive, mentions)`.
6. For reworded copies, trust can call `embed_reviews(bodies)` before this stage.

`threadpoolctl` is imported directly; it arrives with scikit-learn. No new package is needed.

**API**

```
GET /api/subjects/{id}/themes
{"themes": [{"id", "name", "words": [], "accounts", "sentiment",
             "examples": [{"review_id", "position", "text"}]}], "reviews": 2994}

GET /api/subjects/{id}/changes
{"changes": [{"theme": null | {"id", "name"}, "last_before": "2026-12-01", "day": "2026-12-02",
              "since", "until", "before": 0.82, "after": 0.51, "reviews_before", "reviews_after", "p",
              "moves": [{"theme": {"id", "name"}, "before": 0.03, "after": 0.21}]}]}

GET /api/subjects/{id}/ask?q=
{"covered": true, "accounts": 79, "sentiment": {"positive", "mixed", "negative"},
 "matches": [{"review_id", "position", "text", "language", "sentiment", "similarity"}]}
{"covered": false, "message": "The collected reviews do not cover this.", ...}
```

`/ask` must embed the question. Either load the model in the API with `embed([q], on="cpu")`, which is slow on first use, or send it through the worker as text checks are. Leave strongly flagged reviews out.

Wording: "at the same time as", never "because of". When `last_before` and `day` are not neighbouring days, say the change happened between them. `accounts` in `/ask` means "wrote something close to this", not "agree".

## Known gaps

- Temporary dips are mostly missed, because one split cannot isolate them. In 60 days, a 35-point dip of 5 to 10 days was never found, one of 14 days 12% of the time, one of 20 days 83%.
- The shuffle test treats days as independent. A slow drift can be reported as a sudden change.
- Thai, Lao and Khmer have no word splitting, so names in those languages would be whole phrases.
- Swear words in other languages can appear in names.
- Vehicle complaints have no accounts, so each report counts as one.

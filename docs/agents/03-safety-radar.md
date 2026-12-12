<!-- Agent report, 2026-12-12. Updated while working. -->

# Safety radar

Scope: `docs/lld/02-safety-radar.md`. New files only: `backend/saturn/safety/`, the hazard benchmark and the tests.

## Done

- `safety/hazards.py`: candidate words, sentence split, model check, complaint-form flags.
- `safety/support.py`: `single`, `repeated`, `official`.
- `safety/records.py`: NHTSA and CPSC recall lookup and matching.
- `safety/timeline.py`: complaints per month per recalled component.
- Tests for all four, with cut-down real replies in `tests/pages/recalls_nhtsa.json` and `recalls_cpsc.json`.
- `research/data/hazard_sentences.jsonl`: 192 labelled sentences, split in half.

## Checked

```
$ ../.venv/Scripts/python -m pytest tests/test_support.py tests/test_records.py tests/test_hazards.py -q
65 passed in 4.50s
$ ../.venv/Scripts/ruff check saturn/safety
All checks passed!
```

The tests cover both attacks in the design: one planted hazard stays `single`, and copied planted hazards stay `single` (long copies through the trust cluster, short ones by comparing the sentence itself).

**Live check, 2026-12-12:**

```
2022 Tesla Model 3: 18 recalls, no error (22V037000 on 2022-01-27 to 26V507000 on 2026-08-05)
COSORI Pro II Air Fryer 5.8QT: 1 possible match
  23130 2023-02-23 fire  Two Million COSORI Air Fryers Recalled by Atekcity Due to Fire and Burn Hazards
Cosori Electric Kettle: 0, no error        (same brand, different product)
Samsung Galaxy Note7 smartphone: 2 possible matches (16266 and 17011, both fire)
2022 Tesla "Model Three": Could not check NHTSA recalls: api.nhtsa.gov refused the request (HTTP 400).
  The vehicle may have no recalls, or NHTSA may use another model name.
```

## Benchmark

192 sentences in `research/data/hazard_sentences.jsonl`, each containing a hazard word: 98 harmful and 49 harmless from NHTSA complaints about ten vehicles, 2 harmful and 43 harmless from Steam reviews. I labelled them by reading each one, and nobody checked my labels. They are split in half by label and source.

Harmful means the sentence says people were hurt, endangered, or could be. Harmless covers figures of speech, game content, purely mechanical faults, and "there were no injuries".

Development half (50 harmful, 47 harmless), best recall with precision of at least 0.85:

| Model and claim | Recall | Precision |
|---|---|---|
| MiniLMv2-L6, the claim in the LLD | 0.22 | 0.92 |
| MiniLMv2-L6, "Something dangerous happened." | 0.56 | 0.88 |
| MiniLMv2-L6, best of three claims, threshold 0.70 | 0.62 | 0.94 |
| mDeBERTa-v3-base (558 MB), best single claim | 0.40 | 0.87 |
| mDeBERTa-v3-base, best of the same three claims | 0.38 | 0.86 |

mDeBERTa figures are in full precision, because its model card says it does not support half precision; half precision gave about the same. It is larger, slower and worse here, so it is not used.

Chosen on that half: MiniLMv2-L6 (428 MB, MIT), three claims, threshold 0.70.

**Test half, run once with those settings: the 0.85 precision target is missed.**

```
$ HF_HUB_OFFLINE=1 PYTHONPATH=. ../.venv/Scripts/python ../research/hazard_benchmark.py --test
test: 50 harmful, 24 harmless from NHTSA, 21 harmless from Steam
all    precision 0.79 (27/34), recall 0.54 (27/50)
NHTSA  precision 0.93 (27/29), recall 0.55 (27/49)
harmless Steam sentences accepted: 5/21
```

- Precision 0.79 comes from 34 accepted sentences, so the 95% interval is about 0.63 to 0.90. Development precision was 0.94, so part of that was fitting to the half it was chosen on.
- Five of the seven mistakes are Steam sentences. In the app, games keep only the seizure category, so most sentences like these never reach the model. That makes the app's mix easier than this test, but it does not turn the miss into a pass.
- About half of harmful sentences are missed. Absence of a hazard must never be worded as "safe".
- I tried about 15 claim wordings and their combinations on the development half, which is a lot for 97 sentences. An earlier attempt at the test run was killed before it printed anything, so this is the only result I saw.
- The threshold was not changed after this run. The test half is now used: any new model, wording or threshold needs newly labelled sentences.

**Spot check on real use, not a second test.** I read 40 hazards picked at random from 600 complaints on the same ten vehicles, none of them in the labelled set. 38 were clearly about danger, one was a list of fault lights, and one had the wrong category (being shocked, filed under electric shock). The shock words were then narrowed to electric shock. That changes which sentences are read, not the model, claims or threshold. I did not rerun the test half.

**Speed and memory** (GTX 1650, with other jobs running):

| Input | Time |
|---|---|
| 3,000 vehicle complaints, 1,838 sentences to the model | 21 s in one run, 57 s in a busier one |
| 5,500 game reviews, seizure category only | 2 s |
| First load of the model | 28 s and 88 s |

Peak GPU memory was 260 MB. The model loads inside `model_lock`, and `Classifier.predict` takes the lock per batch, so a pasted-text check can run in between.

**End to end on 783 complaints for the 2022 Tesla Model 3**, with form flags and live recalls: crash `official` (240 reports), injury `official` (136), fire `repeated` (9), poisoning `repeated` (3).

**What the app should do**

1. Show hazard sentences as "reports to read", with the sentence itself, and never a bare count or a warning badge for `single`.
2. Say "SATURN's check misses about half of such reports and some it shows are not hazards" beside the panel.
3. Keep using the form flags for vehicles. They do not depend on the model.
4. Next improvement: a small classifier on sentence embeddings, trained on all 192 sentences and tested on a newly labelled set that includes ordinary consumer products, which this set lacks.

## Integration needed

**Tables**

```
hazards(id pk, review_id bigint fk reviews on delete cascade, category varchar(16), sentence text,
        score float, version varchar(32), unique(review_id, category))
official_records(id pk, subject_id fk subjects on delete cascade, authority varchar(16), record_id varchar(32),
        published date, title text, summary text, categories jsonb, url text, match varchar(16),
        component text null, unique(subject_id, authority, record_id))
subjects.safety_checked_at timestamptz null, safety_error text null, safety_unread int default 0
subjects.product_kind varchar(16)   -- "physical", "software" or "media"
```

`component` is not in the LLD's column list; the monthly series needs it. `product_kind` is separate from `subjects.kind` in the intake design (`reviews` or `complaints`). Steam is `software` and vehicles are `physical`. For pages and files the user should choose, because a wrong `software` hides every hazard except seizures.

**Pipeline**, a `safety` stage after `trust` (it reads tier and cluster):

```python
found = hazards.find(items, subject.product_kind)      # replace this subject's rows; version=hazards.VERSION
subject.safety_unread = hazards.unread(items)
with Fetcher() as fetcher:
    lookup = records.for_vehicle(fetcher, year, make, model)   # vehicles
    lookup = records.for_product(fetcher, subject.name, brand=None)   # other physical products
# software and media: no lookup
subject.safety_error, subject.safety_checked_at = lookup.error, now()
```

- On `lookup.error`, upsert what came back and keep the older `official_records`; delete nothing. Without an error, replace them.
- `for_product` takes the first word of the name as the brand. Pass `brand=` when the page gives one; "Magic Chef" needs it.
- A recall lookup failing must not fail the run.
- Vehicle items need `meta` keys `crash`, `fire` (booleans), `injuries`, `deaths` (numbers) and `components` (list of strings), and `language="english"`.

**Read side.** Levels and series are computed on request, so nothing goes stale:

```python
groups = support.levels(found, [Fact(r.id, r.author_hash, t.cluster, t.tier, r.written_at), ...], records)
series = timeline.component_series([(r.written_at, r.meta["components"]), ...], records)   # vehicles only
```

`levels` needs a `Fact` for every review that has a hazard.

**`GET /api/subjects/{id}/safety`**

```json
{
  "kind": "physical",
  "checked_at": "2026-12-12T10:00:00Z",
  "version": "hazard-1",
  "unread": 12,
  "hazards": [
    {"category": "fire", "level": "repeated", "review_ids": [4, 9, 31], "independent": 3,
     "counted": "reports", "span_days": 41, "record_ids": [], "possible_record_ids": ["23130"],
     "sentences": [{"review_id": 4, "sentence": "...", "score": 0.93}]}
  ],
  "records": [
    {"authority": "NHTSA", "record_id": "22V045000", "published": "2022-02-01", "title": "...",
     "summary": "...", "categories": ["injury"], "url": "...", "match": "exact", "component": "ELECTRICAL SYSTEM"}
  ],
  "records_error": null,
  "series": [
    {"component": "SEAT BELTS", "months": [{"month": "2022-01", "count": 2}],
     "recalls": [{"record_id": "22V798000", "published": "2022-10-21", "complaints_before": 5}], "undated": 0}
  ]
}
```

- `checked_at` null means not checked yet. `records_error` is ready to show and starts with "Could not check".
- Wording: "3 separate accounts report fire or burns". When `counted` is `reports`: "3 separate reports; this source does not identify accounts". `match: "possible"` is shown as "possible match" with the recall's title.
- `unread` is shown as "12 reviews are not in English and were not checked".
- Sentences are review text: render as text, and pass them through the agent shield before any AI reader.

## Known gaps

- English only. Other languages are counted in `unread`, never treated as safe.
- A CPSC match never makes a hazard `official`, because a name cannot prove the same model. It appears in `possible_record_ids`. The LLD only says "for the same product"; I chose the stricter reading.
- NHTSA answers HTTP 400 both for a misspelt model and for one with no recalls, so both read "Could not check", with that explanation.
- "Crash" is broad. Most vehicle recalls mention crash risk, so most crash reports on a recalled vehicle become `official` even when the fault differs.
- The monthly series has the same limit: 483 forward-collision complaints came before recall 24V153000, but that recall is about the pedestrian warning sound and most of the complaints I read are about sudden braking. Word it as "complaints about the same part", not "complaints about this fault".
- Seizures in games are effectively unmeasured. 5,500 reviews held only two candidates, one a joke and one the words "Epilepsy thing", and the app accepted neither.
- No ordinary consumer product is in the benchmark, so accuracy on those is unknown.
- NHTSA recall links (`nhtsa.gov/recalls?nhtsaId=`) answered 403 to my script, so I could not confirm they open in a browser.
- Undated reviews are shown but do not count towards `repeated`, so a file without dates never gets there.
- A genuine report whose text was copied by others stops counting, because the trust cluster does not say who wrote it first.

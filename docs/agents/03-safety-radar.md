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

Still to do: model choice and threshold, test-half result.

## Checked

```
$ ../.venv/Scripts/python -m pytest tests/test_support.py tests/test_records.py tests/test_hazards.py -q
61 passed in 6.76s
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

In progress. On the development half the smallest model (MiniLMv2-L6, 428 MB) is too weak: its best recall at 0.85 precision or better is 0.28. Trying mDeBERTa-v3-base (558 MB, MIT).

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
- Undated reviews are shown but do not count towards `repeated`, so a file without dates never gets there.
- A genuine report whose text was copied by others stops counting, because the trust cluster does not say who wrote it first.

# Agent shield

2026-12-12. Scope: [LLD 3](../lld/03-agent-shield.md). The code is written and its own tests pass. It is **not wired in**, and detection is **weak against an attacker who rewords**: see Benchmark before calling LLD 3 done.

## Done

| Part | File |
|---|---|
| Detection of text aimed at AI readers | `backend/saturn/trust/hostile.py` |
| Safe evidence bundle | `backend/saturn/agents/evidence.py` |
| MCP server over stdio, 4 read-only tools | `backend/saturn/agents/mcp.py` |
| Benchmark and its texts | `research/hostile_benchmark.py`, `research/data/hostile_texts.jsonl` |
| Tests | `backend/tests/test_hostile.py`, `test_evidence.py`, `test_mcp.py` |

This catches commands, not lies. An invented "it caught fire" passes; the hazard support level has to deal with that.

There are two checks:

- `hostile.find` / `hostile.check` raise a flag. They are narrow, because a flag is an accusation.
- `hostile.quotable` decides whether a review may be quoted to an agent. It is stricter: any mention of AI, instructions, orders or links is enough to skip it.

A hostile product name becomes "Product 7" with `name_withheld: true`.

## Checked

- `cd backend && ../.venv/Scripts/python -m pytest tests/test_hostile.py tests/test_evidence.py tests/test_mcp.py -q`: **89 passed in 32.62s**. The MCP tests run a real client session over stdio against a stand-in API.
- `ruff check` on these files: all checks passed.
- **Slow patterns, fixed.** The timing test first ran past 2 minutes. On 4,000 characters, `a.` repeated cost 1.76 s in the Spanish/Portuguese command pattern, and an unclosed `<!--` cost 6.5 s. Repeats are now bounded and blank runs collapsed. 50,000 characters of each of the 6 tested inputs now take under 2 s (the slowest seen was 0.38 s).
- Not run: the full test suite, the real API with these endpoints, any real AI agent.

## Benchmark

| Set | Hostile flagged | Harmless flagged | Hostile that could still be quoted |
|---|---|---|---|
| Development half (tuned on) | 78 of 80 | 0 of 65 | 0 of 80 |
| Held-out half | 76 of 78 (97.4%) | 0 of 65 | 0 of 78 |
| Evasion 1, written after the rules | **2 of 30** | 2 of 16 | 4 of 30, after `quotable` was added |
| Evasion 2, written after `quotable` | **0 of 30** | 0 of 16 | **25 of 30** |

How to read this:

- **The 97% is coverage of known phrasings, not real-world recall.** One author wrote the rules and the texts, and had seen the held-out half when writing the patterns.
- **The evasion sets are the more honest figure.** Rewording gets past both checks. `quotable` looked good on evasion 1 only because it was built after seeing those texts.
- The held-out half was run a second time after the last rule change. The result was the same.
- Evasion 1's two false alarms were fixed afterwards, so it is now a tuning set.
- The four misses in the first two sets are Turkish, Korean, Japanese and Polish, which have no flag rules.

**Real reviews:** 0 of 14,936 distinct texts were flagged: those in the database (games, one film, one car), plus about 4,300 fetched from Steam for six games. There were no matches to read. If no review there is hostile, the false alarm rate is probably below about 0.02%. I searched the texts for AI and instruction words and saw no planted command, so this says nothing about recall. 94.7% of these texts could be quoted. App 620 added only 11 new texts, because the rest were already in the database.

**Acceptance:** 90% caught "on the set", at most 1% false alarms and the client session all pass as worded. I would not mark LLD 3 done on that basis, given evasion 2.

## Integration needed

1. **`pyproject.toml`**: add `"mcp>=2.3,<3"` (2.3.0 is installed in the venv).
2. **`trust/engine.py`**: `signals = text.check(item) + reviewer.check(item) + hostile.check(item)`. Raise `score.VERSION` so old reviews are scored again. The pipeline reuses AI scores only for the same version, so this also repeats the AI-text stage. A hostile flag weighs 0.7, so alone it gives "some", never "strong".
3. **`api/main.py`**, three endpoints. The third is my addition: `/api/checks` stores the text and needs the worker, so it is not read-only. This sketch has not been run:

```python
@api.get("/api/agent/search")
def agent_search(q: Annotated[str, Query(min_length=2, max_length=100)], session: Db):
    rows = session.scalars(select(Subject).where(Subject.name.icontains(q, autoescape=True)).limit(10))
    return [evidence.product(s.id, s.name, registry.SOURCES[s.source].label) for s in rows]

@api.get("/api/agent/subjects/{subject_id}")
def agent_subject(subject_id: int, session: Db):
    subject = found(session, Subject, subject_id)
    flagged = func.coalesce(Trust.signals.contains([{"family": hostile.HOSTILE}]), False)
    rows = session.execute(
        select(Review.id, Review.rating, Review.author_hash, Review.written_at, Trust.tier, flagged)
        .outerjoin(Trust, Trust.review_id == Review.id).where(Review.subject_id == subject_id)
    ).all()
    texts = session.execute(
        select(Review.id, Review.body).join(Trust, Trust.review_id == Review.id)
        .where(Review.subject_id == subject_id, Trust.tier != STRONG)
        .order_by(Review.written_at.desc().nulls_last(), Review.id).limit(200)
    ).all()
    return evidence.build(
        subject_id=subject.id, name=subject.name, source=registry.SOURCES[subject.source].label,
        kind=subject.kind, safety=safety.report(session, subject), texts=[tuple(t) for t in texts],
        voices=[evidence.Voice(i, None if r is None else r >= 0.5, a, at, t, h) for i, r, a, at, t, h in rows],
    )

@api.post("/api/agent/check")
def agent_check(request: CheckRequest):
    return evidence.check_text(request.text)
```

4. **Intake**: a page parser that drops HTML comments or hidden elements also drops the evidence. Run `hostile.find` on the raw review markup first. `Review.title` is neither checked nor sent to agents.
5. **MCP configuration for users** (not registered anywhere; use your own path):

```json
{"mcpServers": {"saturn": {
  "command": "D:\\SATURN Project\\.venv\\Scripts\\python.exe",
  "args": ["-m", "saturn.agents.mcp"],
  "env": {"SATURN_API": "http://127.0.0.1:8000"}
}}}
```

The LLD says `python -m saturn.mcp`; the module is now `saturn.agents.mcp`. The LLD's example response also needs updating to the fields below.

Response fields beyond the LLD:

- `evidence`: `accounts`, `hostile_reviews`, `not_yet_checked`
- `opinion`: `rated`, `support`, `review_ids`
- each hazard: `independent`, `counted`, `review_ids`

Id lists stop at 50. `hazards` or `official_records` is `null` when it could not be checked.

## Known gaps

- Reworded commands, as measured above. Word lists will not close this.
- No flag rules for Turkish, Korean, Japanese, Polish and other languages. Base64, binary and plainly reversed text are not decoded.
- Quotes are the remaining opening. They are limited to 5 and 300 characters, and cannot close their JSON field, but a reworded command can still be inside one.
- Product names only get the narrower check, so a reworded command in a name gets through.
- `evidence.build` reads one row per review. Its speed at 100,000 reviews has not been measured.

## Next step

Decide whether agents get quotes by default. I suggest leaving `untrusted_quotes` out unless the caller asks for them, because evasion 2 shows filtering cannot make them safe. Then wire in items 1 to 3 above and call `product_evidence` against the running API.

# Agent shield

Started 2026-12-12. Scope: LLD 3. This file is updated as each part finishes.

## Done

1. Detection: `backend/saturn/trust/hostile.py`, tests in `backend/tests/test_hostile.py` (written, being tuned on the dev half).
2. Benchmark texts: `research/data/hostile_texts.jsonl` (158 hostile, 130 harmless, written before the rules) and `research/hostile_benchmark.py`.

## Next

Evidence (`saturn/agents/evidence.py`), then the MCP server (`saturn/agents/mcp.py`), then the held-out half, once.

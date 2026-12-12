# High-level design

SATURN is an evidence layer for public opinion. It collects what people say about a product, works out which parts can be trusted, finds danger and change early, and hands the result to people and to AI agents with the evidence attached.

Why these capabilities: [research/01-why-now.md](research/01-why-now.md). Where data comes from: [research/02-sources.md](research/02-sources.md).

## Principles

1. **Evidence, not verdicts.** Every figure opens the reviews behind it. SATURN never says a review *is* fake or a product *is* dangerous.
2. **Corroboration before escalation.** One account, one odd trait or one claim never triggers the highest level of anything.
3. **Review text is hostile input.** It is data to people, to the database and above all to AI readers. It never becomes an instruction.
4. **Measure before claiming.** Every detector has a test that reports what it misses and whom it wrongly flags.
5. **Accounts, not people.** Reviewer ids are hashed. No name lookup, no matching across sites.

## System

```
 People                 AI agents              Browser extension
   |                        |                        |
 React site            MCP server               captured page
   |                        |                        |
   +-----------+------------+------------------------+
               v
        API (FastAPI, stateless)
               |  enqueue, read
               v
        PostgreSQL  <---------------------------+
        reviews, results, official records,     |
        job queue                               |
               |                                |
               v                                |
        Workers (pull from the queue) ----------+
          collect -> score -> understand -> trust -> safety -> watch
               |
               v
        Review sites and official APIs
        (robots, rate limits, address safety)
```

## Stages of a run

| Stage | Reads | Writes |
|---|---|---|
| Collect | Source API, page, capture or file | `reviews`, `raw_pages` |
| Sentiment | Review text | `sentiments` |
| Understand | Sentences | `sentences`, `topics` |
| Trust | Text, accounts, timing, copies, AI text, hostile text | `trust`, `subjects.trust_summary` |
| Safety | Hazard sentences and official records | `hazards`, `official_records` |
| Watch | Results of this run and the last | `alerts` |

Each stage can be repeated on its own. Results carry the version of the model or rules that made them, so a better version re-scores old reviews without collecting again.

## Decisions

| Decision | Alternative | Reason |
|---|---|---|
| PostgreSQL for data and queue | Kafka, Redis, a graph database | One service to run. The co-review graph of a few hundred thousand edges fits in memory. Revisit past about 50 million reviews. |
| Small open models on a local 4 GB GPU | A hosted LLM for every review | Free per review, private, repeatable. An LLM reading hostile reviews is also the attack surface described in the research. |
| One sentence-embedding model shared by topics, search and reworded-copy detection | A model for each | One download and one pass over the text. |
| Rules and statistics for trust | An end-to-end classifier | We have no labelled fraud data, and every flag must be explainable. |
| Official records shown beside reviews, never merged into the score | One blended number | They answer different questions, and a blend cannot be traced. |

## Trust boundaries

| Input | Threat | Control |
|---|---|---|
| Pasted URL | Reaching internal systems | Public addresses only, checked for each redirect and pinned to the address that was checked |
| Captured page | Oversized or hostile HTML, the sender's own account details | Size limit; parsed, never rendered; only extracted reviews are stored |
| Review text shown to people | Script injection | Rendered as text |
| Review text sent to agents | Planted commands, planted hazards | [Agent shield](lld/03-agent-shield.md) |
| API from other sites | A page the user visits driving their local SATURN | JSON content type required, no open cross-origin access, capture needs a token |

## Scale

| Load | What happens |
|---|---|
| More products | Add workers. They share nothing but the queue. |
| More readers | Add API processes. They hold no state. |
| Millions of reviews | Partition `reviews` by subject, and store daily totals instead of computing them per request. |

Target: with 100,000 reviews on one product, the overview answers in under 300 ms at the 95th percentile. Not yet measured.

## Build order

| # | Design | Status |
|---|---|---|
| 0 | Hardening from the independent review | Building |
| 1 | [Intake](lld/01-intake.md) | Planned |
| 2 | [Safety radar](lld/02-safety-radar.md) | Planned |
| 3 | [Agent shield](lld/03-agent-shield.md) | Planned |
| 4 | [Red-team lab](lld/04-red-team-lab.md) | Planned |
| 5 | [Understanding](lld/05-understanding.md) | Planned |
| 6 | [Campaigns, case files, watches](lld/06-campaigns-cases-watches.md) | Planned |

A design is marked done only when its acceptance test has been run and the result is written in its file.

# Campaigns and reworded copies

2026-12-17. Scope: the "Campaigns" section of [LLD 6](../lld/06-campaigns-cases-watches.md), plus reworded copies within one product.

## Where this stopped

All three parts are built, tested and measured (2026-12-17). Nothing is wired in; see "Integration needed". `ruff check .` passes in `backend/`; `ruff format --check .` flags only `migrations/versions/0004_understanding.py`, which is not mine. `test_reworded.py`, `test_campaigns.py`, `test_redteam.py` and `test_trust.py`: 63 passed. I did not rerun the full suite after the last changes; the main session reported 555 passed at commit 0feb0e7.

**Headline: the reworded check does not solve reworded campaigns.** On the hand-written set it caught 0 of 40 reviews. See part 2.

## Done

| Part | File |
|---|---|
| Reworded copies within one product | `backend/saturn/trust/reworded.py`, tests in `backend/tests/test_reworded.py` |
| Threshold study on real reviews | `research/reworded_threshold.py`, output in `docs/lab/reworded_threshold.txt` |
| Vector cache for research scripts | `research/vectors.py` (cache in `var/research/review_vectors.npz`) |
| Independent reworded campaigns, written before any detector existed | `research/data/reworded_campaigns.jsonl` |
| Lab with the reworded check | `redteam.assess(items, covered, embed)`, `embed=` on `attack`/`grid`; `research/lab.py --reworded`; output `docs/lab/reworded.txt`, `reworded.json` |
| Hand-written campaign benchmark | `research/reworded_benchmark.py`, output `docs/lab/reworded_independent.txt` |
| Campaigns across products | `backend/saturn/trust/campaigns.py`, `NETWORK` in `signals.py`, tests in `backend/tests/test_campaigns.py` |
| Campaigns study (made-up worlds and the real database) | `research/campaigns_study.py`, output `docs/lab/campaigns.txt` |

### Reworded copies

`reworded.find(items, vectors)` returns groups and, per member review, `(group number, signal)`, in the same shape as `copies.find`. A pair links when both reviews are by named, different accounts, both have 15 words or more (75 characters; long enough text counts for Chinese and Japanese, as in `copies.py`), neither is staff-typed or a ticked-box form, and their whole-review vectors are at least 0.92 apart. Linked reviews are joined with union-find, as `copies.py` does.

**Threshold: 0.92, chosen on real reviews before any attack was measured.** 10,968 Steam reviews of five games; 3,341 are long enough; 1.6 million pairs by different accounts within the same game.

| Threshold | Honest reviews pulled into a group (not already verbatim copies) | Largest honest group |
|---|---|---|
| 0.85 | 225 (6.7% of long reviews) | 73 accounts |
| 0.88 | 48 (1.4%) | 20 |
| 0.90 (the LLD's value) | 22 (0.66%) | 10 |
| 0.91 | 11 (0.33%) | 5 |
| **0.92** | **4 (0.12% of long reviews, 0.04% of all)** | **2** |
| 0.93 | 2 (0.06%) | 2 |

I read the closest 50 pairs. All are by real-looking accounts (hundreds to 100,000 minutes played, many with dozens of reviews). They are:

- Long generic praise of No Man's Sky during the autumn sale, often in different languages (Portuguese, Spanish, Russian, English), several with AI-style headings. These reach 0.928. At 0.90 ten of them form one group, at 0.91 five. They are honest and must not be grouped, which is why 0.90 is too low.
- The same joke told in Spanish and English by two Helldivers 2 players with 375 and 490 hours ("Arrowhead accidentally made a really fun game, and have spent nearly three years fixing that mistake"), 0.975. A real reworded copy, and innocent.
- A Chinese slogan repeated and extended by a second Helldivers 2 player, 0.909. Also a real copy that the verbatim check misses; 0.92 misses it too.
- One verbatim pair in Portal 2 (0.982) that `copies.py` already finds.

With the module as built, on these honest reviews: 3 groups of 2 accounts. 4 reviews move from clear to "some" (the No Man's Sky pair and the joke pair); none becomes strong, because none has a second solid kind of evidence.

**Signal: `reworded`, family `copied`, weight 0.45, at any group size.** Wording: "Reviews by N different accounts make the same points in other words. A shared joke or a common opinion can do this too."

- Same family as verbatim copies, because both checks fire on the same evidence. `score.combine` counts only the strongest signal of a family, so a verbatim copy that is also caught here is not counted twice.
- Never strong alone. TRUST.md allows one kind of evidence to be strong only for "the same text from three or more accounts". Meaning-level closeness is weaker: honest players retell jokes in translation (0.975), honest praise reached 0.928, and five honest accounts already form a group at 0.91. A group of three is only 0.01 of threshold away from happening by chance on these five games, and with more products it will happen. So 0.45 alone gives "some" (risk 45); with a second solid family it becomes strong: barely used before praising (0.3) gives 62, rapid posting (0.45) or the cross-product `network` signal (0.45) gives 70. A link (0.25) gives 59 and stays "some", the same as two-account verbatim copies.
- Accounts without names are left out, as are staff-typed reports: nothing says different people wrote them.

Tests: `test_reworded.py`, 15 tests with fixed vectors, no model. A mutation check (dropping the different-account rule; weight 0.6) makes the expected tests fail.

## Part 2: measured against attacks

### Red-team lab (attacks we generated ourselves)

`research/lab.py --reworded 1 6`, output in `docs/lab/reworded.txt` and `docs/lab/reworded.json` (engine `trust-3`). Each attack is shown without and with the reworded check. The threshold was fixed before this ran.

| Reworded attack | Portal 2 some+ | Portal 2 strong | Helldivers 2 some+ | Helldivers 2 strong |
|---|---|---|---|---|
| Without the check (range over 12 cells) | 0-58% | 0-6% | 20-100% | 0-90% |
| With it | 0-72% | 0-6% | 27-100% | 0-92% |

- Gains are small: at most +20 points in "some+" (Portal 2, burst, throwaway, 1%: 40% to 60%, which is 2 more of 10 reviews; at 20% size, +14), at most +8 in "strong" (Helldivers 2, drip, throwaway, 5%: 55% to 63%).
- "Strong" stays at 0-6% on Portal 2, because Portal 2 is 97.7% positive, so the campaign is negative and nothing else about its accounts counts as solid evidence. On Helldivers 2 (46.5% positive) the campaign praises, and praise after a few minutes of play is a second kind of evidence, which is where its high "strong" comes from, with or without this check.
- Why so small: 44% of the generator's reworded texts are under 15 words and are never compared. The rest share whole sentences, which is how they reach 0.92.
- Copied and template attacks: unchanged at 100% strong. Harm to real reviews: unchanged (0 to 0.10%, from the existing checks).
- Background with the check: Portal 2 0.91% "some", 0% strong; Helldivers 2 0.50% "some", 0% strong.

### Hand-written campaigns (not tuned on)

`research/data/reworded_campaigns.jsonl`: 5 campaigns of 8 reviews (2 negative Helldivers 2 including one in six languages, 1 negative Portal 2, 1 praise each), written on 2026-12-17 before the check existed. 37 of 40 are long enough. Run: `research/reworded_benchmark.py`, output `docs/lab/reworded_independent.txt`.

**Result: 0 of 40 grouped, with fresh or aged accounts; "some+" and "strong" unchanged (16 and 0 of the 80 planted reviews across both account types, all from the existing account checks). No real review was pulled in.**

The reason, measured after the run: reviews written from one brief are only this similar to each other:

| Campaign | Lowest | Median | Highest pair |
|---|---|---|---|
| hd2-patch | 0.449 | 0.658 | 0.734 |
| portal2-overrated | 0.382 | 0.616 | 0.757 |
| hd2-praise | 0.443 | 0.634 | 0.806 |
| portal2-deck | 0.417 | 0.691 | 0.825 |
| hd2-anticheat (6 languages) | 0.633 | 0.776 | 0.883 |

Honest long praise of one game reaches 0.928. So with this model, **whole-review similarity cannot separate a reworded script from honest reviews that agree**: the campaigns sit inside the honest range, not above it. No threshold fixes that; at 0.85, where the most similar campaign pairs would start to link, 6.7% of honest long reviews are already grouped. The lab's attack looked caught only because its generator reuses whole sentences. What the check does catch is near-translation and close paraphrase (the Spanish/English joke at 0.975).

The idea in the next step below is untested.

## Part 3: campaigns across products

`backend/saturn/trust/campaigns.py`, tests in `backend/tests/test_campaigns.py` (10 tests, about 7 s).

- `find(posts, copies=None, seed=0) -> (campaigns, {review_id: (number, signal)})`. `posts` are `Post(review_id, author, product, written_at)` across every collected product. `copies` maps a review id to a key shared by copies of the same product's review (verbatim cluster or reworded group).
- Pair weight, as the LLD: for pairs of named accounts sharing 2 or more products, each shared product adds `1 / log(2 + its reviewers)` when the two posted it within 48 hours of each other, or their reviews of it are copies.
- Bar: account names are shuffled across reviews (each account keeps its number of reviews; each review keeps its product, date and wording). The 99.9th percentile of pair weights over at least 5 shuffles and 20,000 shuffled pairs (at most 1,000 shuffles). Real pairs must be above it.
- Groups: accounts linked to at least two others (repeatedly dropping accounts with one link, which removes the chains and stars that chance makes), then connected groups of 4 or more.
- Signal `ring`, family `network` (new constant in `signals.py`), weight 0.45, only on the reviews that link the group (a member's unrelated review is not flagged). Alone it gives "some"; with reworded or verbatim copies, or rapid posting, it is strong. The detail says how many of the group's products this account shared, because a bystander may share only 2 of them.
- Mutation check: no bar, no 2-link pruning, or no 48-hour limit each make the tests fail.

Bystander: in 1 of the first 11 test worlds, a random account that reviewed 2 of the ring's 5 products within the ring's two-day windows joined the ring (9 accounts). By the LLD's rule it belongs, and it links to every member, so community detection would not separate it either. The test allows one outsider. The study below counts how often.

### Measured (`research/campaigns_study.py`, output `docs/lab/campaigns.txt`)

Made-up worlds: 2,000 accounts, 50 products, 90 days. These worlds were not used to set anything; the bar comes from each world's own shuffles.

| Case (100 worlds each) | Ring found whole | Outsiders pulled in | Other groups |
|---|---|---|---|
| No ring, 200 worlds | | | **0** |
| 8 accounts, 5 mid-popular products | 100 | 1 | 0 |
| 8 accounts, the 5 most popular products | 100 | 1 | 0 |
| 4 accounts, 5 products | 100 | 4 | 0 |
| 8 accounts, 3 products | 100 | 3 | 0 |
| 8 accounts, 2 products | 100 | 0 | 0 |
| 8 accounts, 5 products, each spread over 5 days | 92 | 7 | 0 |

This world is easier than real life: real rings use aged accounts, skip products, and spread wider than 48 hours. The last row shows the 48-hour window starting to fail.

**Real database:** 11,022 named reviews, 10,987 accounts. Only 34 accounts reviewed 2 or more of the collected products, giving 117 pairs that share 2 products (none share 3). Bar from shuffled data: 0.270. **Groups found: 0. No pair is above the bar.** The 18 closest pairs sit exactly on it (two popular games, both posted within 48 hours), and the shuffles reach that weight too, so it is not unusual. I read the closest: accounts 7af9d049 and 7bc2e453 reviewed Portal 2 and Stardew Valley within an hour of each other on 2026-12-11. One wrote short jokes in Russian, the other two lines in Vietnamese ("waiting for updates", "I love Valve"), with 98 and 131 hours in Stardew Valley and 28 and 17 reviews. Many of the 34 accounts posted their two reviews in one sitting during the autumn sale, which is why their gaps match across both games. I see nothing coordinated. With 5 products, this data can hardly show a ring at all; the check becomes useful only when many products are collected.

## Known gaps

- **Reworded campaigns are still mostly missed** (part 2). Whole-review similarity is the wrong tool with this model.
- Reworded copies under 15 words are never compared, which is 44% of the lab generator's texts.
- A likely real pair is missed: two Russian Helldivers 2 reviews posted 4 minutes apart (review ids 11799 and 11801, adjacent), by accounts with 29 and 220 hours played, open with the same sentence and continue differently. Similarity 0.876; the verbatim check misses it too.
- The threshold was chosen on 5 games. On more products, honest pairs above 0.92 will appear; they get "some", not "strong".
- Campaigns: `_pairs` multiplies the account-product matrix, which grows with the square of a product's multi-product reviewers. Fine at this database's size; at hundreds of thousands of reviewers per product it needs blocking.
- Campaigns see only collected products and named accounts. Unnamed sources (vehicle complaints, some files) are left out.

## Integration needed

I did not edit `engine.py`, `pipeline.py`, `models.py`, the API or the frontend.

1. **Review vectors.** Store one whole-review vector per review so a run embeds only new reviews, for example `review_vectors(review_id pk fk reviews cascade, model text, vector bytea)` using `saturn.understand.embed.pack`/`unpack` (768 bytes a review). In `assess_trust`, before `engine.assess`: embed missing bodies with `embed_reviews(bodies, batch_size=32)` (it holds `model_lock`), then pass `vectors` aligned with `items`.
2. **`engine.assess(items, history=None, ai_scores=None, covered=None, vectors=None, network=None)`**:
   ```python
   groups, rewritten = reworded.find(items, vectors) if vectors is not None else ([], {})
   ...
   if item.id in copied:
       cluster, signal = copied[item.id]
       signals.append(signal)
   elif item.id in rewritten:
       signals.append(rewritten[item.id][1])
   if network and item.id in network:
       signals.append(network[item.id][1])
   ...
   summary["reworded"] = [g.as_dict() for g in groups[:50]]
   ```
   `saturn.trust.redteam.assess` does exactly the reworded part today; once the engine takes `vectors`, `redteam.assess` can pass them through instead.
3. **Campaigns, once per run, across the database.** Query every review with an `author_hash`: `Post(id, author_hash, subject_id, written_at)`. Build `copies` from stored results: `(subject_id, "copied", Trust.cluster)` for verbatim clusters and `(subject_id, "reworded", number)` from the stored reworded groups (so the summary must keep every group, or store the group number per review). Call `campaigns.find(posts, copies)`, keep the entries for this subject's reviews, pass them as `network`, and add `summary["campaigns"] = [c.as_dict() for c in found if any(r in this subject's ids for r in c.reviews)]`. A group shown on a page must say it only sees collected products; the signal text already does.
4. **Themes:** `themes.usable(tier, cluster)` should also leave out reviews in a reworded group, or a campaign that is caught could still form a theme.
5. **Version:** raise `score.VERSION` to `trust-4` (I did not change it). The pipeline then also redoes the AI-text stage for every review.
6. No new package: `campaigns.py` uses scipy, already installed with scikit-learn.

## Next step

Compare claims, not whole reviews: split each review into sentences (`understand.sentences.split`, vectors already computed for themes) and link two reviews when several of their sentences match closely. In the hand-written campaigns, sentences like "the devs nerf every weapon people like" recur in different words, while honest praise shares the general topic more than specific sentences. Untested; measure on the same honest data first, then on `reworded_campaigns.jsonl` only once, since it has now been looked at.

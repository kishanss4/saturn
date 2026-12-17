# Campaigns and reworded copies

2026-12-17. Scope: the "Campaigns" section of [LLD 6](../lld/06-campaigns-cases-watches.md), plus reworded copies within one product.

## Where this stopped

Part 1 (reworded copies within one product) is built and tested. Next: part 2, the lab run with the detector on Portal 2 and Helldivers 2, then the independent campaign set, then part 3 (campaigns across products).

## Done

| Part | File |
|---|---|
| Reworded copies within one product | `backend/saturn/trust/reworded.py`, tests in `backend/tests/test_reworded.py` |
| Threshold study on real reviews | `research/reworded_threshold.py`, output in `docs/lab/reworded_threshold.txt` |
| Vector cache for research scripts | `research/vectors.py` (cache in `var/research/review_vectors.npz`) |
| Independent reworded campaigns, written before any detector existed | `research/data/reworded_campaigns.jsonl` |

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

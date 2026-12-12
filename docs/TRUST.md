# Trust engine: design and ideas

## The problem in 2026

Writing a believable fake review used to cost a few dollars and a person. Now it costs almost nothing and takes seconds. Three things follow:

1. **The text alone no longer gives a fake away.** A detector trained on older generated reviews catches only about 4% of those written by a modern model ([dataset authors' test](https://huggingface.co/datasets/Flowerly/modern-fake-reviews)).
2. **AI text is not the same as a fake.** Many honest people use AI to translate or tidy their writing. A 2026 study found that every detector it tested flagged some of those people ([arXiv 2603.20450](https://arxiv.org/html/2603.20450v1)).
3. **It is now a legal risk.** The US rule on fake reviews took effect in October 2024, with penalties of up to $53,088 per violation, and the first public warning letters went out in December 2025 ([summary](https://www.beneschlaw.com/insight/five-stars-zero-tolerance-ftc-turns-up-enforcement-under-consumer-review-rule/)).

So the useful question is not "was this written by AI?" but **"is this an independent, first-hand opinion?"** A campaign can fake the words cheaply. It is much harder to fake the accounts, the usage history, the timing and the independence of hundreds of reviews all at once. That is where SATURN looks.

## Principles

- **Evidence, not verdicts.** Each flag says what was noticed, in words the reader can check. SATURN never says "this review is fake".
- **No single weak sign is enough.** "Strong signals" needs two independent kinds of evidence, or the same text from three or more accounts.
- **AI text never convicts.** It cannot make a case strong, or count as one of the two kinds.
- **Say what could not be checked.** Short and non-English text is reported as unchecked, not as clean.
- **Check the account, not the person.** See below.

## What "background check" means here

SATURN looks at the reviewer's public activity on the same platform: how much they used the product, whether they got it free, how many reviews they have written, how fast they post, and what else the same account reviewed among collected products.

It does not find out who someone is. Account names are replaced by a one-way code before anything is saved, there is no name lookup, and no matching of people across websites. Identifying people would expose honest reviewers to retaliation from sellers, would create legal duties under privacy law, and adds little: a fake account has no real identity to find.

## Built now

| Evidence | What it catches | Can it be innocent? |
|---|---|---|
| Text | Adverts, codes, contact details, links, symbol art, padding | Links sometimes |
| Copied | Near-identical text from different accounts, grouped into clusters | Shared jokes and memes |
| Reviewer | Barely used the product, received it free, only review, several reviews within minutes | Often, so these count for little |
| Timing | Days with far more reviews than usual, and whether opinion shifted that day | Yes: sales, updates, news |
| Rating | The score and the words disagree | Yes: sarcasm |
| Machine | Wording resembles generated text | Yes: see above |

The product page shows the score with and without strongly flagged reviews, so a reader can see whether the flags change the answer.

## Ideas, in the order I would build them

### Next

1. **Reviewer rings.** Link accounts that repeatedly review the same products within days of each other. This is the strongest known sign of paid groups, and it gets better with every product collected.
2. **Meaning-level copies.** Compare meaning instead of wording, to catch one script reworded by AI a hundred times.
3. **Specificity.** Real owners mention concrete details: a level, a part, a fault, a date. Measure how much a review says that could only come from use.
4. **Feedback loop.** Let a user mark a flag right or wrong, and use those marks to set the weights by data instead of by judgement.

### Then

5. **Cross-platform disagreement.** A product loved on one site and disliked on another deserves a closer look.
6. **Timeline of events.** Put sales, patches and news on the chart, so a surge can be explained and not only noticed.
7. **Suppression check.** Watch for reviews that disappear. Deleting bad reviews misleads people as much as adding good ones.
8. **Product switching.** Old reviews that describe a different item, a trick used to inherit a good score.
9. **Evidence file.** Export a cluster with dates and reasons, for a platform report or a legal team.

### Big picture

10. **Red-team lab.** Generate fake campaigns on purpose, in private, and measure which ones the engine misses. This keeps it honest as AI improves.
11. **Open trust API and browser extension.** Show the adjusted score and the reasons on the page where people shop.
12. **Proof of purchase.** In the long run, detection loses ground and proof gains it. A signed "this account bought and used this" beats any guess about wording. SATURN could be the place that reads such proofs.

### Who would use it

| Who | What they want |
|---|---|
| Shoppers | "Can I trust this 4.6?" |
| Brands and game studios | What real users complain about, and whether they are being attacked |
| Marketplaces | A ranked queue for human moderators |
| Journalists and researchers | Evidence of coordinated campaigns |

## Known limits

- The weights are set by judgement. There is no public labelled set of real Steam fakes, so the overall error rate is **unknown**. Idea 4 fixes this.
- A careful campaign with aged accounts, real playtime, varied text and slow posting would mostly pass today.
- Copied text needs at least 8 words. "Great game" from 500 people is normal.

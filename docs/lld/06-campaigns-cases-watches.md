# LLD 6: Campaigns, case files and watches

## Campaigns

Find groups of accounts that act together across products, which is the pattern hardest to fake.

```
for each pair of accounts sharing 2 or more products:
    weight = sum over shared products of 1 / log(2 + reviewers of that product)
    add if they posted within 48 hours of each other, or with reworded copies
drop pairs below the weight seen in shuffled data (99.9th percentile)
groups = communities of 4 or more accounts
```

- Two fans of popular games share products by chance, so popular products add little weight and the shuffled data sets the bar.
- A group is shown with its products, dates and shared wording. It adds a signal of family `network`, weight 0.45, so it needs a second kind of evidence to become strong.
- It only sees products SATURN has collected, and the page says so.

Reworded copies use the sentence vectors from LLD 5: whole-review similarity of 0.9 or more, 15 words or more, different accounts.

## Case files

A report that another person can check without trusting SATURN.

- Summary, findings, method and version, limits, and a table of every review used.
- A manifest of SHA-256 hashes of the stored source pages and reviews, so later edits show.
- A section listing practices that regulators name (undisclosed incentives, insider reviews, suppressed negatives, misleading averages), each marked "pattern seen", "not seen" or "cannot be checked from outside". It states that this is not legal advice and not a finding of wrongdoing.
- Formats: printable page, and JSON.

## Watches

- `watches(subject_id, every_hours, next_run_at)`. A minute task queues runs that are due, at most once a day per product by default.
- After a run, compare with the last and raise an alert for: a new change point, a new surge, a hazard whose support level rose, a new official record.
- `alerts(subject_id, kind, detail, review_ids, created_at, read_at)`, unique per cause so a repeat run does not repeat it.

## Tests

- Campaign: a planted ring of 8 accounts on 5 products is found among 2,000 random accounts; 20 random sets with no ring give at most one group.
- Case file: changing one stored review makes verification fail.
- Watch: a simulated drop raises one alert, and running again raises none.

**Accepted when** those tests pass and one real case file has been read from start to end.

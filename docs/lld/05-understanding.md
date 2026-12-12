# LLD 5: Understanding

Say what people talk about, how they feel about each theme, what changed and when, and answer questions from the reviews.

## Pipeline

1. Split reviews into sentences, up to 12 per review, so one very long review cannot dominate.
2. Score each sentence with the sentiment model already loaded.
3. Embed each sentence with `paraphrase-multilingual-MiniLM-L12-v2` (384 numbers, 50+ languages, so a Hindi and an English complaint about the battery land together).
4. Group sentences into themes. Name each from the words that set it apart from the others, and show three real sentences.

Copied and strongly flagged reviews are left out of themes, so a campaign cannot create one.

## Themes

- Cluster with k-means over normalised vectors, choosing the count from 6 to 24 by silhouette on a sample.
- A theme counts **accounts**, not sentences.
- Themes with fewer than 8 accounts are folded into "other".

## Change points

- Series: daily positive share and the share of reviews that mention each theme.
- Find the split that best separates before from after, then test it by shuffling the days 500 times. Keep it when p < 0.01 and the change is at least 10 points. Repeat inside each part, at most 4 changes.
- For each change, list the themes whose share moved most. The site says "at the same time as", not "because of".

## The score

Shown with a 95% Wilson range. Two versions: all assessed reviews, and leaving out strongly flagged ones, both over the same set. Below 30 reviews the site says the sample is too small.

## Ask the reviews

- Embed the question, take the closest sentences from different accounts, and show them with counts and links.
- No generated answer in this version. It cannot invent anything, and hostile text has nothing to steer. Below a similarity limit it answers "The collected reviews do not cover this."

## Data

`sentences(review_id, position, text, sentiment, theme_id, vector)` with the vector as half-precision bytes; `themes(subject_id, name, words[], accounts, sentiment)`.

## Tests

- Synthetic: three planted subjects in two languages come back as three themes; a planted 30-point drop is dated within 3 days; noise gives no change.
- Real: read the themes of two products and record any that make no sense.

**Accepted when** the synthetic tests pass and a 5,000-review product finishes this stage within 3 minutes on the GTX 1650.

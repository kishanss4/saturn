# LLD 2: Safety radar

Find reports of physical harm in reviews, show how well supported each one is, and place official recalls beside them.

## The problem to avoid

A naive version is a weapon. One invented "it caught fire" review would brand a rival's product as dangerous ([2611.04393](https://arxiv.org/abs/2611.04393)). Ignoring lone reports is also wrong, because a real first warning looks the same. So nothing is hidden, and nothing is escalated without support.

## Finding hazards

1. **Candidates.** Split reviews into sentences. Keep those with a hazard term: fire and burns, electric shock, injury, choking, poisoning and contamination, crash and loss of control, seizure. This step aims for recall and is cheap.
2. **Check.** A small entailment model scores "The product physically hurt someone or could hurt someone" for each candidate. This rejects "this game is fire" and "killed two hours".
3. **Store** the sentence, category and score in `hazards`.

Games and films cannot burn anyone, so software and media subjects only keep the seizure category.

Vehicle complaints already carry crash, fire and injury flags from the official form. Those are used directly.

## Support level

| Level | Rule |
|---|---|
| `single` | Anything below the next row |
| `repeated` | Three or more different accounts, none sharing copied text, none strongly flagged by trust, over at least 7 days |
| `official` | An official recall for the same product names the same hazard category |

Sources with no account ids, such as NHTSA, count distinct reports and say so.

An attacker can still manufacture `repeated` with three patient accounts. The rule raises the price, and the lab measures by how much.

## Official records

| Subject | Looked up in | Match |
|---|---|---|
| Vehicle | NHTSA recalls | Exact year, make and model |
| Other physical product | CPSC | Brand and at least one further distinctive word of the product name in the recall |

CPSC matches are labelled "possible match" with the recall's own title, because names alone cannot prove the same model. A failed lookup is shown as "could not check", never as "no recalls".

## Early-warning view

For each recall with a component, plot complaints about that component per month and mark the recall date. Report how many complaints came before it. This describes history. It does not predict a recall.

## Data

```
hazards(review_id, category, sentence, score, version)
official_records(subject_id, authority, record_id, published, title,
                 summary, categories[], url, match, unique(subject_id, authority, record_id))
subjects.safety_checked_at, safety_error
```

## API

`GET /api/subjects/{id}/safety` returns hazards grouped by category with support level and review ids, the records, and the monthly series.

## Tests

- Rules: every boundary in the support table.
- Model: at least 100 sentences with hazard words, harmful ones from NHTSA complaints and harmless ones from Steam reviews, hand-checked. Report precision and recall.
- Attack: one planted hazard stays `single`; a copied planted hazard stays `single`.

**Accepted when** precision is at least 0.85 on the sentence set, both attacks fail to escalate, and a real vehicle shows its recalls.

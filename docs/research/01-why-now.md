# Research: what a review platform needs to do in 2026

Researched 2026-12-12. Each claim is marked **[P]** if I read it at the primary source, **[A]** if I read only the paper's abstract, and **[S]** if it comes from secondary pages (law firms, vendors, search summaries) and should be checked before anyone relies on it.

## What changed

**1. The best-known checker is gone.** Mozilla shut Fakespot down on 1 July 2025, and ReviewMeta is reported offline or erroring in late 2026 [S]. The replacements reported in comparison articles mostly cover Amazon only and return a grade with little evidence behind it [S].

**2. Fake reviews became an enforcement matter.**

| Where | Status |
|---|---|
| UK | On 27 March 2026 the CMA opened five investigations: Autotrader and Feefo (negative reviews not published), Dignity (staff-written reviews), Just Eat (inflated ratings) and Pasta Evangelists (discounts for five-star reviews). No conclusions had been reached when it was announced. [P] |
| US | The FTC's rule on consumer reviews, 16 CFR Part 465, has applied since 21 October 2024. Warning letters went to 10 companies in December 2025, citing penalties of up to $53,088 per violation. [S] |
| India | IS 19000:2022 covers collecting, moderating and publishing reviews. BIS published a certification scheme document for it in February 2026. I could not confirm that it has been made mandatory. [S] |

These cases are not only about invented reviews. They are about suppressed negatives, undisclosed incentives, insiders and misleading averages. A tool that only asks "is this text fake?" misses most of that.

**3. Reviews are now read by AI agents, and can be used to steer them.**

- *Voluntary Servitude* ([2611.04393](https://arxiv.org/abs/2611.04393)): one invented safety warning, written as an ordinary review, makes an agent reject the honest options. It worked 60.4% of the time, against 66.0% for planted commands, and injection detectors scored the text as harmless. Asking the agent for independent corroboration removed about 95% of the exposure, against an attacker who does not adapt. [P]
- The same paper notes the cost: a genuine warning from one person then also waits for corroboration, and an attacker could manufacture the corroboration. [P]
- *StakeBench* ([2606.13385](https://arxiv.org/abs/2606.13385)): across 3,168 attacked shopping runs, no harm objective was reliably resisted. [A]
- *Agent Data Injection* ([2607.05120](https://arxiv.org/abs/2607.05120)): disguising hostile data as trusted fields bypasses defences built for commands. [A]
- *ANTIDOTE* ([2611.40294](https://arxiv.org/abs/2611.40294)): volume of vague praise alone can move a ranking. Counting attribute-based claims instead of text limits it. [A]

**4. Reviews can warn of danger before a recall.** Bhat and Culotta ([1703.00518](https://arxiv.org/abs/1703.00518)) trained on US safety complaints and, for 45% of recalled products, found a review reporting a hazard before the recall date. [A] Today that evidence is spread over thousands of reviews that nobody reads together.

## What detection research says

- **Who reviews what is harder to fake than text.** Products that buy fake reviews share reviewers, so they cluster in the product-reviewer network, and clustering finds them without labels ([2410.17507](https://arxiv.org/abs/2410.17507)). [A]
- **Text plus behaviour beats either alone** on LLM-written spam ([2510.01801](https://arxiv.org/abs/2510.01801)). [A]
- **Reported scores do not transfer easily.** A survey of 211 studies points to differing label construction, data splits and evaluation protocols, and lists cross-domain transfer and interpretability as open problems ([2609.30292](https://arxiv.org/abs/2609.30292)). [A]
- **Evidence-first review works in production.** JARVIS gathers linked evidence before judging, and reports 75% less manual inspection time ([2602.12941](https://arxiv.org/abs/2602.12941)). [A]

## What SATURN should therefore be

Not another fake-review grader. An **evidence layer for public opinion**, with four kinds of reader:

| Reader | Their question | What exists today |
|---|---|---|
| Shopper | Can I trust this score, and is anything dangerous? | A star average |
| Brand or seller | What broke, when, and am I under attack? | Dashboards without integrity checks |
| Trust team or regulator | Is this organised, and can I show it? | Manual case building |
| AI agent | What can I safely act on? | Raw, hostile text |

Six capabilities follow. Each has a low-level design.

| Capability | Why it matters | Design |
|---|---|---|
| Collect from anywhere lawful | One-site tools died with their one site | [Intake](../lld/01-intake.md) |
| Safety radar | Warnings are buried, and can also be planted | [Safety radar](../lld/02-safety-radar.md) |
| Agent shield | Agents need facts and provenance, not raw text | [Agent shield](../lld/03-agent-shield.md) |
| Red-team lab | Claims of accuracy need measured proof | [Red-team lab](../lld/04-red-team-lab.md) |
| Understanding | Which themes drive opinion, and what changed | [Understanding](../lld/05-understanding.md) |
| Campaigns, case files, watches | Organised abuse spans products and time | [Campaigns](../lld/06-campaigns-cases-watches.md) |

## Considered and left out

| Idea | Why not now |
|---|---|
| Looking up the real person behind an account | Privacy harm, and wrong matches accuse innocent people. We check the account's behaviour only. |
| A single "fake: yes/no" answer | Nobody outside the platform can prove it. We show evidence and its strength. |
| Training our own graph neural network | It needs labelled fraud data we do not have. Unsupervised network evidence comes first. |
| Blockchain-stamped reviews | Proves a record was not altered, not that it was honest. File hashes give case files the same benefit. |
| Medicine side-effect reports as reviews | openFDA is open (CC0), but the reports are unverified and do not show cause. Presenting them beside opinions would mislead. |

## Sources

- [CMA: five businesses under investigation](https://www.gov.uk/government/news/fake-and-misleading-reviews-5-businesses-under-cma-investigation) and [guidance CMA208](https://www.gov.uk/government/publications/fake-reviews-cma208)
- [Benesch on FTC warning letters](https://www.beneschlaw.com/insight/five-stars-zero-tolerance-ftc-turns-up-enforcement-under-consumer-review-rule/); rule text: [16 CFR Part 465](https://www.ecfr.gov/current/title-16/part-465) (link not opened by me)
- [BIS scheme for IS 19000:2022](https://www.bis.gov.in/wp-content/uploads/2026/02/scheme-online-review-Feb-26.pdf) (seen through search only)
- [Fakespot alternatives compared](https://reviewz.ai/blog/fakespot-alternatives), a vendor's page

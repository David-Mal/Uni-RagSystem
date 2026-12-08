---
doc_id: syn03
title: "RPE and RIR"
topic_tags: ["rpe", "fatigue_load"]
citation_keys: ["greig2020"]
---

# RPE and RIR

> Draft: human citation verification and non-author review are pending; see SOURCES.md.

## Effort, reserve and comparable-load drift

Rating of Perceived Exertion describes perceived effort. Repetitions in Reserve
describes additional repetitions the lifter believes were possible.
On a resistance-training RIR-based RPE scale, higher ratings correspond to fewer
estimated repetitions remaining. Greig and colleagues describe this perceptual
relationship and its use in performance monitoring
[greig2020](SOURCES.md#greig2020). Do not mix this scale with another RPE scale
without an explicit mapping.

For its adjusted estimate, the project treats `10 - RPE` as reserve, per
[architecture plan section 5.7](../milestone2-architecture-and-plan.md).
This convention does not recover an unreported rating from load or repetitions.

Under [indicator specification, section 3](../indicator-spec.md), drift uses
working sets of one exercise within the analysis window, with positive weight
and recorded RPE. The reference load occurs in the most valid sets, grouping
weights after rounding to two decimals; ties select the heavier weight.
Comparability uses the inclusive rule `abs(w - ref) <= 0.05 * ref`.
One exercise on one date is a session; its point is mean RPE over comparable
sets. At least four comparable sessions are required. Least-squares slope is in
RPE units per week: above 0.1 is up, below -0.1 is down, otherwise flat. These
configured project rules are not universal fatigue boundaries.
An upward trend records harder perceived work; it informs the qualified
`fatigue_accumulation` hypothesis without identifying a unique cause.

Greig's framework distinguishes fatigue from other performance variation.
A changed rating does not identify one hidden mechanism. Keep
exercise identity, repetition counts and rating coverage visible when comparing
sessions. Missing ratings cannot be replaced by assumed effort, and changing the
task can weaken comparability even when the external load looks similar.

The separate [data-sufficiency gate, section 6](../indicator-spec.md) additionally
requires RPE on at least 50% of considered working sets and applies the session,
history, gap and exercise-matching checks to their specified analyses. Computing
drift and passing that gate are distinct requirements. No RPE prevents drift;
missing ratings follow the coverage and comparability checks. e1RM, weekly volume
and ordinary tonnage may remain available. Explain unavailable analyses
without asserting fatigue from sparse entries.

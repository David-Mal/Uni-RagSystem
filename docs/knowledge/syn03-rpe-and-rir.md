---
doc_id: syn03
title: "RPE and RIR"
topic_tags: ["rpe", "fatigue_load"]
citation_keys: ["greig2020"]
---

# RPE and RIR

> Draft: See [source checks](SOURCES.md#fi3-source-checks). Final document review and corpus approval are pending.

## Effort, reserve and comparable-load drift

Rating of Perceived Exertion describes perceived effort. Repetitions in Reserve
describes additional repetitions the lifter believes were possible.
On a resistance-training RIR-based RPE scale, higher ratings correspond to fewer
estimated repetitions remaining. Greig and colleagues describe this perceptual
relationship and its use in performance monitoring
[greig2020](SOURCES.md#greig2020). Do not mix this scale with another RPE scale
without an explicit mapping.

For the adjusted estimate, [section 2](../indicator-spec.md) treats `10 - RPE`
as reserve. This cannot recover an unreported rating.

For [comparable-load drift, section 3](../indicator-spec.md), use working
sets of one exercise with positive weight and RPE in `[1, 10]`. There is no
repetition limit. Group weights rounded to two decimals. The most frequent
group wins, with ties going to the heavier group. Its heaviest raw weight
is the reference. Compare raw weights using `abs(w - ref) <= 0.05 * ref`.
Average comparable-set RPE per exercise and date. Drift is the least-squares
slope of those means in RPE per week across at least four comparable sessions.
Too few valid e1RM sessions do not prevent drift calculation.

Greig distinguishes fatigue from other sources of performance variation.
Changes in the task or missing ratings can limit comparisons even at similar
weights. A change in RPE alone cannot identify its cause.

[Section 6](../indicator-spec.md) checks matched exercises and gaps first.
In the window, drift requires four sessions for at least one exercise
(check 4) and valid RPE on at least 50% of all considered working sets (5a).
Only if 5a passes does 5b check for at least one exercise with four
comparable-load sessions with valid RPE. Blocking drift can leave other
analyses available.

Under [section 8](../indicator-spec.md), rising drift supports
`fatigue_accumulation` when e1RM is flat or falling. With rising drift and
either rising e1RM or an e1RM error, evidence is weak. Only the focus
exercise gets `insufficient` for unavailable drift with flat or falling e1RM.
Flat or falling drift gives no fatigue label.

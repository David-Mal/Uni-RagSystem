---
doc_id: syn03
title: "RPE and RIR"
topic_tags: ["rpe", "fatigue_load"]
citation_keys: ["greig2020"]
---

# RPE and RIR

> Draft: Filip George Bumbar's author-reported verification (2026-11-30) is recorded in SOURCES.md; independent review and corpus approval remain pending.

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

Under [indicator specification, section 3](../indicator-spec.md), use working
sets of one exercise in the window, with positive weight and RPE in `[1, 10]`;
there is no repetition limit.
Group weights rounded to two decimals; the most frequent group wins, ties
favoring the heavier group. Its heaviest raw weight is the reference.
Compare raw weights with inclusive `abs(w - ref) <= 0.05 * ref`.
Session points are mean comparable-set RPE per exercise/date, with at least four
sessions. Least-squares slope in RPE/week: above 0.1 is up, below -0.1 down,
otherwise flat. Drift is assessed independently when e1RM has insufficient sessions.

Greig's framework distinguishes fatigue from other performance variation.
A changed rating does not identify one hidden mechanism. Keep
exercise identity, repetition counts and rating coverage visible when comparing
sessions. Missing ratings cannot be replaced by assumed effort, and changing the
task can weaken comparability even when the external load looks similar.

[D12, section 8](../indicator-spec.md) evaluates eligible exercises after
section 6. With drift up, `fatigue_accumulation` is `supported` when e1RM is
flat/down and `weak` when it rises or has an error. For the focus exercise only,
unavailable drift with flat/down e1RM is `insufficient`; flat/down drift asserts
no fatigue label. These are project evidence rules, not a unique cause.

Section 6 requires 50% RPE coverage and four comparable sessions for drift.
Missing ratings are not invented. For sufficiency, failed checks with other
analyses allowed give `partial` abstention; none allowed gives `full`.

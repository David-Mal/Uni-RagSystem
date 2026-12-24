---
doc_id: syn04
title: "Progressive overload and plateaus"
topic_tags: ["progression", "logging"]
citation_keys: ["plotkin2022"]
---

# Progressive overload and plateaus

> Draft: Filip George Bumbar's author-reported verification (2026-11-30) is recorded in SOURCES.md; independent review and corpus approval remain pending.

## Progression and interpreting stagnation

Progressive overload concerns an increasing training demand; increasing the
external load is one way to describe progression. Plotkin and colleagues
compared load progression with repetition progression at a fixed load in an
eight-week study of resistance-trained participants. Both approaches produced
adaptations, with uncertainty around differences between outcomes
[plotkin2022](SOURCES.md#plotkin2022). The study does not show that a particular
approach will resolve every plateau or that fixed load necessarily means fixed
training demand.

For log analysis, inspect what changed. Stable load with more repetitions differs
from stable load and repetitions. Lower reported effort at comparable work also
changes the record's interpretation. One variable is not a complete account of
performance.

The project evaluates `stagnant_load_progression` under
[indicator specification, section 8](../indicator-spec.md), per eligible
exercise after the sufficiency check. Flat e1RM trend with at least six sessions
is `supported`; flat trend with four or five sessions, or down trend, is `weak`.
For the focus exercise only, an e1RM error or blocked trend is `insufficient`;
an up trend gives no label. This rule adds no separate stable-load/repetition
test or plateau-duration threshold, and establishes no cause.

Evaluate the observed pattern only after the project's data-sufficiency check.
Missing sessions, changes in exercise identity and incomplete repetition or
effort records can limit what comparisons support. Keep these logging
limitations separate from the overload hypothesis rather than treating absent
records as evidence of absent training.

The [section 1-2 analysis window](../indicator-spec.md) is six weeks, days 0-41
relative to `as_of`. Epley trend uses `100 * slope / mean(session estimates)`,
percent per week: above 0.5 is up, below -0.5 down, otherwise flat, including
both bounds. Warmups and failed sets are excluded; four eligible sessions are
needed to assess trend. Section 8 uses those configured observations as a
hypothesis heuristic, not evidence that a specific programming choice caused
stagnation.

Describe the observed window and inputs, retain uncertainty, and abstain from
unsupported explanations. The cited experiment concerns group outcomes under
its own protocol, not a deterministic explanation for an individual's history.

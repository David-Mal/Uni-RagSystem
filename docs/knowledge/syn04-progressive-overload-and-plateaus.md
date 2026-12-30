---
doc_id: syn04
title: "Progressive overload and plateaus"
topic_tags: ["progression", "logging"]
citation_keys: ["plotkin2022"]
---

# Progressive overload and plateaus

> Draft: See [source checks](SOURCES.md#fi3-source-checks). Final document review and corpus approval are pending.

## Progression and interpreting stagnation

Progressive overload concerns an increasing training demand; increasing the
external load is one way to describe progression. Plotkin and colleagues
compared load progression with repetition progression at a fixed load in an
eight-week study of resistance-trained participants. Both approaches produced
adaptations, with uncertainty around differences between outcomes
[plotkin2022](SOURCES.md#plotkin2022). The study does not show that a particular
approach will resolve every plateau or that fixed load necessarily means fixed
training demand.

Progressive overload means increasing training demand. More repetitions at
the same weight can represent progression even when the load on the bar
stays flat. The project's `stagnant_load_progression` label instead describes
the trend in estimated strength across sessions. An unchanged weight alone
cannot establish stagnation.

[Section 2](../indicator-spec.md) uses each session's highest eligible Epley
estimate for the exercise. The trend measures the fitted weekly change as
a percentage of the mean estimate. Repetitions matter because they enter
the estimate alongside weight. A session without an eligible set contributes
no estimate. Entering zero for it would turn a gap into an apparent decline.

After [data sufficiency checks, sections 6 and 8](../indicator-spec.md),
a flat trend across at least six sessions supports the label. Four or five
flat sessions or a downward trend give weak evidence. An upward trend gives
no label. Only the focus exercise receives `insufficient` when its trend
is blocked or the estimate returns an error.

A change in exercise identity or incomplete repetition records can limit
comparisons. Lower reported effort at comparable work may also change how
a reader interprets the log. The project rule does not test effort or assign
a cause to the plateau. The experiment compared groups over eight weeks,
so its results cannot explain an individual training history.

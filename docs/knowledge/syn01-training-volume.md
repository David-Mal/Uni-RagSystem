---
doc_id: syn01
title: "Training volume"
topic_tags: ["volume", "logging"]
citation_keys: ["ralston2017"]
---

# Training volume

> Draft: Filip George Bumbar's author-reported verification (2026-11-30) is recorded in SOURCES.md; independent review and corpus approval remain pending.

## Weekly effective sets and dose response

Weekly set volume describes repeated training exposure over a week. Ralston and
colleagues' meta-analysis found that medium or high weekly set conditions
generally produced somewhat larger strength improvements than low-volume
conditions. The evidence involved male participants and a small collection of
studies with design differences. It supports a qualified dose-response
relationship, not an unlimited benefit from adding sets or an individual optimum
[ralston2017](SOURCES.md#ralston2017).

The project's effective-set count follows
[indicator specification, section 4](../indicator-spec.md). Working sets exclude
warmups and failed sets; exercise identity must resolve and pass any allowed-exercise
filter. RPE outside `[1, 10]` is missing; otherwise it must be at least 7.
Missing RPE counts with `no_rpe`; weight and reps are not required. Each set contributes 1.0 to primary muscles
and 0.5 to secondary muscles; primary wins if listed in both. These weights are
project conventions, not universal conversion factors.

The research counts sets per exercise, whereas the project reports weighted
sets per muscle. Those quantities must not be treated as interchangeable.
Weekly means divide by the number of weeks shown, default six, including empty
weeks. The separate 0.5-set trend band is not an insufficient-volume cutoff.

Under [D12 rules, section 8](../indicator-spec.md), assess
`insufficient_weekly_volume` only when `weekly_volume` is allowed by section 6,
and only for primary muscles of allowed exercises with an effective set.
With the default six-week view, a mean below 4 is `supported`; 4 to below 8 is
`weak`; at least 8 is not asserted. A mean below 8 with fewer than four shown
weeks containing any logged set is `insufficient`, replacing either positive
level. These configurable starting values in
[indicator configuration](../../configs/indicators.yaml) are project heuristics,
not research-derived universal minima.

Missing effort ratings remain missing. Interpret comparisons alongside exercise
mapping and logging coverage; cite research for group findings and the project
specification for its decisions. No count establishes the cause of an
individual's stalled performance.

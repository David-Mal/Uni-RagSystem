---
doc_id: syn01
title: "Training volume"
topic_tags: ["volume", "logging"]
citation_keys: ["ralston2017"]
---

# Training volume

> Draft: See [source checks](SOURCES.md#fi3-source-checks). Final document review and corpus approval are pending.

## Weekly effective sets and dose response

Weekly set volume describes repeated training exposure over a week. Ralston and
colleagues' meta-analysis found that medium or high weekly set conditions
generally produced somewhat larger strength improvements than low-volume
conditions. The evidence involved male participants and a small collection of
studies with design differences. It supports a qualified dose-response
relationship, not an unlimited benefit from adding sets or an individual optimum
[ralston2017](SOURCES.md#ralston2017).

The project counts effective sets under
[indicator specification, section 4](../indicator-spec.md). A working set must
map to an allowed exercise. Warmups and failed sets are excluded. A valid RPE
must be at least 7 for the set to count. Missing ratings, including values
outside `[1, 10]`, count with the `no_rpe` flag. Weight and reps are optional.
Each set contributes 1.0 to primary muscles and 0.5 to secondary muscles.
If a muscle appears in both lists, only the primary weight applies.

The research counts sets per exercise, whereas the project reports weighted
sets per muscle. Those quantities must not be treated as interchangeable.
Weekly means divide by the number of weeks shown, default six, including empty
weeks. The separate 0.5-set trend band is not an insufficient-volume cutoff.

The [section 8 volume rule](../indicator-spec.md) applies when section 6
allows weekly volume analysis. Only primary muscles of allowed exercises
with an effective set qualify. A low weekly mean can support
`insufficient_weekly_volume`, but too few logged weeks give `insufficient`
even when the mean is low. The [configured thresholds](../../configs/indicators.yaml)
define evidence levels for the project. The study does not establish a
minimum number of sets for an individual muscle.

Missing effort ratings remain missing. Interpret comparisons alongside exercise
mapping and logging coverage; cite research for group findings and the project
specification for its decisions. No count establishes the cause of an
individual's stalled performance.

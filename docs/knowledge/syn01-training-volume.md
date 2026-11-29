---
doc_id: syn01
title: "Training volume"
topic_tags: ["volume", "logging"]
citation_keys: ["ralston2017"]
---

# Training volume

> Draft: human citation verification and non-author review are pending; see SOURCES.md.

## Weekly effective sets and dose response

Weekly set volume describes repeated training exposure over a week. Ralston and
colleagues' meta-analysis found that medium or high weekly set conditions
generally produced somewhat larger strength improvements than low-volume
conditions. The evidence involved male participants and a small collection of
studies with design differences. It supports a qualified dose-response
relationship, not an unlimited benefit from adding sets or an individual optimum
[ralston2017](SOURCES.md#ralston2017).

The project's effective-set count is a separate operational definition in
[indicator specification, section 4](../indicator-spec.md). Working sets exclude
warmups and failed sets. Exercise identity must resolve to the exercise database
and pass the allowed-exercise filter when supplied. Recorded RPE must be at
least 7; missing RPE counts and raises `no_rpe`. Weight and repetitions are not
required for counting. Each effective set contributes 1.0 to primary muscles
and 0.5 to secondary muscles; a muscle listed in both counts as primary only.
These are project conventions, not validated universal conversion factors.

The research counts sets per exercise, whereas the project reports weighted
sets per muscle. Those quantities must not be treated as interchangeable.
Preserve the distinction between an observed weekly count, the eligibility rules
that produced it, and a configurable comparison band. The configured weekly
trend band is 0.5 weighted sets: last minus first is up above 0.5, down below
-0.5, otherwise flat, among weeks with sets and using D3's incomplete-week rule.
That change band does not define insufficient volume.

The threshold for `insufficient_weekly_volume` remains [TO VERIFY] with its
owners; no universal minimum is inferred. Missing effort ratings remain visible rather than becoming
invented ratings. Interpret weekly comparisons alongside consistent exercise
mapping and logging coverage. Cite the research for its group-level finding,
and cite the project configuration for any operational cutoff used in an
individual report.

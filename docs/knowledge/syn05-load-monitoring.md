---
doc_id: syn05
title: "Load monitoring"
topic_tags: ["load_monitoring", "fatigue_load"]
citation_keys: ["nobari2022", "zouhal2021"]
---

# Load monitoring

> Draft: Filip George Bumbar's author-reported verification (2026-11-30) is recorded in SOURCES.md; independent review and corpus approval remain pending.

## Coupled and uncoupled ratios

Acute workload summarizes recent exposure; chronic workload covers a longer
reference period. Their ratio does not independently measure adaptation or
fatigue. Nobari and colleagues describe a coupled calculation that divides the
current week's load by a rolling four-week average containing that week. Their
uncoupled version divides it by the average of the three preceding weeks,
excluding the current week [nobari2022](SOURCES.md#nobari2022).

That study monitored professional soccer players using session-RPE and
GPS-derived variables. Those measures and that population differ from this
project's strength-training logs. The definitions explain the overlap distinction;
they do not establish a universal monitoring window or validate tonnage-based
inferences.

Zouhal and colleagues' editorial summarizes methodological disagreement,
including heterogeneous load measures and insufficient rationale for particular
time windows [zouhal2021](SOURCES.md#zouhal2021). It is an editorial, not a new
experiment. Its discussion provides context for limitations rather than original
experimental estimates. Excluding overlapping observations does not, by itself,
settle the ratio's interpretation.

The project follows [indicator specification, section 5](../indicator-spec.md):
acute days 0-6, chronic days 7-34 relative to `as_of`, excluding acute. Chronic
weekly load is
total / 4; empty weeks count zero. Default `as_of`: last metric-valid set's
date, with a first valid set at least 34 days earlier.

Tonnage is `w * r`; RPE-weighted tonnage is `w * r * RPE / 10`, using kilograms.
Exclude warmups/failed sets; require positive weight, reported reps and any
allowed-exercise filter. RPE outside `[1, 10]` is missing; only weighted
tonnage needs RPE. Count exclusions on days 0-34. Chronic zero yields no ratio,
flags `chronic_zero_ratio_undefined`, and preserves both loads.

[D12, section 8](../indicator-spec.md) uses tonnage with `load_ratio` allowed:
`load_spike` is `supported` at ratio >=1.5, `weak` at 1.3 to below 1.5,
otherwise unasserted, including missing ratios. Report both loads and coverage.
The ratio remains a descriptive heuristic, never a predictive indicator or
causal conclusion.

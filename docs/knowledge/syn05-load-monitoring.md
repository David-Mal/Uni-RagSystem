---
doc_id: syn05
title: "Load monitoring"
topic_tags: ["load_monitoring", "fatigue_load"]
citation_keys: ["nobari2022", "zouhal2021"]
---

# Load monitoring

> Draft: See [source checks](SOURCES.md#fi3-source-checks). Final document review and corpus approval are pending.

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

The [project's uncoupled windows, section 5](../indicator-spec.md) use
`as_of` as day 0. Days 0-6 give acute load and days 7-34 give
chronic load. Chronic weekly load equals the chronic total divided by four,
including empty weeks. The acute week contributes nothing to that average.

By default, `as_of` is the date of the last set valid for the chosen metric.
If the first valid set is less than 34 days before `as_of`, the result is
`insufficient_history`. Exactly 34 days is enough. Section 6 checks history
across all considered working sets, so passing it need not satisfy section 5.

Tonnage is `w * r` in kilograms times repetitions. RPE-weighted tonnage
multiplies this by `RPE / 10`. Both require eligible working sets with
positive weight and reported repetitions. Only the weighted metric requires
valid RPE. A zero chronic load leaves both loads available but no ratio.

[Section 8](../indicator-spec.md) assesses `load_spike` using the tonnage
ratio when allowed. Without a ratio it gives no label. The ratio is a
descriptive heuristic, never a predictive indicator or a causal conclusion.

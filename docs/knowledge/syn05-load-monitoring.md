---
doc_id: syn05
title: "Load monitoring"
topic_tags: ["load_monitoring", "fatigue_load"]
citation_keys: ["nobari2022", "zouhal2021"]
---

# Load monitoring

> Draft: human verification and non-author review are pending. Historical mandatory references remain in SOURCES.md pending confirmation of the issue requirement.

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

The project follows
[indicator specification, section 5](../indicator-spec.md):
acute means the last seven days, and chronic is the weekly average of the
preceding 28 days, excluding the acute period. Relative to `as_of`, acute covers
days 0-6 and chronic days 7-34. Chronic weekly load is chronic total divided by
4; weeks without training contribute zero. This is distinct from Nobari's
three-week uncoupled denominator.

With kilograms `w` and completed repetitions `r`, tonnage is `w * r` and
RPE-weighted tonnage is `w * r * RPE / 10`. Valid sets exclude warmups and failed
sets, require positive weight and reported repetitions, and pass any supplied
allowed-exercise filter. RPE-weighted tonnage excludes sets with missing RPE;
ordinary tonnage does not. If chronic load is zero, the ratio is undefined with
`chronic_zero_ratio_undefined`; acute and chronic loads are still reported.

Report acute load, chronic load and the ratio separately, preserving the metric,
windows and coverage. The ratio remains a descriptive heuristic, never a
predictive indicator or causal conclusion. No performance explanation follows
from the ratio alone.

---
doc_id: syn02
title: "Intensity and estimating 1RM"
topic_tags: ["intensity", "logging"]
citation_keys: ["simonsen2025"]
---

# Intensity and estimating 1RM

> Draft: See [source checks](SOURCES.md#fi3-source-checks). Final document review and corpus approval are pending.

## Intensity, equations and estimation limits

Intensity can describe load relative to a person's exercise-specific capacity;
it should be distinguished from perceived effort. One-repetition maximum is the
load completed for one repetition under a defined test. An estimated 1RM is a
model-derived quantity, not a newly observed maximal lift. Simonsen and colleagues
compared estimates with measured 1RM across ten lower-extremity exercises in
22 participants. Their discussion cautions that equations developed in different
populations and exercises do not automatically transfer to another context
[simonsen2025](SOURCES.md#simonsen2025).

The project equations are fixed in
[indicator specification, section 2](../indicator-spec.md), not introduced as
new research findings. With eligible weight `w` in kilograms and reported
repetitions `r`, primary Epley is `w * (1 + r / 30)`; sensitivity Brzycki is
`w * 36 / (37 - r)`. Epley has no special case for one repetition. The study's
Table 1 uses rounded coefficients, not these exact project forms.

The project excludes sets above 10 repetitions from e1RM estimation because
they fall outside its configured range. This cutoff defines which logged sets
the project compares. It does not establish a universal limit on prediction
accuracy. Only working sets with positive weight and reported repetitions in
the analysis window qualify. RPE-adjusted Epley uses `rtf = r + (10 - RPE)`
and requires both an RPE in `[1, 10]` and `rtf <= 10`. Missing RPE leaves
unadjusted estimates available.

One exercise on one calendar date is a session. Each series takes its own
eligible-set maximum; sessions without eligible sets are absent, not zero.
The adjusted series may have fewer points. Epley trend needs four sessions
and uses the least-squares slope against time in weeks.

The study tested repetitions to failure under a specific protocol. Its
equation table provides secondary evidence for the formulas. The
[formula records](SOURCES.md#formula-provenance-only) distinguish those
citations from the original publications.

Missing inputs, changed exercise identity or a change of estimator limit
comparisons. Preserve those limitations rather than manufacturing a precise
strength change or treating a research comparison as a project threshold.

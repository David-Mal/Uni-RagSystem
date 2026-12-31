---
doc_id: syn09
title: "Logging quality"
topic_tags: ["logging"]
citation_keys: ["bastos2024", "droguett2026"]
---

# Logging quality

> Draft: human citation verification and non-author review are pending; see SOURCES.md.

## Units and implausible values

This section states project rules only and cites no external study. Ingest
stores every weight in kilograms, converting pounds with 1 lb = 0.45359237 kg
([indicator specification, section 1.1](../indicator-spec.md)). Three ingest
flags describe problems with units and values, and all three are listed in
`[hypotheses.quality_flags]`.

`unit_mix` marks an exercise whose loaded sets were logged in both kilograms and
pounds. `implausible_weight` marks a set heavier than a configured limit, and
the set is kept. `implausible_rpe` marks an RPE outside 0 to 10 at ingest,
which becomes missing and is never clamped. Separately, every indicator treats
an RPE outside 1 to 10 as missing.

Mixed units distort the quantities built from weight. Tonnage is the weight
times repetitions, and the estimated one-repetition maximum is the weight times a
function of repetitions, so a pound value read as kilograms or the reverse
changes both directly. The acute and chronic loads are sums of those values. A
ratio of the two is then wrong in a way that no single number reveals.

One known gap remains. A note that contradicts the logged unit, for example
"lbs nu kg", is never converted and is not flagged by the rule. Annotators treat
it as a `logging_quality_issue`, but the rule does not detect it
([indicator specification, section 8.2](../indicator-spec.md) and
[section 9](../indicator-spec.md)).

## Failed sets, warm-ups and duplicates

A working set is any set that is neither a warm-up nor failed. A failed set has
the failed marker or zero repetitions
([indicator specification, section 1.1](../indicator-spec.md) and
[section 1.2](../indicator-spec.md)). Warm-ups and failed sets are excluded from
the indicators and counted under their reasons, never silently dropped
([indicator specification, section 1.3](../indicator-spec.md)).

The word "failure" has two different meanings. In the training
literature, proximity to failure describes how close a set ends to the point at
which another repetition cannot be completed
[bastos2024](SOURCES.md#bastos2024) [TO VERIFY]. In the project, a set taken to
failure that has positive repetitions is a normal working set. Only a set marked
failed, or with zero repetitions, is excluded as failed.

Duplicates are a separate problem. When the same set arrives twice, ingest keeps it once and records a `duplicate_set`
flag. A duplicate that was counted twice would inflate the number of sets, the
tonnage and the acute load, and the flag marks that the log was not clean at
that point.

Each indicator adds its own requirements on top of the working-set rule. Load
needs a positive weight and reported repetitions, so a bodyweight set with
weight 0 adds nothing to load but still counts as an effective set
([indicator specification, section 9](../indicator-spec.md)).

No claim about how repetitions relate to a one-repetition maximum is made here.
The project's formulas for that relationship are given in syn02.

## Missing and inconsistent RPE

A scoping review of 31 studies and 855 participants, mostly adult men,
examined repetitions-in-reserve scales
[bastos2024](SOURCES.md#bastos2024) [TO VERIFY]. Ten of the studies reported that estimates were less accurate the
farther the set was from failure, and the authors suggest that predictions
are more accurate when made close to failure. Five studies suggested that
accuracy can improve with familiarity with the procedures, for instance in later sets. The review is qualitative, and its
authors call for more work on sex, experience and exercise selection.

A small study of 16 adults compared experienced and novice lifters on a
back squat at 70% of one-repetition maximum
[droguett2026](SOURCES.md#droguett2026) [TO VERIFY]. It found no difference in
estimation accuracy between the groups. It covered one exercise, one load and
one age band, so it does not generalise.

For the project, an RPE is a self-report whose error is unknown. A missing RPE
counts the set as effective and raises `no_rpe`. RPE drift needs RPE on at
least 50% of working sets in the window
([indicator specification, section 6](../indicator-spec.md)).

`logging_quality_issue` is supported when at least one ingest flag listed in
`[hypotheses.quality_flags]` exists: `unit_mix`, `implausible_weight`,
`implausible_rpe` or `duplicate_set`. Without such a flag, it is weak when RPE
is present on some sets but coverage is below 0.5. A log
with no RPE at all is the normal case for real exports. It is an abstention
reason for drift, not a quality issue
([indicator specification, section 8.2](../indicator-spec.md)).

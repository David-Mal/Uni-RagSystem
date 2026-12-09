---
doc_id: syn06
title: "Training frequency and consistency"
topic_tags: ["frequency"]
citation_keys: ["ralston2018", "ralston2017", "coleman2024"]
---

# Training frequency and consistency

> Draft: human citation verification and non-author review are pending; see SOURCES.md.

## Frequency when weekly volume is equated

Training frequency is the number of sessions per week in which an exercise or
muscle group is trained. The project uses a narrower unit: a session is one
exercise on one date, so two workouts on the same day count as one session
([indicator specification, section 1.1](../indicator-spec.md)).

Ralston and colleagues pooled 12 studies, 74 treatment groups in all, that
compared training one day, two days, or three or more days per week on strength
gain per exercise [ralston2018](SOURCES.md#ralston2018) [TO VERIFY]. In the
subset of four studies that equated weekly volume, low and high frequency
produced similar strength gains, with a trivial pooled effect and no
heterogeneity. Without volume equating, an upper-body subgroup favoured higher
frequency, whereas the lower-body subgroup showed no clear difference. The
authors read this pattern as weekly volume being the main driver, because more
sessions often add sets, and they stated that the evidence cannot show whether
frequency has an effect of its own.

Their limitations carry over to any use of the result. Few studies were
eligible, so statistical power was low. The samples mixed sexes, training
statuses and ages. Only 2 of the 12 studies were randomised controlled designs,
and the one-repetition-maximum tests may partly reflect task-specific skill.
The meta-analysis measured strength, not muscle size.

For the project, this means that a log with more sessions per week is not
evidence of a different stimulus. It is evidence of a different distribution of
the same logged work, and the effect of frequency cannot be separated from the
effect of volume without the volume figures.

## Distributing weekly volume across sessions

Higher frequency is one way to spread weekly sets over more sessions, or to add
weekly sets. The evidence summarised above does not establish it as a separate
stimulus once volume is held constant. A lifter who moves from two to four
sessions a week while keeping the same weekly total has changed how the work is
distributed, and the meta-analytic evidence gives no reason to expect a
different strength outcome from that change alone.

The weekly-set meta-analysis by Ralston and colleagues analysed sets per
exercise per week as the variable of interest
[ralston2017](SOURCES.md#ralston2017) [TO VERIFY]. Its nine included studies
used two to four sessions per week and enrolled adult men only, so it does not
isolate frequency, and its findings may not extend to women or to other age
groups.

Two quantities are easy to confuse. Frequency per exercise counts sessions of
one movement. Frequency per muscle counts sessions that load a muscle through
any movement, and one muscle can be loaded by several exercises on the same
day. Neither of them is the project's weekly count of sets per muscle.

The project's weekly sets per muscle
([indicator specification, section 4](../indicator-spec.md)) are weighted sets,
not sessions. A muscle can reach a given weekly total in one long session or in
four short ones, and the figure is the same in both cases. The weekly
sets figure therefore does not measure frequency, and no frequency label is read
from it.

## Consistency and gaps in the training log

Some experimental work involves a planned interruption. In a randomised study by
Coleman and colleagues, 39 resistance-trained adults completed a nine-week
programme, with one group abstaining from resistance training for the whole of
week five [coleman2024](SOURCES.md#coleman2024) [TO VERIFY]. The continuous
group gained more lower-body strength, with no appreciable difference in muscle
size. The programme was high in volume, only lower-body outcomes were analysed,
and a single planned break was tested. This evidence concerns a
deliberate break inside a structured programme. It says nothing about the
reasons for gaps in a real log or how long a gap matters.

The project reads gaps from dates alone. The largest gap between consecutive
training dates inside the analysis window is `largest_gap_days`
([indicator specification, section 6](../indicator-spec.md)). The label
`inconsistent_frequency` is weak at a gap of 8 days or more and supported at 10
days or more ([indicator specification, section 8.2](../indicator-spec.md)).
A gap above 14 days fails sufficiency check 2 and gives full abstention, with no
label; a gap of exactly 14 days still passes. The check uses the dates of
working sets of matched exercises, so a day with only warm-ups or failed sets
does not close a gap. Dates are local calendar dates, with no timezone
conversion ([indicator specification, section 1.1](../indicator-spec.md)).

These values are configured starting values, not research cutoffs. A gap is
recorded, not explained: the log does not show why training paused, and the
rule does not infer a reason.

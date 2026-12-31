---
doc_id: syn08
title: "Progression models and periodization basics"
topic_tags: ["progression", "intensity"]
citation_keys: ["evans2019", "wetmore2020", "grgic2017", "hickmott2022"]
---

# Progression models and periodization basics

> Draft: human citation verification and non-author review are pending; see SOURCES.md.

## Periodization models: linear, undulating and block

Periodization is the planned manipulation of training variables, such as volume,
intensity and exercise selection, across training cycles. A mini-review
describes three nested cycle lengths: a macrocycle of about a year, a mesocycle
of about a month and a microcycle of about a week
[evans2019](SOURCES.md#evans2019) [TO VERIFY]. The same review describes linear
periodization as starting with high volume and low intensity and moving over
months toward low volume and high intensity. Undulating periodization varies
the loading zone more often, on a daily, weekly or bi-weekly basis, and the
review notes that the two models are not mutually exclusive.

Block periodization is described in a small study of 15 men as three phases:
accumulation, transmutation and realization
[wetmore2020](SOURCES.md#wetmore2020) [TO VERIFY]. That study followed one 11-week programme in groups split by
strength level, so it describes the model without comparing it with another.

The comparative evidence is mixed in scope. A meta-analysis of 13 trials
compared linear with daily undulating programmes for muscle hypertrophy and
found no clear difference between them, with a pooled standardised difference
near zero [grgic2017](SOURCES.md#grgic2017) [TO VERIFY]. Every included study
had equated training volume. The studies lasted 12 weeks on average, and all but
one enrolled untrained participants, so the result may not transfer to trained
lifters or to longer cycles. The review's outcome was muscle size, not strength,
and block models were not compared.

The mini-review reports that earlier meta-analyses favoured periodized over
non-periodized programmes for maximal strength, while noting that most of the
underlying studies were short [evans2019](SOURCES.md#evans2019) [TO VERIFY].
The evidence for the superiority of any single model is therefore limited, and a
log alone cannot show which model a lifter follows.

## Fixed-percentage versus autoregulated progression

Fixed-percentage loading prescribes each session's weight as a percentage of a
tested one-repetition maximum. Autoregulated loading adjusts the weight to a
reported effort, for example an RPE tied to repetitions in reserve.

A systematic review and meta-analysis compared the two in resistance-trained
people [hickmott2022](SOURCES.md#hickmott2022) [TO VERIFY]. Its background
presents the usual argument for autoregulation: percentage prescriptions rest on
a single maximum test, and the maximum can fluctuate from day to day. The review
also covered velocity-based methods, which this section leaves aside. Six studies on load
autoregulation, with 133 participants, entered the meta-analysis. They lasted 6
to 12 weeks and matched the number of sets between conditions. The pooled
difference in one-repetition-maximum strength was small and not statistically
significant. The three studies using subjective, effort-based autoregulation
showed a small difference in favour of autoregulation that was also not
statistically significant.

The authors reported some risk of bias in all included studies. They also noted
that effort ratings are subjective, and that in some studies the autoregulated
group trained at a higher relative intensity, which may account for part of any
difference. The evidence therefore does not separate the loading method from the
intensity actually used. Studies of 6 to 12 weeks cannot show how the methods
compare over longer programmes.

How load and repetitions progress within each approach is covered in syn04.
This section does not restate it.

## Reading a log against a planned model

A planned variation from session to session, such as heavier and lighter days
under an undulating scheme, is not regression in itself. A log records weights
and repetitions, not the plan, so the project's rules cannot tell a planned
light day from a lost one.

The project reads one trend per exercise. The estimated one-repetition maximum
of each session is the best valid set, and the least-squares slope of those
values is taken over at least four sessions
([indicator specification, section 2](../indicator-spec.md)). The trend is flat
within 0.5% per week either way. The analysis window is six weeks by default, so
a long mesocycle can extend beyond what one reading covers.

`stagnant_load_progression` is supported when the trend is flat across six or
more sessions. It is weak when the trend is flat across four or five sessions, or
when it points down ([indicator specification, section 8.2](../indicator-spec.md)).
Both numbers are configured starting values and were not taken from the studies
above.

Sets above 10 repetitions are left out of the estimate and counted under
`reps_gt_max`, so a planned high-repetition day does not register as a fall in
strength. With fewer than four sessions the trend is not computed, and for the
focus exercise that gives the `insufficient` level.

A flat trend within a planned undulating scheme may be intended. The label
describes the logged values only and does not judge the programme.

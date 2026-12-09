---
doc_id: syn07
title: "Fatigue management as load: deloads"
topic_tags: ["fatigue_load"]
citation_keys: ["bell2023", "rogerson2024", "coleman2024"]
---

# Fatigue management as load: deloads

> Draft: human citation verification and non-author review are pending; see SOURCES.md.

## Deloading as a planned reduction in training demand

In the strength and physique literature, a deload is a planned period of lower
training demand inside a programme. An international Delphi study asked expert
coaches to rate statements over three rounds, with 34 coaches completing the
first round and 21 the third [bell2023](SOURCES.md#bell2023) [TO VERIFY]. The
panel agreed that a deload can reduce overall training demand by lowering
volume, intensity of effort, frequency or proximity to failure. It also agreed
that a deload can sit in the first, middle or final week of a mesocycle, or
between mesocycles, with timing that depends on the competition schedule.

These statements are expert opinion. The authors note the criticisms of the
Delphi method, including expert selection, and the fall in panel size across
rounds. Their proposed framework was not returned to the panel for checking.

Survey data show what athletes report doing, which is not the same as what has
been tested. A cross-sectional survey of 246 competitive strength and physique
athletes, about two thirds of them powerlifters and recruited as a voluntary
convenience sample, reported a typical deload of 6.4 days (SD 1.7), taken about
every 5.6 weeks (SD 2.3) [rogerson2024](SOURCES.md#rogerson2024) [TO VERIFY].
Most respondents reported fewer weekly sets (78.9%), a lower load on
multi-joint exercises (83.7%) and lower effort or proximity to failure
(84.9%), while the number of weekly sessions stayed the same for 63.0%.
Of the respondents, 45.9% were coached and so may not have set their own
deloads, and the multiple-choice format collected no qualitative detail.

These figures describe practice in one sample. They are neither prescriptions
nor evidence that a particular timing or length works.

## Reducing volume or intensity: what studies compare

Controlled evidence on deloading is sparse. The trial located for this document
is a randomised study by Coleman and colleagues. Fifty resistance-trained young
adults were randomised, and 39 completed a nine-week, high-volume programme in
which each body region was trained twice a week
[coleman2024](SOURCES.md#coleman2024) [TO VERIFY]. One group (18 analysed)
abstained from resistance training in week five. The comparison group (21
analysed) trained continuously.

Outcomes were lower-body strength, muscle thickness, local muscular endurance
and jump power. The continuous group gained more strength on both the isometric
test and the one-repetition-maximum squat. The authors reported no appreciable
group differences in muscle size, endurance or power. These are the only
outcomes this document attributes to the study.

The design tested a full week without resistance training, not a reduction in
volume or intensity, so it does not compare reduced-load deloads with
continuous training. The authors list further limits: a single planned break
after four weeks, no autoregulated deload, participants who were young and
trained, only lower-body outcomes measured, and a programme of high volume with
low weekly frequency per muscle. Lower-body sessions were supervised by the
research team, and participants were encouraged to take each set to volitional
failure, so effort was standardised only by instruction. Prior experience with the squat
machine used for testing was not required.

The consensus and survey sources above describe what practitioners reduce.
They do not compare outcomes.

## How the project reads load and effort trends

The project describes training-load patterns and does not prescribe a deload or
infer a physiological state. The general lever named in the consensus work is a
reduction of training demand [bell2023](SOURCES.md#bell2023) [TO VERIFY]; the
rules below only flag patterns in the log.

`fatigue_accumulation` is assessed per exercise. It is supported when the trend
of RPE at comparable load is up while the estimated one-repetition-maximum trend
is flat or down. It is weak when the RPE trend is up and the estimated strength
trend is also up, or when the RPE trend is up and the strength trend cannot be
computed ([indicator specification, section 3](../indicator-spec.md),
[section 2](../indicator-spec.md) and
[section 8.2](../indicator-spec.md)). The RPE trend is the least-squares slope of session mean RPE
at a comparable load, within 5% of the most common weight, over at least four
sessions: up above 0.1 RPE per week, down below -0.1. The strength trend uses
the same four-session minimum and a band of 0.5% per week. The RPE and effort
measures themselves are covered in syn03.

`load_spike` reads the ratio of acute to chronic load. It is weak at a ratio of
1.3 or more and supported at 1.5 or more
([indicator specification, section 5](../indicator-spec.md) and
[section 8.2](../indicator-spec.md)). The windows and definitions of that ratio
are covered in syn05.

All of these cutoffs are configured starting values, not research findings. Both
labels describe how logged load and effort moved. Neither says what the lifter
should do next.

---
doc_id: syn10
title: "Confounders for performance"
topic_tags: ["confounders"]
citation_keys: ["craven2022", "benito2026"]
---

# Confounders for performance

> Draft: human citation verification and non-author review are pending; see SOURCES.md.

## Sleep loss and performance

A confounder is a factor outside the logged training that can change logged
performance. Sleep loss is one candidate. A systematic review and meta-analysis
by Craven and colleagues pooled 227 outcome measures from 69 publications that
compared exercise performance after sleep loss with performance after normal
sleep [craven2022](SOURCES.md#craven2022) [TO VERIFY]. On average, performance
was lower after sleep loss, with a pooled mean change of about 7.6%, and the
heterogeneity between outcomes was very high. For strength tasks alone the
pooled change was smaller, about 2.9%, with lower heterogeneity.

The effect depended on how sleep was lost and when the task was done. Consistent
negative effects were seen after total deprivation and after restriction that
shortened the end of the night, but not for every protocol. Tasks performed in
the afternoon or evening showed consistent effects, whereas tasks performed in
the morning were largely unaffected.

The authors list limits that carry over. Most participants were men, and
nearly all outcomes came from studies that measured how much sleep was lost, not
its quality. Time of day was recorded only as morning or afternoon and evening,
the tasks were discrete and did not mix physical and cognitive demands, and the
review could not test the effect of training status.

The finding supports one cautious statement: sleep loss can affect performance
on average, and the size varies a great deal between studies. It supports no
statement about any amount of sleep, and none is made here.

## Psychological stress, travel and illness as log context

Each factor is treated on its own evidence. For travel, a systematic narrative
review of 89 studies of athletes, a mix of observational studies, reviews and a
few trials, looked at long-haul travel across time zones [benito2026](SOURCES.md#benito2026) [TO VERIFY]. Of the
studies, 69 reported physical performance outcomes, and 18 of the 89 reported
decreased performance, including strength, power and coordination. The results
were not uniform: some studies found no change, and a few reported improvements
in some outcomes. Strength was reported in 14 studies and its direction differed
between them: some found declines after travel, while a study of rugby players
found no change. The authors link the size of effects to travel direction, the
number of time zones crossed and individual differences.

The review's own limits apply. The studies were heterogeneous and many had
small samples, 34% were rated at high risk of bias, and the authors call the
findings indicative rather than definitive. The review concerns long-haul
travel by athletes. It does not describe the shorter trips a log might mention, and because the
studies come from sport settings, they say little about how a lifter's own gym
performance changes after an ordinary trip.

No open-licensed source on psychological stress or on illness was confirmed for
this document, so no scientific claim is made about either. They appear in the
project only as context that a note might mention.

## How the project flags confounders

`confounder_present` reads the user's message and the notes of allowed exercises
inside the analysis window. It is supported when the message, or a note dated at
most 14 days before `as_of`, contains a configured term. It is weak when a
matching note exists only earlier in the window
([indicator specification, section 8.2](../indicator-spec.md)).

The terms form three groups: `sleep_loss`, `illness` and `travel`. A term matches
as a whole word, case-insensitively. Examples from the sleep group are "slept
badly" and "poor sleep", and from the travel group "flight" and "jet lag". The
term lists are configured, not derived from the studies above.

Two limits follow from the design. Stress has no term group, so it is not
detected. Negated terms still match, so "slept well, no travel" matches the term
"travel". Annotators correct such cases by hand, and the cases are counted in the
error analysis.

The rule reads the note text itself with a fixed term list and never uses a model
output. Notes of excluded exercises, and notes that were not assessed, are not
read. The default analysis window is six weeks, so a note older than that is out
of reach.

The label is context to weigh alongside the trends. It does not change any
computed value and does not establish a cause.

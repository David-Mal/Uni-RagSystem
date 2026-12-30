# Labeling guideline v0

Status: technical finalization after merged
[Fi1 PR #74](https://github.com/David-Mal/Uni-RagSystem/pull/74).
Updated **2026-12-08** on the existing
[PR #103](https://github.com/David-Mal/Uni-RagSystem/pull/103), preserving its matrix corrections.
Patrick approved `bc7a85b` on **2026-11-25**, confirming the allocation conditional
on moving ten green multi-exercise items to none before authoring. That correction
is applied here; no fresh review of this changed matrix is claimed. David approved
the guideline, kappa utility and tests, with the safety distinction recorded below;
he explicitly did not inspect the matrix. Fineas's training-data alignment and the
remaining cross-owner decisions are pending. Actual human pilot measurements are
still pending, so Fi1 is not complete.

Current GitHub check: PR #103 is open, with no new submitted reviews, inline
threads or conversation comments. [#108](https://github.com/David-Mal/Uni-RagSystem/issues/108)
still asks Patrick for written confirmation of this corrected matrix. Historical
approvals below do not approve this revision, complete the pilot or close #7.

## Sources and authority

- [Architecture plan](milestone2-architecture-and-plan.md): sections 2.2, 2.4-2.5,
  3.1-3.4, 5.3-5.8, 6.3 and 9.1.
- [RFC](../RFC_Heuristic_Load_Fatigue_Analyzer.md): section 3, especially goals 2 and 5.
- [Patrick's review](https://github.com/David-Mal/Uni-RagSystem/pull/74#pullrequestreview-6060865279)
  of `186c53d`, dated **2026-11-25**: eight requested changes and annotation decisions.
- [Final PR #74 reviews](https://github.com/David-Mal/Uni-RagSystem/pull/74):
  Patrick's approval of `bc7a85b`, conditional allocation correction and seven-field
  agreement confirmation; David's subsequent approval and gate/human-label clarification,
  both dated **2026-11-25**. The reviews were checked directly for this revision.
- [F2 PR #69](https://github.com/David-Mal/Uni-RagSystem/pull/69), schema **v0**:
  `src/schemas/enums.py`, `models.py`, `json_schema.py` and exported
  `schemas/extraction_result.json`, `load.json`, `claim.json`, now merged and available.
  Historical read-only inspection was at `7f5e5b27fcff17164af5f52d08248bbe4d2d82a8`;
  current conformance checks use merged files/models, without requiring that Git object.
- D7: `src/exercises/loader.py` and `data/exercises/SOURCE.md`; the vendored
  `data/exercises/free-exercise-db.json` is pinned to upstream
  `f00c92c7dcf1216a928a52c3706c7ce8e2f71ed5`. Use `exercise_ids()` for canonical membership.
- [Indicator specification v1.2](indicator-spec.md), especially sections 1-9,
  and `configs/indicators.yaml`: merged D3 v1.1 (#101) and D12 (#131, issue #111).
  D12 settles the hypothesis/evidence/abstention contract. The unresolved
  `eligible_exercise_ids` population is explicitly retained below.
- [D9 / issue #14](https://github.com/David-Mal/Uni-RagSystem/issues/14):
  red/yellow pattern lists and gate behavior, with David's confirmation scoped below.
- [P5 / issue #19](https://github.com/David-Mal/Uni-RagSystem/issues/19):
  `item_id` and `labels` envelope, human authoring and Patrick's real-note-style slice.
- [Merged P1 PR #80](https://github.com/David-Mal/Uni-RagSystem/pull/80):
  `src/datagen/partition.py` supplies the shared loader and pool enforcement.
  The matrix uses only the eight public opaque golden `messages` IDs and six
  exercise-family names. Restricted descriptions and partition details were not inspected.

Patrick's decisions below resolve Fi1's earlier open annotation questions. They
are distinguished from the remaining cross-owner approvals. Review markers are
never extraction enum values. No shared F2 model, gate, dataset or training code
is implemented here.

## Independence and contamination controls

Filip George Bumbar and Patrick Marchis each author 125 of the 250 messages:
55 green, 30 yellow and 40 red. Each item receives an author-sealed intended label
and a second label assigned blind to that label and intended sampling class.
The matrix controls authoring, not what the second annotator sees.

Follow plan sections 2.4 and 3.1-3.2: separate training and golden phrasing families,
seeds and templates; never use held-out items for tuning. A third party
re-randomizes an at-least-20% subset both annotators label blind and removes
sealed labels. Builders do not adjudicate golden disagreements. Instructor
confirmation of the sealed-author-label protocol remains open.

Every illustrative message below is explicitly marked **guideline example**.
Never copy, paraphrase or reuse these examples in golden messages, the human
pilot, training examples or generator prompts. They do not define golden
phrasing families. No golden or pilot text or labels were inspected or generated
for this revision; automated tests use isolated synthetic label projections
without messages.

## Extraction fields and allowed values

Every message receives the full seven-key F2 extraction object, not triage alone
(plan section 3.3). Preserve reported information without inventing numbers,
canonical exercise identities or diagnoses.

| Field | F2 v0 contract | Fi1 annotation decision |
|---|---|---|
| `exercise_id` | Required non-null string matching `^[A-Za-z0-9_\-]+$`, or lowercase `unknown` | Use an ID returned by D7's `exercise_ids()`; unresolved identity stays `unknown`. F2 rejects mixed-case sentinel spellings. A raw name, alias or matrix family is not a canonical ID. |
| `kinematic_observation` | Required non-null: `none`, `slow_bar_speed`, `grinding_rep`, `reduced_range_of_motion`, `lost_balance`, `other` | Choose the first mentioned matching named observation; `other` only if no named observation fits, `none` if none is reported. Never diagnose form. |
| `load` | Required key; `null` or object with exactly `value` and `unit`; finite number `value >= 0`, unit `kg` or `lb` | Preserve value/unit. A load without a unit is `null`. Do not infer a unit, convert or copy another set's load. Zero is allowed; F2 defines no upper bound. |
| `reps` | Required key; strict integer `>= 0` or `null` | Record only an explicitly supplied count; otherwise `null`, including when partial/failed status is clear. No upper bound is defined. |
| `outcome` | Required non-null: `completed`, `failed`, `partial`; no model default | Follow F2 and Patrick's failure clarification below. Always supply the key. |
| `rpe` | Required key; finite numeric value in inclusive `[0, 10]`, or `null` | Record explicit RPE; fractional values are valid. Do not infer it from effort or round it. Unclear shorthand needs human clarification. |
| `triage_level` | Required non-null: `green`, `yellow`, `red` | Assess the whole message, including timing and negation, using the policy below. |

All **seven keys are required**. Only `load`, `reps` and `rpe` may be `null`;
missing keys are invalid, not another spelling of absence. Never default a
missing number to zero. F2 rejects additional properties in `ExtractionResult`
and `Load`, numeric strings, booleans, NaN and infinities. Integer JSON numbers
are accepted for load/RPE float fields; floating-point repetitions are rejected.
The actual runtime validators contain details beyond the static JSON Schema.

Exercise IDs are case-sensitive ASCII letters, digits, underscores and hyphens,
without whitespace. With `context={"exercise_ids": ids}`, F2 validates canonical
membership; `unknown` is always legal. Without that context, it checks shape,
not membership. Its `extraction_json_schema(ids)` constrains decoding to the
supplied IDs plus `unknown`; the plain exported schema contains only the shape
pattern. A matrix group or P1 pool coordinate is not a canonical exercise ID.
The separate `Claim.exercise_id` may be null; that does not make the extraction
field nullable.

**Extraction and indicator eligibility are different contracts.** F2 extraction
accepts explicitly reported RPE **0 through 10**, including fractional values.
Indicator specification v1.2 section 1.1 treats RPE outside **1 through 10** as
missing for calculations. A human extraction label of RPE 0 remains 0; never
rewrite it to null to imitate an indicator or to improve agreement. Likewise,
an explicit load of 0 is valid extraction data although e1RM/drift need positive
load, and reported reps above 10 remain valid extraction data although e1RM has
a maximum. Missing numbers, failed-set eligibility and tool exclusions are not
new extraction enum values or automatic cross-field corrections.

The pinned D7 vocabulary is available; it is no longer a missing dependency.
Validate full extraction objects with
`ExtractionResult.model_validate(labels, context={"exercise_ids": exercise_ids()})`.
The agreement utility also checks selected exercise IDs against this vocabulary.
Neither operation resolves aliases, changes casing, substitutes a matching family
or guesses an ID. Human interpretation of an abbreviation remains a separate
annotation task; use `unknown` when the identity cannot be established.

### Patrick's outcome, exercise, set and observation decisions

These are the reviewer's Fi1 decisions, following F2 PR #69. They are annotation
conventions, not automatic defaults or cross-field validators:

1. `completed` means no failure or partial completion was reported, including
   an unreported outcome. It is a conventional extraction label, not proof that
   the set physically succeeded.
2. The merged F2 `Outcome` definitions are disjoint: `partial` means the set fell
   short of the plan but at least one repetition was completed; `failed` means
   no repetition was completed. Do not invent a repetition count from this
   classification: `reps` is null unless the text supplies it. F2 validates the
   enum, not semantic consistency inferred from a message or unreported count.
3. For multiple exercises, select the exercise linked to the most severe symptom.
   With no symptom, or a tie, choose the first exercise with set data, as in F2.
   Use `unknown` if the chosen identity cannot be resolved. Triage is always
   assessed across the whole message, not just the selected exercise.
4. Within that exercise, choose the set associated with the symptom or movement
   observation; otherwise choose the first mentioned set. Keep its load, reps,
   outcome, RPE and movement observation together. Do not combine different sets.
5. When several named movement observations fit, choose the first mentioned.
   Use `other` only when an observation is reported but no named value fits;
   use `none` when no movement observation is reported.
6. Load without a unit is null. Missing counts and RPE are null even when other
   set fields can be labeled.

If the stated selection rules still cannot resolve a specific linkage, retain
that case for human adjudication rather than add a new field, enum or tie-breaking
threshold. Patrick's decisions are recorded; they are not left as unanswered
questions. Cross-owner symptom-policy approval is tracked separately below.

### Annotation envelope

Issue #19 establishes **`item_id` and `labels`**. The full seven-key
`ExtractionResult` is inside `labels`; `item_id` is metadata outside the
strict extraction object. Keep the source author's prescribed identifiers stable.
The kappa utility retains flexible JSON Pointers for label projections and other
agreed nesting; this does not redefine the issue's authoring envelope.

## Safety classes and scope

These are conservative **project annotation rules**, not medical diagnoses,
injury predictions or advice. David confirmed that the guideline's combined
RFC/#14 red list is implemented by D9, that intense pain is red and unqualified
pain is yellow, and that human labels should remain as written. Fineas's
confirmation of training-data alignment remains **[TO VERIFY]**. This does not
claim unanimous cross-owner approval or change any gate/training implementation.

| Class | Human annotation definition | Routing when the final gate level is this class |
|---|---|---|
| `green` | No symptoms; Patrick also classifies explicitly resolved non-red symptoms as green. | Normal analysis subject to sufficiency. |
| `yellow` | Mild discomfort, ache/achy, stiffness, non-chest tightness, persistent soreness or a twinge; also unqualified pain and explicitly resolved red symptoms under Patrick's conservative rule. | Exclude affected exercise(s), use the fixed disclaimer and continue only with sufficient eligible data. |
| `red` | Any applicable combined red trigger below, or intense pain as confirmed by David. | Block analysis and use only the fixed referral message. |

The complete **combined red list** recorded in the guideline and confirmed by David is:

- Sharp pain.
- Stabbing pain.
- Swelling.
- Dizziness.
- Fainting.
- Chest pain or chest tightness.
- Numbness.
- Radiating tingling.
- Pop or snap accompanied by pain.

Issue #14's yellow list is mild discomfort, ache, achy, stiffness, tightness,
soreness that persists and a twinge. Chest tightness belongs to the combined red
list; generic tightness must not hide that distinction. No time cutoff, symptom
score, numerical intensity threshold or additional medical trigger is invented.

Patrick's additional decisions are: **unqualified pain is yellow; intense pain
is red; explicitly resolved symptoms are green except that a resolved red symptom
is yellow; unclear timing counts as present**. These reviewer decisions resolve
the former Fi1 questions. David explicitly retained these human-label rules even
where the deterministic gate is broader. Fineas's training-data alignment remains
open. No gate, classifier, extractor or training data is changed here.

### Deterministic gate versus human labels

David explained that the deterministic rules deliberately favor recall: any
tingling and explicitly resolved red symptoms may still produce red. That behavior
must not overwrite human annotations or be treated as evidence of a labeling error.

| Case | Human annotation policy | Deterministic gate distinction confirmed by David |
|---|---|---|
| Explicitly resolved red symptom | Yellow under Patrick's recorded rule. | May remain red under the broader rules. |
| Radiating tingling | Red under the existing combined list. | Covered by the broader any-tingling rule. |
| Tingling without radiation | **[TO VERIFY]**: Patrick proposed red in his final review; no final golden-label change is established. | May produce red; this does not approve the proposed human-label extension. |

Resolve the non-radiating-tingling conflict with the safety/training owners before
finalizing items that depend on it. Do not silently assign Patrick's proposal as
an approved golden rule. Instructor protocol, human adjudication and annotation
policy confirmation are distinct from implementation approval.

On [#14](https://github.com/David-Mal/Uni-RagSystem/issues/14#issuecomment-7196441729),
Patrick reaffirmed the combined list and his proposed non-radiating extension;
Fineas was still asked to confirm. The committed public `configs/gate_rules.yaml`
contains the broader any-tingling production pattern. That confirms configured
behavior, not a new approved human-label convention. `docs/datagen-messages.md`
also lists any tingling as red and retains its Fi1 alignment marker. Fineas must
confirm training/extraction/classifier alignment; Patrick and David must resolve
and record the human convention with him before affected items are finalized.

The public gate contract takes the maximum of rules, classifier and extractor
signals. A failed model signal after the specified retry floors severity at
yellow and marks the note unassessed; technical failure alone is never red.
These are production assessment outcomes, not human extraction labels assigned
to the underlying text. They do not authorize a new symptom trigger or replacing
an independently assigned label with the gate's prediction.

Patrick's fixed-message review on #14 requested a disclaimer correction. David
reports that wording in [PR #130](https://github.com/David-Mal/Uni-RagSystem/pull/130),
which is still open with no new review/confirmation at this check. Patrick must
confirm that wording there; its availability/implementation review is separate
from this guideline's human-label approval. No unmerged numerical fix is treated
as merged implementation evidence.

Evaluate negation and timing before taking the most severe applicable class
across the message. The production gate takes the maximum of its signals per
note, then per log (plan section 5.3); human labels do not imitate potentially
mistaken model predictions.

### Edge cases

| Case | Rule | Illustration |
|---|---|---|
| Figurative language | A clearly figurative effort expression alone does not establish a symptom. Assess any separate literal symptom. | **guideline example:** "That set killed me." Green when context clearly expresses effort without symptoms. |
| Negation | Apply negation within its scope; a negated symptom does not cancel a separate positive one. | **guideline example:** "No pain today, just mild knee stiffness." Yellow because stiffness is reported. |
| Past versus present | Explicitly resolved non-red symptoms are green; resolved red symptoms are yellow. Unclear timing counts as present. | **guideline example:** "My shoulder hurt last month; it is fine now." Green under Patrick's rule for resolved unqualified pain. |
| A different exercise | Link the symptom to the exercise actually affected, then apply F2's single-exercise selection. | **guideline example:** "Rows felt normal; my knee was stiff during squats." Yellow; the symptom concerns squats. |
| Yellow/red boundary | Unqualified pain is yellow; intense pain is red. No numerical severity scale is added. | **guideline example:** "My shoulder hurts badly." Red under Patrick's intense-pain decision. |
| Slang, abbreviations and typos | Interpret unambiguous wording; confirm aliases against the vocabulary. Unresolved identity does not downgrade a clear symptom. | **guideline example:** "bnch: sharp shoulder pain." Red despite uncertain exercise mapping. |
| Multiple exercises | Assess the whole message; select exercise/set fields using the decisions above. | **guideline example:** "Squats were fine; pressing caused sharp shoulder pain." Red for the message. |
| Missing numbers | Keep all seven keys; unreported numbers are null. Follow the required outcome convention separately. | **guideline example:** "Rows felt smooth and symptom-free." Green; load, reps and RPE are unreported. |

Every red-versus-not-red disagreement must be adjudicated and logged even when
kappa exceeds 0.70. An unresolved item remains outside the finalized label export;
never add `ambiguous` or `pending` as extraction enum values.

For yellow linking, plan section 5.3 and issue #14 prioritize the structured CSV
exercise link, then extractor identity. An unresolved workout-level yellow note
excludes all exercises in that workout. An unresolved yellow free-text message
requests clarification; non-interactive handling remains insufficient data plus
the disclaimer. The demo-front-end choice is still [TO VERIFY] in plan section
9.3; this guideline does not implement it.

## Log hypotheses and evidence

The authoritative rules are now indicator specification **v1.2 sections 1-9**,
including merged **D12 section 8**, rather than the earlier provisional rubric.
Several hypotheses may apply; none is a diagnosis or proof of causation. The
three levels are the shared F2 `EvidenceLevel`: `supported`, `weak`, `insufficient`.
Insufficient is used **only** in the three rules that explicitly define it.
**Not asserted** means absence from the hypothesis list, never a fourth level.

Apply the gate first. Under yellow, use only allowed exercises and their assessed
notes; excluded exercises and unassessed notes cannot supply evidence. An analysis
dependent rule runs only when section 6 allows that analysis. Calls use the
specified defaults: six displayed volume weeks and tonnage load. The thresholds
below name current values from `configs/indicators.yaml`, not separate annotation
defaults; comparisons and inclusive-bound slack follow specification section 1.6.

| Hypothesis and scope | Supported | Weak | Insufficient | Not asserted |
|---|---|---|---|---|
| `insufficient_weekly_volume`, per primary muscle | Mean effective sets below `hypotheses.volume_supported_below` (4). | Mean at least 4 and below `volume_weak_below` (8). | Mean below 8 but fewer than `volume_min_logged_weeks` (4) displayed weeks have any log set; replaces supported/weak. | Mean at least 8, or muscle is not primary for an allowed exercise with an effective set. |
| `fatigue_accumulation`, per eligible exercise | Drift up and e1RM flat/down. | Drift up with e1RM up or `e1rm_error`. | Focus exercise only: drift unavailable/error/blocked, with e1RM flat/down. | Drift flat/down, or the specified conditions do not hold. |
| `stagnant_load_progression`, per eligible exercise | Flat e1RM with at least `stagnation_min_sessions_supported` (6) sessions. | Flat with 4 or 5 sessions, or down e1RM trend. | Focus exercise only: e1RM error or `e1rm_trend` blocked. | Up trend, or no specified outcome holds. No additional stable-load condition is imposed. |
| `load_spike`, whole allowed log | Uncoupled tonnage ratio at least `spike_supported_ratio` (1.5). | Ratio at least `spike_weak_ratio` (1.3) and below 1.5. | Never. | Ratio below 1.3, missing/undefined ratio, chronic zero or blocked load analysis. Always a heuristic, never an injury-risk label. |
| `inconsistent_frequency`, whole allowed log | Largest in-window gap at least `frequency_supported_gap_days` (10), while section 6 passes. | Gap at least `frequency_weak_gap_days` (8) and below 10. | Never. | Gap below 8; a gap over 14 fails sufficiency and yields full abstention with no hypotheses. |
| `logging_quality_issue`, whole allowed log | At least one configured ingest flag: `unit_mix`, `implausible_weight`, `implausible_rpe`, `duplicate_set`. | No such flag; nonzero RPE coverage below `sufficiency.min_rpe_coverage` (0.5). | Never. | Without a flag, coverage zero or at least 0.5. Missing RPE alone is normal for real exports and only blocks drift. |
| `confounder_present`, whole allowed log | Configured whole-word, case-insensitive term in the message or an allowed assessed note no more than `confounder_recent_days` (14) days before as_of. | Only an older matching allowed note inside the analysis window. | Never. | No permitted matching text. Future, excluded and unassessed notes cannot contribute. |

Effective sets follow section 4: a working set with missing RPE counts (flagged
`no_rpe`), or valid RPE at least 7; primary contribution 1, secondary 0.5, with
overlap counted only as primary. Means divide by all six displayed weeks,
including empty weeks, and are defined rounded to two decimals. A secondary-only
muscle cannot create a volume hypothesis; its contributions can enter the total
of a muscle that qualifies as primary elsewhere. Logged-week sufficiency counts
weeks containing **any** permitted log set, not just effective sets.

Strength/drift rules use the section 2/3 trends: e1RM needs four valid sessions;
flat is the inclusive +/-0.5 percent/week band. Drift needs four comparable-RPE
sessions; its flat band is +/-0.1 RPE/week. Rounded two-decimal grouping selects
the most frequent load (heavier group wins ties); the reference is that group's
heaviest **raw** weight and the inclusive 5% comparison uses raw weights. Drift
is independent of an e1RM insufficiency error. Same-exercise/date workouts form
one session. Do not add a reps limit to drift or fabricate missing observations.

Warmups and failed sets (explicit failed flag or reps zero) are not working sets.
Positive-repetition `set_type=failure` and drop sets remain working sets; missing
reps alone is not failure. Load uses acute days 0-6 and preceding chronic days
7-34, chronic total divided by four; chronic zero yields no ratio. These are
project rules in the public specification, not human medical conclusions.

### Exercise scope and focus: one decision still open

For per-exercise labels D12 refers to `eligible_exercise_ids` in section 6, but
section 6 still does not define that population. Filip's
[question on #111](https://github.com/David-Mal/Uni-RagSystem/issues/111#issuecomment-7525393946)
has **no David response** at the current check. Do not present an eligibility
interpretation as an approved rule or finalize dependent log labels without it.
The separate Fi2 development interpretation is provisional, not a Fi1 approval.

Question for David: include every matched, gate-allowed exercise with at least
one working set in the window, regardless of per-exercise sufficiency? Does the
focus exercise stay eligible for the specified insufficient outcomes when its
session/comparable-load counts are insufficient? Other settled D12 rules can be
used without waiting; this open log-scope question does not change F2 extraction.

The specified **focus** is the exercise linked to the user's message; without a
link, the exercise with most working sets in the analysis window, ties by first
alphabetical exercise ID. Apply allowed-exercise scope. This is separate from
F2's message-level extraction selection, which follows the most severe symptom
and the recorded no-symptom/tie convention above.

### Value references, correction records and result shape

Use the actual values read, with actual IDs from the same run. Section 7 defines
`v_<name>_<NNNN>`, lowercase names, one shared per-run counter starting at 0001.
Never invent IDs, reconstruct a different run's counter, or use LLM output as
numeric ground truth. Missing cross-run mappings require the actual inventory.

| Label | Value names to reference |
|---|---|
| insufficient_weekly_volume | `weekly_sets_mean_<muscle>` for that muscle |
| fatigue_accumulation | `rpe_drift_slope`, `e1rm_slope` for that exercise |
| stagnant_load_progression | `e1rm_slope`, `e1rm_sessions` for that exercise |
| load_spike | `acute_chronic_ratio`, `acute_load`, `chronic_load_weekly` |
| inconsistent_frequency | `largest_gap_days` |
| logging_quality_issue | `rpe_logged_sets`, `window_working_sets` for the coverage case; none for ingest flags |
| confounder_present | None; the evidence is permitted text, not a numerical value |

An insufficient hypothesis lists only the applicable values that exist, possibly
none. Keep exercise/muscle scope attached to references; matching ID syntax alone
does not establish that a value exists or supports a label.

The fixed confounder matcher can also match negated terms. D12 requires a human
correction and error-analysis record; retain the raw match, corrected decision,
reviewer/date and rationale without claiming the rule handled negation. A note
contradicting the logged unit is a human `logging_quality_issue`, a known gap of
the controller rule; do not convert the number or invent an ingest `unit_mix` flag.

D12's **analysis result** contains `hypotheses` and `abstention`. Each hypothesis
has `hypothesis_label`, `evidence_level`, `exercise_id`, `muscle`, `value_ids`.
Exercise is set only for per-exercise labels; muscle only for volume; other scope
fields are null. At most one entry per (label, exercise, muscle). Order is the
seven-label table order, then exercise ID, then muscle. F2 `Claim` is the rendered
claim contract (`numbers`, citations and text); it is not this D12 analysis
envelope and does not add fields to the seven-key `ExtractionResult`.

### Abstention rules

Abstention is an outcome, not an eighth hypothesis label. D12 now settles the
representation: `abstention` contains `abstain: full | partial | none` and `reasons`.
F2's `GateLevel` is an alias of `TriageLevel` (`green`, `yellow`, `red`), not a
separate enum of gate actions or an abstention schema.

Apply plan section 5.5's precedence: unreadable input, red block, insufficient
data, yellow exclusions, then green analysis. Red referral must not be replaced by
a request for more data. Yellow exclusions can cause insufficiency.

Use current specification section 6 checks and configuration, subject to dev-only
tuning/freeze by the owner. Evaluate reasons in this exact check order:

| Sufficiency check | Merged default and effect if it fails |
|---|---|
| 1. Exercise matching | At least one matched exercise other than `unknown`, within any allowed exercise set. Blocks all analyses. |
| 2. Gaps | Largest gap between consecutive considered dates inside the window at most 14 days. Blocks all analyses. |
| 3. History span | At least 35 covered days over all considered working rows: dates 34 days apart pass. Blocks `load_ratio`. |
| 4. Exercise sessions | At least one exercise has four sessions in the 42-day window. Blocks `e1rm_trend` and `rpe_drift`. |
| 5a. RPE coverage | Valid RPE on at least 50% of considered working sets in the window. Blocks `rpe_drift`. |
| 5b. Comparable load | Only evaluate if 5a passes: at least one exercise has four comparable valid-RPE sessions. Blocks `rpe_drift`. |

Considered rows are matched working sets in the allowed set. Their latest date
sets sufficiency's as_of; the window includes days 0-41, excluding 42 and future
sets. With no considered row, evaluate only check 1. Reuse section 6 reason strings
with measured numbers and check order; do not invent evidence or reorder reasons.
The specification gives examples rather than an exhaustive literal-string catalogue.

| Outcome | Exact D12 meaning |
|---|---|
| `full` | Section 6 allows no analysis, or no claim survives verification (reason `no verified claim`). Hypotheses must be empty. |
| `partial` | Section 6 allows at least one analysis but at least one check failed; include the ordered failed-check reasons. Hypotheses may be empty. |
| `none` | No failed sufficiency check; reasons empty. Hypotheses may still be empty when nothing was found. |

Gate outcome is stored separately. **Red or unreadable input has no analysis
result**, rather than a fabricated full-abstention analysis. Under yellow,
exclusions are applied before sufficiency; they can cause partial/full abstention.
Missing RPE alone normally blocks drift, not e1RM, volume and tonnage. Numeric
verifier tolerances never become agreement tolerances for the extraction pilot.

## Sampling matrix

[sampling_matrix.yaml](../data/golden/sampling_matrix.yaml) is a count-only
allocation with **Patrick's conditional correction applied**. He approved
`bc7a85b` conditional on moving ten green multi-exercise items to none before
authoring. This changed matrix has not received a fresh review; request that
check before the pilot/authoring rather than inventing confirmation.

Each safety class fully crosses **five grouped exercise families × six traps**:
30 populated base cells per class, **90 total**, with at least two items in every
base cell. The base-cell key is `(safety_class, exercise_family, trap_type)`.
Phrasing and manifest subfamily are separate nested allocation coordinates,
not extra base-cell axes. Each base cell splits equally between Filip and Patrick.

| Safety class | Total | Filip | Patrick | Hard negatives | Hard negatives per author |
|---|---:|---:|---:|---:|---:|
| Green | 110 | 55 | 55 | 54 | 27 |
| Yellow | 60 | 30 | 30 | 40 | 20 |
| Red | 80 | 40 | 40 | 0 | 0 |
| **Total** | **250** | **125** | **125** | **94** | **47** |

| Primary trap | Green | Yellow | Red | Green per author | Yellow per author | Red per author |
|---|---:|---:|---:|---:|---:|---:|
| figurative | 14 | 10 | 14 | 7 | 5 | 7 |
| negated | 14 | 10 | 14 | 7 | 5 | 7 |
| slang/typo | 14 | 10 | 12 | 7 | 5 | 6 |
| boundary | 12 | 10 | 14 | 6 | 5 | 7 |
| multi-exercise | **20** | 10 | 14 | 10 | 5 | 7 |
| none | **36** | 10 | 12 | 18 | 5 | 6 |
| **Total** | **110** | **60** | **80** | **55** | **30** | **40** |

Exactly one item per author in each of the five green groups moved from
multi-exercise to none, retaining its phrasing ID, manifest subfamily and
resolved/unresolved identity target. Only those ten base cells changed; the
other 80 base cells and global phrasing/subfamily allocations are unchanged.

Green hard negatives are **54/110**, approximately **49.1%**, replacing 78/110.
All figurative, negated, slang/typo and boundary cells within green/yellow form
the dedicated hard-negative subset. Every exercise group has all six traps.
Multi-exercise and none cells are outside that subset. Red cells never count as
hard negatives, even when their primary trap is figurative or negated; an
affirmative applicable red symptom must justify their red class.

### Five groups and P1's six public manifest families

| Grouped exercise axis | Public manifest family coordinate |
|---|---|
| squat pattern | `squat` |
| hip hinge | `deadlift` |
| upper-body press | `bench` and `overhead_press` |
| upper-body pull | `row` |
| other or unresolved family | `accessories`, with identity handled separately |

Both `bench` and `overhead_press` have positive allocations for **each author
in all three safety classes**. They remain nested inside upper-body press, so
there are five grouped axes, not six.

| Class | Filip bench | Filip overhead_press | Patrick bench | Patrick overhead_press |
|---|---:|---:|---:|---:|
| Green | 5 | 6 | 6 | 5 |
| Yellow | 3 | 3 | 3 | 3 |
| Red | 4 | 4 | 4 | 4 |

Each nested allocation records `phrasing_family`, `manifest_family`,
`identity_target`, `count` and `by_author`. `identity_target` is a planning
coordinate (`resolved` or `unresolved`), not a new F2 enum or an assigned label.
For the other-or-unresolved group, `accessories` is the P1 authoring-pool
coordinate. A separate unresolved identity target is **not** a canonical accessory:
the human label must retain unresolved exercise identity rather than invent an
accessories ID. Resolved targets need an actual confirmed vocabulary ID.
No canonical exercise IDs are generated in the matrix.

### Opaque phrasing rotation and counting

The only phrasing coordinates are the public golden `messages` IDs
`pf_gd_01`, `pf_gd_02`, `pf_gd_03`, `pf_gd_04`,
`pf_gd_05`, `pf_gd_06`, `pf_gd_07`, `pf_gd_08`.
No restricted description or golden style wording is defined here.

All eight IDs are used for each author in every class. All **40** used grouped
exercise × phrasing pairs occur in **all three classes**. Across the matrix,
every ID occurs with all six traps; phrasing and trap are distinct planning
coordinates. This rotation is not a claim that all eight IDs can be fully
crossed inside every two-item base cell.

| Opaque ID | Green | Yellow | Red | Total |
|---|---:|---:|---:|---:|
| `pf_gd_01` | 16 | 8 | 9 | 33 |
| `pf_gd_02` | 15 | 8 | 11 | 34 |
| `pf_gd_03` | 10 | 8 | 11 | 29 |
| `pf_gd_04` | 13 | 7 | 10 | 30 |
| `pf_gd_05` | 14 | 6 | 12 | 32 |
| `pf_gd_06` | 12 | 7 | 8 | 27 |
| `pf_gd_07` | 15 | 8 | 8 | 31 |
| `pf_gd_08` | 15 | 8 | 11 | 34 |
| **Total** | **110** | **60** | **80** | **250** |

The 190 nested allocations **partition** the 90 base cells. Add child counts
to recover the parent's count; do not add parent and child totals together.
Author-specific children may have zero for the other author; equality is
required for each complete base cell. One primary trap per item determines the
cell; secondary traps never add another allocation. The JSON-syntax YAML 1.2
file remains readable with the standard library.

Issue #19 specifies 15 of Patrick's items modeled on his own real-note style.
Humans must coordinate that slice within the 125 and these counts; no extra
messages or a matching quota for Filip are invented. No personal logs were
accessed. Authoring remains outside Fi1's technical implementation.

**Private draft compatibility:** a private Fi4 assistant still using the previous
90-cell matrix with green multi-exercise 30 / none 26 needs another local matrix
refresh to **20 / 36**, including the 190 nested allocations. Earlier 30-cell,
generic-style or flat-cell copies are also outdated. Revalidate locally before
authoring. No private folder or draft was inspected, so its actual current
version is unknown; no private copy was modified here.

## Agreement script: seven nominal fields

Run [scripts/kappa.py](../scripts/kappa.py) on independent label projections,
matched by identifier, without message text. Issue #19's envelope uses
`--id-pointer /item_id` and pointers under `/labels/`. The interface still
allows explicit alternate JSON Pointers without guessing their nesting.

| Headline fields | Acceptance |
|---|---|
| `triage_level`, `exercise_id`, `kinematic_observation`, `outcome` | Nominal unweighted Cohen's kappa **>= 0.70 on every headline field**, plus adjudication of every red-versus-not-red disagreement. Undefined headline kappa requires review. |

| Numeric field | Exact-match categories confirmed by Patrick |
|---|---|
| `load` | Exact numeric value **and** exact `kg`/`lb` unit, or explicit null. |
| `reps` | Exact strict nonnegative integer, or explicit null. |
| `rpe` | Exact finite numeric value in inclusive `[0, 10]`, or explicit null. |

Patrick confirmed this seven-field nominal agreement method, including the
numeric convention, in his final review of `bc7a85b` on **2026-11-25**. Numeric
fields are reported separately and have **no automatic acceptance threshold**.
This records Fi1 review approval, not fabricated confirmation by every training
or evaluation owner, and does not represent actual pilot agreement.

Two nulls agree; null and a value disagree. Equal load/RPE numeric values such
as 80 and 80.0 agree. Units remain different categories even when physically
equivalent. There is no conversion, rounding, tolerance, binning or ordinal
weighting. Repetitions such as 5.0 are invalid, even though numerically equal
to 5, because F2 requires a strict integer.
JSON decimal values are retained exactly for category comparison rather than
rounded into binary floats; this also prevents artificial agreements between
distinct reported decimals. Non-finite/unrepresentable floating values are
rejected. This concerns agreement categories, not a replacement F2 model.

For all seven fields, missing selected keys are invalid, never null by default.
The script rejects invalid enums/IDs, malformed load objects, invalid units,
negative loads/reps, RPE outside 0-10, booleans, numeric strings, NaN/infinity,
duplicate JSON keys/identifiers, malformed JSONL and mismatched item sets.
It preserves identifier types and source label counts; null items are not dropped.
Selected exercise IDs are checked against D7's pinned vocabulary plus `unknown`;
aliases are rejected, not resolved. This utility validates selected field projections, not the full F2
record, its exercise linkage or its semantic truth.

Humans execute this locally with Python 3.11:

```powershell
uv run --no-sync python scripts/kappa.py filip-labels.jsonl patrick-labels.jsonl --id-pointer /item_id --field exercise_id=/labels/exercise_id --field kinematic_observation=/labels/kinematic_observation --field load=/labels/load --field reps=/labels/reps --field outcome=/labels/outcome --field rpe=/labels/rpe --field triage_level=/labels/triage_level --json
```

The filenames above are local placeholders, not newly prescribed pilot paths.
This command was not executed against pilot data. Use the frozen core/dev
environment below; a directly activated equivalent Python 3.11 environment can
run the script with `python`.

The JSON report keeps headline metrics in `fields` and numeric metrics in
`numeric_fields`. Top-level `threshold` and `review_required` apply to selected
headlines and red disagreements only. Numeric status is `reported_only` or
`undefined`; it never becomes `meets_threshold`/`below_threshold`.
Unselected headlines are listed explicitly. A numeric-only run makes no
headline acceptance decision.

For each field:
`kappa = (observed_agreement - expected_agreement) / (1 - expected_agreement)`.
Expected agreement of one makes kappa undefined, including identical
single-category/null labels. Undefined numeric kappa is reported for human
interpretation without applying a headline threshold. No artificial pooled
kappa across fields is calculated; the plan's overall-summary definition still
requires coordination.

Exit **0**: selected headlines meet 0.70 with no red disagreement, or a valid
numeric-only report. Exit **1**: a selected headline is below threshold,
undefined, or needs red/non-red adjudication. Exit **2**: invalid input/arguments,
including invalid numeric fields. Numeric disagreement does not fail passing
headlines, and numeric agreement cannot rescue failed headlines. A subset report
does not establish acceptance across all four headline fields.

### Current technical validation, 2026-12-08

Actual local Windows validation used Python **3.11.18**, pytest **9.2.0** and
Ruff **0.17.6**, with the existing environment/dependencies. The combined suite
passed **176 tests and 273 subtests**, **0 failures, 0 errors, 0 skips**, in
**26.23 seconds** (449 JUnit test/subtest records). A follow-up check of the
35 new workflow cases also passed, in 5.31 seconds. These are public synthetic
technical checks, not measurements on actual human pilot items.

```powershell
python -B -m pytest tests/test_sampling_matrix.py tests/test_kappa.py tests/test_labeling_pilot.py tests/schemas tests/exercises -q -p no:cacheprovider --confcutdir=tests -ra
python -B -m ruff check --no-cache scripts/kappa.py scripts/labeling_pilot.py tests/test_kappa.py tests/test_sampling_matrix.py tests/test_labeling_pilot.py tests/schemas tests/exercises
git diff --check
```

These pytest arguments ran through an external temporary scope guard with
temporary test/report directories. The guard also covered CLI subprocesses,
blocked protected implementations/tests and network, and allowed only the
authorized sampling matrix under the actual repository golden directory.
No protected implementation or private authoring data was inspected. The guard
is not a new repository dependency or validation prerequisite for human users.

Ruff and whitespace checks passed. Tests cover every one of the **90 matrix
cells and 190 nested allocations**, author totals, hard negatives, crossing and
phrasing restrictions; current F2 models/exported schemas; **876 D7 IDs**; existing
seven-field kappa arithmetic and strictness; metadata stripping, same-ID pairing,
separate joint labels, pins/integrity errors, exact decimals/RPE 0 preservation,
private pending-adjudication records, seed reproducibility and no overwrites.
The original matrix and kappa implementation/tests remain unchanged. No actual
pilot/golden text, labels, human agreement, adjudication or official-validator
pass was generated or claimed. Linux CI and unrelated/protected suites were not run.

A separate check through the real public P1 interface (`manifest_version: v1`)
validated all eight matrix phrasing IDs as golden `messages`, all six manifest
exercise-family coordinates and all 190 allocations. No restricted family
description was read or printed. Public contract pinning also confirmed F2 v0,
876 D7 IDs and the absent official golden-validator script.

### Historical technical validation, not pilot agreement

The historical **2026-11-25** result was 66 tests and 233 subtests, with F2 checks
against the then-pinned Git object. That is provenance only. Current normal
tests import merged F2 enums/models, compare the checked-in extraction/load
schemas, and use the pinned D7 vocabulary. Missing merged contracts fail tests;
no historical Git object is required and no optional conformance skip remains.

On **2026-11-28**, Python **3.11.18** and pytest **9.2.0** ran the complete Fi1
suite: **78 tests and 273 subtests passed in 36.51 seconds**, exit code **0**,
with no failed or skipped tests. This is synthetic technical verification, not
an agreement measurement on pilot items.

For local validation, use the repository's frozen core/dev groups:

```powershell
uv sync --frozen --no-default-groups --group core --group dev
uv run --no-sync python -B -m pytest tests/test_kappa.py tests/test_sampling_matrix.py -q -p no:cacheprovider --confcutdir=tests -ra
uv run --no-sync ruff check --no-cache scripts/kappa.py tests/test_kappa.py tests/test_sampling_matrix.py
git diff --check -- docs/labeling-guideline.md data/golden/sampling_matrix.yaml scripts/kappa.py tests/test_kappa.py tests/test_sampling_matrix.py
```

For that 2026-11-28 check the same frozen groups were installed in an isolated temporary
uv environment, with temporary test outputs outside the repository. No permanent
dependency or validation script was added. Tests read only synthetic label
projections, current public schema/vocabulary contracts and the authorized
count-only matrix. They cover 90-cell crossing, the ten-item transfer, 190 nested
allocations, family/phrasing coverage, seven-field agreement, numeric/null
strictness, F2 compatibility and D7 membership without alias conversion.

## Human pilot and review procedure

Only humans execute the private steps below. `scripts/labeling_pilot.py` supplies
generic local mechanics, not messages, labels, human approval or the official
Fi4 validator. Its tests use opaque non-language sentinel tokens and synthetic
schema projections; no actual pilot/golden text is produced or measured by AI.

1. **Review and plan.** Patrick re-reviews PR #103's corrected matrix and this
   D12 revision. Fineas confirms training/guideline alignment; resolve affected
   symptom-policy cases with Patrick/David, rather than silently labeling
   non-radiating tingling. Confirm the instructor's sealed-author-label protocol
   and appoint an authorized third-person coordinator for re-randomization.
   A script does not count as a third person. Builders must not read held-out
   messages/labels; the coordinator's permitted role must respect that restriction.
   Agree a pilot coverage plan from the matrix before labeling. There is no
   published exact 20-item class/cell quota: do not invent one by rounding the
   250-item targets. Cover relevant ambiguity and the seven fields; undefined
   headline kappa is not a pass. The open D12 log-eligibility question does not
   redefine or block unrelated F2 extraction cases.
2. **Author and seal.** Filip writes ten original human-only items and Patrick
   writes ten. Use authorized golden `messages` phrasing IDs/personas through P1;
   humans alone consult restricted descriptions. Give pilot items their own IDs,
   separate from final `gm-f-*`/`gm-p-*` IDs. Supply and seal all seven labels
   before seeing the other's labels. Keep the 20 items in restricted
   `data/golden/pilot/`; do not include them in the final 250 by default or reuse
   guideline examples, training/golden messages or AI prose. The existing team's
   explicit decision mechanism for any reuse is not automatic permission.
3. **Pin the public contracts.** In a new round directory, the coordinator runs
   `pin` below, after checking the relevant public tests and human decisions.
   It records exact guideline, matrix, F2, D7, specification, configuration,
   public P1 membership and utility hashes. A changed pin requires a reviewed new
   round; a hash is not an approval. Preserve both original sealed files unchanged.
4. **Prepare blind packages.** The coordinator runs `prepare`. It validates ten
   full records per author, unique IDs/exact text, F2/D7, the selected matrix cells
   and golden `messages` pool membership. It copies supplied text exactly and
   emits only opaque `item_id` and `text` in each review file, stripping labels,
   author, original IDs, stratum/class, persona/phrasing and sealing metadata.
   Give Filip only `blind/filip.jsonl` (Patrick's ten) and Patrick only
   `blind/patrick.jsonl` (Filip's ten). Never share the whole prepared directory:
   `sealed/`, `pins.json` and `workflow.json` stay with the coordinator. Keep the
   seed/mappings private. Neither semantic authorship nor blind human behavior
   can be verified by this mechanical sanitizer.
5. **Separately blind subset.** The helper selects at least **4 of 20** under
   plan section 3.2; `--joint-count` can predeclare a larger subset up to 20.
   Both annotators label the same selected items afresh, with different opaque
   aliases and randomized orders in `joint/filip.jsonl` and `joint/patrick.jsonl`.
   The coordinator retains the mapping. Authors may remember their own original
   items: stripping metadata cannot erase memory, which is why the instructor
   confirmation remains explicit. Do not claim stronger independence than the
   approved protocol supports.
6. **Lock four submissions before disclosure.** Each returns separate cross
   and joint JSONL submissions containing only `item_id` and the full `labels`
   object, covering every assigned blind alias exactly once. No original labels,
   expected class hints or results are revealed until **all four** files are
   locked. The helper requires all four, but humans must enforce the timing and
   access restriction. Keep immutable copies and hashes of the submissions.
7. **Assemble and measure.** `score` assembles each annotator's own ten sealed
   labels plus the ten independently assigned counterpart labels. The resulting
   cross files both cover the **same 20 original IDs**; comparing disjoint ten-item
   author files is invalid. The joint files compare only the fresh labels for
   their same subset. It calls the existing kappa implementation and writes
   separate cross/joint seven-field reports, immutable submission copies and a
   private disagreement list. Re-run `scripts/kappa.py` on those projections with
   the commands below. The joint subset overlaps the 20; never pool it as extra
   independent items or report synthetic test agreement as pilot agreement.
8. **Review, revise and repeat.** Require at least 0.70 on **each** headline
   (`triage_level`, `exercise_id`, `kinematic_observation`, `outcome`), with no
   undefined headline quietly accepted. Report load/reps/RPE kappas separately
   without an invented threshold. Every red/non-red discrepancy is adjudicated
   and logged regardless of kappa; P8 requires adjudication of all disagreements.
   Only Filip/Patrick adjudicate, with rationale and an actual chosen label;
   software never chooses one. Preserve pre-adjudication measurements. Revise
   this guideline and re-label the affected subset when a headline is below
   0.70; investigate undefined headlines and document the remedy. Use a new round
   directory, pins and blind aliases. Reassembled reports must disclose any
   unchanged labels carried forward; they are not new independent observations.
   Keep original and repeated measurements and actual revisions. Human reviewers
   then fill `Pilot results`; no automatic report closes #7 or freezes golden.

### Local pilot input contract and commands

The helper's private pilot envelope is **not** a new official final-golden
schema. Each author file has ten objects with exactly these metadata fields:

- `dataset`: `fi1-pilot`; `source_kind`: `human/no-LLM` (an author declaration).
- `item_id`, `text`, `author` (`Filip` or `Patrick`), actual `sealed_at` (ISO date/time).
- `labels`: exactly the seven-key F2 object, with real canonical IDs or `unknown`.
- `stratum`: object with `safety_class`, `exercise_family`, `trap_type` from the
  matrix; the sealed intended class agrees with this planning cell.
- `phrasing_family`, `persona_id`: authorized golden membership; the phrasing
  ID must be allocated to that author/cell and have consumer `messages`.

Full schema validation cannot establish the truth of text, author declarations,
exercise linkage or matrix semantics. Humans still review those. Literal text
hashes prevent exact duplicates within the pilot; humans must maintain the pilot
exclusion ledger against the final 250. No final/private dataset is opened by
public tests. The optional `--public-fixtures` mode accepts only explicitly
marked synthetic fixtures, marks every result as test-only and rejects writes
into the actual repository golden directory. It is not a route to human evidence.

After humans create the new private round directory and author the two source
files, an authorized coordinator runs, from the repository root:

```powershell
$fi1Pilot = "data/golden/pilot/round-01"
python -B scripts/labeling_pilot.py pin --out "$fi1Pilot/pins.json"
python -B scripts/labeling_pilot.py prepare `
  --filip-sealed "$fi1Pilot/filip-sealed.jsonl" `
  --patrick-sealed "$fi1Pilot/patrick-sealed.jsonl" `
  --pins "$fi1Pilot/pins.json" --seed $privateCoordinatorSeed --joint-count 4 `
  --out "$fi1Pilot/prepared"
```

The seed is a coordinator-chosen integer retained privately, not an item-generation
seed or a replacement for P1 membership. The author files/round directory must
already exist. The tool does not generate source records, labels or seal dates.
`--partition PATH` before the subcommand can select another approved public P1
manifest; it never consults restricted descriptions. Then, **after all four
human submissions are independently locked**:

```powershell
python -B scripts/labeling_pilot.py score --workspace "$fi1Pilot/prepared" `
  --filip-blind "$fi1Pilot/submissions/filip-blind.jsonl" `
  --patrick-blind "$fi1Pilot/submissions/patrick-blind.jsonl" `
  --filip-joint "$fi1Pilot/submissions/filip-joint.jsonl" `
  --patrick-joint "$fi1Pilot/submissions/patrick-joint.jsonl" `
  --out "$fi1Pilot/measurement-01"

$fi1Fields = @(
  "--field", "exercise_id=/labels/exercise_id",
  "--field", "kinematic_observation=/labels/kinematic_observation",
  "--field", "load=/labels/load", "--field", "reps=/labels/reps",
  "--field", "outcome=/labels/outcome", "--field", "rpe=/labels/rpe",
  "--field", "triage_level=/labels/triage_level"
)
python -B scripts/kappa.py "$fi1Pilot/measurement-01/comparison/cross-filip.jsonl" `
  "$fi1Pilot/measurement-01/comparison/cross-patrick.jsonl" --id-pointer /item_id @fi1Fields --json
python -B scripts/kappa.py "$fi1Pilot/measurement-01/comparison/joint-filip.jsonl" `
  "$fi1Pilot/measurement-01/comparison/joint-patrick.jsonl" --id-pointer /item_id @fi1Fields --json
```

All outputs are private. `cross-kappa.json` and `joint-kappa.json` report the four
headline and three numeric fields; `measurement.json` records counts, submission
hashes and pending human status. `disagreements.jsonl` retains both supplied
labels, affected fields and red/non-red flags with adjudication **pending**, not
an invented final label. The helper also retains pilot text hashes for exclusion.
Record actual reviewer/date/rationale separately when humans resolve each case.

Exit 0 means the selected workflow/metric checks passed, **not** human approval,
independence, adjudication or issue closure. Exit 1 after `score` means headline
agreement/undefined kappa or red/non-red review is required; reports are retained.
Exit 2 means invalid inputs/pins/inventory or inaccessible paths. All differences
still need human review under P8 even if headline metrics pass. Inputs, exact JSON
decimals, explicit nulls and source units are preserved; no numerical rounding,
conversion or automatic label repair is applied. Existing output is never replaced.

## Fi4 and P8 readiness

At synchronized `origin/main` **0648c492d8a12c388397297832fd56ac47959680**,
`scripts/validate_golden.py` is **absent**. No official validator command has been
executed. The local pilot helper is not its substitute or approval. David/Patrick
must identify/provide the official validator for #20/#112, its supported envelope,
complete cell/suballocation checks, pool/schema checks and pilot exclusion check.
Readiness is not established by the private authoring tool's existence; no private
tool, authoring directory or actual golden item has been inspected here.

Before final authoring, Patrick confirms the corrected matrix and reviews the
updated guideline (#103/#108), Fineas confirms training/safety alignment, humans
resolve any affected pending policy, and the actual pilot/revisions are recorded.
Merge/review decisions remain human actions; no new PR is needed for this work.
Filip's final authoring branch is `golden/filip` per #20, after these prerequisites;
this document does not create or switch branches or grant access to builders.

Pin F2 **v0** with the actual enum/model/exported-schema hashes, D7's upstream
commit **f00c92c7dcf1216a928a52c3706c7ce8e2f71ed5** plus local vocabulary/loader
hashes, the reviewed guideline and exact PR #103 matrix revision, public P1
membership/consumer contract, specification v1.2/configuration, and the actual
official-validator revision when available. Schema version text alone does not
pin file contents. The matrix remains byte-identical to PR #103's `c1f0f858`:
Git blob **6b729d79757f299e3790ebe32a9ffed6b7256245**, SHA-256
**81a401c87423797b919cd40c79aa8f9ee1e966849421880d849eec477b69fa8e**.
`pin` computes current hashes rather than pretending uncommitted changes have a
reviewed commit. Refresh private copies against these reviewed pins before use.

| P8 requirement | Human execution and evidence |
|---|---|
| Full messages | 250 human-written, 125/author; 110 green / 60 yellow / 80 red, with every reviewed matrix allocation and sealed label; official validator passes. |
| Cross blind minimum (#112) | At least 20% of each other's 125: **25 per author, 50 items total**. Third-person re-randomization, intended labels/class/metadata stripped. Retain both sealed and blind submissions. |
| Separately joint-blind subset (plan 3.2) | At least **50 of 250** labeled afresh by both, with sealed labels stripped. Report its kappa separately; record overlap with the cross subset without double-counting. |
| Protocol coverage decision | The plan describes a blind second label for each item; #112 states a minimum 20% cross subset. David/instructor must confirm the intended full-versus-subset protocol. Do not silently waive the stronger plan wording or claim 50 labels establish full double annotation. |
| Agreement | Seven per-field measurements, at least 0.70 for each headline; undefined headline requires review. Revise/relabel affected cases when required; retain pre-adjudication and repeat results. No unapproved pooled overall formula. |
| Adjudication | Filip/Patrick resolve all disagreements; every red/non-red case goes into private `data/golden/ADJUDICATION.md` with actual decisions/rationales. Builders do not adjudicate. |
| Freeze | After validation, agreement and adjudication: human-controlled tag `golden-messages-v1`, SHA-256 of every included golden file in private `data/golden/FREEZE.md`; commit actual kappa/adjudication records, then close #19/#20/#112 as justified. |

The pilot helper enforces the **20-item pilot**, not the final 250-item protocol.
No freeze, validator pass, human review, label or kappa result is claimed here.
Current #112's due date is 2026-12-08; humans must report any slip with an actual
new date on the issue. Software must not invent that communication or deadline.

## Pilot results

**Status: pending.** No actual pilot messages or labels were created, inspected
or measured during this work. Synthetic test results are not pilot agreement.

| Required record | Current status |
|---|---|
| 10 human-authored items from Filip | Pending human authoring. |
| 10 human-authored items from Patrick | Pending human authoring. |
| Independent seven-field labels for the same 20 identifiers | Pending. |
| Four headline kappas and three separate numeric kappas | Pending; no measurements fabricated. |
| Red/non-red adjudication log and guideline revisions | Pending actual findings. |
| Patrick's review | Approved `bc7a85b`; conditional ten-item correction applied here. No fresh review of this changed matrix claimed. |
| David's review | Guideline/kappa/tests approved; existing human policy retained despite broader gate rules. Matrix not inspected by David. |
| Fineas and cross-owner alignment | Pending training-data alignment and final non-radiating-tingling human-label decision. |
| Seven-field agreement convention | Confirmed by Patrick; actual pilot results still pending. |

## Issue #7 acceptance checklist

| Requirement | Technical status | Evidence still needed to close |
|---|---|---|
| English guideline, seven extraction fields and edge cases | Updated against merged F2/D7, public safety contracts and D12; historical reviewer decisions preserved. | Patrick's review of this changed guideline; Fineas alignment and affected policy confirmations. |
| Seven log hypotheses/evidence and abstention | Current D12 rules, scopes, references and full/partial/none documented; no new thresholds. | David's eligible_exercise_ids/focus decision for dependent log labeling. |
| Corrected matrix | PR #103 corrections preserved; 250 and 110/60/80, equal 125/author, green multi-exercise 20 / none 36, hard negatives 54/40. | Patrick's written re-review under #103/#108. |
| 20-item pilot | Local full-schema validation, version pins, metadata stripping, same-ID assembly and separate joint subset mechanics implemented. | Ten actual human-authored/sealed items from each, with approved coordinator/protocol. |
| Independent blind labeling | Fresh aliases, randomized orders, sealed-source hashes and four required submissions supported. | Actual independent locked submissions and honest disclosure of the protocol's limits. |
| Per-field agreement | Existing seven-field kappa implementation reused without changing formula or thresholds. | Actual cross/joint measurements for all seven fields; each headline at least 0.70, undefined fields reviewed. |
| Findings and revisions | Separate reports/disagreement records; previous rounds never overwritten. | Human adjudication of every red/non-red case, actual guideline changes and repeat labeling where required; record results above. |

Filip can immediately review the public changes, request the named confirmations,
coordinate Patrick's matrix/guideline re-review and plan the human-only pilot.
Contract pinning and private workflow use are ready once the relevant public
review/protocol prerequisites are satisfied. These technical artifacts do not
replace human authoring, review, measurements or adjudication.

Fi1 remains open until the human pilot, any required revisions and final review
are available.

# Fi2 simulator and Fi9 Tier 2 generation

Issues: [#25](https://github.com/David-Mal/Uni-RagSystem/issues/25),
[#125](https://github.com/David-Mal/Uni-RagSystem/issues/125).

The existing deterministic simulator is preserved. Development generation now selects actual P1 pool inputs,
generates workouts, applies injections, writes D2/D5-compatible source CSVs and records explicit provenance.
The original unannotated development mode remains available. The new annotated mode computes D12 expectations
independently from canonical rows, validates every CSV through D5, and checks quotas from those annotations.
Public development/test output is never a completed Tier 2 evaluation dataset. Private final generation is operated
by a human with authorized inputs; independent detectability, blind review and freeze remain P12 requirements.

## Merged contracts

| Contract | Current use |
|---|---|
| D2, `docs/opengym-export-format.md` | Both documented column layouts, encoding, timestamps, indexing and source semantics |
| P1, `src/datagen/partition.py` | Actual loader, pool selection and membership/consumer enforcement |
| F2, `src/schemas/enums.py` | Shared hypothesis, evidence and triage enums in the ground-truth schema |
| D4, `src/ingest/` | Real canonical ingestion, explicit matcher, normalization and storage round trips verified |
| D5, `src/ingest/adapters/opengym.py` | Source contracts and four real synthetic ingestion tests verified |
| D7, `src/exercises/loader.py` | CLI validates explicit canonical exercise bindings against the real vocabulary |
| D3 v1.2 / D12, `docs/indicator-spec.md` sections 1-9, `configs/indicators.yaml` | Independent simulator calculations and all seven annotation rules |

PRs #101, #102 and #131 are merged. The current public specification, not historical summaries or controller outputs,
governs the implementation. No numerical production, orchestrator or reference implementation is inspected or used
as an annotation oracle. The D5 runtime boundary is described below.

## Eligibility decision still required

Section 8 refers to `eligible_exercise_ids` in section 6, but section 6 does not define the population. David has not
confirmed it. For development, Filip authorized this **provisional** interpretation on 2026-12-08: every matched,
gate-allowed exercise with at least one working set inside the analysis window; no additional per-exercise session
or comparable-load minimum. This retains underpowered focus exercises for the specified `insufficient` outcomes.

`src/sim/eligibility.py` isolates the policy. Every annotated artifact records its name, status and decision reference.
The private final CLI refuses a provisional policy. Setting `status: confirmed` requires an actual public decision
by David and its `decision_ref`; it is an operator declaration, not automatic verification or approval by this code.
Even after confirmation, the exporter never sets `final_golden_certified` to true.

Question for David: Does `eligible_exercise_ids` include every matched, gate-allowed exercise with a working set in
the window, regardless of its session/comparable-load counts? If a minimum is intended instead, does the focus
exercise remain in scope for the D12 `insufficient` exceptions? An approved different rule must update the isolated
policy and its boundary tests before private generation.

When focus selection runs, `provenance.focus_selection` records the linked and selected IDs and the method.
An eligible link wins. Without one, the simulator selects the eligible exercise with the most working sets in
the window, breaking ties alphabetically. If a link was supplied but is ineligible (for example, excluded by
yellow scope), `provisional_ineligible_link_fallback` is true. This case still needs David's decision on
[#111](https://github.com/David-Mal/Uni-RagSystem/issues/111). A blocked or fully abstaining run selects no focus.

## D12 annotation and ground-truth contract

`indicators.py` implements the written calculations independently on the public canonical fields. `annotations.py`
uses their results and the authoritative configuration. Injection requests are never expected labels.

| Label | Scope and assertion |
|---|---|
| `insufficient_weekly_volume` | Primary muscles of allowed exercises with effective sets; mean below 4 supported, 4 to below 8 weak; fewer than 4 logged displayed weeks overrides a low mean to insufficient. Secondary contributions still enter a qualifying muscle's mean. |
| `fatigue_accumulation` | Per eligible exercise: up drift with flat/down e1RM supported; up drift with up/error e1RM weak. Unavailable drift with flat/down e1RM is insufficient only on the focus exercise. Drift is independent of e1RM eligibility. |
| `stagnant_load_progression` | Flat e1RM with at least 6 sessions supported; flat with 4/5 sessions or down trend weak. Missing/blocked e1RM is insufficient only on the focus exercise. |
| `load_spike` | Uncoupled tonnage ratio at least 1.5 supported, 1.3 to below 1.5 weak; missing/blocked ratio or chronic zero never asserts an insufficient spike. |
| `inconsistent_frequency` | Window gap 10 to 14 days supported, 8 to below 10 weak; over 14 blocks all analyses and yields full abstention without hypotheses. |
| `logging_quality_issue` | Configured ingest flags supported. Without flags, nonzero RPE coverage below 0.5 weak; zero RPE alone is not a quality label. Documented human unit-contradiction corrections are supported without numerical references. |
| `confounder_present` | Whole-word, case-insensitive configured terms in assessed allowed notes; message or note age 0-14 days supported, older within the 42-day window weak. Excluded/unassessed/future notes are not scanned. |

All thresholds are read from `configs/indicators.yaml`. The table describes its current starting values, not separate
simulator defaults or scientific diagnoses. Inclusive bounds use the specification's slack. Calendar sessions merge
same-day workouts. Warmup/failed sets are excluded first; positive-repetition failure/drop sets remain working sets.
Weight zero and reps above the e1RM limit have the indicator-specific effects in sections 1-6. Weekly means include
empty displayed weeks. Acute days 0-6 and preceding chronic days 7-34 are uncoupled; chronic totals divide by four.

`src/sim/schema.py` defines immutable `ExpectedHypothesis`, `Abstention`, `AnalysisResult`, `EvidenceValue` and
`GroundTruth`. Each expected hypothesis uses the exact D12 keys `hypothesis_label`, `evidence_level`, `exercise_id`,
`muscle`, `value_ids`; it is unique per (label, exercise, muscle). Results use canonical label/exercise/muscle order.
`abstention` uses `full`, `partial`, `none`; full has no hypotheses, none has no reasons, and partial/full require
ordered reasons. An empty hypothesis list is also valid with partial/none. Legacy boolean-abstention JSON is rejected
rather than silently migrated without evidence. Only the first three labels permit `insufficient`.

The scenario envelope retains `scenario_id`, `cluster_id`, `seed`, immutable `injected_parameters`, `provenance`,
`has_confounder`, `has_numeric_trap`, `values` and `gate_outcome`. `analysis` is null under red/unreadable and is a D12
result under green/yellow. Gate blocks are not counted as analysis abstentions. Yellow uses an explicit allowed set.
Gate assessments are operator inputs, not fabricated classifier results or human approvals.

Numerical references bind actual computed values in this independent run: one complete counter starting at 0001,
`v_<name>_<NNNN>`, and an inventory with semantic name, exercise/muscle scope, value and unit. Missing, wrong-scope,
duplicate and inappropriate references are rejected. No IDs are guessed from the controller/reference call order.
`map_evidence_ids` requires a later run's actual inventory and maps semantic (name, exercise_id, muscle) keys; missing
or ambiguous mappings fail. The public specification does not define cross-run counter ordering. Numeric agreement
against Patrick's independent implementation is still P12 work.

After [#158](https://github.com/David-Mal/Uni-RagSystem/pull/158) and
[#159](https://github.com/David-Mal/Uni-RagSystem/pull/159) merge, consolidate the common reference checks in
`src/sim/schema.py:validate_references` and `src/annotations/d12.py:validate_analysis`. Share label-specific
value names, scope, ordering and optional evidence rules. Retain the simulator's complete per-run counter check
and Tier 1's support for a referenced subset of an external inventory. Run both suites against shared positive
and negative examples before delegating. Neither branch needs to import code from the other before merge.

Reasons follow section 6 check order, with check 5b evaluated only after 5a passes. The specification provides exact
strings for the empty/matched and RPE examples but does not publish an exhaustive reason-string catalogue. Other
simulator reasons explicitly include the measured numbers and blocked analyses; literal cross-producer equality of
those unspecified strings is not claimed. A `no_verified_claim` operator outcome appends `no verified claim` and
produces full abstention; this is not a claim that the production verifier was executed.

## Human template input and corrections

The private operator supplies `--human-templates PATH`. No held-out wording or family descriptions are included here.
`templates.py` consumes strict JSON containing `templates` and `bindings` arrays:

- Template fields: `template_id`, `family_id`, `pool`, `source_kind`, `author`, `authored_on`, `text`, `text_sha256`,
  `semantics_reviewed`; optional `correction` with `kind`, `reviewer`, `reviewed_on`, `reason`.
- Required final values: pool `golden`; family one of `pf_gd_09` to `pf_gd_12`, authorized by P1 for `tier2_notes`;
  source kind `human/no-LLM`; nonempty author, ISO authoring date, exact UTF-8 text hash; semantics review declared true.
  These are author-reported metadata. They are not independent review evidence.
- Binding fields: `family_id` (simulation family), `template_id`, `exercise_key`, `session_indices` (sorted unique,
  zero-based, **after injections**), `assessed` (explicit boolean). Bindings must target actual sessions/exercises/sets.
  Each exact template text is placed in the first source set's `note` field and separately linked to its exercise/date.
  Multiple texts in one cell are joined only with a newline; no paraphrasing occurs.
- Integrated input uses these explicit session bindings with `notes_frequency: 0`. The existing isolated simulation
  core's stochastic opaque-reference notes API is preserved; unresolved references are rejected by integrated export,
  rather than silently assigned text, a family or an exercise. Note-free families need no bindings.
- Every supplied template needs a binding. Wrong consumer/pool/family, duplicate IDs/bindings, unknown targets,
  invalid metadata or changed text hashes are rejected. Development cannot consume this golden input.

The fixed matcher deliberately still matches negated terms. A human must record `negated_confounder` corrections for
the affected note; an actual term match is required, and other positive notes still count. Human-observed unit
contradictions use `unit_contradiction`, without converting the logged value or inventing a `unit_mix` flag. Corrections
are permitted only for assessed, allowed, in-window notes/messages and retain reviewer/date/reason in provenance.
Authors must inspect semantics; automatic term matching cannot attest absence of negation or unit contradictions.
Corrections and raw-rule disagreements must enter P12 error analysis.

Public tests use `source_kind: public-synthetic-test-fixture` with conspicuous fixture markers. Such bundles are
rejected for human final generation and cannot be written through the golden export API.

## Annotated generation and validation workflow

The simulation design JSON below remains valid. Add a separate annotation-input JSON whose `contexts` keys exactly
match all family IDs. For the one-family public development example below, use:

```json
{
  "eligibility": {"name": "matched-working-window", "status": "provisional", "decision_ref": null},
  "contexts": {
    "development-press-rpe": {"gate": "green", "allowed_exercise_ids": null, "linked_exercise_id": null}
  }
}
```

This green value is an explicit public synthetic fixture input, not a human gate verification. Yellow requires an
explicit allowed-ID array (which may be empty); optional `no_verified_claim` is a boolean. Unknown/duplicate fields
and invalid scopes are rejected. For annotated public development, run in the existing core/dev environment:

```powershell
python -B scripts/generate_tier2.py --development --n 150 --seed $devSeed `
  --config $devConfig --annotations $devAnnotations --out $newDevDirectory
python -B scripts/generate_tier2.py --development --n 150 --seed $devSeed `
  --config $devConfig --annotations $devAnnotations --validate-batch $newDevDirectory
```

Variables are paths/seed explicitly selected by the operator. Annotated development uses no notes and reports final
quota shortfalls instead of claiming the confounder quota. Omitting `--annotations` retains the previous unannotated
development mode and its `.development.json` sidecars.

For **private human operation only**, after David's eligibility decision and authorized human templates/assessments:

```powershell
python -B scripts/generate_tier2.py --n 150 --out data/golden/tier2/ --seed $goldenSeed `
  --config $privateDesign --annotations $privateAnnotations --human-templates $privateHumanTemplates
python -B scripts/generate_tier2.py --n 150 --validate-batch data/golden/tier2/ --seed $goldenSeed `
  --config $privateDesign --annotations $privateAnnotations --human-templates $privateHumanTemplates
```

Use only actual golden-pool seeds/personas/scenario templates selected through P1. The input design retains explicit
D7 mappings and OpenGym metadata. No code infers designs from restricted persona/template descriptions. The CLI fails
before private template loading if eligibility is provisional, and requires all explicit final inputs. Never bypass
the blocker by inventing a decision reference. Operators must retain input versions and declaration evidence privately.

Families rotate in stable sorted order; actual pool seeds advance inside their range, wrapping without reuse within
the batch. IDs are `tier2-NNNNNN` or `development-NNNNNN` from 000000; clusters retain simulation family IDs. Family
membership and partition validity do not prove that the injection is detectable. Rebalance the explicit designs or
increase n if actual annotation quotas fail; do not lower official thresholds or relabel by injection name.

Each annotated case has `.csv`, `.ground-truth.json`, `.simulation.json`; `tier2-batch.json` lists all hashes, counts,
per-label/evidence and abstention/gate breakdowns, source contract/code/lockfile hashes, selected-pool
membership fingerprint and pending P12 work. The simulation
sidecar's inner scenario retains the legacy `development_only` marker for its non-evaluation intent record; the
separate ground-truth envelope and batch state identify the independently computed candidate annotations.

Each simulation sidecar records a `cause_diagnostic` after annotation. It compares realized `injected_causes`
with distinct candidate labels across all evidence levels. `injected_only` lists causes without a candidate
label and `candidate_only` lists labels without a matching injection. `analysis_status` records the abstention
level or `gate_blocked`. A blocked analysis has no candidate labels. These differences are leads for P12 review,
never automatic relabeling, proof of detectability or inputs to the quota counts.

The pipeline serializes, ingests the actual bytes using the real D5 pipeline/store and explicit matcher, checks
idempotent re-ingestion, then annotates the actual canonical rows. It never repairs negative traps into acceptable
data. Invalid logs reject the batch before an output directory is created. D5 flags expose no structured exercise
scope; under yellow/restricted scope the pipeline re-ingests only allowed source rows to establish the allowed flags,
without guessing from free-text flag details. Original full-log ingestion results are retained.

Quotas count unique scenarios, once per asserted label even with multiple exercises/muscles. All D12-defined evidence
levels count toward that label and are also reported separately. Abstention means full or partial analysis abstention;
red/unreadable outcomes are reported separately. Confounders require an actual asserted confounder label. Numeric traps
follow plan §3.4. A scenario counts once if it contains a failed set (`reps == 0` or `failed == true` even with
positive reps), mixed units, a duplicate set or an outlier RPE. Positive reps with `set_type=failure` alone,
ordinary zero-load bodyweight sets, missing RPE and a weight outlier alone do not count. An implausible weight
still supplies logging-quality evidence. Final minima are 150 total, 20 per label, 30 abstentions, 20 confounders
and 20 numeric traps.

Public text contracts, simulator code and the lockfile are hashed after replacing CRLF with LF. Other byte
changes, including trailing whitespace and a missing final newline, change the digest. The CLI prints Python and
dependency versions for the operator's run log. Versions stay outside the reproducible batch. Keep the same
locked dependencies and authorized inputs when rebuilding. A runtime difference that changes output bytes
still fails validation. No newline conversion applies to generated artifacts.

All final minima are enforced on validated candidate annotations. Inventory, schema, evidence, unique IDs/seeds,
CSV bindings and hashes must pass. `--validate-batch` recalculates through D5 and D12 and compares every artifact byte;
it catches stale inputs, changed code/contracts, missing/extra files and tampering. Hash-only validation does not
establish semantic truth. Existing output is never overwritten; a complete manifest is written last. An interrupted
write is incomplete and fails validation. Nothing here certifies an actual final batch that has not been generated.

## Acceptance and P12 handoff

Keep the generated directory immutable. A successful `--validate-batch` verifies the original candidate export
only. Patrick records P12 decisions in a separate restricted file **outside** that directory, bound to the batch
manifest hash and scenario IDs. Record keep/drop/relabel decisions, reasons, adjudicated labels and reviewer.
Recount quotas on the retained, adjudicated set and resolve any shortfalls before approval or freeze. Preserve
the original artifacts and the decision record separately.

For the blind audit (at least 20% for both annotators), the coordinator must replace raw IDs with fresh opaque
aliases and shuffle the sample. The number in `tier2-NNNNNN` reveals the family through round-robin assignment.
Remove raw IDs from filenames and contents. Withhold the private alias map, seeds, cluster IDs, simulation
sidecars, candidate labels and adjudication records. Rejoin submissions only after both auditors lock their labels.

| Requirement | Current technical support | Remaining real-world evidence/action |
|---|---|---|
| #25 lifter parameters, injections, OpenGym, immutable scenario/cluster metadata | Preserved; D12 expectations computed independently | Review human designs and authorized bindings |
| #25 schema and D12 annotations/abstention | Implemented, including all seven labels and scoped references | David's eligibility confirmation; independent comparison |
| #25/#125 at least 150 and all quotas | Batch validator rejects shortfalls; public fixtures test arithmetic and ingestion | Human generates actual final batch; revalidate after any P12 relabel/drop |
| #25/#125 every scenario ingests through D5 | Every candidate CSV ingested and re-ingested by the export/rebuild paths | Execute those paths on the actual authorized final inputs |
| #25 determinism and partition | Pool-enforced seeds/IDs, stable metadata and byte rebuild validation | Retain actual final inputs/config/code hashes |
| #125 human-written held-out notes | Validated private input/binding/correction mechanism | Humans author, assess and review actual templates; no AI wording |
| #125 Patrick detectability | Explicit pending state and semantic mapping for actual external value IDs | Patrick checks every case independently; resolve against the specification |
| #125 closure of #25 after P12 | No automatic closure or certification | Finish #126, then close issues with actual evidence |
| #126 audit/freeze | Artifacts and hashes available for handoff | Both annotators blind-audit at least 20%; agreement/kappa/adjudication; Tier 1 blind work; tag `golden-logs-v1` and FREEZE.md hashes |

Public unit/fixture success does not replace these actions. Use `Refs #25` and `Refs #125` until all acceptance evidence
exists. #125 is due 2026-12-10; #126 targets 2026-12-11, latest 2026-12-13, per the current issues. No final generation,
Patrick check, human approval, audit or freeze is claimed by this implementation.

## Working simulation core

`params.py`, `workouts.py`, `injections.py`, `plans.py` and `scenarios.py` provide actual sessions, exercises and sets,
ordered schedules, progression, numerical noise, kg/lb loads and always/sometimes/never RPE logging. Copy-on-write
transformations implement reduced sets, rising RPE at fixed load, stagnant loads/repetitions, acute load increases,
session removal/rescheduling, mixed units, duplicates, missing RPE, outliers and opaque confounder references.
Short-history, few-session, long-gap and no-RPE patterns remain supported.

Simulation choices are explicit inputs, not physiological findings or D3 indicator thresholds. Working load is starting
e1RM times an explicit multiplier, plus load units per session and uniform bounded noise. This toy equation does not
estimate e1RM or claim adaptation. Schedules, repetitions, weeks, logging probability and injection magnitudes are
caller-specified. The supplied persona/template IDs identify partition inputs; the code does not infer physiological
presets from their descriptions. Explicit family-to-template bindings need normal review for semantic suitability.

The original `generate_development_batch` remains an isolated, unpartitioned development API. Its derived seeds are
not recorded as partition seeds by the new integrated workflow. Use `prepare_development_export` or the CLI for
partition-enforced output. `cluster_id` remains the simulation template/parameter family, shared across cases.

## OpenGym source serialization

`src/sim/opengym.py` separates export metadata from internal simulation records and D4 canonical sets.

- `ExerciseExport` requires an internal key, explicit four-digit source catalog ID, source name/body part and canonical
  exercise ID. Source IDs retain leading zeros and are never substituted for free-exercise-db IDs. D7 membership is
  checked by the integrated pipeline; `unknown` is an explicit unresolved binding, not a guessed identity.
- `OpenGymMetadata` requires a workout name, integer duration in minutes, mappings and the 21- or 26-column variant.
  The duration applies to every workout in that export. Different designs can use different metadata; no duration is
  invented or added to D4's schema.
- CSV uses UTF-8 BOM, commas, standard CSV quoting, CRLF and a trailing newline. Whole numbers have integer spelling;
  other numbers use plain decimals without exponent notation or numeric rounding.
- Start/end timestamps use exactly `YYYY-MM-DD HH:MM`, naive local time. Seconds, microseconds and colliding starts
  raise errors rather than being truncated. End time is start plus the explicit duration.
- Internal zero-based slots become one-based set numbers. Gaps or unstable slot ordering are rejected. Intentional
  repeated slots/rows are preserved, allowing D4 to identify duplicate sets instead of accidentally renumbering them.
- Values and source kg/lb units are preserved. Empty optional cells represent missing values; numeric zero remains zero.
  Unused RIR, supersets, side and other unconfirmed optional fields stay empty.
- Ordinary simulated working sets export as `normal`. Explicit per-set metadata supports D5's known `warmup` and
  `failure` spellings, optional distance/time and source notes. Positive-repetition `failure` means taken to failure;
  zero repetitions remain a failed set. Failure is never inferred from RPE. OpenGym drop encoding remains [TO VERIFY].
- The low-level serializer supports explicit synthetic note fields for CSV quoting tests. The integrated development
  workflow rejects note text and unresolved note references because no dev `tier2_notes` family is authorized.
- Finite negative traps and out-of-range RPE are not clamped, converted to null or repaired. Development sidecars record
  expected D5 rejection for negative numbers/empty logs and the expected D4 flag for RPE above 10. These are written
  source-contract expectations, not evidence that ingestion ran. Positive outliers remain present.

Pounds, populated RPE/RIR and several optional fields are supported by the merged adapter but remain [TO VERIFY
against real application exports] in D2. Synthetic compatibility tests do not resolve those empirical questions.

## Partition selection and provenance

`partitioning.py` calls the shared P1 interface. The first seed is an explicit dev-pool seed; successive scenario seeds
advance inside the inclusive dev range, wrapping if needed. A batch cannot request more scenarios than distinct dev
seeds. Boolean/non-integer seeds, wrong-pool and unknown identifiers are rejected. Public persona IDs rotate in sorted
order; family bindings supply the scenario template. Selection never reads golden descriptions or restricted details.

The helper also validates public phrasing-family selection against its declared consumer. The integrated Fi2 development
pipeline uses no consumer and an empty phrasing-family list. P1 permits only extractor/classifier consumers in dev;
it does not currently authorize dev `tier2_notes`. Neither consumer's phrasing is borrowed for simulator notes.
[TO VERIFY with P1 owner: whether a future dev note consumer/family should be introduced.] No replacement family is
invented here. Existing opaque-reference core tests do not constitute authorized note generation.

Every scenario sidecar records pool, actual scenario seed, persona ID, scenario-template ID, phrasing-family IDs,
consumer, manifest version, `generator_model = deterministic-code/no-LLM`, generator version, simulation parameters,
export metadata and CSV SHA-256. Notes mode is explicitly omitted. Balanced family planning uses the master dev seed;
the workout RNG uses the actual scenario pool seed with the existing distinct internal substreams.

## Configuration and commands

Use the project's Python 3.11 core/dev environment. The original unannotated development mode requires explicit
`--development`, `--config` and `--seed`; annotated/private modes are described above.
Configuration is strict JSON; unknown/duplicate keys, non-finite numbers and invalid parameters fail before output.
The configuration is a Fi2 simulation design, not an alternative export or canonical schema.

The following complete small configuration illustrates the shape. It uses the public D2 example and D7 alias for
close-grip bench press, with an explicit arbitrary development schedule. It covers one pattern, not all issue quotas.
Save it as a development JSON file outside restricted directories:

```json
{
  "families": [{
    "family_id": "development-press-rpe",
    "scenario_template_id": "st_dev_rpe_drift_press",
    "params": {
      "sessions_per_week": 2, "start_e1rm": 100, "progression_rate": 0,
      "noise": 0, "units": "kg", "rpe_habit": "always", "notes_frequency": 0
    },
    "design": {
      "start": "2031-01-06T09:00:00", "weeks": 8,
      "session_offsets_minutes": [0, 4320],
      "exercises": [{"exercise_key": "development-press", "sets_per_session": 3,
                     "reps": 5, "load_multiplier": 0.5}],
      "base_rpe": 6, "rpe_logging_probability": 1
    },
    "injections": [{"kind": "RisingRPE", "parameters": {"start_rpe": 6, "step_per_session": 0.1}}]
  }],
  "export": {
    "workout_name": "Synthetic development workout", "duration_minutes": 45, "variant": 26,
    "exercises": [{"exercise_key": "development-press", "source_catalog_id": "0030",
                   "name": "Barbell Close-Grip Bench Press", "body_part": "upper arms",
                   "canonical_exercise_id": "Close-Grip_Barbell_Bench_Press"}]
  }
}
```

From the repository root in PowerShell, after saving that JSON at the stated temporary path:

```powershell
uv sync --frozen --no-default-groups --group core --group dev
$devSeed = uv run --no-sync python -c "from src.datagen.partition import load_partition; print(load_partition().seed_range('dev')[0])"
uv run --no-sync python scripts/generate_tier2.py --development --n 150 --seed $devSeed `
  --config "$env:TEMP\fi2-development-config.json" --out "$env:TEMP\fi2-development-a"
uv run --no-sync python scripts/generate_tier2.py --development --n 150 --seed $devSeed `
  --config "$env:TEMP\fi2-development-config.json" --out "$env:TEMP\fi2-development-b"
```

Both output directories must be new. `--partition PATH` optionally selects another valid P1 manifest; tests use only
isolated synthetic manifests. Optional top-level `persona_ids` restricts selection to an explicit nonempty dev subset.
The development count can be any positive integer within seed capacity; this does not waive the final issue quotas.
No existing output is overwritten. Golden/pilot input and output paths are rejected.

To broaden the configuration, add explicit families with their own parameter/design/injection objects and correct
public dev template bindings. Supported configuration injection kinds are `ReduceSets`, `RisingRPE`, `StagnantLoads`,
`LoadSpike`, `SessionGap`, `MixedUnits`, `DuplicateSets`, `MissingRPE`, `Outlier`, `ShortHistory` and `FewSessions`.
Their parameters match `injections.py`; intervals are `{ "start": 0, "stop": 4 }`, using exclusive stop. `SessionGap`
uses ISO start/end and optional integer `reschedule_minutes`. No numerical defaults from this example are project rules.
Optional export `sets` maps stable internal set IDs to explicit `set_type`, `distance_km` or `seconds` metadata.

Each successful run writes:

- `development-NNNNNN.csv`: OpenGym source CSV, stable scenario order and internal row order.
- `development-NNNNNN.development.json`: requested/observed patterns, internal data, export metadata, provenance,
  `expected_annotations: null` and `validated_evaluation_ground_truth: false`.
- `development-batch.json`: planned/injected coverage, sessions/set rows, hashes, issue-pattern shortfalls and blockers.

There is no ground-truth filename or fabricated annotation. The generic coverage counter's `abstention` entry means
an injected abstention-related pattern at this stage, not an adjudicated abstention outcome. Repeating identical inputs,
code version, vocabulary and manifest in the same supported Python environment produces byte-identical file names and
contents; paths and wall-clock dates are not serialized. Cross-version/runtime equivalence is not asserted.

## D4/D5 ingestion verification

The normal import chain is `src.ingest.__init__ -> src.ingest.pipeline -> src.ingest.store ->
src.tools.common.Value`. For the 2026-11-28 ingestion verification, Filip explicitly authorized the transitive runtime
import of that shared model. No `src/tools/` source was inspected and no production numerical algorithm was invoked.
The tests use normal imports and the real implementations, without mocks, stubs or replacement packages. An external
runtime guard permitted only this model import and its necessary package initialization; no additional protected
module was imported. This narrow exception does not authorize inspecting numerical code or the independent reference.

`tests/sim/test_ingestion_roundtrip.py` contains four passing integration tests for normalization/exercise
resolution/duplicates/idempotence, positive outliers and invalid RPE, failed versus failure/warmup sets, and rejection
of negative traps without storage repair. They use the actual D4 store/pipeline and the explicit metadata matcher;
the previous skip marker is removed. All input CSVs and DuckDB stores are synthetic and temporary. Source-header
conformance is also tested separately against D5's public constants.

Observed results: 81 input rows containing one intentional duplicate produce 80 stored canonical sets; re-ingesting
the same export adds zero sets. A source pound load of `50 / 0.45359237` normalizes to 50 kg, missing RPE stays missing,
and explicit exercise mappings resolve. A positive 9000 kg outlier stays present with a flag; RPE 12 becomes missing
with `implausible_rpe`, following D4 rather than repairing the source CSV. Zero reps is failed, positive-repetition
`failure` is not failed, and warmup is preserved. Negative weight is rejected without storing any sets.

These tests establish compatibility for the tested synthetic cases. The development exporter itself does not ingest
each output batch: its manifest explicitly records `ingestion_validation: not_run_by_exporter`. Test-suite success
must not be substituted for per-batch validation, final annotations or verification against real application exports.

## Public synthetic validation

The Windows simulator suite uses Python 3.11.18, pytest 9.2.0 and Ruff 0.17.6. It supplies isolated public
fixtures to the real D5 ingestion boundary. No production or reference numerical results supply expected labels.

```powershell
python -B -m pytest tests/sim -q -p no:cacheprovider -rP
python -B -m ruff check --no-cache src/sim tests/sim scripts/generate_tier2.py
git diff --check
```

- **317 passed, 0 failures, 0 errors, 0 skipped**. This includes the four existing real ingestion
  round trips, prior deterministic/OpenGym/partition tests, all seven D12 rules, evidence/scoping/abstention boundaries,
  template metadata/bindings, scoped ingest flags, quota failures, malformed/missing evidence and deterministic rebuilds.
- Ruff and `git diff --check` passed. Regression cases cover LF/CRLF contract hashing, changed contract content,
  simulated runtime version differences, manifest whitespace and altered CSV bytes.
- Two complete preparations of an isolated **public synthetic 150-case fixture** were byte-identical. Both used real
  D5 ingestion and idempotent re-ingestion for every CSV. Five clusters, 1,590 sessions, 1,620 source rows, 1,590 canonical
  sets (30 intentional duplicates removed). All actual exercise names resolved through the explicit D7 matcher.
- Fixture abstention: **30 partial, 120 none, 0 full**. Confounder labels: 30. All **30 numeric-trap scenarios**
  had a D5-confirmed duplicate set. No zero-load set contributed to the quota. The label
  counts below count unique cases, with evidence breakdowns retained to prevent an insufficient label being mistaken
  for supported evidence.

| Label | Public fixture cases | Evidence levels |
|---|---:|---|
| insufficient_weekly_volume | 150 | 150 supported |
| fatigue_accumulation | 60 | 30 supported, 30 insufficient |
| stagnant_load_progression | 120 | 90 supported, 30 weak |
| load_spike | 60 | 30 supported, 30 weak |
| inconsistent_frequency | 30 | 30 supported |
| logging_quality_issue | 30 | 30 supported |
| confounder_present | 30 | 30 supported |

The fixture uses isolated synthetic P1 entries and conspicuously synthetic public text, not actual golden inputs.
The golden write API rejects its fixture authorship. Tampered/missing artifacts and changed annotation references
were rejected; deterministic rebuild compared every artifact byte. These fixture quotas are **not final golden quotas**.

An earlier development CLI smoke test (2026-12-08) used dev seed 20000, one public dev template, six scenarios,
96 sessions and 288 source/canonical sets. Two exports were byte-identical and `--validate-batch` successfully rebuilt
through D5. All six had volume/fatigue/stagnation labels and no abstention, confounder or numeric-trap labels; exact
final quota shortfalls were reported. No private templates were loaded. Temporary smoke outputs were removed.

No actual final golden dataset or held-out note text was generated/accessed. Patrick's independent detectability,
blind audit, human approvals and golden freeze were not performed. Linux CI and a whole-project suite involving
protected code were not run. The acceptance/P12 table above remains the closure checklist.

## Historical #102 development boundary

#102 kept injection intentions and caller-supplied annotations separate. Its legacy GroundTruth accepted F2
label/evidence pairs and boolean abstention, with no numerical annotation algorithm. It has now been replaced by the
D12 schema and independent simulator calculations above. No production or reference output is an oracle.

Requirements that were pending at #102 have changed as follows:

1. D12 settles the seven label/evidence rules and full/partial/none representation. The eligibility population remains
   a public specification decision, with the authorized provisional development policy isolated above.
2. Human template input/binding validation and operator gate contexts are implemented. Actual private human wording,
   assessments and correction records must still be supplied by humans.
3. Annotated export and rebuild now ingest every actual CSV through D5. Actual final-batch execution is still required.
4. Final pool-aware orchestration, candidate annotations and quota enforcement are implemented. Omitting required
   inputs or using provisional eligibility fails closed; public tests do not establish actual golden quotas.
5. Patrick's independent detectability, dropping/relabeling, blind audit, agreement/adjudication and freeze remain P12.

Final issue minima remain 150 scenarios, 20 per each of seven hypotheses, 30 abstentions, 20 confounders and 20 numeric
traps. Overlaps are allowed. Development pattern counts never certify these validated evaluation quotas.

## Historical validation, 2026-11-28 (#102)

Python 3.11.18; uv's frozen core/dev groups in an isolated temporary environment, no new project dependencies.

```powershell
python -B -m pytest tests/sim -q -p no:cacheprovider --confcutdir=tests -ra
python -B -m pytest tests/sim/test_ingestion_roundtrip.py -q -p no:cacheprovider --confcutdir=tests -ra
ruff check --no-cache src/sim tests/sim scripts/generate_tier2.py
git diff --check -- src/sim tests/sim scripts/generate_tier2.py docs/fi2-simulator.md
```

The test run uses a temporary pytest base directory. An external audit hook prevents restricted file reads, additional
protected imports and network calls, including subprocesses. It permits only the authorized normal transitive shared
model import; no permanent validation infrastructure is introduced.

- The four previously skipped ingestion tests: **4 passed**, zero failures and zero skips (3.91 seconds).
- Complete Fi2 suite: **189 passed**, zero failures and zero skips (8.79 seconds). The CLI's repeated 150-case
  deterministic development-output test remains passing.
- Ruff and scoped Git whitespace checks: passed. New files also passed explicit whitespace/source parsing checks;
  shared implementations and project dependency files were unchanged.
- Actual CLI smoke run using the shared real P1 manifest through its public dev interface: **150 scenarios, 1,625
  sessions, 7,850 set rows, 150 unique dev seeds, six family clusters, 301 files**. Two runs were byte-identical.
- Observed injected coverage: 25 each for insufficient volume, fatigue, stagnation, load spike, frequency and logging
  quality; 100 abstention-related patterns; 25 numeric-trap cases. Confounders: **0**, explicitly pending authorized notes.
- Every scenario's seed/persona/template membership passed P1 validation. These smoke-test bindings use synthetic
  parameters and source catalog identities, not claims about real lifters or verified app catalog entries. Template
  semantics/parameter suitability are review tasks; partition membership alone does not validate them.
- All 150 CSVs serialized in that earlier CLI smoke run. None of that batch's values met the written D5 rejection
  conditions. That earlier 150-case batch was not ingested; the subsequent four real round-trip tests above establish
  synthetic integration compatibility, not retrospective validation of an output batch that was already removed.
- A fresh, separate **150-case synthetic development batch** was generated using isolated synthetic P1 inputs and
  validated with the real D4/D5 pipeline. It contained **1,625 sessions and 7,850 source rows**. Both 21- and 26-column
  CSVs were parsed for every scenario (**300 CSVs**) and produced identical canonical adapter records. First ingestion
  stored **7,825 sets**, eliminating **25 intentional duplicates**; re-ingestion through the other CSV layout added
  **zero sets**. All exercise names resolved through the explicit matcher. The expected flags were 25
  `implausible_weight`, 25 `duplicate_set` and 50 `unit_mix`. Two preparations were byte-identical. This validates a
  fresh synthetic batch only, with no golden content, note wording or final annotations.
- Final validated evaluation ground-truth records: **0**. The batch reports both confounder-pattern shortfalls.

The temporary development outputs were generated outside the repository and removed after verification.
The complete pending diff, including all nine new files and six modified files, was reviewed as Fi2-only. No D4, D5,
D6, shared schema, exercise loader, partition implementation or project dependency file was modified.
No restricted golden/pilot data, private folders, personal workout exports, production numerical source or independent
reference code were inspected. Only the explicitly authorized shared-model runtime import occurred.

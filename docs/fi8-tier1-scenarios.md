# Fi8: private human-operated Tier 1 workflow

Refs #124. Related #126. This document and `scripts/tier1.py` prepare the public
technical workflow; they contain no actual held-out planning matrix, personal
export, scenario, note or expected annotation. Passing the public synthetic tests
does not complete Fi8, establish human agreement or authorize a golden freeze.

## Requirements and dependency baseline

The authoritative requirements are [issue #124](https://github.com/David-Mal/Uni-RagSystem/issues/124),
[P12 #126](https://github.com/David-Mal/Uni-RagSystem/issues/126),
[the milestone plan](milestone2-architecture-and-plan.md) §§2.4, 3.4, 3.5 and 5.6,
[indicator specification v1.2](indicator-spec.md) §§1–9 and
[`configs/indicators.yaml`](../configs/indicators.yaml). Scientific interpretation,
consent, authoring, expected labels and adjudication remain human responsibilities.

| Requirement | Tier 1 | Tier 2, handled separately by Fi2/Fi9 |
| --- | --- | --- |
| Inputs | Authorized, anonymized real logs plus documented human edits | Simulator generation with authorized human-written held-out templates |
| Count | At least 60 scenarios | At least 150 scenarios |
| Abstentions | At least 20 annotated `full` or `partial` analysis abstentions | At least 30, under the separate Tier 2 contract |
| Other coverage | Confounders and numeric traps; report categories, without inventing numerical per-category quotas | Separate per-hypothesis, confounder and trap quotas |
| Expected labels | Filip's manually supplied D12 labels | Separate independent simulator/specification annotation contract |
| Independent review | Patrick independently labels **every** Tier 1 scenario | Detectability check of every item; blind audit of at least 20% by both |
| Statistical unit | Anonymized source **lifter**, shared by all edits/exports from that lifter | Separate simulator cluster contract |

Fi8 validates public D12 payloads with `src/annotations/d12.py` independently
of [PR #158](https://github.com/David-Mal/Uni-RagSystem/pull/158). After both
PRs merge, consolidate structural reference checks for scoped values, names
and ordering. Retain the producer's complete-run ID counters. Fi8 accepts
referenced subsets and must preserve the supplied IDs.

## Private execution and consent

Run the following workflow yourself, outside an AI-accessible workspace. Do not
upload personal exports, held-out notes, the private matrix or sealed annotations
to an assistant. Do not use a model to write, paraphrase or label them. Public
tests use only explicitly marked synthetic mechanical fixtures and opaque note
tokens; their annotations test structure, not scientific correctness.

Before selecting a source, verify actual authorization, consent and anonymization.
Record an actual consent reference, responsible human and date. Remove identifying
information from all relevant CSV cells and metadata before this workflow reads
the source. If an earlier source is changed, retain provenance to the authorized
anonymized revision and recompute its hash. Do not mistake a checked declaration
for evidence that software established consent or anonymization.

The CLI never searches for source logs or chooses edits. `source-index` and
`prepare` require an explicit source declaration and all three operator flags
before opening the selected file. Read-back validation uses the sealed source
snapshot, not the original source path. These snapshots are private artifacts.

The existing public `scripts/anonymize_opengym.py` is an optional human-only
preprocessing utility; Fi8 does not duplicate its date-shift/blanking operations.
It prints retained free text for human inspection, so run it only in the private
terminal and keep its output private. It does not prove anonymization or consent.
Any deliberate preprocessing must occur before pinning the selected source hash;
Fi8 then preserves the notes supplied in that authorized anonymized revision.

Use a dedicated clean checkout of the reviewed commit with Python 3.11 and
locked dependencies. Keep the same HEAD and contract files from preparation
through handoff. Restore that checkout for replay. Public text inputs including
the specification, configuration, schemas, vocabulary, headers, workflow and
lockfile use SHA-256 after CRLF to LF normalization. Runtime versions record
the preparation environment for diagnosis. Local patch differences alone do
not invalidate a round. Generated files including the saved version record
must match their sealed bytes exactly. Archive the originals and start a new
round after any substantive change.

```powershell
# HUMAN TERMINAL ONLY. Supply a separate private checkout that AI cannot access.
$privateRoot = Read-Host 'Absolute path of the private checkout'
Set-Location -LiteralPath $privateRoot
$py = Join-Path $privateRoot '.venv\Scripts\python.exe'
$work = Join-Path $privateRoot 'private-tier1-work'
$golden = Join-Path $privateRoot 'data\golden\tier1'
& $py scripts/tier1.py --help
```

All input JSON is UTF-8. JSONL has one object per line, no blank rows or duplicate
JSON keys. Schema fields below are required unless a default is described; use
explicit `null` or empty arrays when applicable. Extra fields are rejected.
Output directories must be new: the workflow never overwrites an earlier round.

## Human planning and source registry

Create a **private**, human-written `planning.jsonl` and `sources.jsonl`; no public
matrix generator is provided. Keep intentions separate from sealed labels.

| Planning field | Human input |
| --- | --- |
| `scenario_id` | Unique stable scenario identifier |
| `source_log_id`, `cluster_id` | Registry source and anonymized source-lifter identity |
| `intended_hypotheses`, `intended_abstention` | Planning intent only; canonical labels and a boolean |
| `confounders`, `numeric_traps` | Intended category arrays, without expected labels in blind inputs |
| `documented_edits`, `author` | Preparation references/descriptions and actual human author |
| `preparation_status` | `planned`, `prepared` or `validated` |
| `annotation_status`, `review_status` | `pending`/`sealed`; `pending`/`submitted`/`adjudicated` |
| `prepared_directory` | Explicit prepared artifact directory, or `null` before preparation |

Source declarations have `source_log_id`, `cluster_id`, explicit `path`, source
`sha256`, `source_kind: authorized-anonymized-log`, booleans `authorized`,
`anonymized`, `consent_confirmed`, and actual `consent_ref`, `confirmed_by`,
`confirmed_at` (ISO date/time). `exercise_mappings` maps source exercise **names**
to canonical D7 IDs or `unknown`. A four-digit OpenGym catalogue ID is not a D7 ID.
Resolve mappings explicitly using the public D7 vocabulary. Do not infer identity
from an edited scenario. Exports from the same lifter must share `cluster_id`;
the validator rejects assigning different clusters to identical source hashes.
Only humans can confirm that different exports really came from the same lifter.

Plan at least 60 with at least 20 genuine abstentions. Plan §3.4 restricts
both planning and annotation categories to the following vocabulary.

- Confounders include `sleep_loss`, `illness` and `travel`.
- Numeric traps include `failed_reps` (zero reps or explicit `failed=true`,
  including positive reps), `unit_mix`, `duplicate_set` and `outlier_rpe`
  (covers #158's `implausible_rpe` and `out_of_indicator_range_rpe`).

Normal zero-load bodyweight sets, a failure set type alone, missing RPE or
implausible weight alone do not count as numeric traps. Humans verify the
categories. Counts come from annotations without per-category minima.
Red/unreadable gate cases do not count as analysis
abstentions. Recheck coverage after adjudication or dropping items.

```powershell
& $py scripts/tier1.py plan-check --inventory "$work\planning.jsonl" --sources "$work\sources.jsonl" --draft
# Remove --draft when the intended inventory contains at least 60 items.
& $py scripts/tier1.py plan-check --inventory "$work\planning.jsonl" --sources "$work\sources.jsonl"
```

## Explicit preparation of each selected scenario

For one selected source, copy its declaration into a private `source.json`.
Pin the SHA-256 using `Get-FileHash -Algorithm SHA256` on that explicitly chosen
anonymized file. Indexing reports stable 1-based row IDs, row hashes, dates and
source catalogue IDs, without echoing notes.

```powershell
& $py scripts/tier1.py --confirm-authorized --confirm-anonymized --confirm-consent source-index --source-spec "$work\source.json" --out "$work\source-index-round1"
& $py scripts/tier1.py --confirm-authorized --confirm-anonymized --confirm-consent prepare --source-spec "$work\source.json" --recipe "$work\recipe.json" --out "$work\prepared\chosen-scenario-round1"
```

Human-written recipe fields are `scenario_id`, `source_log_id`, `author`,
`prepared_at`, inclusive calendar `start_date`/`end_date` or `null`, `edits`,
exact `message` or `null`, `message_human_written`, optional-null `as_of` and
`bodyweight_kg`, and `validation_expectation: ingestible|unreadable`. Dates use ISO
format; no clock-dependent default is substituted. Bodyweight is a finite number
when supplied. Message and note content must be independently human-written.

Every edit records `operation`, `row_id`, `expected_row_sha256`, `changes`,
`added_row`, `after_row_id`, `reason`, `author`, `at` and `notes_human_written`.
Use `null` for inapplicable fields. All CSV cell values are literal strings.

| Operation | Exact operator input |
| --- | --- |
| `update` | Original 1-based row ID, hash of its current contents, explicit existing-column changes; other action fields `null` |
| `remove` | Original row ID and current hash; changes/addition/anchor `null` |
| `add` | Every source column and literal value in `added_row`; original row/hash/changes `null`; `after_row_id` selects a retained original row, or `null` inserts first |

Edits apply sequentially after date selection. Repeated edits to a row require
its new current hash. The canonical row hash is SHA-256 of sorted-key compact
ASCII JSON with one trailing LF, as produced by `src.tier1.common.encode`.
Additions do not acquire an invented source row number. Removals do not silently
renumber sets: supply any needed follow-up updates yourself. Output CSV uses the
documented 21/26-column layout, UTF-8 BOM and CRLF. Supplied note/message strings,
including punctuation and embedded newlines, are preserved; CSV quoting may be
serialized differently. Original source bytes are retained unchanged.

Each preparation stores source and output snapshots, source declaration, exact
recipe/input, window removals, edit audit, D2 structure issues, actual D5 runtime
result and artifact hashes. D5 runs in a temporary local store and re-ingestion
must add zero sets. It never supplies expected hypotheses. An ordinary scenario
must pass D2 checks and D5. An intentional unreadable scenario must actually be
rejected by D5; naming it unreadable does not establish that result. Unresolved
OpenGym observations remain in the public format specification; unsupported
layouts are rejected rather than guessed or silently repaired.

## Manual D12 annotation and sealing

Filip supplies one private annotation per prepared scenario. The envelope contains
`scenario_id`, `source_log_id`, `cluster_id`, exact `csv_sha256`, `annotator`,
`sealed_at`, `annotation_origin: human-manual`, separate `gate_outcome`, `analysis`,
`values`, `evidence_origin_ref`, `reason_checks`, `allowed_exercise_ids`,
`eligibility`, `coverage` and `human_correction_records`.

Apply the current public specification by hand. Preserve all seven labels in
canonical order: insufficient weekly volume, fatigue accumulation, stagnant load
progression, load spike, inconsistent frequency, logging quality issue and
confounder present (their machine spellings are the F2 `HypothesisLabel` enum).
Per-muscle, per-exercise and log scopes, focus-exercise conditions, levels and
when not to assert a label come from §8. Do not label scenario intent as an outcome.
`insufficient` is available only for the first three labels, exactly where D12
permits it. The software validates structure and references, never the numerical
threshold application, scientific interpretation or annotation completeness.

`analysis` is the published D12 object: `hypotheses` entries each contain exactly
`hypothesis_label`, `evidence_level`, `exercise_id`, `muscle`, `value_ids`; and
`abstention` contains `abstain` (`full`, `partial`, `none`) and `reasons`.
Keys `(hypothesis_label, exercise_id, muscle)` must be unique and canonically
ordered. `full` has no hypotheses; `none` has no reasons. `partial` and `full`
require ordered reasons. Red/unreadable gates have `analysis: null`, empty values
and empty reason checks; they are not fabricated full-abstention analyses.
Yellow requires an explicit `allowed_exercise_ids` array and excludes other
exercise hypotheses. Humans must also exclude unassessed/excluded notes.

`reason_checks` records the failed §6 checks in order: `matched_exercises`, `gap`,
`history`, `sessions`, `rpe_coverage`, `comparable_load`; `no_verified_claim` is
reserved for that published verifier outcome. Each code has one untouched reason
string. Check 5b is not evaluated after failed check 5a. The public specification
does not publish a complete numbered reason-message registry, so these are local
check metadata, not a new official reason vocabulary.

Every supplied evidence record has `value_id`, `name`, finite numeric `value`,
`exercise_id`, `muscle`, nullable `unit`. Record the actual provenance of that
inventory in `evidence_origin_ref`. IDs must be actual public-format IDs, bound
to the right names/scopes and listed in D12 order. Do not invent IDs, reconstruct
another producer's counter or map independently allocated IDs by guesswork.
Reference discrepancies are retained for human audit. If an authorized public
ID/provenance mapping is unavailable, stop that annotation at an explicit blocker;
do not use a simulator, production controller or reference output as a label oracle.

`eligibility` is `{status: pending|confirmed, decision_ref: null|actual-reference}`.
David has not answered the `eligible_exercise_ids` population/focus-insufficiency
question in #111. This workflow assigns no eligibility policy. Record any human
provisional interpretation explicitly in private annotation provenance and retain
`pending`; per-exercise labels with pending scope are listed for P12. Do not
certify the final golden interpretation until David confirms it. Confirmation
requires an actual decision reference, not a software declaration.

`coverage` contains human-assessed `confounders`, `numeric_traps` category arrays
and `rationale`, independently of the planning fields. `human_correction_records`
is an array with `kind` (`negated_confounder` or `unit_contradiction`), `input_ref`,
`reviewer`, ISO `at` and `rationale`. D12 requires these human corrections/error
analysis; software neither detects the prose condition nor invents corrections.

Mark the private planning records prepared/sealed, then seal a new round:

```powershell
& $py scripts/tier1.py seal --inventory "$work\planning.jsonl" --sources "$work\sources.jsonl" --annotations "$work\filip-original.jsonl" --author 'Filip George Bumbar' --out "$golden\sealed-round1"
& $py scripts/tier1.py validate --batch "$golden\sealed-round1"
Get-FileHash -LiteralPath "$golden\sealed-round1\tier1-batch.json" -Algorithm SHA256
```

Sealing checks exact scenario/label inventories, source-lifter bindings, 60/20
minima, annotated confounder/trap presence, all artifact hashes and D5 readability.
Identical CSV/context groups are reported for human review, not silently deleted
or counted as independent lifters. Source/annotation snapshots are never overwritten.
For the authorized human round, post only the round identifier and SHA-256
of `tier1-batch.json` on [#124](https://github.com/David-Mal/Uni-RagSystem/issues/124)
before distributing the blind package. Verify that digest before review and
handoff. Keep a read-only private archive. The seal provides no encryption.
Keep labels private until Patrick locks his independent submission and the
coordinator records its digest. Only then publish the sealed labels through
the project's authorized private-data procedure. Never attach them to the issue.
SHA-256 detects changes against a trusted pinned hash; it is not an immutable
filesystem, human signature or proof of consent. If anything changes, create a
new explicit round and repeat the affected blind review.

## Full independent blind review and adjudication

Choose a private integer seed and export all scenarios:

```powershell
$blindSeed = [int](Read-Host 'Private rerandomization seed; keep it with the coordinator')
& $py scripts/tier1.py blind --batch "$golden\sealed-round1" --reviewer 'MarchisPatrick04' --seed $blindSeed --out "$work\blind-round1" --coordinator-out "$work\coordinator-round1"
```

Use Patrick's agreed identity. The operator-supplied name cannot establish
independent review. Send **only** `blind-round1`. Keep the batch, share,
coordinator and result directories disjoint with no nesting. Never share
their parent or the private P12 handoff. Keep `coordinator-round1\coordinator.json`
private because it maps
randomized aliases back to original scenario/source/lifter IDs and includes the
seed and trusted parent-manifest hash. All derivatives of one lifter keep one
blind lifter alias. No original labels, planning intentions, edit reasons,
consent/source paths or outcome reports enter `blind-round1`. Scenario CSV bytes and
necessary message/date/bodyweight/D7 mappings remain intact for independent
annotation. No evidence-value inventory is supplied as an expected answer.

Before sharing, humans must check anonymization and ensure that workout names,
messages and other retained input fields do not encode expected-outcome hints.
Semantic hints cannot be safely stripped automatically without altering the
scenario. Software removes the defined metadata; it cannot establish human
independence, erase author memory or prove that retained prose is blinded.

Patrick independently supplies the same annotation envelope using the blind
scenario/source/lifter aliases and CSV hashes, with his own actual evidence
inventory/provenance. Do not send Filip's original labels or use them to populate
Patrick's private annotation input. Exactly every scenario must have one second
annotation. The 20% Tier 2 audit rule does not apply here.

```powershell
& $py scripts/tier1.py review --batch "$golden\sealed-round1" --blind-package "$work\blind-round1" --coordinator "$work\coordinator-round1" --annotations "$work\patrick-independent.jsonl" --out "$work\comparison-round1"
```

Keep the raw submission and both annotations. Pending adjudication and
consensus changes use semantic labels. Compare corrections by `(kind, input_ref)`
and allowed exercises as an unordered collection. Retain reviewer, time and
rationale as provenance. Review and handoff include `evidence-inventories.jsonl`
with both inventories and scoped references for each pair. Inspect those
separately. Different IDs, numbering or value formatting alone cannot trigger
label adjudication. Each submission must pass D12 reference validation.

Review intake rejects any extra file in the share folder as well as altered or
missing expected artifacts. Do not copy coordinator or author metadata into it.

P12 requests kappa, but no public approved convention specifies the observational
unit/absence encoding for scoped multi-label hypotheses and evidence, weighting,
unreadable handling or acceptance threshold. Patrick owns the agreement proposal in #126.
Wait for the approved convention before official measurements. `review --descriptive-gate-kappa` can optionally
call the existing `scripts.kappa.cohens_kappa` arithmetic on paired green/yellow/red
gates, reporting excluded unreadable pairs and no threshold. That diagnostic is
not complete Tier 1 agreement. Do not apply Fi1's message headline threshold or
invent an official multi-label score. Do not report synthetic diagnostics as human
agreement. Preserve the pre-adjudication labels for the approved measurement.

Both humans inspect every disagreement and provide adjudication records containing
`scenario_id`, both actual `reviewers`, ISO `decided_at`, `rationale`, and the complete
`final_annotation`. Supply a complete human final annotation file for all scenarios;
the program never chooses one annotator's labels. Changed consensus labels also
require a documented decision. Unresolved records remain explicit in the handoff.

## P12 handoff and issue closure

```powershell
& $py scripts/tier1.py handoff --batch "$golden\sealed-round1" --blind-package "$work\blind-round1" --coordinator "$work\coordinator-round1" --review-results "$work\comparison-round1" --final-annotations "$work\human-final.jsonl" --adjudications "$work\human-adjudications.jsonl" --out "$work\p12-round1"
# Once an actual approved agreement report exists, repeat into a NEW output folder:
& $py scripts/tier1.py handoff --batch "$golden\sealed-round1" --blind-package "$work\blind-round1" --coordinator "$work\coordinator-round1" --review-results "$work\comparison-round1" --final-annotations "$work\human-final.jsonl" --adjudications "$work\human-adjudications.jsonl" --agreement-report "$work\actual-agreement.json" --out "$work\p12-round2"
```

An external agreement report records nonempty `metric_definition`, actual
`approval_ref`, `reported_by`, nonempty `results`, and `input_hashes` containing
`author_annotations_sha256` for sealed `annotations.jsonl` and
`reviewer_annotations_sha256` for comparable `second-annotations.jsonl`.
Hashes must match. These are provenance fields; the program does not validate
that the referenced approval occurred or that a reported measurement is correct.

The handoff keeps the private coordinator map and exact blind inputs, source-lifter cluster counts, all source/annotation hashes,
exact round pins, full second-label coverage, human final labels, adjudication
records and pending decisions. Final 60/20 and category checks run again against
the supplied final labels. The report always states that software has not
certified the dataset, human semantics or consent, and has not performed a freeze.

Filip and Patrick must then verify unresolved decisions, human agreement and
adjudication, review cluster-based statistical limitations and separately complete
Tier 2 detectability/audit. No minimum independent lifter count or effective sample
size is invented from the 60 edited scenarios. P12's humans prepare the actual
audit/kappa tables, `data/golden/FREEZE.md` with final hashes and the
`golden-logs-v1` tag under the team's authorized process. This CLI does not commit,
push, tag, approve, run the reference implementation or combine Tier 2 output.

Issue #124 can close only after actual authorized human preparation and annotation,
at least 60 real-log/hand-edited OpenGym scenarios, at least 20 genuine annotated
abstentions, confounder/trap coverage, human-only notes, sealed labels committed
under `data/golden/tier1/`, and full independent Patrick annotation with required
adjudication/evidence. P12 freeze has its own acceptance criteria. Technical
synthetic tests fulfill none of these human dataset-evidence requirements. If the
10 December authoring target is not reachable, humans must report the slip and
new date on #124; the 60-item requirement remains.

## Permitted public validation

Run only the synthetic/public contracts; do not substitute private data paths.

```powershell
& $py -B -m pytest tests/tier1 tests/test_kappa.py tests/schemas/test_schemas.py tests/exercises/test_loader.py tests/sim/test_opengym.py tests/sim/test_ingestion_roundtrip.py -k 'not test_both_layouts_match_the_merged_d5_header_contract and not test_failure_and_warmup_canonical_semantics' -q
& (Join-Path $privateRoot '.venv\Scripts\ruff.exe') check src/annotations src/tier1 scripts/tier1.py tests/tier1
git diff --check
```

The implementation uses only the permitted `ingest_workout_log`, `IngestError`
and `open_store` runtime boundary for D5. It does not inspect ingestion source,
production numerical/controller code or protected reference tests, and does not
use them as an annotation oracle. Source ID/consent provenance, semantic label
correctness, true blinding, approved multi-label agreement and final freeze
require actual external human evidence.

The command deliberately deselects one existing test that reads an ingestion
implementation to extract constants and one that directly calls an adapter,
outside this task's narrower pipeline/store runtime boundary. Fi8's own tests
exercise both documented layouts through that permitted boundary instead.

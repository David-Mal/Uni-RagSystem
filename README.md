# Heuristic Load & Fatigue Analyzer

Why might a lift have stalled? This research prototype reads OpenGym, Strong or Hevy
strength logs and reports training patterns with supporting measurements. It can
exclude an exercise, ask for clarification, abstain when history is insufficient,
or stop at the safety gate. Hypotheses describe associations. They do not establish
causes. The system gives no medical, injury, diet or technique/form advice.

## Quick start on Windows or Linux

Install Git and [uv](https://docs.astral.sh/uv/getting-started/installation/).
Use PowerShell or a Linux shell. The first sync needs access to Python and the
locked packages. For a pre-merge rehearsal, check out the Fi12 revision provided
by the presenter before syncing.

```sh
git clone https://github.com/David-Mal/Uni-RagSystem.git
cd Uni-RagSystem
uv sync --locked
uv run python scripts/demo.py --case red
```

Run commands from the repository root. The red case should show the fixed referral
and no analysis tools. No export, account, model download or GPU is needed.

[pyproject.toml](pyproject.toml) selects Python 3.11 and four default groups.
`core` provides ingestion and schemas, `rag` includes Chroma and BM25, `mcp`
provides the tool protocol, and `dev` includes pytest and Ruff. Keep [uv.lock](uv.lock)
unchanged for reproduction. Optional `uv sync --locked --group embed` installs
the embedding stack. `uv sync --locked --group ml` adds GPU training dependencies.
Skip both for this demo.

## Checkpoint demo

```sh
uv run python scripts/demo.py --case green
uv run python scripts/demo.py --case yellow
uv run python scripts/demo.py --case red
```

| Case | Synthetic input | What to look for |
| --- | --- | --- |
| Green | Six weeks at constant load and reps with increasing perceived effort (RPE) | Supported fatigue accumulation and stagnant load progression with tool values |
| Yellow | Same sessions with a discomfort note on the final squat set | Squat is excluded. Bench analysis continues with a disclaimer |
| Red | One session and a message reporting dizziness | The gate stops before the agent. No analysis labels or tool calls |

Each [synthetic case](data/fixtures/demo/) pairs a Hevy-format CSV with a UTF-8
message of the same name. The two longer logs simulate three sessions per week
with four sets each of bench press and squat. These are demonstrations, not
evaluation samples. Use only these public files for rehearsal.

**Gate behavior.** Green and yellow explicitly supply the existing demo signals
that return green for both models. The real rules still run and the squat note
triggers yellow. Missing signals would otherwise make even a neutral message
at least yellow. Red runs with both models unavailable. An `unassessed_by_model`
warning is expected. The dizziness rule triggers red. This does not measure a
trained classifier or extractor. Never use stub signals to assess real inputs.

Append `--json` to see labels when present. Default transport is MCP over stdio.
Use `--in-process` to exercise the same cases without a child server. Named
cases fix their own path, message and signals. The original positional export,
`-m`, `--controller`, `--stub-models` and no-argument mode remain available
separately. For example, to observe the ordinary fail-safe on a public input:

```sh
uv run python scripts/demo.py data/fixtures/demo/red.csv -m "I felt dizzy during my last set."
```

## Architecture

[Component diagram](docs/diagrams/architecture-components.mmd) from the
[design plan](docs/milestone2-architecture-and-plan.md). It shows the target
architecture, including optional and planned components.

```mermaid
flowchart LR
    UI["Front end: CLI, Streamlit or notebook"] --> ORC["Orchestrator: fixed stage order"]
    subgraph ST1["Stage 1: Ingestion"]
        ING["Adapters + normalization"] --> MER["match_exercise_rag cascade"]
    end
    subgraph ST2["Stage 2: Note extraction + Safety gate"]
        RUL["Deterministic rules, high recall"]
        EXT["SLM extractor: QLoRA + constrained decoding"]
        CLS["Triage classifier: separate fine-tune, other family"]
        AGG["Max severity + fail-safe policy"]
        RUL --> AGG
        EXT --> AGG
        CLS --> AGG
    end
    subgraph ST3["Stage 3: Agent loop"]
        AGT["Agent controller A, B', B or C"]
        MCPS["MCP server: 7 deterministic tools"]
        AGT <-->|"closed action schema"| MCPS
    end
    subgraph ST4["Stage 4: Claims + verification"]
        VER["output_verifier"]
        REN["Deterministic renderer"]
        VER --> REN
    end
    ORC --> ING
    ORC --> RUL
    ORC --> EXT
    ORC --> CLS
    AGG -->|"red: fixed referral"| ORC
    AGG -->|"green or yellow + allowed sets"| AGT
    AGT -->|"JSON claims"| VER
    VER -->|"fail: one retry"| AGT
    REN --> UI
    MER --> DUCK[("DuckDB: sets, values, provenance")]
    MCPS --> DUCK
    MCPS --> CHR[("Chroma: exercise + synthesis chunks")]
    EXT --> CAC[("Extraction cache by note hash")]
    KDOC[("Knowledge docs + SOURCES.md")] --> CHR
    VER --> DUCK
    VER --> CHR
    classDef det fill:#dbeafe,stroke:#1e40af,color:#111
    classDef model fill:#fde68a,stroke:#92400e,color:#111
    classDef store fill:#e5e7eb,stroke:#374151,color:#111
    class UI,ORC,ING,MER,RUL,AGG,MCPS,VER,REN det
    class EXT,CLS,AGT model
    class DUCK,CHR,CAC,KDOC store
```

[Controller A and the orchestrator](https://github.com/David-Mal/Uni-RagSystem/issues/119)
ingest the export, run the gate, restrict the agent to allowed exercises and
return verified output through the current orchestrator rendering path.
[Dedicated M10 integration](https://github.com/David-Mal/Uni-RagSystem/issues/117)
is pending. The checkpoint does not demonstrate trained controllers, a production
knowledge index or final M10 rendering. See the [indicator specification](docs/indicator-spec.md)
and [gate rules](configs/gate_rules.yaml).

## Reproduce and test

Record `git rev-parse HEAD`, `uv --version` and `uv run python -V`. After sync,
disconnect from the network and run each case in a fresh process. For example:

```sh
uv run --offline --locked python scripts/demo.py --case green --json
uv run --offline --locked pytest -q tests/test_demo.py tests/gate
uv run --offline --locked ruff check scripts/demo.py tests/test_demo.py
git diff --check
```

The tests check gate outcomes, exercise scope, the referral, CLI compatibility
and in-process operation without external connections. Compare label names and
exercise scope with the table. Time each standard command from launch through
exit, including startup, aiming for under 30 seconds per case on CPU. Use
`Measure-Command { uv run python scripts/demo.py --case green | Out-Host }`
in PowerShell or `time uv run python scripts/demo.py --case green` on Linux.
Repeat for yellow and red.

The full CI commands are `uv run pytest` and `uv run ruff check`. Follow
[CONTRIBUTING.md](CONTRIBUTING.md) and respect data and implementation
independence boundaries. Use the scoped commands above for checkpoint work.

## Independent rehearsal and fallback recording

1. Have another member use a fresh clone at the same revision. Repeat setup
   and the offline checks on Windows and Linux. Record OS, CPU, revision,
   versions, timings, exit codes and observed outcomes on
   [#141](https://github.com/David-Mal/Uni-RagSystem/issues/141). Flag any
   discrepancy and repeat after renderer integration.
2. Close unrelated windows, hide notifications and use a large terminal font.
   Capture only the terminal. Run green, yellow and red in order with the
   commands, model disclosures, exclusions and complete referral visible.
3. Play the recording back offline and check readability. Keep a local copy
   on the presentation laptop. Share it through team-approved storage, verify
   teammate access and post the link in an issue comment. Keep video out of Git.

## Results so far

See [results and reproduction notes](docs/results/), including
[exercise matching](docs/results/week9_matching.md) and
[E1 pruning](docs/results/week9_e1_pruning.md). Check each report's scope
and audit status. Demo outputs illustrate control flow and provide no estimate
of generalization or safety accuracy.

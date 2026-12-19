# results/

Results of the experiments of plan §7, committed so that every number in `docs/results/` and in the report can be
traced to the run that produced it (plan §8.1). How to produce them: `docs/training-runbook.md`.

## Layout

```
results/
  <experiment>/                 E1 ... E8 (plan §7)
    <kind>/                     what was run, e.g. smoke, dev, golden, classifier
      <run_id>/                 one run; run_id = start time YYYYMMDD-HHMMSS, or a readable name for evaluations
        config.yaml             the config the run used, after command-line overrides
        run_manifest.json       provenance: commit, git_dirty, config / data / adapter hashes, model revision, GPU, time
        metrics.json            the run's own metrics (metrics_partial.json when the harness adds the rest)
        ...                     logs, predictions, figures; eval/ for the harness output of an evaluation
```

Current folders:

- `E1/dev/`: retrieval on the dev questions.
- `E3/smoke/<run_id>/`: the QLoRA smoke run (#29). Inside it:
  - the training files;
  - `dev30_ft/` and `dev30_ft_cd/`, its dev evaluations;
  - a paired comparison of the two.
- To come:
  - `E3/dev/<name>_ft[_cd]/`, the dev evaluations of the full runs (#114, #136);
  - `E3/golden/<run_id>/`, the golden runs (#123, #143);
  - `E4/classifier/<run_id>/`, the triage classifier (#116).

## What is committed and what is not

- **Committed:**
  - configs, manifests, metrics, logs and loss curves;
  - predictions with their gold files;
  - harness outputs.
  - Gold files of a dev evaluation hold dev labels, never golden ones.
- **Never committed (`.gitignore`):**
  - adapter weights and the tokenizer copy in `adapter/`. Only `adapter_config.json` stays, as a record of the LoRA
    settings.
  - `checkpoints/`;
  - `tmp/`;
  - any `*.safetensors`, `*.pt`, `*.pth` or `*.bin` weights.
- **Adapters** are stored in the team adapter repo on Hugging Face (runbook §5), under `<experiment>/<name>/<run_id>/`.
  A run refers to its adapter by `adapter_sha256` in `run_manifest.json`. Check a downloaded adapter with
  `python -m src.training.provenance <adapter folder>`, which prints the same hash.

## Rules

- A number is reported only if its run folder is committed.
- A run with `git_dirty: true` used uncommitted code. Say so where its numbers are reported, or run it again from a
  clean commit.
- Do not edit the files of a finished run. If a run is wrong, run it again in a new folder and say why.

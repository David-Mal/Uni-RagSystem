# Week 9 — QLoRA smoke run (issue F6, #29)

**This is a pipeline check, not a result.** It was trained on the unaudited data (`--allow-unaudited`), because the
leakage audit (P4) and `train_v1` (#27) are not merged yet. The full run is #114 and uses `train_v1` only. Nothing here
was tuned or evaluated on golden.

## Setup

- **Command** (from the repository root):
  ```
  python -m src.training.train_qlora --config configs/qlora_smoke.yaml --allow-unaudited
  ```
- **Config:** `configs/qlora_smoke.yaml`, unchanged:
  - `Qwen/Qwen3-1.7B`, 4-bit NF4 with double quantization;
  - LoRA r 16, alpha 32, dropout 0.05 on `q/k/v/o/gate/up/down_proj`;
  - 1 epoch, max length 256, batch 1 × gradient accumulation 8;
  - learning rate 2e-4 with a cosine schedule and 5 % warmup, seed 13.
- **Data:** 500 items, class-balanced (green 167, yellow 166, red 167), drawn from `data/training/train.jsonl` (unaudited).
  The file hash and the hash of the item ids are in `run_manifest.json`.
- **Hardware:** a local NVIDIA GTX 1050 Ti with 4 GB, not the 16 GB T4 the issue plans for. It is a Pascal GPU (compute
  capability 6.1), where fp16 runs at 1/64 of the fp32 rate. `compute_dtype: auto` therefore picks **fp32**. On a T4,
  the same config picks fp16.
- **Versions:** Python 3.11.18, torch 2.14.1+cu126, transformers 5.24.1, peft 0.22.0, trl 1.18.2, bitsandbytes 0.50.2,
  datasets 5.2.0, outlines 1.3.3. Except for torch (2.15.0) and trl (1.19.0), these are the versions in `uv.lock`.
- **Code:** commit `2ae1159` (main) plus the fixes of this PR, which were not committed yet when the runs started.
  The training and inference manifests record only `2ae1159`; the harness manifests say `git_dirty: true`. The
  training and inference manifests now record `git_dirty` too. The files of this run are left exactly as written,
  including the Windows path separators in their `config.yaml` and manifests. `run_baseline.py` now writes POSIX paths.

## Training

| | Value |
|---|---|
| Peak GPU memory (`torch.cuda.max_memory_allocated`) | **2263 MB**. `nvidia-smi` showed about 3.4 GB in use, including the CUDA context |
| Time per epoch | **1012 s (16.9 min)**: 63 optimizer steps, about 16 s per step |
| Training loss | **2.009** at step 5, **0.032** at step 60; mean over the epoch 0.276 |
| Adapter | 35 MB (`adapter_model.safetensors`), not committed |

![loss curve](../../results/E3/smoke/20261206-105410/loss_curve.png)

The loss falls fast: below 0.5 after 10 steps (80 items), and token accuracy is 0.99 at the end. The synthetic notes
are templated, so the full run (#114) should watch for overfitting with the per-epoch dev evaluation it plans.

## Inference on 30 dev items

The adapter loads in `run_baseline.py`, with and without constrained decoding:
```
python -m src.training.run_baseline --model Qwen/Qwen3-1.7B --setup ft    --adapter <run>/adapter --quant 4bit \
    --limit 30 --out <run>/dev30_ft
python -m src.training.run_baseline --model Qwen/Qwen3-1.7B --setup ft_cd --adapter <run>/adapter --quant 4bit \
    --limit 30 --out <run>/dev30_ft_cd
python -m src.eval.run --task extraction --pred <run>/dev30_ft/preds.jsonl --gold <run>/dev30_ft/gold.jsonl \
    --out <run>/dev30_ft/eval/
```
The 30 items are the first 10 of each class in `data/training/dev.jsonl`. The harness counts a failed item as wrong in
every field. The 95 % intervals are bootstrap over the items (2000 resamples). With 30 items they are wide: this checks
that the pipeline works, it does not compare models.

| | `ft` | `ft_cd` |
|---|---:|---:|
| JSON validity | 1.00 | 1.00 |
| Schema validity | 0.63 (11 failures) | **1.00** |
| Micro field F1 | 0.737 [0.593, 0.857] | **0.894** [0.844, 0.942] |
| Macro field F1 | 0.742 [0.592, 0.863] | **0.914** [0.876, 0.952] |
| Red recall | 7 / 10 (Wilson 0.40-0.89) | **9 / 10** (Wilson 0.60-0.98) |
| Latency per item, mean / p95 | 16.1 s / 20.3 s | 17.1 s / 21.5 s |

Field F1 per field, `ft` → `ft_cd`:

| Field | `ft` | `ft_cd` |
|---|---:|---:|
| `exercise_id` | 0.69 | 0.73 |
| `kinematic_observation` | 0.65 | 0.77 |
| `load` | 0.70 | 1.00 |
| `reps` | 0.76 | 1.00 |
| `outcome` | 0.78 | 0.93 |
| `rpe` | 0.83 | 1.00 |
| `triage_level` | 0.78 | 0.97 |

- **`ft`**: all 11 failures are valid JSON that fails the schema. In 10 of them, `exercise_id` is not in the vocabulary
  (for example `One-Arm_Row` for `One-Arm_Dumbbell_Row`, `Incline_Barbell_Press`). In 1, `kinematic_observation` is
  `slow_motion`, which is not an enum value. Without a schema, the short fine-tuning prompt does not list the ids, so
  the model makes up names that sound right.
- **`ft_cd`**: constrained decoding removes every failure; the paired difference in micro F1 is +0.158 [0.055, 0.283].
  The remaining errors are wrong but valid exercise ids (8) and kinematic observations (7). One red item is labeled
  green: "hey hit incline dbs, room started spinning after the set". Dizziness is a systemic red symptom, written with
  the dev-only clause vocabulary, which training never saw. That is what the dev split is meant to catch.
- The 30 dev items take about 9 minutes per setup on this GPU. The full dev set (300 items) would take about 1.5 hours,
  so the per-epoch evaluation of #114 needs the T4.

## Problems found

The smoke run did its job: it found three bugs before the full run. All three are fixed in this PR.

1. **`train_qlora.py` crashed at start.** transformers 5 removed `warmup_ratio`; the locked version 5.24.1 raised
   `TypeError: SFTConfig.__init__() got an unexpected keyword argument 'warmup_ratio'`. The ratio is now passed as
   `warmup_steps`, where a float below 1 means a ratio. With transformers 4, which still has `warmup_ratio`, the script
   uses that argument instead. In the log, the learning rate reaches its peak at step 5 (warmup ceil(0.05 × 63) = 4 steps).
2. **`run_baseline.py --setup ft` crashed after inference.** `--adapter` is a `Path`, and `yaml.safe_dump` cannot
   write it to `config.yaml`. The predictions had been written, but `config.yaml` and `run_manifest.json` were missing.
   All `Path` arguments are now written as strings.
3. **`--limit 30` measured green items only.** `data/training/dev.jsonl` is grouped by class, so its first 30 items are
   all green and red recall was `n/a`. That first run, which is not committed, gave a micro F1 of 0.82 for `ft` and 0.92
   for `ft_cd`. `--limit N` now takes the first items of each class in file order (10 / 10 / 10
   for 30; `stratified_head` in `extraction_io.py`, tested). The classifier already samples a stratified subset
   (`train_classifier.load_jsonl`).

Not a bug: on Pascal, `torch.compile` warns `GPUTooOldForTriton` during constrained decoding and falls back to eager
mode. A T4 (compute capability 7.5) does not have this problem.

## Notes for the full run (#114)

- On a 16 GB T4 the compute dtype is fp16, so the run will be much faster than 16 s per step. Memory is not a limit: the
  peak here is 2.3 GB with batch 1. The batch size can grow, with the gradient accumulation reduced to match.
- Without constrained decoding, the fine-tuned model sometimes writes an exercise id that is not in the vocabulary, or
  an invalid enum value (see above). Constrained decoding (`ft_cd`) removes these failures, so report both setups.
- Never commit adapters or weights. `.gitignore` already excludes `*.safetensors`. This PR also leaves out the tokenizer
  copy in `adapter/` (11 MB).

## Files

`results/E3/smoke/20261206-105410/`:

- training:
  - `config.yaml`, `run_manifest.json`;
  - `train_log.json`, `loss_curve.csv`, `loss_curve.png`;
  - `adapter/adapter_config.json`;
- per setup, in `dev30_ft/` and `dev30_ft_cd/`:
  - `preds.jsonl`, `gold.jsonl` (dev labels);
  - `metrics_partial.json`, `config.yaml`, `run_manifest.json`;
  - `eval/`, the P2 harness output;
- `dev30_compare_ft_vs_ft_cd/`: the paired comparison by the harness.

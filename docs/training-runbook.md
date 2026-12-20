# Training runbook

How to train and evaluate the extractor (QLoRA) and the triage classifier on a free Colab or Kaggle GPU, and where the
results and adapters go (issue F16). It is written from the smoke run of #29 (report:
`docs/results/week9_qlora_smoke.md`). Follow it step by step; every command is run from the repository root.

## 0. Rules

- **Never** train, tune or evaluate on `data/golden/`. The scripts refuse a path with a `golden` folder in it.
- Real runs use `train_v1` (after the leakage audit, P4). `--allow-unaudited` is for pipeline checks only, and the
  manifest records it (`unaudited_data: true`).
- **Commit the config before the run** (`configs/<name>.yaml`) and train from a clean checkout of that commit. The
  manifest records the commit and `git_dirty`; a run with `git_dirty: true` cannot be reproduced from the history.
- **Never commit** adapters, checkpoints or tokens. `.gitignore` keeps `adapter/` (except `adapter_config.json`) and
  `checkpoints/` out of `results/`. Adapters go to the team adapter repo (§5), referred to by their SHA-256.
- Every run writes `results/<experiment>/<...>/<run_id>/` with `config.yaml` and `run_manifest.json` (see
  `results/README.md`). Commit that folder after the run.

## 1. Platform and GPU

| | Colab (free) | Kaggle |
|---|---|---|
| GPU to pick | Runtime > Change runtime type > **T4 GPU** | Settings > Accelerator > **GPU T4 x2** (the scripts use one) |
| Do not pick | - | **P100**: a Pascal GPU, like the GTX 1050 Ti of the smoke run (see below) |
| Secrets | key icon in the left bar: add `HF_TOKEN`, allow notebook access | Add-ons > Secrets: add `HF_TOKEN` |
| Internet | on | Settings > Internet on (needs a phone-verified account) |
| Disconnects | yes, when idle or after the session limit: write the run to Drive and use `--resume` (§4) | a committed run (Save Version > Save & Run All) runs in the background and survives closing the browser |

On a T4 (compute capability 7.5) the scripts compute in fp16. On a Pascal GPU (P100, GTX 10xx) they compute in fp32,
which is much slower, and the torch build of `uv.lock` (CUDA 13) does not support Pascal at all: the smoke run used
`torch 2.14.1+cu126` instead (§2).

## 2. Setup

**Token.** Create a token at huggingface.co > Settings > Access Tokens. *Read* is enough to download models; to upload
adapters to the team repo (§5) it needs *Write* (or a fine-grained token with write access to that repo). Store it as a
notebook secret only, never in a cell, a file or a commit.

**Llama licence.** Only for the Llama models (extractor `meta-llama/Llama-3.2-3B-Instruct`, #115; classifier
`meta-llama/Llama-3.2-1B-Instruct`): open the model page while logged in with the account of the token, accept the
Llama 3.2 Community License and wait until huggingface.co > Settings > Gated repositories shows the access as accepted.
Before that, the download fails with a 403 / `GatedRepoError`. Qwen3 needs no licence step.

**Colab** (one cell each):

```python
from google.colab import drive, userdata
import os
drive.mount("/content/drive")                       # the run folder goes to Drive (§3), so a disconnect loses nothing
os.environ["HF_TOKEN"] = userdata.get("HF_TOKEN")
```

**Kaggle:**

```python
from kaggle_secrets import UserSecretsClient
import os
os.environ["HF_TOKEN"] = UserSecretsClient().get_secret("HF_TOKEN")
os.chdir("/kaggle/working")
```

**Both:**

```bash
!git clone https://github.com/David-Mal/Uni-RagSystem.git
%cd Uni-RagSystem
!git checkout <commit of your config>
!pip install -q uv
!uv sync --locked --group ml          # also downloads Python 3.11, which the project requires
!.venv/bin/python -c "import torch; print(torch.__version__, torch.cuda.is_available(), torch.cuda.get_device_name(0))"
```

The last line must print `True` and `Tesla T4`. Run every later command with `.venv/bin/python`, not `uv run`: `uv run`
syncs the environment again and could remove the `ml` group.

If it prints `False`, the platform's NVIDIA driver is older than the CUDA 13 build of torch in `uv.lock` needs
(`!nvidia-smi` shows the driver's CUDA version in its header). Install the build the smoke run used and write it in
your issue comment; the manifest records the torch version:

```bash
!uv pip install --python .venv/bin/python torch==2.14.1 --index-url https://download.pytorch.org/whl/cu126
```

## 3. Commands

### Extractor: QLoRA training (`src/training/train_qlora.py`)

```bash
!.venv/bin/python -m src.training.train_qlora --config configs/<config>.yaml \
    --output-dir /content/drive/MyDrive/uni-ragsystem/results/E3/<experiment>
```

- On Kaggle, use `--output-dir results/E3/<experiment>` (it stays under `/kaggle/working`).
- The script prints the run folder (`out`) at the end and writes the adapter to `<run>/adapter/`.
- The script refuses unaudited data. Add `--allow-unaudited` only for a pipeline check.
- The config sets the subset (`n_train`, class-balanced and seeded), the LoRA and the schedule. To pin the base model
  weights, add `base_model_revision: <commit>` to the config. Either way, the manifest records the revision that was
  loaded.

### Extractor: dev evaluation (`src/training/run_baseline.py`, then the harness)

```bash
!.venv/bin/python -m src.training.run_baseline --model Qwen/Qwen3-1.7B --setup ft    --adapter <run>/adapter \
    --quant 4bit --out results/E3/dev/<name>_ft
!.venv/bin/python -m src.training.run_baseline --model Qwen/Qwen3-1.7B --setup ft_cd --adapter <run>/adapter \
    --quant 4bit --out results/E3/dev/<name>_ft_cd
!.venv/bin/python -m src.eval.run --task extraction --pred results/E3/dev/<name>_ft/preds.jsonl \
    --gold results/E3/dev/<name>_ft/gold.jsonl --out results/E3/dev/<name>_ft/eval/
!.venv/bin/python -m src.eval.run --task extraction --mode compare --pred results/E3/dev/<name>_ft/preds.jsonl \
    --pred-b results/E3/dev/<name>_ft_cd/preds.jsonl --gold results/E3/dev/<name>_ft/gold.jsonl \
    --out results/E3/dev/<name>_compare_ft_vs_ft_cd/
```

- `ft_cd` constrains the output to the extraction JSON schema (Outlines); `ft` decodes freely. Report both.
- `--data` defaults to `data/training/dev.jsonl` (300 items). `--limit N` takes the first N/3 items of each class, for a
  quick check.
- The run manifest records the adapter path and its `adapter_sha256`, so each dev number points to one adapter.

### Triage classifier (`src/training/train_classifier.py`)

```bash
!.venv/bin/python -m src.training.train_classifier --config configs/classifier_smoke.yaml --smoke   # pipeline check
!.venv/bin/python -m src.training.train_classifier --config configs/<classifier config>.yaml       # full run
!.venv/bin/python -m src.training.choose_triage_rule results/E4/classifier/<run_id>                # decision rule
```

- The full run writes `metrics.json`, the adapter and, once #132 is merged, `dev_predictions.jsonl`.
- `choose_triage_rule` comes with #132 (D14). It picks the decision rule from those dev predictions.
- With #132, the classifier also refuses unaudited data unless `--allow-unaudited` is given.

## 4. Numbers from the smoke run, out-of-memory, disconnects

**Smoke run (#29)**, Qwen3-1.7B 4-bit NF4, LoRA r 16 on all projections, 500 items, batch 1 × gradient accumulation 8,
max length 256, on a GTX 1050 Ti (4 GB, fp32):

| | Value |
|---|---|
| Optimizer steps | 63 per epoch (`ceil(500 / 8)`) |
| Time | 1012 s per epoch, about 16 s per step |
| Peak GPU memory | 2263 MB (`torch.cuda.max_memory_allocated`); `nvidia-smi` showed about 3.4 GB with the CUDA context |
| Dev inference | about 17 s per item on this GPU, so the 300 dev items take about 1.5 hours per setup |

- **Steps:** `ceil(n_train / (batch_size × grad_accum)) × epochs`. All 3000 training items with the smoke settings give
  375 steps per epoch.
- **T4 times:** they are added here after the first T4 run (#114). On a T4 the compute is fp16, so expect it to be much
  faster than the fp32 numbers above.
- **Memory:** it is not a limit on a 16 GB T4.

**Out of memory** (`torch.OutOfMemoryError: CUDA out of memory`):

1. Check that nothing else holds the GPU (`!nvidia-smi`). Restart the runtime to free memory left over by an earlier
   cell.
2. Lower `batch_size` and raise `grad_accum` so that their product (the effective batch) stays the same.
3. Keep `gradient_checkpointing: true` and the 4-bit quantization.
4. Lower `max_length`. The notes are short, and 256 tokens hold the prompt and the JSON answer.
5. Set `PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True` before starting Python, against fragmentation.

**Disconnects.**
- **Extractor training:**
  - Every `save_steps` optimizer steps (default 50; set it in the config), the script saves a checkpoint to
    `<run>/checkpoints/`. Only the last one is kept.
  - After a disconnect, set up again (§2) and continue from it:
    ```bash
    !.venv/bin/python -m src.training.train_qlora --resume /content/drive/MyDrive/uni-ragsystem/results/E3/<experiment>/<run_id>
    ```
  - `--resume` uses the run's own `config.yaml`, so do not pass `--config`. Pass `--allow-unaudited` again if the first
    start had it.
  - Training continues at the saved step, with the same data order and learning-rate schedule. The manifest records
    `resumed_from`, and its `train_seconds` covers the last session only.
  - The checkpoints are deleted once the adapter is saved. The run folder must be on Drive for this to work: `/content`
    is lost on a disconnect.
- **Known gaps:**
  - `train_classifier.py` and `run_baseline.py` cannot resume; a disconnect means running them again.
  - A classifier run is short (1500 items, 3 epochs, batch 16, about 280 steps).
  - For the evaluation, keep the browser tab active or use a committed Kaggle run.

## 5. Team adapter repository on Hugging Face

The [uni-ragsystem organization](https://huggingface.co/uni-ragsystem) owns the private model repository
[`uni-ragsystem/uni-ragsystem-adapters`](https://huggingface.co/uni-ragsystem/uni-ragsystem-adapters).
It keeps a version history so teammates can download a trained adapter from Colab or Kaggle after the original
training session ends.

**Access.** Post your Hugging Face username on [issue #162](https://github.com/David-Mal/Uni-RagSystem/issues/162)
and accept the organization invitation. Ask for the **Write** role to upload adapters. Use your own token with
read and write access to this repository. Store it as the `HF_TOKEN` notebook secret described in §2.

**Storage check (#162).** A test file uploaded from Colab and downloaded from the private repository matched the
original byte for byte and by SHA-256. The test file was then deleted and its removal confirmed in the repository listing.

**Layout.** Upload the contents of the run's `adapter/` directory, including `adapter_model.safetensors`,
`adapter_config.json` and any tokenizer files, to `<experiment>/<name>/<run_id>/`. Use a separate directory for each run,
for example `E3/qwen_seed13/20261210-101500/`.

### Upload after training

In the E3 example below, replace `<run>` with the local run directory, `<name>` and `<run_id>` with the experiment
name and run ID, and `<hash12>` with the first 12 characters of `adapter_sha256` from `run_manifest.json`.
For a triage classifier, use `E4` in place of `E3`.

```bash
!.venv/bin/hf upload uni-ragsystem/uni-ragsystem-adapters "<run>/adapter" "E3/<name>/<run_id>" \
    --commit-message "E3 <name> <run_id>, adapter_sha256 <hash12>"
```

### Download and verify an adapter

```bash
!.venv/bin/hf download uni-ragsystem/uni-ragsystem-adapters --include "E3/<name>/<run_id>/*" --local-dir adapters
!.venv/bin/python -m src.training.provenance "adapters/E3/<name>/<run_id>"
```

Compare the **full** SHA-256 of `adapter_model.safetensors` with `adapter_sha256` in the run's `run_manifest.json`.
Once they match, pass the downloaded directory to `run_baseline.py` with `--adapter` for extractor evaluation (§3).
Include the repository path and the first 12 characters of the hash in the issue comment that reports the run.

## 6. What every training manifest records

`train_qlora.py` and `train_classifier.py` write these fields to `run_manifest.json`
(`src/training/provenance.py`, `REQUIRED_FIELDS`). A manifest without one of them is refused:

| Field | Meaning |
|---|---|
| `git_commit`, `git_dirty` | the commit that ran, and whether tracked files differed from it at the start |
| `config_sha256` | SHA-256 of the config after the command-line overrides (key order ignored) |
| `train_file_sha256`, `data_version` | the training file (line endings normalized) and the `data_version` of its items |
| `base_model`, `base_model_revision` | the model id and the Hugging Face commit of the weights that were loaded |
| `adapter_sha256` | SHA-256 of `adapter_model.safetensors`; `null` for a classifier smoke run, which saves no adapter |
| `gpu`, `wall_seconds` | the GPU name and the time from start to manifest, loading and saving included |

The extractor manifest also records the class counts, the hash of the item ids, the loss, the steps, the peak memory
and the library versions. The dev evaluation (`run_baseline.py`) records the data file hash and the `adapter_sha256` of
the adapter it loaded.

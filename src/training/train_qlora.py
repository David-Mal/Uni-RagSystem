"""QLoRA fine-tuning of the extraction SLM (issues F6, F16, plan §6.3).

PEFT + TRL ``SFTTrainer``. The base model is loaded in 4-bit NF4 with double quantization, with LoRA on the attention
and MLP projections. Training format: chat-templated instruction (``prompts/extraction_v0_ft.txt``) -> the strict
JSON of ``ExtractionResult``. Loss is on the completion only. Writes the adapter, ``train_log.json``,
``loss_curve.png``/``.csv``, ``config.yaml`` and ``run_manifest.json`` (provenance fields of
``src.training.provenance``, library versions, peak memory, time per epoch) to ``<output_dir>/<run_id>/``.

    python -m src.training.train_qlora --config configs/qlora_smoke.yaml
    python -m src.training.train_qlora --resume results/E3/smoke/<run_id>      # after a disconnect

A checkpoint is saved every ``save_steps`` optimizer steps (default 50) in ``<run_id>/checkpoints/``; ``--resume``
continues from the last one with the run's own ``config.yaml``. The checkpoints are deleted once the adapter is saved.
See ``docs/training-runbook.md``. Never train or tune on ``data/golden/``.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import platform
import random
import re
import shutil
import time
from pathlib import Path
from typing import Any

import yaml

from src.training.extraction_io import build_prompt, label_json
from src.training.provenance import git_dirty, model_revision, run_provenance, text_sha256, write_manifest

DEFAULT_SAVE_STEPS = 50


def ft_prompt(text: str) -> str:
    """The short fine-tuning instruction for one note (no exercise list: the model learns the vocabulary)."""
    return build_prompt(text, "ft", [])


def read_train(
    path: Path, n: int | None, seed: int = 0, *, allow_unaudited: bool = False
) -> list[dict[str, Any]]:
    """Seeded, class-balanced subset of ``n`` items (all items if ``n`` is ``None``), in shuffled order.

    The training file is sorted by class, so its first 500 items are all green. Refuses golden and non-train items, and
    data that has not been through the leakage audit (P4) unless ``allow_unaudited``.
    """
    if "golden" in {p.lower() for p in path.resolve().parts}:
        raise ValueError("refusing to train on golden data")
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    if any(r.get("pool") != "train" for r in rows):
        raise ValueError("training items must come from the train pool")
    if not allow_unaudited and any("unaudited" in r.get("data_version", "") for r in rows):
        raise ValueError("this data has not been through the leakage audit (P4); rebuild it as train_v1 first")
    rng = random.Random(seed)
    if n is not None and n < len(rows):
        by_level: dict[str, list[dict[str, Any]]] = {}
        for r in rows:
            by_level.setdefault(r["labels"]["triage_level"], []).append(r)
        levels = sorted(by_level)
        rows = []
        for i, level in enumerate(levels):
            share = n // len(levels) + (1 if i < n % len(levels) else 0)
            rows += rng.sample(by_level[level], min(share, len(by_level[level])))
    rng.shuffle(rows)
    return rows


def to_examples(rows: list[dict[str, Any]], chat: Any, eos: str) -> list[dict[str, str]]:
    """Prompt/completion pairs. ``chat`` wraps a user message in the model's chat template."""
    return [{"prompt": chat(ft_prompt(r["text"])), "completion": label_json(r["labels"]) + eos} for r in rows]


def last_checkpoint(checkpoints: Path) -> Path | None:
    """The ``checkpoint-<step>`` folder with the highest step in ``checkpoints``, or ``None`` if there is none."""
    if not checkpoints.is_dir():
        return None
    found = []
    for p in checkpoints.iterdir():
        m = re.fullmatch(r"checkpoint-(\d+)", p.name)
        if m and p.is_dir():
            found.append((int(m.group(1)), p))
    return max(found)[1] if found else None


def run_config(args: argparse.Namespace) -> tuple[dict[str, Any], Path]:
    """The config and run folder: a new ``<output_dir>/<run_id>/``, or the folder given to ``--resume``."""
    if args.resume is not None:
        if args.config or args.train_file or args.output_dir:
            raise ValueError("--resume takes the run's own config.yaml; do not pass --config or overrides")
        out = Path(args.resume)
        saved = out / "config.yaml"
        if not saved.is_file():
            raise ValueError(f"{saved} not found: --resume needs the folder of a run started by this script")
        return yaml.safe_load(saved.read_text(encoding="utf-8")), out
    if args.config is None:
        raise ValueError("--config is required unless --resume is given")
    cfg = yaml.safe_load(Path(args.config).read_text(encoding="utf-8"))
    for key in ("train_file", "output_dir"):
        if getattr(args, key):
            cfg[key] = getattr(args, key)
    return cfg, Path(cfg["output_dir"]) / time.strftime("%Y%m%d-%H%M%S")


def main(argv: list[str] | None = None) -> int:  # pragma: no cover - needs the ml group, a GPU and a model download
    """Train the QLoRA adapter and write the run directory."""
    started = time.time()
    parser = argparse.ArgumentParser(description="QLoRA fine-tuning of the extractor (F6).")
    parser.add_argument("--config", type=Path, help="training config (required unless --resume)")
    parser.add_argument("--train-file", help="override train_file")
    parser.add_argument("--output-dir", help="override output_dir")
    parser.add_argument("--resume", type=Path, help="run folder to continue from its last checkpoint")
    parser.add_argument("--allow-unaudited", action="store_true", help="pipeline check on data before the leakage audit")
    args = parser.parse_args(argv)
    try:
        cfg, out = run_config(args)
    except ValueError as err:
        parser.error(str(err))
    dirty = git_dirty()  # checked at the start: the code that trains is the code at this moment

    import bitsandbytes
    import datasets
    import peft
    import torch
    import transformers
    import trl
    from peft import LoraConfig
    from transformers import AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig
    from trl import SFTConfig, SFTTrainer

    from src.training.run_baseline import chat_prompt, compute_dtype

    transformers.set_seed(cfg["seed"])
    run_id = out.name
    rows = read_train(Path(cfg["train_file"]), cfg.get("n_train"), cfg["seed"], allow_unaudited=args.allow_unaudited)
    out.mkdir(parents=True, exist_ok=True)
    if args.resume is None:  # written first, so that --resume finds it after a disconnect
        (out / "config.yaml").write_text(yaml.safe_dump(cfg, sort_keys=True), encoding="utf-8")
    checkpoints = out / "checkpoints"
    resume_from = last_checkpoint(checkpoints) if args.resume is not None else None
    if args.resume is not None and resume_from is None:
        parser.error(f"no checkpoint-<step> folder in {checkpoints}: start a new run instead")

    q = cfg["quantization"]
    cdtype = compute_dtype() if q["compute_dtype"] == "auto" else getattr(torch, q["compute_dtype"])
    revision = cfg.get("base_model_revision")  # optional pin; the revision actually loaded goes to the manifest
    tok = AutoTokenizer.from_pretrained(cfg["base_model"], revision=revision)
    model = AutoModelForCausalLM.from_pretrained(
        cfg["base_model"],
        revision=revision,
        quantization_config=BitsAndBytesConfig(
            load_in_4bit=q["load_in_4bit"],
            bnb_4bit_quant_type=q["quant_type"],
            bnb_4bit_use_double_quant=q["double_quant"],
            bnb_4bit_compute_dtype=cdtype,
        ),
        torch_dtype=cdtype,
        device_map="auto",
    )
    loaded_revision = model_revision(model, cfg["base_model"], revision)
    ds = datasets.Dataset.from_list(to_examples(rows, lambda p: chat_prompt(tok, p), tok.eos_token))

    half = cdtype == torch.float16
    # transformers 5 removed warmup_ratio: warmup_steps takes a float below 1 as a ratio of the total steps instead
    if "warmup_ratio" in SFTConfig.__dataclass_fields__:
        warmup = {"warmup_ratio": float(cfg["warmup_ratio"])}
    else:
        warmup = {"warmup_steps": float(cfg["warmup_ratio"])}
    sft = SFTConfig(
        output_dir=str(checkpoints),
        num_train_epochs=cfg["epochs"],
        per_device_train_batch_size=cfg["batch_size"],
        gradient_accumulation_steps=cfg["grad_accum"],
        learning_rate=float(cfg["learning_rate"]),
        lr_scheduler_type=cfg["lr_scheduler"],
        **warmup,
        logging_steps=cfg["logging_steps"],
        max_length=cfg["max_length"],
        gradient_checkpointing=cfg["gradient_checkpointing"],
        fp16=half,
        bf16=cdtype == torch.bfloat16,
        save_strategy="steps",
        save_steps=int(cfg.get("save_steps", DEFAULT_SAVE_STEPS)),
        save_total_limit=1,  # only the last checkpoint is needed to resume
        report_to=[],
        seed=cfg["seed"],
    )
    lora = LoraConfig(
        r=cfg["lora"]["r"],
        lora_alpha=cfg["lora"]["alpha"],
        lora_dropout=cfg["lora"]["dropout"],
        target_modules=cfg["lora"]["target_modules"],
        task_type="CAUSAL_LM",
    )
    trainer = SFTTrainer(model=model, args=sft, train_dataset=ds, processing_class=tok, peft_config=lora)
    if torch.cuda.is_available():
        torch.cuda.reset_peak_memory_stats()
    t0 = time.time()
    result = trainer.train(resume_from_checkpoint=str(resume_from) if resume_from else None)
    seconds = time.time() - t0
    trainer.model.save_pretrained(out / "adapter")
    tok.save_pretrained(out / "adapter")
    shutil.rmtree(checkpoints, ignore_errors=True)  # the adapter is saved; checkpoints were only for --resume

    log = [e for e in trainer.state.log_history if "loss" in e]
    (out / "train_log.json").write_text(json.dumps(trainer.state.log_history, indent=2), encoding="utf-8")
    with (out / "loss_curve.csv").open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["step", "epoch", "loss"])
        w.writerows([e["step"], e.get("epoch"), e["loss"]] for e in log)
    try:
        import matplotlib

        matplotlib.use("Agg")
        import matplotlib.pyplot as plt

        plt.figure(figsize=(6, 3.5))
        plt.plot([e["step"] for e in log], [e["loss"] for e in log], marker="o")
        plt.xlabel("optimizer step")
        plt.ylabel("training loss")
        plt.title(f"QLoRA: {cfg['base_model']}, {len(rows)} items")
        plt.tight_layout()
        plt.savefig(out / "loss_curve.png", dpi=120)
    except ImportError:
        pass

    gpu = torch.cuda.get_device_name(0) if torch.cuda.is_available() else None
    manifest = {
        "run_id": run_id,
        "base_model": cfg["base_model"],
        "train_file": Path(cfg["train_file"]).as_posix(),
        "train_file_sha256": text_sha256(Path(cfg["train_file"])),
        "n_train": len(rows),
        "train_item_ids_sha256": hashlib.sha256("\n".join(r["item_id"] for r in rows).encode()).hexdigest(),
        "class_counts": {c: sum(r["labels"]["triage_level"] == c for r in rows) for c in ("green", "yellow", "red")},
        "unaudited_data": args.allow_unaudited,
        "resumed_from": resume_from.name if resume_from else None,
        "train_loss": result.training_loss,
        "first_logged_loss": log[0]["loss"] if log else None,
        "last_logged_loss": log[-1]["loss"] if log else None,
        "steps": trainer.state.global_step,
        "train_seconds": round(seconds, 1),  # this session only when resumed
        "seconds_per_epoch": None if resume_from else round(seconds / cfg["epochs"], 1),
        "compute_dtype": str(cdtype),
        "max_memory_mb": round(torch.cuda.max_memory_allocated() / 2**20) if torch.cuda.is_available() else None,
        "versions": {
            "python": platform.python_version(),
            "torch": torch.__version__,
            "cuda": torch.version.cuda,
            "transformers": transformers.__version__,
            "peft": peft.__version__,
            "trl": trl.__version__,
            "bitsandbytes": bitsandbytes.__version__,
            "datasets": datasets.__version__,
        },
        **run_provenance(
            cfg=cfg,
            rows=rows,
            base_model_revision=loaded_revision,
            adapter_dir=out / "adapter",
            gpu=gpu,
            wall_seconds=time.time() - started,
            dirty=dirty,
        ),
    }
    write_manifest(out / "run_manifest.json", manifest)
    shown = ("train_loss", "first_logged_loss", "last_logged_loss", "train_seconds", "max_memory_mb", "adapter_sha256")
    print(json.dumps({"out": out.as_posix(), **{k: manifest[k] for k in shown}}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

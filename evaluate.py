import argparse
import gc
from src.dataset import tokenize_split
from src.evaluation import check_independence, evaluate, signature
from src.model import gpu, load, memory_guard, tokenizer
from src.preprocessing import records
from src.runs import adapter_path, selected, verify_run
from src.utils import REPORTS, config, file_hash, run_path, save


def main():
    p = argparse.ArgumentParser()
    p.add_argument("stage", choices=["base","checkpoints","final"])
    p.add_argument("--run")
    p.add_argument("--config", choices=["pilot","low_vram"], default="pilot")
    args = p.parse_args()
    if (args.stage == "base") == bool(args.run):
        p.error("Use --run only for checkpoints and final")
    cfg = config(args.config)
    check_independence(records("train"))
    jobs = []
    final_rows = None
    if args.stage == "base":
        jobs.append((None, REPORTS / signature(cfg) / "base.json"))
    else:
        run = run_path(args.run)
        meta = verify_run(run, cfg)
        if args.stage == "final":
            adapter = selected(run, cfg)
            jobs.append((adapter, run / "final89.json"))
            final_rows = records("test89")
        else:
            for step in meta["points"]:
                jobs.append((adapter_path(run, step), run / "evaluation" / f"{step}.json"))
    with memory_guard():
        run_jobs(cfg, jobs, final_rows)


def run_jobs(cfg, jobs, final_rows):
    import torch
    tok = tokenizer(cfg)
    data = tokenize_split("test89" if final_rows else "validation", tok, cfg)
    for adapter, dest in jobs:
        print("Evaluating", adapter or "base")
        dtype = gpu(cfg)
        model = load(cfg, dtype, adapter)
        report = evaluate(model, tok, cfg, data, dtype, final_rows)
        report.update(model=cfg["model"], revision=cfg["revision"], split="test89" if final_rows else "validation",
                      adapter_sha256=file_hash(adapter/"adapter_model.safetensors") if adapter else None)
        save(dest, report)
        print(dest, report["metrics"], report["flags"])
        del model
        gc.collect()
        torch.cuda.empty_cache()


if __name__ == "__main__":
    main()

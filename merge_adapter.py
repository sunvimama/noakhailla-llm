import argparse
from src.runs import selected
from src.utils import config, run_path
from src.model import snapshot, tokenizer


def main():
    p = argparse.ArgumentParser(description="Explicit offline CPU merge into a new directory")
    p.add_argument("--run", required=True)
    p.add_argument("--config", choices=["pilot","low_vram"], default="pilot")
    args = p.parse_args()
    cfg = config(args.config)
    run = run_path(args.run)
    adapter = selected(run, cfg)
    dest = run / ("merged-" + adapter.name)
    if dest.exists():
        raise FileExistsError(dest)
    import torch
    from peft import PeftModel
    from transformers import AutoModelForCausalLM
    base = AutoModelForCausalLM.from_pretrained(snapshot(cfg), dtype=torch.float32,
                    use_safetensors=True, local_files_only=True, device_map={"":"cpu"})
    model = PeftModel.from_pretrained(base, str(adapter), local_files_only=True)
    merged = model.merge_and_unload(safe_merge=True).to(torch.bfloat16)
    dest.mkdir()
    merged.save_pretrained(dest, safe_serialization=True)
    tokenizer(cfg).save_pretrained(dest)
    print("Standalone BF16 model:", dest)


if __name__ == "__main__":
    main()

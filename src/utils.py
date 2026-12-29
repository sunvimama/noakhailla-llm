import hashlib
import json
import os
import re
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
REPORTS = ROOT / "reports"
OUTPUT = ROOT / "outputs"
SYSTEM = ("You are a helpful conversational assistant. Respond naturally in Romanized "
          "Noakhailla unless the user requests another language. Give accurate, relevant answers.")


def config(name="pilot"):
    import yaml
    def load(key):
        return yaml.safe_load((ROOT / "configs" / f"{key}.yaml").read_text(encoding="utf8"))
    cfg = load("pilot")
    if name != "pilot":
        cfg.update(load(name))
    cfg["inference"] = load("inference")
    for key, value in dict(method="QLoRA", quantization="4bit", packing=False,
                           optimizer="adamw_8bit").items():
        if cfg[key] != value:
            raise ValueError(f"Only {key}={value} supported")
    for key in ("epochs","micro_batch_size","gradient_accumulation_steps","max_sequence_length","lora_rank"):
        if not isinstance(cfg[key],int) or cfg[key] < 1:
            raise ValueError(f"{key} must be a positive integer")
    if not re.fullmatch("[0-9a-f]{40}", str(cfg["revision"])):
        raise ValueError("Pin the model to a full commit hash in pilot.yaml")
    return cfg


def read(path):
    return json.loads(path.read_text(encoding="utf8"))


def write(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(f".{uuid.uuid4().hex}.tmp")
    temp.write_bytes(content if isinstance(content, bytes) else content.encode("utf8"))
    os.replace(temp, path)


def save(path, obj):
    write(path, json.dumps(obj, indent=2, ensure_ascii=False, allow_nan=False) + "\n")


def digest(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def file_hash(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def run_path(name, smoke=False):
    if not re.fullmatch(r"[a-zA-Z0-9_-]+", name):
        raise ValueError("Use letters, numbers, underscores or hyphens for the run name")
    return OUTPUT / ("smoke" if smoke else "runs") / name


def message(role, content):
    return {"role": role, "content": content}


def plan(n, cfg, smoke=False):
    width = cfg["micro_batch_size"] * cfg["gradient_accumulation_steps"]
    per_epoch = (n + width - 1) // width
    total = 3 if smoke else per_epoch * cfg["epochs"]
    points = [total] if smoke else sorted({max(1, round(total * i / 4)) for i in range(1, 5)})
    return width, per_epoch, total, points

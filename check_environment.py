import sys
import argparse
import subprocess
from importlib.metadata import version
from src.utils import ROOT, config
from src.model import gpu, memory_guard

if __name__ == "__main__":
    if sys.version_info[:2] != (3,12):
        raise SystemExit("Use 64-bit Python 3.12")
    parser = argparse.ArgumentParser()
    parser.add_argument("--system", action="store_true", help="Check the existing Python 3.12 environment")
    args = parser.parse_args()
    result = subprocess.run([sys.executable,"-m","pip","check"], capture_output=True, text=True)
    print(result.stdout, result.stderr)
    if result.returncode:
        unrelated = result.stdout.strip().splitlines()
        if not (args.system and unrelated and not result.stderr.strip() and
                all(line.startswith("mysql-connector-python 8.1.0 has requirement protobuf") for line in unrelated)):
            raise SystemExit("pip check failed")
        print("Warning: pre-existing MySQL connector conflict outside this project.")
    requirements = "requirements-system.txt" if args.system else "requirements.txt"
    for line in (ROOT / requirements).read_text().splitlines():
        if "==" in line:
            name, want = line.split("==")
            actual = version(name)
            print(name, actual)
            if actual != want and actual.split("+")[0] != want:
                raise SystemExit(f"Expected {name}=={want}")
    import torch
    import bitsandbytes as bnb
    from transformers import Qwen2ForCausalLM
    from peft import LoraConfig
    with memory_guard():
        dtype = gpu(config("low_vram"))
        x = torch.randn(128, 128, device="cuda", dtype=dtype)
        q, state = bnb.functional.quantize_4bit(x, quant_type="nf4", compress_statistics=True)
        y = bnb.functional.dequantize_4bit(q, state)
        if not torch.isfinite(y).all():
            raise RuntimeError("NF4 verification failed")
        print("CUDA and NF4 OK")

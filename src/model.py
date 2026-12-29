"""One CUDA device, no offload, no remote code or implicit adapter discovery."""
import contextlib
from pathlib import Path

OOM = ("Insufficient CUDA memory. Close GPU apps and other model processes, then try "
       "python train.py --config low_vram --run lean01 in a fresh CMD. No CPU fallback.")


@contextlib.contextmanager
def memory_guard():
    import torch
    try:
        yield
    except torch.OutOfMemoryError as exc:
        raise RuntimeError(OOM) from exc


def gpu(cfg):
    import torch
    if not torch.cuda.is_available():
        raise RuntimeError("CUDA unavailable. Check nvidia-smi and reinstall the CUDA torch wheel.")
    torch.cuda.set_device(0)
    major, minor = torch.cuda.get_device_capability()
    free, total = torch.cuda.mem_get_info()
    dtype = torch.bfloat16 if torch.cuda.is_bf16_supported(including_emulation=False) else torch.float16
    print(torch.cuda.get_device_name(), f"sm_{major}{minor}", torch.version.cuda, dtype,
          f"{free/2**30:.2f}/{total/2**30:.2f} GiB free")
    if major < 6:
        raise RuntimeError("NF4 requires compute capability 6.0 or later")
    if free < cfg["min_free_gib"] * 2**30:
        raise RuntimeError(OOM)
    return dtype


def tokenizer(cfg, online=False):
    from transformers import AutoTokenizer
    tok = AutoTokenizer.from_pretrained(cfg["model"], revision=cfg["revision"], use_fast=True,
                                        local_files_only=not online, trust_remote_code=False)
    if not tok.chat_template or tok.eos_token_id is None:
        raise ValueError("Native chat template and EOS required")
    if tok.pad_token_id is None:
        tok.pad_token = tok.eos_token
    return tok


def snapshot(cfg, online=False):
    from huggingface_hub import snapshot_download
    path = Path(snapshot_download(cfg["model"], revision=cfg["revision"], local_files_only=not online,
                allow_patterns=["*.json", "*.jinja", "merges.txt", "*.model", "model*.safetensors"]))
    if (path / "adapter_config.json").exists() or not list(path.glob("model*.safetensors")):
        raise ValueError("Fresh base safetensors required. Run download_model.py first.")
    return path


def load(cfg, dtype, adapter=None, training=False):
    from transformers import AutoModelForCausalLM, BitsAndBytesConfig
    from peft import (LoraConfig, PeftModel, get_peft_model, prepare_model_for_kbit_training)
    quant = BitsAndBytesConfig(load_in_4bit=True, bnb_4bit_quant_type=cfg["quantization_type"],
                               bnb_4bit_use_double_quant=cfg["double_quantization"],
                               bnb_4bit_compute_dtype=dtype)
    model = AutoModelForCausalLM.from_pretrained(snapshot(cfg), local_files_only=True, dtype=dtype,
                device_map={"": 0}, quantization_config=quant, use_safetensors=True,
                attn_implementation="sdpa", trust_remote_code=False)
    if not model.is_loaded_in_4bit or any(p.device.type != "cuda" for p in model.parameters()):
        raise RuntimeError("Expected full 4-bit CUDA placement")
    if cfg["max_sequence_length"] > model.config.max_position_embeddings:
        raise ValueError("Training window exceeds model limit")
    if training:
        model.config.use_cache = False
        model = prepare_model_for_kbit_training(model,
            use_gradient_checkpointing=cfg["gradient_checkpointing"],
            gradient_checkpointing_kwargs={"use_reentrant": False})
        if cfg.get("half_frozen_embeddings"):
            model.get_input_embeddings().to(dtype=dtype)
            model.get_output_embeddings().to(dtype=dtype)
        if adapter is None:
            spec = LoraConfig(r=cfg["lora_rank"], lora_alpha=cfg["lora_alpha"],
                    lora_dropout=cfg["lora_dropout"], target_modules=cfg["target_modules"],
                    bias="none", task_type="CAUSAL_LM")
            model = get_peft_model(model, spec)
    if adapter is not None:
        model = PeftModel.from_pretrained(model, str(adapter), is_trainable=training,
                                           local_files_only=True)
    if training:
        model.print_trainable_parameters()
        params = [n for n,p in model.named_parameters() if p.requires_grad]
        if not params or any("lora_" not in n for n in params):
            raise RuntimeError("Only fresh LoRA parameters may train")
        return model.train()
    return model.eval()


def supervised_logits(model, inputs, labels):
    """Pair logit at t with target at t+1. Ignore every masked target."""
    targets = labels[:, 1:]
    valid = targets != -100
    if model.config.model_type == "qwen2" and labels.shape[0] == 1:
        # Skip the vocabulary projection for all prompt positions.
        pos = valid[0].nonzero(as_tuple=True)[0]
        logits = model(**inputs, use_cache=False, logits_to_keep=pos).logits[0]
    else:
        logits = model(**inputs, use_cache=False).logits[:, :-1][valid]
    return logits, targets[valid]


def loss_sum(model, rows, pad_id, dtype):
    """Sum negative log likelihood over next-token targets only."""
    import torch
    from .masking import pad
    batch = {k:torch.tensor(v, device="cuda") for k,v in pad(rows, pad_id).items()}
    labels = batch.pop("labels")
    with torch.autocast("cuda", dtype=dtype):
        logits, targets = supervised_logits(model, batch, labels)
        loss = torch.nn.functional.cross_entropy(logits.float(), targets, reduction="sum")
    if not torch.isfinite(loss).item():
        raise FloatingPointError("Non-finite assistant loss")
    return loss, logits.shape[0]


def validation(model, dataset, pad_id, dtype):
    import torch
    total, count = 0., 0
    was_training = model.training
    model.eval()
    with torch.no_grad():
        for row in dataset:
            loss, n = loss_sum(model, [row], pad_id, dtype)
            total += loss.item()
            count += n
    model.train(was_training)
    return total / count

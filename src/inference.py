import gc
import threading
from datetime import datetime
from pathlib import Path
from .masking import check_content, encode, render
from .model import gpu, load, memory_guard, tokenizer
from .runs import adapter_path, selected, verify_run
from .utils import OUTPUT, config, message, run_path, save


def options(p):
    p.add_argument("--config", choices=["pilot","low_vram"], default="pilot")
    p.add_argument("--base", help="Cached base repository ID")
    p.add_argument("--revision", help="Pinned revision of --base")
    p.add_argument("--run", help="Use selected adapter for this run")
    p.add_argument("--step", type=int, help="Inspect a particular checkpoint in --run")
    p.add_argument("--adapter", type=Path, help="Explicit local adapter directory")
    p.add_argument("--system-prompt")
    for key in ("temperature","top_p","repetition_penalty","max_new_tokens","context_window"):
        p.add_argument("--"+key.replace("_","-"), type=int if key in ("max_new_tokens","context_window") else float)
    a = p.parse_args()
    cfg = config(a.config)
    if bool(a.base) != bool(a.revision) or (a.run and (a.adapter or a.base)) or (a.step and not a.run):
        p.error("Pair --base with --revision. Use --step with --run. Keep --run separate from custom paths.")
    if a.base:
        cfg.update(model=a.base, revision=a.revision)
    adapter = a.adapter
    if a.run:
        run = run_path(a.run)
        verify_run(run, cfg)
        adapter = adapter_path(run, a.step) if a.step else selected(run, cfg)
    if adapter and not (adapter / "adapter_model.safetensors").is_file():
        p.error("Expected a local safetensors adapter directory")
    cfg["inference"].update({k:v for k,v in vars(a).items() if k in cfg["inference"] and v is not None})
    return cfg, adapter


def prompt_ids(tok, history, settings, limit):
    if not history or history[-1]["role"] != "user" or len(history)%2 != 1:
        raise ValueError("Expected dialogue ending with a user question")
    if any(m["role"] != ("user","assistant")[i%2] for i,m in enumerate(history)):
        raise ValueError("Invalid history")
    budget = min(limit, settings["context_window"]) - settings["max_new_tokens"]
    if settings["max_new_tokens"] < 1 or budget < 1 or not settings["system_prompt"].strip():
        raise ValueError("Invalid prompt or generation budget")
    system = message("system", settings["system_prompt"])
    check_content(tok, [system, *history])
    for start in range(0, len(history), 2):
        ids = encode(tok, render(tok, [system, *history[start:]], True))
        if len(ids) <= budget:
            return ids, start//2
    raise ValueError("Current question exceeds the window. Shorten it or increase --context-window.")


def generate(model, tok, history, settings, stream=False):
    import torch
    from transformers import TextIteratorStreamer, GenerationConfig
    ids, dropped = prompt_ids(tok, history, settings, model.config.max_position_embeddings)
    if dropped:
        print(f"Context: omitted {dropped} oldest complete pairs")
    x = torch.tensor([ids], device="cuda")
    temp = settings["temperature"]
    if temp < 0 or not 0 < settings["top_p"] <= 1 or settings["repetition_penalty"] <= 0:
        raise ValueError("Invalid sampling parameters")
    stops = model.generation_config.eos_token_id
    stops = stops if isinstance(stops, list) else [stops]
    stops = sorted(set(stops + [tok.eos_token_id]) - {None})
    gen = GenerationConfig(do_sample=temp>0, temperature=temp or 1.,
          top_p=settings["top_p"] if temp else 1., top_k=0 if temp else 50,
          repetition_penalty=settings["repetition_penalty"], max_new_tokens=settings["max_new_tokens"],
          pad_token_id=tok.pad_token_id, eos_token_id=stops, use_cache=True)
    kwargs = dict(input_ids=x, attention_mask=torch.ones_like(x), generation_config=gen)
    if not stream:
        with torch.inference_mode():
            out = model.generate(**kwargs)
        yield tok.decode(out[0,len(ids):], skip_special_tokens=True)
        return
    streamer = TextIteratorStreamer(tok, skip_prompt=True, skip_special_tokens=True)
    errors = []

    def worker():
        try:
            with torch.inference_mode():
                model.generate(**kwargs, streamer=streamer)
        except BaseException as exc:
            errors.append(exc)
            streamer.end()

    thread = threading.Thread(target=worker)
    thread.start()
    try:
        yield from streamer
    finally:
        thread.join()
    if errors:
        raise errors[0]


def export(history, settings):
    path = OUTPUT / "exports" / (datetime.now().strftime("%Y%m%d-%H%M%S-%f")+".json")
    save(path, dict(settings=settings, messages=[message("system", settings["system_prompt"]), *history]))
    return str(path)


class Session:
    def __init__(self, cfg, adapter):
        self.cfg = cfg
        self.tok = tokenizer(cfg)
        self.model = None
        self.switch(adapter)

    def switch(self, adapter):
        import torch
        self.model = None
        gc.collect()
        torch.cuda.empty_cache()
        with memory_guard():
            self.model = load(self.cfg, gpu(self.cfg), adapter)
        self.adapter = adapter

    def reply(self, history, settings):
        with memory_guard():
            yield from generate(self.model, self.tok, history, settings, stream=True)

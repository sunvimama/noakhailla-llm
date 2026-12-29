from .utils import DATA, digest, file_hash, read


def identity(cfg):
    manifest = read(DATA / "manifest.json")
    if not manifest["ready"]:
        raise ValueError("Prepare data first")
    return digest([cfg, manifest["splits"]])


def checkpoint(run, step):
    return run / f"checkpoint-{step}"


def verify_run(run, cfg, complete=True):
    meta = read(run / "run.json")
    if meta["identity"] != identity(cfg) or meta["config"] != cfg or meta["smoke"]:
        raise ValueError("Expected matching pilot data and configuration")
    if complete and not (run / "complete.json").is_file():
        raise ValueError("Incomplete run. Resume before comparing.")
    return meta


def adapter_path(run, step):
    path = checkpoint(run, step)
    mark = read(path / "metrics.json")
    if (mark["step"] != step or mark["identity"] != read(run / "run.json")["identity"]
            or mark["adapter_sha256"] != file_hash(path / "adapter_model.safetensors")
            or mark["spec_sha256"] != file_hash(path / "adapter_config.json")):
        raise ValueError("Checkpoint integrity mismatch")
    return path


def selected(run, cfg):
    meta = verify_run(run, cfg)
    choice = read(run / "selected.json")
    if choice["step"] not in meta["points"]:
        raise ValueError("Invalid selection")
    from .evaluation import signature
    if choice["signature"] != signature(cfg):
        raise ValueError("Benchmark changed after selection. Restore the original benchmark.")
    adapter = adapter_path(run, choice["step"])
    if choice["sha256"] != file_hash(adapter / "adapter_model.safetensors"):
        raise ValueError("Selected weights changed")
    return adapter

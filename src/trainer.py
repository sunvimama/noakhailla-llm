import csv
import math
import random
import uuid
from importlib.metadata import version

from .dataset import tokenize_split
from .model import gpu, load, loss_sum, tokenizer, validation
from .runs import adapter_path, checkpoint, identity, verify_run
from .sampling import epoch_order, exposure
from .utils import ROOT, file_hash, plan, save


def repetition_check(model, tok, cfg, writer, step):
    """Short, deterministic warning probes from validation. No test or benchmark access."""
    from .evaluation import measure, warnings
    from .inference import generate
    from .masking import encode
    from .preprocessing import records
    settings = dict(cfg["inference"], temperature=0., max_new_tokens=64)
    samples = []
    model.eval()
    try:
        for item in records("validation")[:8]:
            history = item["messages"][1:2]
            reply = next(generate(model, tok, history, settings))
            samples.append(dict(id=item["conversation_id"], response=reply, tokens=len(encode(tok,reply))))
    finally:
        model.train()
    metrics, details = measure(samples)
    flags = warnings(metrics, cfg)
    for key in ("heda_response_fraction","multiple_heda","repeated_3gram_fraction","empty"):
        writer.add_scalar("probe/" + key, metrics[key], step)
    if flags:
        print(f"Step {step} validation probe warnings: {flags}. Review before selection.")
    return dict(samples=samples, metrics=metrics, details=details, flags=flags)


def graphs(run):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    rows = {}
    for log in sorted(run.glob("session-*/metrics.csv")):
        with log.open(newline="") as f:
            for row in csv.DictReader(f):
                if row.get("step") and row.get("peak_gib"):
                    rows[int(row["step"])] = row
    for key in ["train_loss", "validation_loss"]:
        pairs = [(s, float(r[key])) for s,r in sorted(rows.items()) if r[key]]
        if pairs:
            fig, ax = plt.subplots(figsize=(8,4))
            ax.plot(*zip(*pairs), marker="." if len(pairs) < 10 else None)
            ax.set(xlabel="Optimizer step", ylabel=key, title=run.name)
            ax.grid(alpha=.25)
            fig.tight_layout()
            fig.savefig(run / f"{key}.png")
            plt.close(fig)


def save_checkpoint(run, model, opt, schedule, scaler, row, ident):
    import torch
    temp = run / ("saving-" + uuid.uuid4().hex)
    model.save_pretrained(temp, safe_serialization=True, save_embedding_layers=False)
    torch.save(dict(optimizer=opt.state_dict(), scheduler=schedule.state_dict(),
                    scaler=scaler.state_dict(), cpu=torch.get_rng_state(),
                    cuda=torch.cuda.get_rng_state(), python=random.getstate()), temp / "state.pt")
    save(temp / "metrics.json", dict(**row, identity=ident,
         adapter_sha256=file_hash(temp / "adapter_model.safetensors"),
         spec_sha256=file_hash(temp / "adapter_config.json")))
    temp.rename(checkpoint(run, row["step"]))


def train(cfg, run, smoke, resume):
    import bitsandbytes as bnb
    import torch
    from torch.utils.tensorboard import SummaryWriter
    from tqdm import tqdm
    from transformers import get_scheduler, set_seed

    if not resume and run.exists():
        raise FileExistsError(f"Run exists: {run}. Use a fresh --run name or --resume.")
    if resume and (run / "complete.json").exists():
        raise ValueError("Completed run cannot be resumed")
    dtype = gpu(cfg)
    from .evaluation import check_independence
    from .preprocessing import records
    train_rows = records("train")
    check_independence(train_rows)
    counts = exposure(train_rows)
    set_seed(cfg["seed"])
    tok = tokenizer(cfg)
    data = tokenize_split("train", tok, cfg)
    val = tokenize_split("validation", tok, cfg)
    width, per_epoch, total, points = plan(len(data), cfg, smoke)
    orders = [epoch_order(counts, width, cfg["seed"] + e, cfg.get("max_heda_per_update"))
              for e in range((total + per_epoch - 1) // per_epoch)]
    ident = identity(cfg)
    print(f"{total} optimizer steps; checkpoint steps {points}")
    start = 0
    adapter = None
    versions = {k:version(k) for k in ("torch","transformers","peft","accelerate","bitsandbytes")}
    if resume:
        meta = verify_run(run, cfg, complete=False)
        if meta["versions"] != versions or meta["points"] != points:
            raise ValueError("Restore original training environment and schedule")
        start = max((s for s in points if checkpoint(run,s).is_dir()), default=0)
        if start:
            adapter = adapter_path(run, start)
        print("Restarting after completed step", start)
    else:
        run.mkdir(parents=True, exist_ok=False)
        save(run / "run.json", dict(config=cfg, identity=ident, steps=total, points=points,
             versions=versions, smoke=smoke, precision=str(dtype), gpu=torch.cuda.get_device_name()))
    torch.cuda.reset_peak_memory_stats()
    model = load(cfg, dtype, adapter=adapter, training=True)
    params = [p for p in model.parameters() if p.requires_grad]
    opt = bnb.optim.AdamW8bit(params, lr=cfg["learning_rate"], weight_decay=cfg["weight_decay"])
    schedule = get_scheduler(cfg["lr_scheduler"], optimizer=opt,
        num_warmup_steps=math.ceil(total*cfg["warmup_ratio"]), num_training_steps=total)
    scaler = torch.amp.GradScaler("cuda", enabled=dtype == torch.float16, init_scale=256)
    if adapter:
        state = torch.load(adapter / "state.pt", map_location="cpu", weights_only=True)
        opt.load_state_dict(state["optimizer"])
        schedule.load_state_dict(state["scheduler"])
        scaler.load_state_dict(state["scaler"])
        torch.set_rng_state(state["cpu"])
        torch.cuda.set_rng_state(state["cuda"])
        random.setstate(state["python"])
        del state
    session = f"session-{len(list(run.glob('session-*'))):04d}"
    (run / session).mkdir()
    logs = ROOT / "logs" / run.parent.name / run.name / session
    micro = cfg["micro_batch_size"]
    with (SummaryWriter(str(logs)) as writer,
          (run / session / "metrics.csv").open("x", newline="") as csv_file,
          tqdm(total=total, initial=start, unit="step") as bar):
        fields = ["step","train_loss","validation_loss","grad_norm","lr","peak_gib"]
        log = csv.DictWriter(csv_file, fieldnames=fields)
        log.writeheader()
        for index in range(start, total):
            epoch, offset = divmod(index, per_epoch)
            order = orders[epoch]
            group = [data[i] for i in order[offset*width:(offset+1)*width]]
            # Normalize once across the entire update, including a partial last batch.
            count = sum(y != -100 for x in group for y in x["labels"][1:])
            opt.zero_grad(set_to_none=True)
            train_loss = 0.
            for i in range(0, len(group), micro):
                loss, _ = loss_sum(model, group[i:i+micro], tok.pad_token_id, dtype)
                train_loss += loss.item() / count
                scaler.scale(loss / count).backward()
                del loss
            scaler.unscale_(opt)
            norm = torch.nn.utils.clip_grad_norm_(params, cfg["max_grad_norm"], error_if_nonfinite=True)
            lr = opt.param_groups[0]["lr"]
            scaler.step(opt)
            scaler.update()
            schedule.step()
            step = index + 1
            val_loss = ""
            if step in points:
                val_loss = validation(model, val, tok.pad_token_id, dtype)
                bar.write(f"Step {step}: validation loss {val_loss:.6f}")
            row = dict(step=step, train_loss=train_loss, validation_loss=val_loss,
                       grad_norm=norm.item(), lr=lr, peak_gib=torch.cuda.max_memory_allocated()/2**30)
            log.writerow(row)
            csv_file.flush()
            for k,v in row.items():
                if k != "step" and v != "":
                    writer.add_scalar(k, v, step)
            bar.update()
            bar.set_postfix(loss=f"{train_loss:.4f}", norm=f"{norm.item():.3f}",
                            lr=f"{lr:.2g}", peak=f"{row['peak_gib']:.2f}GiB")
            if step in points:
                if not smoke:
                    probe = repetition_check(model, tok, cfg, writer, step)
                    save(run / session / f"probe-{step}.json", probe)
                writer.flush()
                save_checkpoint(run, model, opt, schedule, scaler, row, ident)
                graphs(run)
    graphs(run)
    save(run / "complete.json", dict(steps=total, points=points))
    print("Completed:", run)

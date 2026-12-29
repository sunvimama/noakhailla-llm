"""Create inspectable labels and the deterministic epoch plan without running a model."""
from collections import Counter
from src.dataset import tokenize_split
from src.evaluation import check_independence
from src.model import tokenizer
from src.preprocessing import jsonl, records
from src.sampling import epoch_order, exposure
from src.utils import DATA, REPORTS, config, digest, file_hash, plan, save


def export(cfg):
    tok = tokenizer(cfg)
    train = records("train")
    check_independence(train)
    dest = DATA / "tokenized"
    manifest = dict(model=cfg["model"], revision=cfg["revision"], template=digest(tok.get_chat_template()),
                    config=digest(cfg), splits={})
    for split in ("train","validation"):
        rows = train if split=="train" else records(split)
        dataset = tokenize_split(split, tok, cfg)
        examples = []
        for row, encoded in zip(rows,dataset,strict=True):
            target = [y for y in encoded["labels"] if y != -100]
            expected = "".join(m["content"]+tok.eos_token for m in row["messages"][2::2])
            actual = tok.decode(target,skip_special_tokens=False,clean_up_tokenization_spaces=False)
            if expected != actual or target.count(tok.eos_token_id) != len(row["messages"])//2:
                raise ValueError(f"Unexpected supervision in {split}/{row['conversation_id']}")
            examples.append(dict(conversation_id=row["conversation_id"],**encoded))
        path = dest / f"{split}.jsonl"
        jsonl(path,examples)
        manifest["splits"][split] = dict(source=file_hash(DATA/"processed"/path.name),
            sha256=file_hash(path), conversations=len(examples),
            token_count=sum(len(r["input_ids"]) for r in examples),
            supervised=sum(y != -100 for r in examples for y in r["labels"]),
            longest=max(len(r["input_ids"]) for r in examples))
    width, _, _, points = plan(len(train),cfg)
    counts = exposure(train)
    def schedule(cap):
        order = epoch_order(counts,width,cfg["seed"],cap)
        batches = [order[i:i+width] for i in range(0,len(order),width)]
        return [dict(step=i+1,heda=sum(counts[j] for j in batch),
                     ids=[train[j]["conversation_id"] for j in batch]) for i,batch in enumerate(batches)]
    original, adjusted = schedule(None), schedule(cfg.get("max_heda_per_update"))
    hist = lambda steps: dict(sorted(Counter(r["heda"] for r in steps).items()))
    summary = dict(before=hist(original),after=hist(adjusted),occurrences=sum(counts),
                   conversations_with_heda=sum(bool(n) for n in counts),checkpoints=points)
    save(REPORTS/"epoch-plan.json",dict(**summary,updates=adjusted))
    save(dest/"manifest.json",manifest)
    print(manifest["splits"])
    print(summary)


if __name__ == "__main__":
    export(config())

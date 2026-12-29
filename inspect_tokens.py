import argparse
import json
from src.utils import config
from src.model import tokenizer
from src.masking import masked, probe, render
from src.preprocessing import records

if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--id", default="1")
    p.add_argument("--split", choices=["train","validation"], default="train")
    args = p.parse_args()
    cfg = config()
    tok = tokenizer(cfg)
    row = next((r for r in records(args.split) if r["conversation_id"] == args.id), None)
    if row is None:
        p.error("Unknown conversation ID")
    msgs = row["messages"]
    print(json.dumps(row, indent=2, ensure_ascii=False))
    print(render(tok, msgs))
    print(probe(tok, msgs, cfg["max_sequence_length"]))
    sample = masked(tok, msgs, cfg["max_sequence_length"])
    live = []
    print("index\tID\tlabel\tstate\ttoken")
    for i,(x,y) in enumerate(zip(sample["input_ids"],sample["labels"])):
        if y != -100:
            live.append(y)
        print(i, x, y, "mask" if y == -100 else "learn", repr(tok.convert_ids_to_tokens(x)), sep="\t")
    print("Decoded supervision:", tok.decode(live, skip_special_tokens=False))
    print(f"Supervised: {len(live)/len(sample['labels']):.2%}")

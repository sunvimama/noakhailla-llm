"""Diagnostic generations and held-out evaluation. No automated dialect grades."""
import math
import re
from collections import Counter
from .audit import NK, agreement, grams
from .inference import generate
from .model import validation
from .preprocessing import words
from .utils import ROOT, digest, message, read
from .runs import identity


def benchmark():
    return read(ROOT / "configs/diagnostics.json")


def signature(cfg):
    return digest([identity(cfg), benchmark(), "diagnostics-v1"])


def check_independence(train):
    prompts = {tuple(words(m["content"])) for r in train for m in r["messages"][1::2]}
    for case in benchmark():
        for q in case["prompts"]:
            if tuple(words(q)) in prompts:
                raise ValueError("Diagnostic prompt occurs in training. Replace the diagnostic.")


def measure(outputs):
    n = len(outputs)
    texts = [r["response"] for r in outputs]
    docs = [words(t) for t in texts]
    freq = Counter(w for d in docs for w in d)
    total = max(1, freq.total())
    lengths = sorted(map(len,docs))
    stats = dict(responses=n, empty=sum(not t.strip() for t in texts),
          bengali_script=sum(bool(re.search("[\u0980-\u09ff]", t)) for t in texts),
          possible_agreement_errors=sum(agreement(t) for t in texts),
          mean_words=sum(lengths)/n, median_words=lengths[n//2],
          mean_generated_tokens=sum(r["tokens"] for r in outputs)/n,
          unique_words=len(freq), type_token_ratio=len(freq)/total,
          heda_response_fraction=sum("heda" in d for d in docs)/n,
          heda_per_1000_words=1000*freq["heda"]/total,
          multiple_heda=sum(d.count("heda") > 1 for d in docs),
          heda_openings=sum(d[:1]==["heda"] for d in docs),
          adjacent_repeated_words=sum(any(a==b for a,b in zip(d,d[1:])) for d in docs))
    for size in (2,3,4):
        counts = [Counter(grams(d,size)) for d in docs]
        stats[f"repeated_{size}gram_fraction"] = (sum(c.total()-len(c) for c in counts)
                                                / max(1,sum(c.total() for c in counts)))
    for kind in ("context","capability"):
        results = [row[kind] for row in outputs if kind in row]
        if results:
            stats[kind+"_anchor_hits"] = sum(results)
            stats[kind+"_anchor_checks"] = len(results)
    details = dict(top_openings=Counter(" ".join(d[:2]) for d in docs if d).most_common(10),
        repeated_phrases=Counter(g for d in docs for g in grams(d,3)).most_common(20),
        nk_counts={k:sum(grams(d,len(k.split())).count(k) for d in docs) for k in NK})
    details["repeated_phrases"] = [p for p in details["repeated_phrases"] if p[1]>1]
    return stats, details


def warnings(stats, cfg):
    flags = []
    if stats["heda_response_fraction"] > cfg["heda_response_limit"] or stats["multiple_heda"]:
        flags.append("Review heda usage")
    if stats["repeated_3gram_fraction"] > cfg["repeat_trigram_limit"]:
        flags.append("Review repetition")
    if stats["empty"]:
        flags.append("Empty response")
    return flags


def retained(base, candidate):
    """Paired checks only. Absence of base hits gives an empty denominator."""
    summary = {}
    for kind in ("capability", "context"):
        pairs = [(a[kind],b[kind]) for a,b in zip(base,candidate,strict=True) if kind in a]
        summary[kind] = dict(base_hits=sum(a for a,b in pairs),
                             retained=sum(a and b for a,b in pairs),
                             lost=sum(a and not b for a,b in pairs),
                             gained=sum(b and not a for a,b in pairs))
    return summary


def evaluate(model, tok, cfg, dataset, dtype, final_rows=None):
    from transformers import set_seed
    from tqdm import tqdm
    from .masking import encode
    loss = validation(model, dataset, tok.pad_token_id, dtype)
    outputs = []
    def answer(key, category, history, checks):
        set_seed(cfg["seed"] + len(outputs))
        text = next(generate(model, tok, history, cfg["inference"]))
        row = dict(id=key, category=category, prompt=history[-1]["content"], history=history.copy(),
                   response=text, tokens=len(encode(tok,text)))
        for kind, anchor in checks.items():
            if anchor is not None:
                row[kind] = anchor.casefold() in words(text)
                row[kind+"_expected"] = anchor
        outputs.append(row)
        return text

    if final_rows is None:
        for i, case in enumerate(tqdm(benchmark(), desc="Diagnostics")):
            history = []
            for j,q in enumerate(case["prompts"]):
                history.append(message("user",q))
                checks = dict(context=case.get("context",{}).get(str(j)),
                              capability=case.get("checks",{}).get(str(j)))
                response = answer(f"{i+1}.{j+1}", case["category"], history, checks)
                history.append(message("assistant",response))
    else:
        for row in tqdm(final_rows, desc="Final Batch 89"):
            turns = row["messages"][1:]
            for j in range(1,len(turns),2):
                answer(f"{row['conversation_id']}.{(j+1)//2}", "test89", turns[:j], {})
                outputs[-1]["reference"] = turns[j]["content"]
    stats, details = measure(outputs)
    stats.update(assistant_loss=loss, perplexity=math.exp(loss) if loss < 709 else None)
    return dict(signature=signature(cfg), settings=cfg["inference"], metrics=stats, details=details,
                flags=warnings(stats,cfg), responses=outputs)

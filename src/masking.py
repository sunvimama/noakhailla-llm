"""Derive and prove response spans using the model's own generation prefixes."""
import re
from .preprocessing import validate


def render(tok, messages, generate=False):
    return tok.apply_chat_template(messages, tokenize=False, add_generation_prompt=generate)


def encode(tok, text):
    return tok.encode(text, add_special_tokens=False)


def check_content(tok, messages):
    for m in messages:
        if any(s and s in m["content"] for s in tok.all_special_tokens):
            raise ValueError("Special token literal inside message")


def masked(tok, messages, limit):
    validate(messages)
    check_content(tok, messages)
    if not tok.eos_token or tok.eos_token_id is None:
        raise ValueError("Tokenizer needs an end-of-turn EOS")
    full = render(tok, messages)
    ids = encode(tok, full)
    if len(ids) > limit:
        raise ValueError(f"{len(ids)} tokens exceeds {limit}. Increase length, no truncation permitted.")
    labels = [-100] * len(ids)
    ends = []
    for i in range(2, len(messages), 2):
        prefix = render(tok, messages[:i], True)
        answer = messages[i]["content"] + tok.eos_token
        through = prefix + answer
        if not full.startswith(through) or not render(tok, messages[:i+1]).startswith(through):
            raise ValueError("Unsupported chat template: response/EOS boundary cannot be verified")
        before, after = encode(tok, prefix), encode(tok, through)
        start, stop = len(before), len(after)
        if (ids[:start] != before or ids[:stop] != after or stop <= start + 1
                or after[-1] != tok.eos_token_id or (ends and start <= ends[-1])
                or tok.decode(ids[start:stop], skip_special_tokens=False,
                              clean_up_tokenization_spaces=False) != answer):
            raise ValueError("Unsafe token boundary or non-lossless response")
        labels[start:stop] = ids[start:stop]
        ends.append(stop)
    if not ends or all(y == -100 for y in labels):
        raise ValueError("All labels masked")
    return dict(input_ids=ids, labels=labels)


def probe(tok, messages, limit):
    custom = masked(tok, messages, limit)
    native_ids = tok.apply_chat_template(messages, tokenize=True, add_generation_prompt=False,
                                         return_dict=False)
    if native_ids != custom["input_ids"]:
        raise ValueError("IDs differ from native template")
    if not re.search(r"{%-?\s*generation\b", tok.get_chat_template()):
        return "No native generation tags. Using verified prefix spans."
    native = tok.apply_chat_template(messages, tokenize=True, return_dict=True,
                                     return_assistant_tokens_mask=True)
    same = list(native["assistant_masks"]) == [int(x != -100) for x in custom["labels"]]
    return f"Native mask matches response + EOS: {same}. Using verified prefix spans."


def pad(batch, pad_id):
    if pad_id is None:
        raise ValueError("Tokenizer needs a padding ID")
    width = max(len(x["input_ids"]) for x in batch)
    out = dict(input_ids=[], labels=[], attention_mask=[])
    for row in batch:
        n = len(row["input_ids"])
        out["input_ids"].append(row["input_ids"] + [pad_id] * (width - n))
        out["labels"].append(row["labels"] + [-100] * (width - n))
        out["attention_mask"].append([1] * n + [0] * (width - n))
    return out

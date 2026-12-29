from .masking import masked, probe
from .preprocessing import records
from .utils import DATA, save


def tokenize_split(split, tok, cfg):
    from datasets import Dataset
    rows = records(split)
    limit = cfg["max_sequence_length"]
    result, errors = [], []
    for row in rows:
        try:
            result.append(masked(tok, row["messages"], limit))
        except ValueError as exc:
            errors.append(dict(**row, error=str(exc)))
    save(DATA / "quarantine" / f"{split}_tokenization.json", errors)
    if errors:
        raise ValueError(f"{len(errors)} unsafe examples in {split}. Inspect data/quarantine.")
    print(probe(tok, rows[0]["messages"], limit))
    return Dataset.from_list(result)

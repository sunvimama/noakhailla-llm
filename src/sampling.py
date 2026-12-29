"""Deterministic whole-dialogue shuffle with bounded local word concentration."""
import random
from .preprocessing import words


def exposure(rows):
    return [sum(words(m["content"]).count("heda") for m in r["messages"][2::2]) for r in rows]


def epoch_order(counts, width, seed, cap=None):
    order = list(range(len(counts)))
    rng = random.Random(seed)
    rng.shuffle(order)
    if cap is None:
        return order
    if cap < 1 or max(counts, default=0) > cap:
        raise ValueError("Increase max_heda_per_update or set it to null. Conversations stay intact.")
    groups = [order[i:i+width] for i in range(0,len(order),width)]
    totals = [sum(counts[i] for i in g) for g in groups]
    for k,g in enumerate(groups):
        # Exchange complete dialogues only. Leave all other shuffled positions alone.
        while totals[k] > cap:
            pos = max(range(len(g)), key=lambda i: counts[g[i]])
            weight = counts[g[pos]]
            candidates = [j for j, n in enumerate(totals) if n+weight <= cap
                          and any(counts[i]==0 for i in groups[j])]
            if not candidates:
                raise ValueError("Cannot balance without repetition. Increase max_heda_per_update or use null.")
            j = rng.choice(candidates)
            other = rng.choice([p for p,i in enumerate(groups[j]) if not counts[i]])
            g[pos], groups[j][other] = groups[j][other], g[pos]
            totals[k] -= weight
            totals[j] += weight
    result = [i for g in groups for i in g]
    if sorted(result) != list(range(len(counts))):
        raise RuntimeError("Invalid training permutation")
    return result

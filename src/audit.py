from collections import Counter
from .preprocessing import words
from .utils import DATA, read

NK = ("ai aar aare angor togor ogga killai koddur beke beggin heda udriya higun bhitre "
      "achokka hobore bheinna kodu hani konai hiyane haf sai loibi aijja hairbi "
      "tui anne aiben khaiben koirben jaiben anner annere").split() + ["goda begga"]


def grams(tokens, n):
    return [" ".join(tokens[i:i+n]) for i in range(len(tokens)-n+1)]


def agreement(text):
    w = set(words(text))
    return bool(("tui" in w and w.intersection({"aiben", "khaiben", "koirben", "jaiben"}))
                or ("anne" in w and w.intersection({"aibi", "loibi", "hairbi", "koroser", "kos"})))


def distribution(xs):
    s = sorted(xs)
    return dict(min=s[0], median=s[len(s)//2], p95=s[int(.95*(len(s)-1))],
                max=s[-1], mean=round(sum(s)/len(s), 3), total=sum(s))


def lexical(rows):
    turns = [(r["conversation_id"], i, m["content"]) for r in rows
             for i, m in enumerate(r["messages"][2::2], 1)]
    docs = [words(s) for _, _, s in turns]
    freq = Counter(w for d in docs for w in d)
    users = Counter(w for r in rows for m in r["messages"][1::2] for w in words(m["content"]))
    flags = []
    for (cid, i, text), d in zip(turns, docs):
        reasons = []
        if d.count("heda") > 1:
            reasons.append("multiple heda")
        if agreement(text):
            reasons.append("possible register mismatch")
        if any("\u0980" <= ch <= "\u09ff" for ch in text):
            reasons.append("Bengali script")
        if len(grams(d, 3)) > len(set(grams(d, 3))):
            reasons.append("repeated trigram")
        if reasons:
            flags.append(dict(conversation_id=cid, assistant_turn=i, review=reasons))
    total = max(1, freq.total())
    return dict(conversations=len(rows), assistants=len(docs),
                messages_excluding_system=dict(Counter(len(r["messages"])-1 for r in rows)),
                assistant_words=distribution(list(map(len, docs))),
                assistant_vocabulary=dict(freq.most_common()), user_vocabulary=dict(users.most_common()),
                at_least_one_percent={w:n/total for w,n in freq.most_common() if n/total >= .01},
                openings={n:Counter(" ".join(d[:n]) for d in docs if len(d)>=n).most_common(50)
                          for n in (1,2,3)},
                common_ngrams={n:Counter(g for d in docs for g in grams(d,n)).most_common(80)
                               for n in (2,3,4)},
                nk_counts={k:sum(grams(d, len(k.split())).count(k) for d in docs) for k in NK},
                heda_response_fraction=sum("heda" in d for d in docs)/len(docs),
                heda_per_1000_words=1000*freq["heda"]/total, review=flags)


def audit(tok=None, cfg=None):
    from .preprocessing import records
    from .dataset import tokenize_split
    report = {"manifest":read(DATA / "manifest.json")}
    for split in ("train", "validation"):
        section = report[split] = lexical(records(split))
        if tok is not None:
            dataset = tokenize_split(split, tok, cfg)
            section["template_tokens"] = distribution([len(x["input_ids"]) for x in dataset])
            section["target_tokens"] = distribution([sum(y != -100 for y in x["labels"]) for x in dataset])
            print(split, section["template_tokens"], "targets", section["target_tokens"])
        print(split, "heda response rate", f"{section['heda_response_fraction']:.2%}",
              "openings", section["openings"][1][:5], "review flags", len(section["review"]))
    return report

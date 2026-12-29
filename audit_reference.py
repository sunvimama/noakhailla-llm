"""Read-only cross-check against explicitly corrected Batch 10 in the supplied NK PDF."""
import re
from collections import Counter, defaultdict
from src.audit import NK, grams
from src.preprocessing import records, words
from src.utils import DATA, REPORTS, save, file_hash


def corrected(pdf):
    from pypdf import PdfReader
    pages = PdfReader(pdf).pages
    def clean(i):
        return " ".join(pages[i].extract_text().split())
    if len(pages) != 74 or "Status: User- corrected lines" not in clean(69):
        raise ValueError("Check the NK reference edition before extracting corrected line IDs.")
    joined = " ".join(clean(i) for i in range(70,74)).split("Note:",1)[0]
    result = {}
    for cid,body in re.findall(r"Conversation (\d+) (.*?)(?=Conversation \d+ |$)",joined):
        for line,text in re.findall(r"\u25cf L(\d+): (.*?)(?=\u25cf|$)",body):
            key = f"10/{cid}/L{line}"
            if key in result:
                raise ValueError(f"Duplicate reference ID {key}")
            # The PDF explicitly marks parentheses as explanatory glosses.
            result[key] = words(re.sub(r"\([^()]*\)", " ", text))
    if len(set(k.split('/')[1] for k in result)) != 20 or not all(result.values()):
        raise ValueError("Incomplete corrected reference extraction")
    return result


def audit():
    path = DATA/"reference/nk_samples.pdf"
    refs = corrected(path)
    report = dict(reference_sha256=file_hash(path), section="Batch 10, corrected lines only, pp. 71-74",
                  reference_lines=len(refs), reference_vocab=Counter(w for t in refs.values() for w in t),
                  splits={})
    for split in ("train","validation"):
        matches = defaultdict(list)
        vocab = Counter()
        for r in records(split):
            for i,m in enumerate(r["messages"][1:],1):
                seq = words(m["content"])
                matches[tuple(seq)].append([r["conversation_id"],i,m["role"]])
                vocab.update(seq)
        exact = {key:matches[tuple(seq)] for key,seq in refs.items() if tuple(seq) in matches}
        coverage = {key:dict(reference=sum(grams(t,len(key.split())).count(key) for t in refs.values()),
                             pilot=sum(grams(t,len(key.split())).count(key)*len(ids) for t,ids in matches.items()))
                    for key in NK}
        report["splits"][split] = dict(exact_normalized_line_matches=exact, nk_counts=coverage,
                                        reference_words_absent=sorted(report["reference_vocab"].keys()-vocab.keys()))
        print(split, len(exact), "of",len(refs),"corrected lines match individual turns")
    save(REPORTS/"reference-overlap.json",report)


if __name__ == "__main__":
    audit()

"""Allow-listed import only. Archive names are never used as output paths."""
import collections
import io
import json
import re
import zipfile
from pathlib import Path, PurePosixPath

from .utils import DATA, ROOT, REPORTS, SYSTEM, file_hash, message, save, write

ARCHIVE = "noakhailla-20261228T171256Z-1-001.zip"
ORGANIZED = "Noakhailla_Organized_Dataset.zip"
SPLITS = {
    "train": ("Noakhailla-Pilot-Train.txt", 1127, 2955),
    "validation": ("Noakhailla-Pilot-Validation.txt", 60, 153),
    "test89": ("Noakhailla-Chat-89.txt", 20, 81),
    "future90": ("Noakhailla-Chat-90.txt", 20, 84),
    "future91-96": ("Noakhailla-Chat-91-96.txt", 120, 446),
    "future97-102": ("Noakhailla-Chat-97-102.txt", 120, 437),
}
HEADER = re.compile(r"^Conversation[ \t]+(\d+)[ \t]*$", re.M)
ROLE = re.compile(r"^(User|Assistant):[ \t]?(.*)$")
LIMIT = 32 * 1024**2


def locate(source=None):
    if source:
        path = Path(source).resolve(strict=True)
        if path.is_dir() or path.name == ARCHIVE:
            return path
        raise ValueError(f"Expected source folder or {ARCHIVE}")
    for root in (ROOT, ROOT.parent):
        paths = [p for p in root.iterdir() if p.name in {"noakhailla", ARCHIVE}]
        if paths:
            return next((p for p in paths if p.is_dir()), paths[0])
    raise FileNotFoundError(f"Specify --source pointing to noakhailla or {ARCHIVE}")


def member(z, name):
    matches = []
    for entry in z.infolist():
        p = PurePosixPath(entry.filename.replace("\\", "/"))
        if p.name == name:
            if p.is_absolute() or ".." in p.parts or ":" in str(p) or entry.is_dir():
                raise ValueError(f"Unsafe archive name for {name}")
            matches.append(entry)
    if len(matches) != 1 or matches[0].file_size > LIMIT:
        raise ValueError(f"Missing, ambiguous or oversized archive entry: {name}")
    return z.read(matches[0])


def collect(source):
    names = [info[0] for info in SPLITS.values()] + [ORGANIZED]
    if source.is_dir():
        files = {}
        for name in names:
            p = source / name
            if p.resolve().parent != source or p.stat().st_size > LIMIT:
                raise ValueError(f"Outside source or oversized: {name}")
            files[name] = p.read_bytes()
    else:
        with zipfile.ZipFile(source) as z:
            files = {name: member(z, name) for name in names}
    with zipfile.ZipFile(io.BytesIO(files.pop(ORGANIZED))) as z:
        files["nk_samples.pdf"] = member(z, "nk_samples.pdf")
    if not files["nk_samples.pdf"].startswith(b"%PDF-"):
        raise ValueError("Invalid NK reference")
    return files


def validate(messages):
    turns = messages[1:]
    if not messages or messages[0]["role"] != "system" or not messages[0]["content"].strip():
        raise ValueError("Missing system prompt")
    if not 2 <= len(turns) <= 12 or len(turns) % 2:
        raise ValueError("Expected 2-12 messages ending in assistant")
    for i, m in enumerate(turns):
        if m["role"] != ("user", "assistant")[i % 2] or not m["content"].strip():
            raise ValueError(f"Empty or non-alternating turn {i+1}")
        if re.search(r"<\|.*?\|>", m["content"]):
            raise ValueError("Reserved template delimiter")


def parse(text, source):
    text = text.removeprefix("\ufeff").replace("\r\n", "\n").replace("\r", "\n")
    headers = list(HEADER.finditer(text))
    good, bad = [], []
    pre = text[:headers[0].start()] if headers else text
    if pre.strip() or not headers:
        bad.append(dict(source=source, error="Unrecognized preamble or no headers", raw=pre))
    counts = collections.Counter(h[1] for h in headers)
    for i, h in enumerate(headers):
        raw = text[h.start():headers[i+1].start() if i+1 < len(headers) else len(text)]
        meta = dict(source=source, conversation_id=h[1])
        msgs = [message("system", SYSTEM)]
        try:
            if counts[h[1]] > 1:
                raise ValueError("Duplicate conversation ID in source")
            for line in raw.split("\n")[1:]:
                match = ROLE.match(line)
                if match:
                    msgs.append(message(match[1].lower(), match[2]))
                elif re.match(r"^(?:Conversation\b|(?:system|human|assistant|user|bot)\s*:)", line, re.I):
                    raise ValueError("Malformed header or role")
                elif len(msgs) > 1:
                    msgs[-1]["content"] += "\n" + line
                elif line.strip():
                    raise ValueError("Text outside speaker turns")
            for m in msgs:
                m["content"] = m["content"].strip("\n")
            validate(msgs)
            good.append(dict(**meta, messages=msgs))
        except ValueError as exc:
            bad.append(dict(**meta, raw=raw, error=str(exc)))
    return good, bad


def words(s):
    return re.findall(r"\w+(?:'\w+)*", s.casefold())


def overlaps(groups, threshold=0.8):
    """Exact normalized conversations, shared prompts and trigram Jaccard candidates."""
    idx = collections.defaultdict(list)
    exact, prompts, gramsets = {}, {}, {}
    result = dict(duplicates=[], near=[], shared_users=[])
    for split, rows in groups.items():
        for row in rows:
            key = f"{split}/{row['conversation_id']}"
            turns = tuple(tuple(words(m["content"])) for m in row["messages"][1:])
            if turns in exact:
                result["duplicates"].append([exact[turns], key])
            else:
                exact[turns] = key
            for q in turns[::2]:
                if q in prompts and prompts[q].split("/")[0] != split:
                    result["shared_users"].append([prompts[q], key, len(q)])
                prompts.setdefault(q, key)
            seq = [w for t in turns for w in (*t, "|")]
            grams = set(zip(seq, seq[1:], seq[2:]))
            common = collections.Counter(other for g in grams for other in idx[g])
            for other, n in common.items():
                similarity = n / (len(grams) + gramsets[other] - n)
                if similarity >= threshold and exact[turns] != other:
                    result["near"].append([other, key, round(similarity, 4)])
            gramsets[key] = len(grams)
            for g in grams:
                idx[g].append(key)
    return result


def jsonl(path, rows):
    write(path, "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows))


def prepare(source):
    manifest = DATA / "manifest.json"
    save(manifest, {"ready": False})
    files = collect(source)
    write(DATA / "reference/nk_samples.pdf", files.pop("nk_samples.pdf"))
    groups, stats = {}, {}
    failed = False
    for split, (name, n, a) in SPLITS.items():
        directory = DATA / ("future" if split.startswith("future") else "raw")
        write(directory / name, files[name])
        try:
            rows, bad = parse(files[name].decode("utf-8-sig"), name)
        except UnicodeDecodeError as exc:
            rows, bad = [], [dict(source=name, error=str(exc), raw_file=name)]
        groups[split] = rows
        turns = sum(len(x["messages"]) // 2 for x in rows)
        jsonl(DATA / "quarantine" / f"{split}.jsonl", bad)
        path = (directory if split.startswith("future") else DATA / "processed") / f"{split}.jsonl"
        jsonl(path, rows)
        stats[split] = dict(conversations=len(rows), assistants=turns, quarantined=len(bad),
                            expected=[n, a], sha256=file_hash(path), raw_sha256=file_hash(directory / name))
        print(f"{split}: {len(rows)}/{n} conversations, {turns}/{a} assistants, {len(bad)} quarantined")
        failed |= bool(bad) or (len(rows), turns) != (n, a)
    matches = overlaps(groups)
    save(REPORTS / "overlaps.json", matches)
    print("Review matches:", {k: len(v) for k, v in matches.items()})
    failed |= any(not any(x.startswith("future") for x in pair) for pair in matches["duplicates"])
    save(manifest, dict(ready=not failed, splits=stats, matches={k: len(v) for k,v in matches.items()}))
    if failed:
        raise ValueError("Pilot blocked. Inspect data/quarantine, data/manifest.json and reports/overlaps.json.")


def records(split):
    if split not in ("train", "validation", "test89"):
        raise ValueError("Excluded split")
    from .utils import read
    manifest = read(DATA / "manifest.json")
    path = DATA / "processed" / f"{split}.jsonl"
    if not manifest["ready"] or file_hash(path) != manifest["splits"][split]["sha256"]:
        raise ValueError("Data incomplete or modified. Run prepare_data.py again.")
    rows = [json.loads(line) for line in path.read_text(encoding="utf8").split("\n") if line]
    name, n, a = SPLITS[split]
    if len(rows) != n or sum(len(r["messages"])//2 for r in rows) != a:
        raise ValueError("Split counts changed")
    for r in rows:
        validate(r["messages"])
        if r["source"] != name or r["messages"][0]["content"] != SYSTEM:
            raise ValueError("Unexpected source or system prompt")
    return rows

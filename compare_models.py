import argparse
import csv
import html
import re
from collections import Counter
from src.audit import lexical
from src.evaluation import signature, retained
from src.preprocessing import records, words
from src.runs import adapter_path, verify_run
from src.utils import REPORTS, config, file_hash, read, run_path, save, write


def cell(value):
    return "<td>" + html.escape(str(value)) + "</td>"


def excel_safe(value):
    return "'" + value if value.lstrip().startswith(("=", "+", "-", "@")) else value


def review_tags(prompt, reply):
    query, answer = words(prompt), words(reply)
    tags = []
    if query and query == answer:
        tags.append("Prompt copied")
    if any(answer[i:i+n] == answer[i+n:i+2*n]
           for n in range(2, len(answer)//2+1) for i in range(len(answer)-2*n+1)):
        tags.append("Adjacent repeated phrase")
    if re.search(r"(\d)\1{7,}", reply) or len(re.findall(r"\d+", reply)) >= 10:
        tags.append("Long numeric sequence")
    if answer.count("heda") > 1:
        tags.append("Multiple heda")
    return tags


def review_cell(prompt, reply):
    tags = review_tags(prompt, reply)
    badge = "<strong>" + html.escape(" · ".join(tags)) + "</strong><br>" if tags else ""
    return "<td>" + badge + html.escape(reply) + "</td>"


def probe_table(run, points):
    paths = [sorted(run.glob(f"session-*/probe-{s}.json")) for s in points]
    if not all(paths):
        return ""
    probes = [read(matches[-1])["samples"] for matches in paths]
    prompts = {r["conversation_id"]:r["messages"][1]["content"] for r in records("validation")}
    table = ["<h2>Short validation probes</h2><p>Greedy decoding with a 64-token limit. "
             "These probes are separate from the sampled diagnostic benchmark.</p><table>",
             "<tr><th>First question</th>"+"".join(f"<th>{s}</th>" for s in points)+"</tr>"]
    for series in zip(*probes, strict=True):
        if len({r["id"] for r in series}) != 1:
            raise ValueError("Validation probe IDs differ")
        q = prompts[series[0]["id"]]
        table.append("<tr>"+cell(q)+"".join(review_cell(q,r["response"]) for r in series)+"</tr>")
    return "".join(table)+"</table>"


def compare(run, cfg, points):
    sig = signature(cfg)
    reports = {"Base":read(REPORTS / sig / "base.json")}
    for step in points:
        report = read(run / "evaluation" / f"{step}.json")
        if report["adapter_sha256"] != file_hash(adapter_path(run,step) / "adapter_model.safetensors"):
            raise ValueError("Adapter changed since evaluation")
        reports[str(step)] = report
    base = reports["Base"]
    keys = [(r["id"],r["prompt"]) for r in base["responses"]]
    for r in reports.values():
        if (r["signature"] != sig or r["settings"] != cfg["inference"] or r["split"] != "validation"
                or [(x["id"],x["prompt"]) for x in r["responses"]] != keys):
            raise ValueError("Mismatched evaluation conditions. Re-evaluate.")
    ref = lexical(records("train"))
    page = ["<!doctype html><meta charset=utf-8><title>Noakhailla pilot</title>",
            "<style>body{font:15px system-ui;margin:2rem;color:#162637}table{border-collapse:collapse}",
            "td,th{border:1px solid #b4c7d1;padding:.65rem;vertical-align:top;white-space:pre-wrap;",
            "min-width:14rem;overflow-wrap:anywhere}th{position:sticky;top:0;background:#cee9e0}"
            "strong{color:#983f05;font-size:13px}tr:nth-child(even){background:#f3f7f7}</style>",
            "<h1>Noakhailla pilot</h1>",
            f"<p>Training replies containing heda {ref['heda_response_fraction']:.2%}. ",
            "Anchor matches are review aids. Check entire sequences, facts, language and tone manually.</p>"]
    header = "<tr><th>Item</th>" + "".join(f"<th>{k}</th>" for k in reports) + "</tr>"
    page.append("<p>Highlighted replies need review. Matching ignores punctuation and case. "
                "A phrase contains at least two words. Numeric flags mark eight identical digits "
                "in a row or at least ten numbers. A flag alone does not establish an error.</p>")
    page.append("<table>" + header)
    counts = [Counter(tag for row in report["responses"]
                      for tag in review_tags(row["prompt"],row["response"])) for report in reports.values()]
    for tag in ("Prompt copied","Adjacent repeated phrase","Long numeric sequence","Multiple heda"):
        page.append("<tr>"+cell(tag+" (replies)")+"".join(cell(c[tag]) for c in counts)+"</tr>")
    for metric in base["metrics"]:
        page.append("<tr>" + cell(metric) + "".join(cell(r["metrics"][metric]) for r in reports.values()) + "</tr>")
    for kind in ("capability", "context"):
        page.append("<tr>"+cell(kind+" paired anchors")+"".join(
            cell(retained(base["responses"],r["responses"])[kind]) for r in reports.values())+"</tr>")
    for name in ["flags","top_openings","repeated_phrases","nk_counts"]:
        page.append("<tr>"+cell(name)+"".join(cell(r["flags"] if name=="flags" else r["details"][name])
                                               for r in reports.values())+"</tr>")
    page.append("</table><h2>Responses</h2><table>" + header)
    for i,(key,q) in enumerate(keys):
        category = base["responses"][i]["category"]
        page.append("<tr>"+cell(f"{key} {category}\n{q}")+
                    "".join(review_cell(q,r["responses"][i]["response"]) for r in reports.values())+"</tr>")
    write(run / "comparison.html", "".join(page)+"</table>"+probe_table(run, points))
    for name,r in reports.items():
        print(name, "loss", r["metrics"]["assistant_loss"], "flags", r["flags"])
        if name == "Base":
            continue
        path = run / f"human-{name}.csv"
        if path.exists():
            print("Preserved existing reviewer sheet", path)
            continue
        with path.open("x",newline="",encoding="utf-8-sig") as f:
            writer = csv.writer(f)
            writer.writerow(["Prompt","Base response","Fine-tuned response","Dialect authenticity",
                "Grammatical correctness","Naturalness","Relevance","Factual correctness",
                "Context retention","Repetition","Reviewer comments"])
            for b,t in zip(base["responses"],r["responses"]):
                prompt = "\n".join(m["content"] for m in b["history"] if m["role"]=="user")
                writer.writerow([excel_safe(s) for s in (prompt,b["response"],t["response"])] + [""]*8)
    print("Review", run / "comparison.html")
    return reports


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--run", required=True)
    p.add_argument("--config", choices=["pilot","low_vram"], default="pilot")
    p.add_argument("--select", action="store_true")
    args = p.parse_args()
    cfg, run = config(args.config), run_path(args.run)
    points = verify_run(run,cfg)["points"]
    reports = compare(run,cfg,points)
    if args.select:
        if (run / "selected.json").exists():
            p.error("This run already has a locked choice")
        value = input(f"After reviewing the HTML and CSVs, enter step {points} or Enter to defer: ").strip()
        if not value:
            return
        if value not in map(str,points):
            p.error("Enter an evaluated step")
        report = reports[value]
        if report["flags"] and input("Review flags present. Type REVIEWED to accept: ") != "REVIEWED":
            return
        save(run/"selected.json", dict(step=int(value), sha256=report["adapter_sha256"],
                                       signature=report["signature"]))
        print("Locked checkpoint", value)


if __name__ == "__main__":
    main()

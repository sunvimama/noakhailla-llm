"""Render the current pilot data and measured base outputs into a local review page."""
from html import escape
from src.evaluation import signature
from src.preprocessing import records
from src.utils import DATA, REPORTS, config, digest, read, write


def build():
    cfg = config()
    exported = read(DATA/"tokenized/manifest.json")
    base = read(REPORTS/signature(cfg)/"base.json")
    if exported["config"] != digest(cfg) or base["signature"] != signature(cfg):
        raise ValueError("Re-export the current pilot or regenerate its matching baseline")
    report = read(REPORTS/"audit.json")
    reference = read(REPORTS/"reference-overlap.json")
    plan = read(REPORTS/"epoch-plan.json")
    rows = {r["conversation_id"]:r["messages"] for r in records("train")}
    stats = base["metrics"]
    page = ["""<!doctype html><html lang="en"><meta charset="utf-8">
    <meta name="viewport" content="width=device-width,initial-scale=1">
    <title>Noakhailla | Pilot review</title>
    <style>
    body{font:16px/1.55 system-ui,sans-serif;color:#162f38;background:#f3f6f5;max-width:980px;margin:auto;padding:3vw}
    h1,h2{letter-spacing:-.03em}h2{margin-top:2em}small,summary,a{color:#096553}
    table{width:100%;border-collapse:collapse;background:white}th,td{padding:.65em;text-align:left;border-bottom:1px solid #d5e1de}
    .wide{overflow-x:auto}details{background:white;border-left:4px solid #14856a;padding:12px 16px;margin:9px 0}
    summary{font-weight:600;cursor:pointer}p{white-space:pre-wrap;overflow-wrap:anywhere}
    </style><main><small>NOAKHAILLA / PILOT</small><h1>Data and base model review</h1>
    <a href="#data">Dataset</a> · <a href="#model">Base responses</a> · <a href="#review">Flagged examples</a>
    <h2 id="data">Data prepared for the pilot</h2>
    <div class="wide"><table><tr><th>Split</th><th>Conversations</th><th>Answers</th><th>Tokens</th>
    <th>Supervised</th><th>Longest</th></tr>"""]
    for name, data in exported["splits"].items():
        page.append(f"<tr><td>{name}</td><td>{data['conversations']:,}</td><td>{report[name]['assistants']:,}</td>"
                    f"<td>{data['token_count']:,}</td><td>{data['supervised']:,} ({data['supervised']/data['token_count']:.1%})</td>"
                    f"<td>{data['longest']}</td></tr>")
    page.append("</table></div><p>Only assistant answers and their end tokens contribute to loss. "
                "Batch 89 is reserved for final testing. The future batches and reference PDF are excluded.</p>")
    page.append(f"<p>Heda appears in {report['train']['heda_response_fraction']:.2%} of training replies. "
                f"The maximum number of occurrences within one planned update went from {max(map(int,plan['before']))} "
                f"to {max(map(int,plan['after']))}. Every conversation remains intact.</p>")
    matched = {k:len(v["exact_normalized_line_matches"]) for k,v in reference["splits"].items()}
    page.append(f"<p>Of {reference['reference_lines']} explicitly corrected NK Batch 10 lines, "
                f"{matched['train']} matched training turns and {matched['validation']} matched validation turns "
                "after normalization. The reference was never appended.</p>")
    page.append(f'<h2 id="model">Base model · {escape(base["model"])}</h2>'
                "<p>Loss and perplexity use assistant tokens in validation. The remaining measures use generated "
                "diagnostic responses. Expected word or number matches cannot establish correctness.</p><table>")
    for key,value in stats.items():
        display = f"{value:.5g}" if isinstance(value,float) else str(value)
        page.append(f"<tr><th>{escape(key.replace('_',' '))}</th><td>{escape(display)}</td></tr>")
    page.append("</table><h3>Diagnostic generations</h3>")
    for output in base["responses"]:
        page.append(f"<details><summary>{escape(output['id'])} · {escape(output['category'])} · "
                    f"{escape(output['prompt'])}</summary><p>{escape(output['response'] or '[empty]')}</p></details>")
    page.append('<h2 id="review">Examples flagged for review</h2><p>These checks can flag quotations, '
                'comparisons and deliberate contrasts in speech. Review with <a href="../data/reference/nk_samples.pdf">NK samples</a>.</p>')
    for item in report["train"]["review"]:
        cid,turn = item["conversation_id"],item["assistant_turn"]
        text = rows[cid]
        page.append(f"<details><summary>Conversation {escape(cid)} · Answer {turn} · "
                    f"{escape(', '.join(item['review']))}</summary>")
        for msg in text[1:2*turn+1]:
            page.append(f"<p><b>{escape(msg['role'])}</b>  {escape(msg['content'])}</p>")
        page.append("</details>")
    write(REPORTS/"pilot.html","\n".join(page)+"</main></html>")
    print(REPORTS/"pilot.html")


if __name__=="__main__":
    build()

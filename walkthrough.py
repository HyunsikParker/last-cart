#!/usr/bin/env python3
"""Build a local walkthrough from the bundled evidence and a second, matching replay."""
import csv
import hashlib
import json
import sys
from html import escape as esc
from pathlib import Path

import prepare
import readings

ROOT = Path(__file__).resolve().parent
PROOF = ROOT / "evidence"


def data(name):
    return json.loads((PROOF / name).read_bytes())


def keyed(rows, col):
    return {r[col]: r for r in rows}


def short(value):
    return esc(value[:12])


def show_table(columns, rows, focus=1):
    heads = "".join(f'<th scope="col">{esc(c)}</th>' for c in columns)
    def row(i, fields):
        text = "".join(f"<td>{esc(str(c))}</td>" for c in fields)
        return f'<tr class="{"here" if i == focus else ""}">{text}</tr>'
    basic = "".join(row(i, line) for i, line in enumerate(rows))
    return f'<div class="tab"><table><thead><tr>{heads}</tr></thead><tbody>{basic}</tbody></table></div>'


CSS = """
:root{--ink:#142e31;--muted:#4d6464;--paper:#f7f6f0;--sheet:#fffefa;--line:#c7d0ca;--light:#e9eee8;--green:#006044;--pale:#def0e7;--rust:#913811;--warm:#fbebda;--mono:ui-monospace,SFMono-Regular,Consolas,monospace;--display:Georgia,"Times New Roman",serif}
*{box-sizing:border-box}
body{margin:0;background:var(--paper);color:var(--ink);font:18px/1.46 system-ui,-apple-system,sans-serif;font-variant-numeric:tabular-nums}
nav{max-width:1080px;margin:0 auto;padding:18px 4px;display:flex;flex-wrap:wrap;gap:20px}
a{color:var(--green);font-weight:600;text-underline-offset:.2em}
main{max-width:1080px;margin:auto;padding-bottom:40px}
section{background:var(--sheet);margin:0 0 26px;break-inside:avoid}
header{display:flex;align-items:baseline;justify-content:space-between;flex-wrap:wrap;gap:8px;background:var(--ink);color:white;padding:14px 4.2%}
header strong{font:26px var(--display)}
header span{font:15px var(--mono);word-spacing:.27em}
article{padding:30px 4.2% 0}
h1,h2,h3,p,blockquote{margin:0}
h2{font:normal clamp(30px,4.1vw,46px)/1.06 var(--display);letter-spacing:-.027em;text-wrap:balance}
.lead{ text-wrap:pretty;margin:10px 0 25px;color:var(--muted);max-width:80ch;font-size:19px}
h3{font:600 16px/1.4 var(--mono);color:var(--green);margin:25px 0 9px}
.tab{width:100%;overflow:auto}
table{width:100%;border-collapse:collapse;font-size:17px;text-align:left}
th,td{padding:11px 15px;border-bottom:1px solid var(--line);white-space:nowrap}
th{background:var(--light);font-size:15px;font-weight:550;color:#374d4c}
.here{background:var(--pale);font-weight:600}
.note{border-left:4px solid var(--green);padding:16px 22px;background:var(--paper);margin-top:20px}
.note small{font:15px/1.5 var(--mono);color:var(--green)}
blockquote{font:25px/1.32 var(--display);margin-top:7px;max-width:61ch;text-wrap:pretty}
footer{margin:26px 4.2% 0;border-top:1px solid var(--line);padding:14px 0 20px;font:14px/1.45 var(--mono);color:var(--muted);overflow-wrap:anywhere}
.message{border-left:4px solid var(--rust);padding:15px 22px;margin-top:19px;background:var(--warm)}
.message strong{color:var(--rust)}
code{font:16px var(--mono);overflow-wrap:anywhere}
.after{margin-top:21px;max-width:85ch}
@media(max-width:740px){nav{padding:14px 4%}main{width:100%}h3{font-size:14px}blockquote{font-size:22px}article{padding-top:24px}body,.lead{font-size:17px}th,td{font-size:15px;padding:10px}footer{font-size:12px}}
@media print{nav{display:none}section{break-before:page}section:first-child{break-before:auto}body{print-color-adjust:exact;-webkit-print-color-adjust:exact}th,td{padding:7px 10px;font-size:14px}header{color:var(--ink);background:none}.tab{overflow:visible}}
nav a{display:inline-flex;align-items:center;min-height:32px}
:focus-visible{outline:3px solid var(--green);outline-offset:3px}
::selection{background:var(--green);color:var(--sheet)}
.coverage{width:min(100%,680px);margin-block:19px 24px}
.coverage th,.coverage td{text-align:right;background:transparent;padding:10px 12px}
.coverage th:first-child{text-align:left;white-space:normal}
.coverage th b{display:inline-block;width:7.4em;font-weight:600}
.coverage th span{font-weight:400;color:var(--muted)}
.coverage thead th{background:var(--light)}
.coverage td{font:17px var(--mono)}
#step6 .note p,.keyline{margin-top:13px;max-width:72ch}
.keyline{margin-block:19px}
.ledger{border-bottom:1px solid var(--line)}
.ledger details{border-top:1px solid var(--line)}
.ledger summary{padding:13px 4px;cursor:pointer;color:var(--green);font-weight:630}
.ledger summary:hover,.ledger label:hover{text-decoration:underline;text-underline-offset:.22em}
.ledger ol{list-style:none;padding:0;margin:0}
.ledger input{width:19px;height:19px;vertical-align:middle;accent-color:var(--green);margin:0 10px 0 5px}
.ledger label{display:inline-block;vertical-align:middle;cursor:pointer;padding:12px 0;font-size:16px;max-width:calc(100% - 40px)}
.ledger input:checked ~ ol .agreed{display:none}
.ledger li{display:grid;grid-template-columns:1fr 300px;gap:16px;padding:15px 5px;border-top:1px solid var(--line);align-items:center}
.ledger li b{margin-right:6px;font:600 15px var(--mono);color:var(--muted)}
.answers{display:grid;grid-template-columns:repeat(3,1fr);font:16px var(--mono)}
.answers span{padding:6px 7px;display:grid;align-content:start;gap:3px}
.answers small{font:14px/1.25 system-ui,sans-serif;color:var(--muted)}
.answers .miss,.answers .gap{color:var(--rust);background:var(--warm);font-weight:650}
.answers .miss small,.answers .gap small{color:var(--rust)}
.answers .miss:after,.answers .gap:after{content:"Miss";font:13px/1.25 system-ui,sans-serif}
.answers .gap:after{content:"No reply"}
@media(max-width:800px){
.ledger li{grid-template-columns:minmax(0,1fr);gap:10px;font-size:16px}
.answers{max-width:316px;font-size:15px}
.answers span{padding:5px}
}
@media(max-width:520px){
.coverage th,.coverage td{font-size:14px;padding:9px 4px}
.coverage th b,.coverage th span{display:block;width:auto}
.coverage th:first-child{width:45%}
.ledger label{font-size:15px}
#step6 .note{padding:15px 16px}
nav{gap:5px 18px}
}
@media print{
#step6 .ledger{display:none}
#step6 .lead,.keyline,#step6 .note p{font-size:15px}
}
"""


def panel(page, tag, title, lead, contents, refs):
    return f"""<section id="step{page}">
      <header><strong>Last Cart</strong><span>R4 / {tag} / {page:02}</span></header>
      <article><h2>{title}</h2><p class="lead">{lead}</p>{contents}</article>
      <footer>{refs}</footer></section>"""

def walkthrough(folder):
    prepare.compare(folder)
    notes = keyed(json.loads((ROOT / "example/changes.json").read_bytes()), "key")
    add = json.loads((ROOT / "example/latest.json").read_bytes())
    notes[add["key"]] = add
    receipts = data("receipts.json")
    engine = data("engine.json")
    actual = keyed(data("trace.json")["records"], "key")
    early = keyed(data("before/packet.json")["rows"], "hold")
    final = keyed(data("after/packet.json")["rows"], "hold")
    late = receipts["rejected"]
    diff = late["events"][-1]
    summary = data("audit.json")
    counts = data("inspection.json")
    prepare.check(diff["key"] == add["key"] and late["filesWritten"] == 0, "Bad late event")
    prepare.check(summary["changed"] == ["H32"] and early["H31"] == final["H31"], "Wrong copy")
    prepare.check(summary["cart"]["spark"] == 13 and summary["reserve"]["spark"] == 12
                  and summary["unread"] == ["N16"], "Different language run")
    with (PROOF / "after/pick.csv").open(newline="", encoding="utf8") as f:
        paper = keyed(list(csv.DictReader(f)), "hold")

    def source(note):
        return f"""<div class="note"><small>{esc(note["at"])} / {esc(note["key"])} / {esc(note["hold"])}</small>
          <blockquote>{esc(note["text"])}</blockquote></div>"""

    pair = ("H31", "H32")
    one = show_table(["Hold", "Barcode", "Title", "Format", "Original stop"], [
        [early[h][s] for s in ("hold", "barcode", "title", "edition", "bin")] for h in pair])
    pages = [panel(1, "Incoming note", "Which copy stays behind?",
                   "The noon slip lists both copies for Lake. At 15:39 a reader cancels one of them. The van leaves at 16:00.",
                   one + source(add) + """<p class="after">H32 is the large print copy. Match the six digits on its barcode to the slip before you take it off the cart.</p>""",
                   "Fictional cart · example/cart.json + example/latest.json")]

    changed = show_table(["Input", "Notes", "SHA-256 prefix", "State"], [
        ["notes.json", receipts["initial"]["notes"], short(diff["before"]), "Prepared"],
        ["notes.json", receipts["final"]["notes"], short(diff["after"]), "Changed during approval"]])
    events = f"""<div class="message"><strong>SparkACEHarness: {esc(late["status"])}.</strong>
                 {esc(late["error"])}</div><p class="after">Files written by this attempt:
                 <b>{late["filesWritten"]}</b>. The original sheet in <code>before/</code> still lists H32 for Lake.
                 The clerk needs a fresh sheet.</p>"""
    pages.append(panel(2, "SparkACEHarness", "The old sheet is out of date",
                       "N21 arrives between two steps: SparkACEHarness reads the notes, then asks to save the sheet.",
                       changed + events, "evidence/receipts.json · rejected.events · dispatch.mjs"))

    local = show_table(["Note", "Text SHA-256", "Spark", "Input tokens", "Output", "Time"], [
        [k, short(actual[k]["sha256"]), actual[k]["action"], actual[k]["input"],
         actual[k]["output"], f'{actual[k]["ms"]:,} ms'] for k in ("N01", "N21")])
    delivery = show_table(["Copy", "Format", "Earlier", "Rebuilt", "Next step"], [
        [paper[h]["copy"], paper[h]["format"], early[h]["kind"], paper[h]["suggestion"],
         paper[h]["check"]] for h in pair])
    pages.append(panel(3, "Local model", "Spark reads “cancel” despite the mention of Oak",
                       "Spark sees the text of each note. The dispatch skill matches the reply to the hold and writes a fresh sheet.",
                       source(add) + "<h3>Spark-X2.6-1.7B · Q4_K_M · CPU</h3>" + local
                       + "<h3>dispatch · after/pick.csv</h3>" + delivery,
                       "evidence/trace.json + receipts.json · SparkACEHarness " + short(engine["harness"])))

    hashes = receipts["final"]["outputs"]
    rows = [[name, short(value), short(prepare.sha(folder / "after" / name)), "Match"]
            for name, value in hashes.items()]
    check_table = show_table(["File", "Measured SHA-256", "Replay SHA-256", "Full hash"], rows, -1)
    status = f"""<p class="after">The replay used the saved labels. It made <b>no model calls</b> and checked six files
       across the two snapshots, including each barcode and its original branch.</p>
       <h3>The other copy</h3>
       <p>The hardback, <code>{esc(final["H31"]["barcode"])}</code>, still needs a decision.
       N01 asked for Oak. Spark said ASK. The new note left that decision alone.</p>"""
    pages.append(panel(4, "Verification", "One hold changed out of 24",
                       "H32 changed from the original route to a proposed pull. The other 23 records stayed the same.",
                       check_table + status, "prepare.py compare · final hash prefixes shown · full hashes in evidence/receipts.json"))

    def grade(names, column):
        return [[k, *(counts["summary"][name][key] for key in column)] for k, name in names]
    comparison = show_table(["Source", "Match", "Wrong", "Set aside"], grade(
        [("Literal rules", "literal"), ("Local Spark", "spark"), ("Rules without N16", "literal_same_gap")],
        ["matches", "wrong", "deferred"]))
    post = f"""<h3>Post-run comparison · 20 holds with notes</h3>{comparison}
        <div class="message"><strong>Why check every note?</strong>
        Testing all five wrong labels for each note produced {counts["forced_outcomes"]["wrong"]}
        wrong suggestions in {counts["forced"]} cases, including 11 wrong pulls. Check the note before removing a book.</div>"""
    pages.append(panel(5, "Failure analysis", "Two fewer wrong suggestions, four more referrals",
                       "Spark missed 8 of 21 notes, including one interrupted response. The sheet flagged all eight for desk review. On N12, Spark said KEEP. The literal rules would have pulled the book.",
                       source(notes["N12"]) + post,
                       "inspection.py · controlled label substitutions, not observed error rates"))
    pages.append(panel(6, "Reading log", "Spark labeled 44 of 45 notes",
                       "Processed shows how many notes got a label. Exact shows how many labels matched the key. Both columns count all 21 cart notes, including N16.",
                       readings.report(), "Recorded run · evidence/votes.jsonl and evidence/audit.json · Six labels in relay.mjs"))
    links = "".join(f'<a href="#step{n}">{s}</a>' for n, s in
                    enumerate(("Input", "Late edit", "Spark", "Replay", "Mistakes", "Reading log"), 1))
    report = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<title>Last Cart · The 16:00 van</title><style>{CSS}</style></head>
<body><nav aria-label="Run notes">{links}<a href="evidence/after/desk.html">Try the desk</a></nav>
<main><h1 style="position:absolute;clip-path:inset(50%);width:1px;height:1px;overflow:hidden">Last Cart: a measured practice run</h1>{"".join(pages)}</main></body></html>
"""
    return report


if __name__ == "__main__":
    if len(sys.argv) != 3:
        raise SystemExit("Usage: python walkthrough.py REPLAY_DIR OUTPUT.html")
    text = walkthrough(Path(sys.argv[1]))
    with Path(sys.argv[2]).open("x", encoding="utf8") as f:
        f.write(text)

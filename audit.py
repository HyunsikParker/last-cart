"""Score the two fixed sets after inference. This file never supplies a label to the model."""
import csv
import hashlib
import json
import re
import statistics
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent
ACTIONS = ("CANCEL", "KEEP", "OAK", "LAKE", "HILL", "ASK")


def check(ok, why):
    if not ok:
        raise RuntimeError(why)


def load(file):
    return json.loads(file.read_bytes())


def sha(file):
    return hashlib.sha256(file.read_bytes()).hexdigest()


def words(note):
    """Literal comparator: cancellation before single branch, then preservation."""
    s = note.lower()
    if re.search(r"\b(cancel|release|remove|drop|withdraw)\b|no longer|take .+ off", s):
        return "CANCEL"
    places = set(re.findall(r"\b(lake|oak|hill)\b", s))
    if len(places) == 1:
        return next(iter(places)).upper()
    if re.search(r"\b(leave|keep|unchanged)\b|no change|as (is|booked)", s):
        return "KEEP"
    return "ASK"


def evaluate(notes, actual, key):
    cases = []
    for n in notes:
        k = n["key"]
        r = actual[k]
        check(r["sha256"] == hashlib.sha256(n["text"].encode()).hexdigest(), "Stale note binding")
        check(r["action"] in ACTIONS + ("UNREAD",) and key[k] in ACTIONS, "Unknown class")
        cases.append(dict(key=k, expected=key[k], spark=r["action"], literal=words(n["text"])))
    matrix = {}
    for label in ACTIONS:
        relevant = [z for z in cases if z["expected"] == label]
        matrix[label] = {k: sum(z[k] == label for z in relevant) for k in ("spark", "literal")}
        matrix[label]["total"] = len(relevant)
    return {
        "n": len(cases),
        "spark": sum(x["expected"] == x["spark"] for x in cases),
        "literal": sum(x["expected"] == x["literal"] for x in cases),
        "errors": [x for x in cases if x["expected"] != x["spark"]],
        "literal_errors": [x["key"] for x in cases if x["expected"] != x["literal"]],
        "per_class": matrix,
    }


def verify(out):
    trace = load(out / "trace.json")
    live = trace["mode"] == "run"
    rows = trace["records"]
    check(rows == [json.loads(s) for s in (out / "votes.jsonl").read_text().splitlines()], "Run journal differs")
    example = ROOT / "example"
    tests = ROOT / "tests"
    initial = load(example / "changes.json")
    later = load(example / "latest.json")
    messages = initial + [later]
    reserve = load(tests / "phrases.json")
    inputs = messages + reserve
    check([n["key"] for n in inputs] == [r["key"] for r in rows], "Incomplete trace")
    predictions = {r["key"]: r for r in rows}
    check(len(predictions) == len(inputs) == 45, "Incorrect number of test items")
    check(sha(tests / "labels.json") == "5d2b6c9c565d177f0e5ee7b6aac391cc5350ba90dbcd419a48e8c048c88de887", "New labels")
    check(sha(tests / "phrases.json") == "ee42d13dd06e117c3a652b6635583548925293e730dbd5936a8ffae6184972b2", "Test changed")
    labels = load(tests / "labels.json")
    check(set(labels) == set(predictions), "Incomplete key")
    check(Counter(labels[n["key"]] for n in reserve) == Counter({a: 4 for a in ACTIONS}), "Test not balanced")
    receipts = load(out / "receipts.json")
    rejected = receipts["rejected"]
    check(rejected["status"] == "rejected" and rejected["filesWritten"] == 0, "Stale plan accepted")
    check(not any((out / "race" / i).exists() for i in ("desk.html", "packet.json", "pick.csv")), "Stale handoff exists")
    change = rejected["events"][-1]
    check(change["before"] == sha(out / "before/notes.json"), "First snapshot missing")
    check(change["after"] == sha(out / "race/notes.json") == sha(out / "after/notes.json"), "Late note missing")
    expected = load(example / "cart.json")["copies"]
    results = {}
    for step, label, notes in [("before","initial",initial), ("after","final",messages)]:
        d = out / step
        evidence = receipts[label]
        for group in ("inputs","outputs"):
            for name, value in evidence[group].items():
                check(sha(d / name) == value, "Changed after handoff: " + name)
        check(evidence["csvProblem"] is None and evidence["status"] == "delivered", "Delivery check")
        check(load(d/"cart.json") == load(example/"cart.json"), "Changed manifest")
        check(load(d/"notes.json") == notes, "Changed notes")
        packet = load(d/"packet.json")
        items = packet["rows"]
        sheets = list(csv.DictReader((d / "pick.csv").open(encoding="utf8", newline="")))
        embedded = re.search(r'<script type="application/json" id="run">(.*?)</script>', (d/"desk.html").read_text())
        check(embedded and json.loads(embedded.group(1)) == packet, "HTML does not match packet")
        check(len(sheets) == len(items) == len(expected) == 24, "Incomplete manifest")
        check(len({x["barcode"] for x in items}) == len(items), "Duplicate barcode")
        supplied = defaultdict(list)
        for n in notes:
            supplied[n["hold"]].append(dict(n, action=predictions[n["key"]]["action"]))
        for original, desk, paper in zip(expected, items, sheets, strict=True):
            check(all(desk[k] == v for k,v in original.items()), "Copy was substituted")
            check(paper["copy"] == "B-"+desk["barcode"] and paper["original"] == desk["bin"], "Wrong printed copy")
            check(paper["hold"] == desk["hold"] and paper["title"] == desk["title"]
                  and paper["format"] == desk["edition"], "Edition or title mismatch")
            check(paper["suggestion"] == desk["kind"] and paper["suggested_stop"] == (desk["to"] or ""), "Wrong stop")
            check(desk["notes"] == supplied[desk["hold"]], "Wrong note or hold pairing")
            check((desk["kind"] == "ROUTE") == (len(desk["notes"]) == 0), "Changed hold bypassed review")
            check(paper["note_ids"] == " ".join(n["key"] for n in desk["notes"]), "Missing reference")
            if desk["notes"]:
                check(paper["check"] != "scan", "Note allowed through")
            if desk["kind"] in ("DESK","PULL"):
                check(desk["to"] is None, "Unapproved branch in held row")
            if desk["kind"] in ("KEEP","ROUTE"):
                check(desk["to"] == original["bin"], "Stop changed without a move")
            if desk["kind"] == "MOVE":
                note = desk["notes"][0]
                check(note["action"] == desk["to"].upper(), "Prediction does not support branch")
                check(re.search(r"\b"+desk["to"]+r"\b",note["text"],re.I), "Unsupported branch")
        results[label] = {x["hold"]:x for x in items}
    before, after = results["initial"], results["final"]
    changed = [k for k in after if after[k] != before[k]]
    check(changed == [later["hold"]], "A second book changed")
    check(all(after[k]["kind"] == "DESK" for k in ("H35","H36","H39","H45")), "Review rule failed")
    check(before["H32"]["kind"] == "ROUTE" and after["H32"]["kind"] != "ROUTE", "Stale cart survived")
    tagged = [r for r in after.values() if r["notes"]]
    missing = [v["key"] for v in rows if v["action"] == "UNREAD"]
    check(missing in ([], ["N16"]), "Unexpected gap in trace")
    for v in after.values():
        if any(n["key"] in missing for n in v["notes"]):
            check(v["kind"] == "DESK", "An unread message was routed")
    elapsed = sorted(v["ms"] for v in rows if v["action"] != "UNREAD")
    summary = {
        "mode": trace["mode"], "calls": len(elapsed) if live else 0, "unread": missing,
        "cart": evaluate(messages,predictions,labels), "reserve": evaluate(reserve,predictions,labels),
        "decision_counts": dict(Counter(v["kind"] for v in after.values())), "flagged":len(tagged),
        "copies":len(after), "stale_rejected": True, "changed": changed,
        "unchanged_twin": before["H31"] == after["H31"],
        "recorded_gateway_ms": {"median":statistics.median(elapsed), "minimum":min(elapsed),
                               "maximum":max(elapsed), "total":sum(elapsed)},
        "tokens": {k:sum(int(p[k]) for p in rows) for k in ["input","output"]},
    }
    return summary


if __name__ == "__main__":
    output = Path(sys.argv[1])
    report = verify(output)
    with (output / "audit.json").open("x") as f:
        json.dump(report, f, indent=2)
    print(report["mode"], "cart", report["cart"]["spark"], "/ 21; separate set",
          report["reserve"]["spark"], "/ 24; literal rules", report["reserve"]["literal"], "/ 24.")

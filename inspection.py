"""Post-run audit. Compare clerk suggestions and stress wrong labels, without inference."""
from collections import Counter
import json
from pathlib import Path
import runpy
import sys

ROOT = Path(__file__).resolve().parent
load = lambda p: json.loads(p.read_bytes())
classifier = runpy.run_path(str(ROOT / "audit.py"))
joined = runpy.run_path(str(ROOT / "skill/last-cart/reconcile.py"))["joined"]
ACTIONS = classifier["ACTIONS"]


def expect(copy, messages, key):
    # Physical destination derived from the fixture key, not model predictions.
    # A second note or an edition mismatch goes to a clerk even with perfect text labels.
    if len(messages) != 1:
        return "CLERK"
    note = messages[0]
    if note.get("edition", copy["edition"]).casefold() != copy["edition"].casefold():
        return "CLERK"
    gold = key[note["key"]]
    if gold == "ASK":
        return "CLERK"
    if gold == "CANCEL":
        return "PULL"
    if gold == "KEEP":
        return copy["bin"]
    return gold.title()


def result(row, truth):
    if row["kind"] == "DESK":
        return "deferred"
    last = "PULL" if row["kind"] == "PULL" else row["to"]
    return "matches" if last == truth else "wrong"


def check(ok, text):
    if not ok:
        raise ValueError(text)


def controls():
    copy = dict(edition="Hardback", bin="Hill")
    notes = [dict(key="A")]
    for desired, expected in (("HILL", "Hill"), ("CANCEL", "PULL"), ("KEEP", "Hill"),
                              ("ASK", "CLERK"), ("OAK", "Oak"), ("LAKE", "Lake")):
        check(expect(copy, notes, {"A": desired}) == expected, "Bad reference")
    check(expect(copy, notes * 2, {}) == expect(copy, [dict(edition="Large print")], {}) == "CLERK",
          "Conflicting notes or wrong format")
    check(result({"kind": "PULL"}, "Lake") == "wrong", "Wrong pull went undetected")
    check(result({"kind": "KEEP", "to": "Hill"}, "Hill") == "matches", "Unchanged pickup")
    check(result({"kind": "DESK"}, "Oak") == "deferred", "Wrong deferral count")
    print("Eleven reference checks passed.")


def audit(evidence):
    example = ROOT / "example"
    notes = load(example / "changes.json") + [load(example / "latest.json")]
    cart = load(example / "cart.json")
    labels = load(ROOT / "tests/labels.json")
    events = {r["key"]: r for r in load(evidence / "trace.json")["records"]}
    ids = [n["key"] for n in notes]
    votes = [dict(key=k, sha256=events[k]["sha256"], action=events[k]["action"]) for k in ids]
    actual = load(evidence / "after/packet.json")["rows"]
    check(joined(cart, notes, votes) == actual, "Cannot reproduce printed decisions")
    truth = {}
    for c in cart["copies"]:
        messages = [n for n in notes if n["hold"] == c["hold"]]
        if messages:
            truth[c["hold"]] = expect(c, messages, labels)
    check(len(truth) == 20 and len(actual) == 24, "Changed population")

    def review(v):
        r = {}
        for row in joined(cart, notes, v):
            h = row["hold"]
            if h not in truth:
                check(row["kind"] == "ROUTE" and row["to"] == row["bin"], "Unrelated copy")
                continue
            r[h] = dict(reference=truth[h], suggestion=row["kind"], to=row["to"],
                        verdict=result(row, truth[h]))
        return r

    baseline = [dict(v, action=classifier["words"](n["text"]))
                for v, n in zip(votes, notes, strict=True)]
    matched = [lit if s["action"] != "UNREAD" else s
               for lit, s in zip(baseline, votes, strict=True)]
    reviews = {"spark": review(votes), "literal": review(baseline), "literal_same_gap": review(matched)}
    summary = {}
    for method, rows in reviews.items():
        counts = Counter(r["verdict"] for r in rows.values())
        summary[method] = {k: counts[k] for k in ("matches", "wrong", "deferred")}
    raw_errors = [n["key"] for n in notes if events[n["key"]]["action"] != labels[n["key"]]]
    desk = {n["key"] for r in actual if r["kind"] == "DESK" for n in r["notes"]}

    # Enumerate the five incorrect labels at each note, leaving all others as recorded.
    # A cell can coincide with an observed mistake. These are controls, not samples.
    trials = []
    for i, n in enumerate(notes):
        hold = n["hold"]
        for action in ACTIONS:
            if action == labels[n["key"]]:
                continue
            forced = votes.copy()
            forced[i] = dict(votes[i], action=action)
            rows = review(forced)
            check(all(rows[h] == reviews["spark"][h] for h in rows if h != hold),
                  "Cross-copy side effect")
            trials.append(dict(key=n["key"], hold=hold, forced=action, **rows[hold]))
    wrong = [c for c in trials if c["verdict"] == "wrong"]
    return dict(holds=len(truth), raw_errors=raw_errors, missed_at_desk=sorted(set(raw_errors) & desk),
                summary=summary, holds_by_method=reviews, forced=len(trials),
                forced_outcomes=dict(Counter(c["verdict"] for c in trials)),
                affected_holds=len({c["hold"] for c in wrong}), controls=trials)


if __name__ == "__main__":
    if sys.argv[1:] == ["--check"]:
        controls()
    else:
        path = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "evidence"
        print(json.dumps(audit(path), indent=2))

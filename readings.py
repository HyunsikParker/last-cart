"""Join the recorded language checks by note ID. The original evidence is read-only."""
import csv
from html import escape
import hashlib
import json
from pathlib import Path

from audit import ACTIONS, words, check

ROOT = Path(__file__).resolve().parent
SETTINGS = (("cart", "Cart", 21), ("reserve", "Separate test", 24))


def get(name):
    return json.loads((ROOT / name).read_bytes())


def comparison(notes, recorded, key, frozen):
    """Reject missing, repeated, changed or extra records before counting coverage."""
    ids = [n["key"] for n in notes]
    check(len(ids) == len(set(ids)) == frozen["n"], "Note count changed")
    check([v["key"] for v in recorded] == ids, "Note and reply order differ")
    rows = []
    for n, v in zip(notes, recorded, strict=True):
        note, text = n["key"], n["text"]
        check(v["sha256"] == hashlib.sha256(text.encode()).hexdigest(), "Note changed")
        check(v["action"] in ACTIONS + ("UNREAD",) and key[note] in ACTIONS, "Invalid label")
        if v["action"] == "UNREAD":
            check(v["ms"] == v["input"] == v["output"] == 0, "Unread item has a reply")
        else:
            check(v["output"] > 0 and v["input"] > 0, "Missing token counts")
        rows.append(dict(key=note, text=text, expected=key[note], spark=v["action"], literal=words(text)))
    misses = [{a: r[a] for a in ("key", "expected", "spark", "literal")}
              for r in rows if r["expected"] != r["spark"]]
    literal = [r["key"] for r in rows if r["literal"] != r["expected"]]
    check(misses == frozen["errors"] and literal == frozen["literal_errors"], "Run differs from the audit")
    check(len(rows) - len(misses) == frozen["spark"] and len(rows) - len(literal) == frozen["literal"],
          "Original scores changed")
    return rows


def read_tables():
    key = get("tests/labels.json")
    cart = get("example/changes.json") + [get("example/latest.json")]
    separate = get("tests/phrases.json")
    lines = (ROOT / "evidence/votes.jsonl").read_text(encoding="utf8").splitlines()
    votes = [json.loads(line) for line in lines]
    fixed = get("evidence/audit.json")
    check(len(key) == len(votes) == 45 and set(key) == {v["key"] for v in votes}, "Incomplete journal")
    check(votes == get("evidence/trace.json")["records"], "Journal differs from trace")
    gaps = [r["key"] for r in votes if r["action"] == "UNREAD"]
    check(gaps == fixed["unread"] == ["N16"] and len(votes) - len(gaps) == fixed["calls"] == 44,
          "The saved run has one interruption")
    with (ROOT / "evidence/after/pick.csv").open(encoding="utf8", newline="") as sheet:
        gap_book = [(v["hold"], v["suggestion"]) for v in csv.DictReader(sheet) if v["note_ids"] == "N16"]
    check(gap_book == [("H38", "DESK")], "The saved desk decision changed")
    result = []
    offset = 0
    for (slug, name, n), notes in zip(SETTINGS, (cart, separate), strict=True):
        part = comparison(notes, votes[offset:offset + n], key, fixed[slug])
        result.append((slug, name, part))
        offset += n
    gap_row = next(v for v in result[0][2] if v["key"] == "N16")
    check(gap_row["literal"] == gap_row["expected"] == "OAK", "The comparator changed")
    return result


def detail(row):
    match = row["spark"] == row["literal"] == row["expected"]

    def cell(title, field):
        v = row[field]
        flag = "gap" if v == "UNREAD" else ("miss" if v != row["expected"] else "hit")
        return f'<span class="{flag}"><small>{title}</small>{escape(v)}</span>'

    return (f'<li class="{"agreed" if match else "review"}"><div><b>{escape(row["key"])}</b> '
            f'{escape(row["text"])}</div><div class="answers">{cell("Key", "expected")}'
            f'{cell("Spark", "spark")}{cell("Literal", "literal")}</div></li>')


def report():
    summary, drawers = [], []
    tables = read_tables()
    for slug, name, records in tables:
        count = len(records)
        for field, source in [("spark", "Spark"), ("literal", "Literal rules")]:
            processed = sum(r[field] != "UNREAD" for r in records)
            exact = sum(r[field] == r["expected"] for r in records)
            summary.append(f'<tr><th scope="row"><b>{name}</b> <span>{source}</span></th>'
                           f'<td>{processed}/{count}</td><td>{exact}/{count}</td></tr>')
        issues = sum(not (r["spark"] == r["literal"] == r["expected"]) for r in records)
        drawers.append(f'<details><summary>{name}: {count} notes</summary>'
                       f'<input type="checkbox" id="only-{slug}"><label for="only-{slug}">'
                       f'Show only notes with a miss ({issues})</label>'
                       f'<ol>{"".join(map(detail, records))}</ol></details>')
    note = next(r["text"] for _, _, rs in tables for r in rs if r["key"] == "N16")
    return (f'<table class="coverage"><thead><tr><th scope="col">Notes</th>'
            '<th scope="col">Processed</th><th scope="col">Exact</th></tr></thead>'
            f'<tbody>{"".join(summary)}</tbody></table>'
            '<div class="note"><small>N16 / UNREAD</small>'
            f'<blockquote>{escape(note)}</blockquote>'
            '<p>The run stopped here and skipped N16 on restart. The literal rules picked Oak. '
            'The cart list flagged H38 for desk review.</p></div>'
            '<p class="keyline">Spark could choose KEEP, CANCEL, OAK, LAKE, HILL or ASK. '
            'ASK counts as a reply. UNREAD means Spark gave no reply.</p>'
            f'<div class="ledger">{"".join(drawers)}</div>')

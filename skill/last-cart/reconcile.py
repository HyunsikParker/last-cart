"""Bind physical copies to model suggestions. No part of a note is executable."""
import csv
import hashlib
import io
import json
import os
import re
import tempfile
from pathlib import Path


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def safe_string(s, limit):
    return (isinstance(s, str) and 0 < len(s) <= limit and s == s.strip()
            and all(c.isprintable() for c in s))


def unique(rows, key):
    require(len(rows) == len({r[key] for r in rows}), f"Repeated {key}")


def clock(s):
    require(isinstance(s, str) and re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", s), "Bad time")
    return s


def joined(cart, notes, votes):
    """One same-day snapshot. Ambiguous ownership stops the whole export."""
    stops = cart["stops"]
    require(stops == ["Lake", "Oak", "Hill"], "Unexpected route")
    require(cart["route"] == "R4" and cart["from"] == "Central", "Unrecognized origin")
    require(clock(cart["loaded"]) < clock(cart["asOf"]) < clock(cart["departure"]), "Check the cutoff")
    copies = cart["copies"]
    require(isinstance(copies, list) and 1 <= len(copies) <= 200, "Check the manifest size")
    require(isinstance(notes, list) and isinstance(votes, list) and len(notes) == len(votes) <= 500,
            "Missing or extra classifications")
    grouped = {}
    for copy in copies:
        require(set(copy) == {"hold", "barcode", "title", "edition", "bin"}, "Check copy fields")
        require(re.fullmatch("H[0-9]{2,5}", copy["hold"]), "Unknown hold number")
        require(re.fullmatch("[0-9]{6}", copy["barcode"]), "Use a six-digit barcode as text")
        require(copy["bin"] in stops, "Branch not on this route")
        require(safe_string(copy["edition"], 45) and safe_string(copy["title"], 120), "Check catalog text")
        grouped[copy["hold"]] = []
    unique(copies, "hold")
    unique(copies, "barcode")
    unique(notes, "key")
    unique(votes, "key")
    by_note = {p["key"]: p for p in votes}
    for note in notes:
        require(set(note) in ({"at", "key", "text", "hold"}, {"at", "key", "text", "hold", "edition"}),
                "Unexpected message field")
        require(note["hold"] in grouped, "A note cannot be tied to a single hold")
        require(re.fullmatch("N[0-9]{2,5}", note["key"]), "Bad note ID")
        require(cart["loaded"] < clock(note["at"]) <= cart["asOf"], "Rebuild the snapshot for that time")
        require(safe_string(note["text"], 480) and safe_string(note.get("edition", "none"), 45),
                "Check the message")
        vote = by_note.get(note["key"])
        require(vote and vote["action"] in ("CANCEL", "KEEP", "LAKE", "OAK", "HILL", "ASK", "UNREAD"),
                "Unknown or missing label")
        require(vote["sha256"] == hashlib.sha256(note["text"].encode()).hexdigest(),
                "This note changed after classification")
        grouped[note["hold"]].append({**note, "action": vote["action"]})
    return [propose(book, sorted(grouped[book["hold"]], key=lambda n: (n["at"], n["key"])))
            for book in copies]


def propose(book, messages):
    def result(kind, destination, reason):
        return {**book, "kind": kind, "to": destination, "reason": reason, "notes": messages}

    old = book["bin"]
    if not messages:
        return result("ROUTE", old, "No changes since the pull list.")
    if len(messages) != 1:
        return result("DESK", None, "More than one message. Ask the desk to reconcile them.")
    note = messages[0]
    if note.get("edition", book["edition"]).casefold() != book["edition"].casefold():
        return result("DESK", None, "The requested format differs from the copy on this cart.")
    action = note["action"]
    if action == "UNREAD":
        return result("DESK", None, "The run stopped here. Read the note at the desk.")
    if action == "ASK":
        return result("DESK", None, "The note leaves the pickup unresolved.")
    mentioned = set(re.findall(r"\b(?:lake|oak|hill)\b", note["text"].casefold()))
    if len(mentioned) > 1:
        return result("DESK", None, "Two branches appear in the note. Check which one applies.")
    if action == "CANCEL":
        return result("PULL", None, "Check the cancellation before removing this copy.")
    if action == "KEEP":
        return result("KEEP", old, "Check that the original pickup still stands.")
    target = action.title()
    if target.casefold() not in mentioned:
        return result("DESK", None, "The note does not name the suggested branch.")
    if target == old:
        return result("KEEP", old, "The note names the branch already on file.")
    return result("MOVE", target, "Check the new pickup branch against the note.")


def csv_cell(value):
    # A catalog title is text, even when a spreadsheet would read it as a formula.
    return "'" + value if value.lstrip().startswith(("=", "+", "-", "@")) else value


def sheet(rows):
    out = io.StringIO(newline="")
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(["hold", "copy", "title", "format", "original", "suggestion",
                     "suggested_stop", "note_ids", "check"])
    for x in rows:
        writer.writerow(map(csv_cell, [
            x["hold"], "B-" + x["barcode"], x["title"], x["edition"], x["bin"], x["kind"],
            x["to"] or "", " ".join(n["key"] for n in x["notes"]),
            "scan" if not x["notes"] else ("set aside" if x["kind"] == "DESK" else "read note first")
        ]))
    return out.getvalue()


def embedded(data):
    return (json.dumps(data, ensure_ascii=True, separators=(",", ":"))
            .replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026"))


def dispatch(cart, notes, votes, template, html, csvfile, record):
    rows = joined(cart, notes, votes)
    packet = {k: v for k, v in cart.items() if k != "copies"}
    packet.update(rows=rows)
    require(template.count("%%LAST_CART%%") == 1, "Check the desk template")
    outputs = [(html, template.replace("%%LAST_CART%%", embedded(packet))),
               (csvfile, sheet(rows)),
               (record, json.dumps(packet, indent=2, ensure_ascii=True) + "\n")]
    require(not any(Path(name).exists() for name, _ in outputs), "Use a new output directory")
    with tempfile.TemporaryDirectory(dir=".") as root:
        for name, data in outputs:
            (Path(root) / name).write_text(data, encoding="utf-8", newline="")
        for name, _ in outputs:
            os.replace(Path(root) / name, name)
    return {"copies": len(rows), "notes": len(notes), "desk": sum(r["kind"] == "DESK" for r in rows)}

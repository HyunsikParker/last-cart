---
name: last-cart
description: Check a branch courier cart against pickup changes before the van leaves.
sparkaceharness-executor: operations.json
sparkaceharness-route-inputs: json
sparkaceharness-route-outputs: csv html
sparkaceharness-route-words: courier barcode pickup library
---

Use a fresh directory for each snapshot. Supply the manifest, the notes, the local decisions and the print template. Run `dispatch` once. If a file changes while the operation waits for approval, discard the old plan. Read the new note and classify it first.

The CSV lists suggestions. Scan each copy in the HTML desk. A clerk checks every changed hold against the note. Put unresolved copies aside.

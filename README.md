# Last Cart

At 15:39 a reader cancels the large print copy of *Pines in Winter*. Two copies are on the cart for the 16:00 van. Which six digits should the clerk look for?

[Download the practice cart](https://github.com/HyunsikParker/last-cart/archive/refs/heads/main.zip), unzip it and open `walkthrough.html` in a browser. Choose `Try the desk`, type `025147` and press Enter. Read the note. Then try `025174`. That book has a request of its own.

![The large print copy, the cancellation and the choice to set it aside](images/04-large-print.png)

The desk works offline. It accepts six digits followed by Enter, the same keystrokes a scanner can send. Selecting a title opens a preview. A scan or `Try` enables the decision buttons. If you disagree with a suggestion, set the copy aside. `Undo last check` reopens the last copy. Save the log before closing the tab. `Print list` puts the checklist on one page and the messages on the next. All holds, titles and notes are fictional.

## What happens at 15:39

1. [Two slips](images/01-copies.png). The noon list sends the hardback and the large print copy to Lake. Titles alone can't tell them apart.
2. [Late edit](images/02-stop.png). The test adds N21 after SparkACEHarness prepares the job. The input check fails before the first write. This attempt creates zero output files.
3. [Local decision](images/03-spark.png). Spark sees the reader's words without the hold number. It returns `CANCEL` for N21 in 1,339 ms. The skill checks the note ID and text hash and joins it back to H32. The clerk sees [the original request](example/latest.json) beside the barcode.
4. [Wrong branch](images/05-hill.png). Try `450209`. N07 says Hill. Spark said Lake. Lake isn't in the message, so the desk offers no transfer.
5. [Replay](images/06-check.png). A second run uses the saved replies. The HTML, CSV and JSON match byte for byte in both snapshots. Only H32 changes between the two lists.

[See the new CSV](evidence/after/pick.csv) · [Open the receipts](evidence/receipts.json) · [Repeat the run](REPLAY.md)

## The model missed the target

The test plan called for at least 16 correct labels on 21 cart notes and 18 on 24 separate messages. On the separate set, Spark also had to beat the literal rules. The literal rules look for cancellation words, then a single named branch, then language that keeps the existing pickup. If none match, the rules return ASK.

| Exact intent on synthetic text | Spark | Literal rules |
|---|---:|---:|
| Cart messages | 13/21 | 16/21 |
| Separate test, four examples per class | 12/24 | 15/24 |

Spark missed all eight Oak and Hill requests in the separate test. On the cart, memory pressure stopped the first run after 15 replies. The restart kept those replies, marked N16 unread and handled the remaining 29 messages. That gap counts as a miss. [Trace](evidence/trace.json) · [Class totals and errors](evidence/audit.json)

Open **Reading log** in the walkthrough to check each note against the answer key. Spark labeled 20 of 21 cart notes and all 24 notes in the separate test. The literal rules labeled all 45. Select **Show only notes with a miss** to see where either method went wrong.

## Which suggestions would a clerk have to catch?

This follow-up check compares the suggestions for 20 holds with messages. Four other books stayed on their original routes. Both methods use the same checks on conflicting notes, formats and destinations. A match means the proposed pull or final stop agrees with the answer key. A second note or a format mismatch requires desk review.

| Source | Matches the requested action | Wrong suggestion | Set aside |
|---|---:|---:|---:|
| Spark | 8 | 0 | 12 |
| Literal rules | 10 | 2 | 8 |
| Literal rules with the same gap at N16 | 9 | 2 | 9 |

N12 says “Please leave it where it is. Don't cancel it!” The literal rule catches *cancel* and proposes a pull. Spark kept the pickup. On N03, the rules send the book to Lake even though the note says to leave it as booked. Spark asked for help. Across the cart, two fewer wrong suggestions meant four more books at the desk.

If Spark had read N12 as a cancellation, the desk would have offered the same wrong pull. A [stress test](evidence/inspection.json) substitutes each of five incorrect labels for one note at a time. The desk offered 25 wrong suggestions in 105 forced cases, including 11 wrong pulls. Each substitution affected at most one hold. The test measures what can slip through. It does not estimate how often that happens. A clerk decides what goes on the van.

![Comparison of suggestions and books set aside](images/07-decisions.png)

## Who did what

[BoundedAccord](https://huggingface.co/BoundedAccord) ([HyunsikParker](https://github.com/HyunsikParker)) is the sole entrant and directed the project, approved the local run and authorized publication. OpenAI Codex proposed the workflow, wrote the fixtures, labels, code and documentation, ran the checks and prepared the submission. Local Spark classified the notes. The experiment used no reader records or live library system. [Sources and setup](REPLAY.md)

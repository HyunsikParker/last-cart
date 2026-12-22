# Run Last Cart

The [desk](evidence/after/desk.html) runs as a local HTML file. Download the repository and open it in a browser. You can try the desk without installing anything.

## Replay the recorded decisions

Start in an empty directory with Git, Node 24.11 or newer, npm and Python 3.13. Use a POSIX shell. Keep both checkouts under the same parent. The runner imports the core modules directly.

```sh
git clone https://github.com/HyunsikParker/last-cart.git last-cart
git init -q harness
git -C harness fetch --depth=1 https://github.com/XHToken/spark-ace-harness.git 9f77f678277b483671c6e49aefe53f853eefc379
git -C harness checkout -q --detach FETCH_HEAD
python3.13 -m venv .venv
.venv/bin/python -IB last-cart/prepare.py deps
.venv/bin/python -Im pip install --require-hashes --only-binary=:all: -r harness-python.txt
npm ci --ignore-scripts --no-fund --no-audit
```

The helper selects six packages from the pinned Python lock and checks the integrity of `fflate` against the upstream pnpm lock. After installation these commands work offline. The output directory must be new.

```sh
node last-cart/tests/control.mjs "$PWD/harness" "$PWD/.venv/bin/python"
.venv/bin/python -IB last-cart/run.py --harness harness --replay last-cart/evidence/trace.json --out replay
.venv/bin/python -IB last-cart/prepare.py compare replay
.venv/bin/python -IB last-cart/inspection.py --check
.venv/bin/python -IB last-cart/inspection.py > check.json
cmp check.json last-cart/evidence/inspection.json
.venv/bin/python -B last-cart/walkthrough.py replay last-cart/second-look.html
cmp last-cart/second-look.html last-cart/walkthrough.html
```

The control test rejects eight bad inputs. Replay uses the saved replies, reruns the structured operation and checks each barcode and note against the sheet. The comparison checks both snapshots, covering six files and three operation records. Replay makes no model calls. The times in the trace belong to the original run.

## Run the model on an Apple silicon Mac

Tested on an Apple M4 with 32 GB, macOS 27.2.1, Node 26.13.1 and Python 3.13.18. The official macOS arm64 [runtime archive](https://github.com/XHToken/spark-ace-harness/releases/tag/runtime-v1) is 5,187,605 bytes. In the directory from the previous step:

```sh
curl --fail --location --proto '=https' --proto-redir '=https' -o runtime.tar.gz https://github.com/XHToken/spark-ace-harness/releases/download/runtime-v1/sparkaceharness-runtime-darwin-arm64.tar.gz
.venv/bin/python -IB last-cart/prepare.py runtime
```

Check the local cache and free space before downloading. The official [model card](https://huggingface.co/XHToken/Spark-X2.6-1.7B-GGUF) covers several files. Use only [Spark-X2.6-1.7B-Q4_K_M.gguf](https://huggingface.co/XHToken/Spark-X2.6-1.7B-GGUF/resolve/547ea7e236a6021ff027eab8e393f1bc38b6de81/Spark-X2.6-1.7B-Q4_K_M.gguf), **1,768,720,512 bytes (1.77 GB)**. Reuse the exact file if present. Ask the device owner before a first download. The runner never downloads weights. Set `WEIGHTS` to the local path.

```sh
.venv/bin/python -IB last-cart/run.py --harness harness --server bin-distribution/llama-server --model "$WEIGHTS" --out fresh
```

The runner verifies the checkout, runtime manifest and weight hash. A new run makes 45 local requests. Compare its own `fresh/audit.json` with the original. The new run includes N16. The recovery option accepts only the 15 saved lines in [prefix.jsonl](evidence/prefix.jsonl). Use replay to reproduce the original gap.

## What to inspect

- [Model settings](evidence/engine.json). The run used the official Q4_K_M GGUF from Hugging Face with the device owner's approval. The CPU served one request at a time on loopback with two threads, a 2,048-token context, reasoning off, seed 493, temperature 0, top-k 1, top-p 1 and a 32-token output cap. The [prompt and output schema](relay.mjs) allow six labels. Median round trip through the gateway: 1,239 ms across 44 completed requests. The load and workflow times refer only to the resumed process.
- [Run journal](evidence/votes.jsonl). The text hash ties each reply to the note that produced it. N16 has no reply or timing. The first 15 replies came from the interrupted run. [Starts](evidence/starts.jsonl) lists the remaining 29 calls. [Audit](audit.py) reads the answer key after inference. [Language results](evidence/audit.json) include the separate 24-message set.
- [Execution](dispatch.mjs). The Node driver connects directly to SparkACEHarness 0.1.0. Its edge gateway relays local inference and its structured executor prepares and checks `last-cart.dispatch`. The test changes `notes.json` inside the write authorization callback. A stale plan must fail before the three files appear. The CSV goes through the built-in delivery check. [Receipts](evidence/receipts.json) show the read and write events, error and digests.
- [Follow-up check](inspection.py). The reference uses the fixture key and the copy's original stop. If a hold has two messages, the format differs or the label is ASK, the reference requires a clerk. Every desk referral counts as deferred, even when the reference calls for review. Forced labels vary one note at a time, including N16. Some forced cases repeat an observed mistake. The check reads no separate test phrases.

## Sources

The upstream [SparkACEHarness](https://github.com/XHToken/spark-ace-harness/tree/9f77f678277b483671c6e49aefe53f853eefc379) and the [Spark model](https://huggingface.co/XHToken/Spark-X2.6-1.7B-GGUF/tree/547ea7e236a6021ff027eab8e393f1bc38b6de81) are Apache-2.0. The [runtime pin](https://github.com/XHToken/spark-ace-harness/blob/9f77f678277b483671c6e49aefe53f853eefc379/resources/local-model/runtime.json) names the engine and build. Third-party packages keep their licenses. The example data, skill, driver, tests and results are part of this project. The model and runtime stay on the user's machine.

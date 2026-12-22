#!/usr/bin/env python3
"""Select Harness dependencies, check a runtime archive or compare a replay.

This helper reads local files. It neither downloads nor starts the model.
Use an empty working directory with harness/ and last-cart/ as siblings.
"""
import argparse
import hashlib
import json
import subprocess
import tarfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
KIT = Path("harness")
PIN = "9f77f678277b483671c6e49aefe53f853eefc379"
RUNTIME = "e8fbb55ba35713266a5090600025a7f6857b2ce884d61e4c1183a344b6fc2eb2"


def check(ok, message):
    if not ok:
        raise ValueError(message)


def sha(file):
    with file.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def read(path):
    return json.loads(path.read_bytes())


def verify_kit():
    def git(*args):
        return subprocess.check_output(["git", "-C", KIT, *args], text=True).strip()
    check(git("rev-parse", "HEAD") == PIN and not git("status", "--porcelain"),
          "Use a clean copy of the pinned Harness revision")


def dependencies():
    verify_kit()
    modules = {"jsonschema", "jsonschema-specifications", "rpds-py",
               "attrs", "typing-extensions", "referencing"}
    source = (KIT / "resources/python/requirements.lock").read_text().replace("\\\n", "")
    selected = [s for s in source.splitlines() if s.partition("==")[0] in modules
                and " --hash=sha256:" in s]
    check(len(selected) == len(modules), "Check the Python lock file")
    lock = read(HERE / "deps/package-lock.json")
    entry = lock["packages"]["node_modules/fflate"]
    check(set(lock["packages"]) == {"", "node_modules/fflate"}
          and entry["version"] == "0.8.3"
          and entry["integrity"] in (KIT / "pnpm-lock.yaml").read_text(),
          "Check the fflate version and integrity in the Harness lock file")
    files = {"harness-python.txt": ("\n".join(selected) + "\n").encode(),
             "package-lock.json": (HERE / "deps/package-lock.json").read_bytes(),
             "package.json": (HERE / "deps/package.json").read_bytes()}
    for path in files:
        check(not Path(path).exists(), f"{path} already exists. Start in a fresh directory.")
    for path, contents in files.items():
        with Path(path).open("xb") as f:
            f.write(contents)
    print("Prepared six Python dependencies and fflate from the pinned locks.")


def runtime():
    verify_kit()
    pin = read(KIT / "resources/local-model/runtime.json")
    archive = Path("runtime.tar.gz")
    check(archive.stat().st_size == 5187605 and sha(archive) == RUNTIME
          and pin["targets"]["darwin-arm64"]["sha256"] == RUNTIME,
          "Wrong macOS arm64 archive")
    dest = Path("bin-distribution")
    with tarfile.open(archive) as f:
        items = f.getmembers()
        check(len(items) == 22 and sum(i.size for i in items) < 80 * 2**20,
              "Unexpected archive contents")
        by_name = {Path(i.name).name: i for i in items}
        check(len(by_name) == len(items) and all(
            Path(i.name).parent == Path(".") and ".." not in Path(i.name).parts
            for i in items), "Unexpected path in archive")
        for i in items:
            if i.isfile() or i.isdir():
                continue
            target = i
            for _ in range(3):
                if target.isfile():
                    break
                check(target.issym() and Path(target.linkname).name == target.linkname
                      and target.linkname.endswith(".dylib"), "Unexpected library link")
                target = by_name[target.linkname]
            check(target.isfile(), "Unresolved link")
        dest.mkdir()
        f.extractall(dest, filter="data")
    m = read(dest / "runtime-manifest.json")
    check(m["commit"] == pin["commit"] and m["platform"] == "darwin"
          and m["arch"] == "arm64" and m["repository"] == pin["repository"],
          "Unexpected runtime build")
    check(len(m["files"]) == 20, "Missing runtime components")
    for item in m["files"]:
        file = dest / item["name"]
        check(file.resolve().parent == dest.resolve() and file.stat().st_size == item["size"]
              and sha(file) == item["sha256"], "Runtime file differs from the manifest")
    print("Verified the pinned archive and 20 runtime files.")


def compare(folder):
    fixed = HERE / "evidence"
    audit = read(folder / "audit.json")
    check(audit["mode"] == "replay" and audit["calls"] == 0, "Expected a replay")
    measured = read(fixed / "audit.json")
    for k in (set(measured) - {"mode", "calls"}):
        check(measured[k] == audit[k], "Mismatch in " + k)
    check(read(fixed / "trace.json")["records"] == read(folder / "trace.json")["records"],
          "Different decisions")
    actual = read(folder / "receipts.json")
    check(actual == read(fixed / "receipts.json"), "Different Harness receipts")
    for stage, subdir in (("initial", "before"), ("final", "after")):
        for name, expected in actual[stage]["outputs"].items():
            check(sha(folder / subdir / name) == expected == sha(fixed / subdir / name),
                  "Changed file: " + name)
    print("Both carts match. Six files, three receipts and all 45 trace slots checked.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("deps", "runtime", "compare"))
    parser.add_argument("folder", type=Path, nargs="?")
    args = parser.parse_args()
    if args.mode == "compare":
        check(args.folder is not None, "Give the replay output directory")
        compare(args.folder)
    elif args.mode == "deps":
        dependencies()
    else:
        runtime()

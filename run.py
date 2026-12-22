#!/usr/bin/env python3
"""Run Last Cart on one Mac or replay the saved trace without an inference server."""
import argparse
import hashlib
import http.client
import json
import os
import platform
import secrets
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
COMMIT = "9f77f678277b483671c6e49aefe53f853eefc379"
WEIGHTS = "7abd9859c10924be3c583945456fa9b25d0569484876105a7b7376f7938fffb7"
MODEL = "XHToken/Spark-X2.6-1.7B-GGUF"
REVISION = "547ea7e236a6021ff027eab8e393f1bc38b6de81"
ENGINE = "4a3635c32fc9f044c2bde9ebeabf50c7e1ec5991"
RUNTIME = "e8fbb55ba35713266a5090600025a7f6857b2ce884d61e4c1183a344b6fc2eb2"
FLAGS = [
    "--offline", "--host", "127.0.0.1", "--alias", "spark-local",
    "--device", "none", "--gpu-layers", "0", "--fit", "off",
    "--threads", "2", "--threads-batch", "2", "--parallel", "1",
    "--ctx-size", "2048", "--batch-size", "192", "--ubatch-size", "128",
    "--cache-ram", "0", "--no-cache-prompt", "--no-webui", "--no-slots",
    "--no-mmproj-auto", "--jinja", "--reasoning", "off", "--seed", "493",
    "--chat-template-kwargs", '{"enable_thinking":false}',
]


def require(flag, reason):
    if not flag:
        raise RuntimeError(reason)


def sha(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def environment(tmp):
    # No parent credentials, proxies, model endpoints or package startup options.
    result = {k: os.environ[k] for k in ("PATH", "SystemRoot") if k in os.environ}
    result.update(HOME=tmp, TMPDIR=tmp, LANG="en_US.UTF-8", LC_ALL="C",
                  NODE_NO_WARNINGS="1", GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull,
                  GIT_TERMINAL_PROMPT="0", VECLIB_MAXIMUM_THREADS="2", OMP_NUM_THREADS="2")
    return result


def child_ready(proc, port, key):
    deadline = time.monotonic() + 90
    while time.monotonic() < deadline:
        require(proc.poll() is None, "The pinned runtime stopped during model load")
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=2)
        try:
            conn.request("GET", "/v1/models", headers={"Authorization":"Bearer " + key})
            reply = conn.getresponse()
            if reply.status == 200:
                models = json.loads(reply.read(256 * 1024))["data"]
                require(any(x["id"] == "spark-local" for x in models), "Wrong model alias")
                return
            require(reply.status == 503, "Unexpected model readiness response")
        except (ConnectionError, TimeoutError, http.client.RemoteDisconnected):
            pass
        finally:
            conn.close()
        time.sleep(.15)
    raise TimeoutError("Local model did not become ready")


def check_files(cfg, env):
    def git(*args):
        return subprocess.check_output(["git", "-C", str(cfg.harness), *args],
                                       env=env, text=True).strip()

    require(git("rev-parse","HEAD") == COMMIT and not git("status","--porcelain"),
            "Use the pristine pinned Harness checkout")
    require(shutil.which("node") and sys.version_info >= (3, 11), "Node and Python 3.11+ required")
    require(int(subprocess.check_output(["node","-p","process.versions.node.split('.')[0]"],
                                       env=env, text=True)) >= 24, "Use Node 24.11 or newer")
    if cfg.replay:
        require(cfg.replay.is_file(), "Missing trace")
        return
    require(platform.system() == "Darwin" and platform.machine() == "arm64",
            "Use the trace replay on a different platform")
    require(cfg.server and cfg.model, "Pass both --server and --model for inference")
    pins = json.loads((cfg.harness / "resources/local-model/runtime.json").read_text())
    require(pins["commit"] == ENGINE and pins["targets"]["darwin-arm64"]["sha256"] == RUNTIME,
            "Check the release pin")
    base = cfg.server.parent
    manifest = json.loads((base / "runtime-manifest.json").read_text())
    require(manifest["commit"] == ENGINE and manifest["repository"] == pins["repository"]
            and manifest["platform"] == "darwin" and manifest["arch"] == "arm64",
            "Unexpected runtime build")
    names = set()
    for row in manifest["files"]:
        f = base / row["name"]
        require(f.resolve().parent == base and f.stat().st_size == row["size"] and sha(f) == row["sha256"],
                "Unexpected local runtime file")
        names.add(f.name)
    require(cfg.server.name == "llama-server" and cfg.server.name in names and len(names) == 20,
            "Missing runtime component")
    require(cfg.model.stat().st_size == 1768720512 and sha(cfg.model) == WEIGHTS,
            "Use the specified Spark-X2.6 Q4_K_M file")


def stop(p):
    if p.poll() is None:
        p.terminate()
        try:
            p.wait(6)
        except subprocess.TimeoutExpired:
            p.kill()
            p.wait(5)


def run(cfg):
    with tempfile.TemporaryDirectory(prefix="last-cart-") as tmp:
        env = environment(tmp)
        check_files(cfg, env)
        cfg.out.mkdir(parents=True, exist_ok=False)
        node = subprocess.check_output(["node", "--version"], text=True, env=env).strip()
        invoke = ["node", str(ROOT / "flow.mjs"), str(cfg.harness), sys.executable, str(cfg.out)]
        record = dict(harness=COMMIT, node=node, python=platform.python_version())
        if cfg.replay:
            subprocess.run([*invoke, "replay", str(cfg.replay)], env=env, cwd=ROOT, check=True, timeout=90)
            record.update(mode="replay", trace_sha256=sha(cfg.replay))
        else:
            with socket.socket() as probe:
                probe.bind(("127.0.0.1",0))
                port = probe.getsockname()[1]
            key = secrets.token_hex(32)
            cmd = [str(cfg.server), *FLAGS, "--model", str(cfg.model), "--port", str(port)]
            started = time.monotonic()
            with tempfile.TemporaryFile() as log:
                child = subprocess.Popen(cmd, env={**env, "LLAMA_API_KEY":key}, cwd=tmp,
                                         stdin=subprocess.DEVNULL, stdout=log, stderr=log)
                try:
                    child_ready(child, port, key)
                    opened = time.monotonic()
                    print("Spark model ready on loopback.", flush=True)
                    subprocess.run([*invoke, "run", str(port), *([str(cfg.resume)] if cfg.resume else [])], cwd=ROOT,
                                   env={**env, "LAST_CART_SESSION":key}, timeout=610, check=True)
                    require(child.poll() is None, "Model stopped during inference")
                    finished = time.monotonic()
                    record.update(mode="run", resumed_from=sha(cfg.resume) if cfg.resume else None, model=MODEL, revision=REVISION, weight_sha256=WEIGHTS,
                                  runtime_commit=ENGINE, archive_sha256=RUNTIME, flags=FLAGS,
                                  os=platform.system(), version=platform.mac_ver()[0], arch=platform.machine(),
                                  cold_load_ms=round(1000 * (opened-started)),
                                  workflow_ms=round(1000 * (finished-opened)))
                except BaseException:
                    log.seek(0)
                    data = log.read().lower()
                    hints = [s for s in ("invalid argument", "unknown argument", "failed to load",
                             "error loading", "not supported", "server is listening", "http 400",
                             "invalid request", "out of memory", "invalid model") if s.encode() in data]
                    print("Runtime indicators:", ", ".join(hints) or "none", file=sys.stderr)
                    raise
                finally:
                    stop(child)
        with (cfg.out / "engine.json").open("x") as f:
            json.dump(record, f, indent=2)
        subprocess.run([sys.executable, "-IB", str(ROOT/"audit.py"),str(cfg.out)],
                       env=env, cwd=ROOT, timeout=30, check=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--harness", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--model", type=Path)
    parser.add_argument("--server", type=Path)
    parser.add_argument("--replay", type=Path)
    parser.add_argument("--resume", type=Path, help="First 15 results of the interrupted demonstration only")
    cfg = parser.parse_args()
    for name, p in vars(cfg).items():
        if p is not None:
            setattr(cfg, name, p.expanduser().resolve())
    require(not (cfg.replay and (cfg.server or cfg.model or cfg.resume)), "Choose inference or replay, not both")
    if cfg.resume:
        require(sha(cfg.resume) == "2a644cfadfa3ae02d30f38ef9e3ba8d586f0ecd06cf96a0db351e039ed5c7778",
                "Wrong journal for the interrupted demonstration")
    run(cfg)


if __name__ == "__main__":
    def cancelled(*_):
        raise InterruptedError("Cancelled")
    signal.signal(signal.SIGTERM, cancelled)
    main()

"""Replay the installed macOS Memmy runtime in a fresh database using a local Ollama model."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import secrets
import socket
import subprocess
import sys
import tempfile
import time
from types import SimpleNamespace
import urllib.request
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.schemas.commercial_memory import MemoryScope
from app.services.commercial_memory_transport import MemoryBindingSettings, provider_from_settings


def timed(operation, fn, timings):
    started = time.monotonic()
    try:
        return fn()
    finally:
        timings.setdefault(operation, []).append(round((time.monotonic() - started) * 1000, 1))


def experiment(folder, app, runtime):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    url = f"http://127.0.0.1:{port}"
    token = secrets.token_urlsafe(32)
    config_path = folder / "config.json"
    database = folder / "memory.sqlite"
    model = {"provider": "openai_compatible", "vendor": "ollama", "endpoint": "http://127.0.0.1:11434/v1",
             "model": "qwen3.5:0.8b", "apiKey": "synthetic-local", "enableThinking": False,
             # Pass Ollama's OpenAI-compatible option explicitly for Qwen3.5.
             "extraBody": {"reasoning_effort": "none"}, "temperature": 0,
             "maxTokens": 1100, "maxRetries": 0, "malformedRetries": 0}
    config = {"storage": {"sqlitePath": str(database), "token": token},
              "agentAccess": {"autoScanKnownAgents": False, "watchFileChanges": False},
              "roleRouting": {"summary": "fixed", "evolution": "fixed"}, "summary": model, "evolution": model}
    with os.fdopen(os.open(config_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as stream:
        json.dump({"memmyMemory": config}, stream)
    # Keep the app away from personal memories, files, cloud models and existing local daemons.
    sandbox = (f'(version 1)(allow default)(deny network-outbound)(allow network-outbound '
               f'(remote ip "localhost:{port}") (remote ip "localhost:11434"))'
               f'(deny file-read* (subpath {json.dumps(str(Path.home()))}))(deny file-write*)'
               f'(allow file-write* (subpath {json.dumps(str(folder))}) (literal "/dev/null"))')
    env = {"ELECTRON_RUN_AS_NODE": "1", "MEMMY_HOME": str(folder), "MEMMY_CONFIG": str(config_path),
           "MEMMY_EMBEDDING_MODEL_ROOT": str(runtime / "embedding-models"), "TMPDIR": str(folder),
           "PATH": "/usr/bin:/bin"}
    command = ["/usr/bin/sandbox-exec", "-p", sandbox, str(app / "MacOS/Memmy"),
               str(runtime / "dist/src/server/index.js"), "--config", str(config_path), "--db", str(database),
               "--port", str(port)]
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open("http://127.0.0.1:11434/api/tags", timeout=3) as response:
        installed = {entry["name"] for entry in json.load(response)["models"]}
    if model["model"] not in installed:
        raise RuntimeError("Install the specified Ollama model before running this replay.")
    with (folder / "runtime.log").open("w") as log:
        process = subprocess.Popen(command, cwd=folder, env=env, stdout=log, stderr=log)
        try:
            for _ in range(100):
                if process.poll() is not None:
                    raise RuntimeError("Isolated Memmy startup failed.")
                try:
                    with opener.open(url + "/health", timeout=1) as response:
                        json.load(response)
                    break
                except OSError:
                    time.sleep(0.15)
            else:
                raise RuntimeError("Isolated Memmy startup timed out.")
            return exercise(url, token)
        finally:
            process.terminate()
            try:
                process.wait(5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()


def exercise(url, token):
    def bind(project):
        scope = MemoryScope(space_id=space, project_id=project, actor_id=owner)
        settings = MemoryBindingSettings(provider="memmy", binding_key="local-replay", enabled=True,
            base_url=url, token=token, space_id=space, project_id=project, owner_user_id=owner,
            processing_authorized=True, timeout_seconds=45)
        return scope, provider_from_settings(settings)

    space, owner = uuid4(), uuid4()
    scope, provider = bind(uuid4())
    other_scope, other = bind(uuid4())
    content = "Synthetic audit ZED941: the North maintenance lot has a 16 hour response window."
    query = "ZED941 maintenance response"
    item = SimpleNamespace(id=uuid4(), content=content, content_digest=hashlib.sha256(content.encode()).hexdigest())
    timings = {}
    ids = timed("add", lambda: provider.add(item, scope, str(uuid4())), timings)
    first_seen = None
    started = time.monotonic()
    while time.monotonic() - started < 90:
        found = timed("search", lambda: provider.search_ids(scope, query, 5), timings)
        if set(found).intersection(ids):
            first_seen = round((time.monotonic() - started) * 1000, 1)
            break
        time.sleep(1)
    foreign = timed("other_project_search", lambda: other.search_ids(other_scope, query, 5), timings)
    deleted = timed("delete", lambda: provider.delete(scope, ids, str(uuid4())), timings)
    after = timed("after_deletion_search", lambda: provider.search_ids(scope, query, 5), timings)
    checks = {"write_receipt": bool(ids), "recalled_registered_id": first_seen is not None,
              "other_project_excluded": not set(foreign).intersection(ids),
              "delete_acknowledged": deleted, "id_absent_after_delete": not set(after).intersection(ids)}
    return {"checks": checks, "passed": all(checks.values()), "elapsed_ms_by_request": timings,
            "ms_until_first_confirmed_recall": first_seen}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--receipt", required=True, type=Path)
    args = parser.parse_args()
    app = Path("/Applications/Memmy.app/Contents")
    runtime = app / "Resources/memory-runtime"
    report = {"memmy_runtime": json.loads((runtime / "memory-runtime.json").read_text())["version"],
              "model": "qwen3.5:0.8b", "cases": 1, "source": "synthetic", "database": "temporary SQLite",
              "public_network": False, "human_reviewers": 0, "billed_provider_calls": 0}
    with tempfile.TemporaryDirectory(prefix="af-memmy-", dir="/tmp") as folder:
        report.update(experiment(Path(folder).resolve(), app, runtime))
    args.receipt.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())

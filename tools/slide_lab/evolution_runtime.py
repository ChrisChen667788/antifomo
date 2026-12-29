"""Disposable local inference for the synthetic preference audit only."""

from __future__ import annotations

import http.client
import json
import os
import re
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time
from contextlib import contextmanager, nullcontext
from pathlib import Path
from uuid import uuid4


def request(port, path, data=None):
    """Only contact the disposable loopback process. Never use proxy settings."""
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=80)
    try:
        body = json.dumps(data, ensure_ascii=False).encode() if data else None
        connection.request(
            "POST" if body else "GET", path, body, {"Content-Type": "application/json"}
        )
        response = connection.getresponse()
        if response.status != 200:
            raise RuntimeError("isolated inference rejected request")
        return json.loads(response.read(1_000_000))
    finally:
        connection.close()


def _clean(work):
    return {
        "HOME": str(work),
        "TMPDIR": str(work),
        "XDG_CACHE_HOME": str(work),
        "PATH": "/usr/bin:/bin",
        "HF_HUB_OFFLINE": "1",
        "TRANSFORMERS_OFFLINE": "1",
        "OMP_NUM_THREADS": "1",
        "TOKENIZERS_PARALLELISM": "false",
        "WECHAT_AGENT_AUTO_START": "false",
    }


@contextmanager
def isolated_llm(work, models):
    """Share only existing Qwen weights. Do not reuse any running Ollama session."""
    exe = shutil.which("ollama")
    if not exe:
        raise RuntimeError("missing local ollama")
    base = Path(models).resolve(strict=True)
    manifest = base / "manifests/registry.ollama.ai/library/qwen3.5/0.8b"
    raw = manifest.read_bytes()
    data = json.loads(raw)
    name = "trial-" + uuid4().hex
    dest = work / "models"
    path = dest / "manifests/registry.ollama.ai/library" / name
    path.mkdir(parents=True)
    (path / "latest").write_bytes(raw)
    (dest / "blobs").mkdir()
    for record in [data["config"], *data["layers"]]:
        if not re.fullmatch(r"sha256:[a-f0-9]{64}", record["digest"]):
            raise ValueError("invalid local blob reference")
        filename = record["digest"].replace(":", "-")
        source = (base / "blobs" / filename).resolve(strict=True)
        if not source.is_relative_to(base) or source.stat().st_size != record["size"]:
            raise ValueError("missing local model data")
        (dest / "blobs" / filename).symlink_to(source)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    env = dict(
        _clean(work),
        OLLAMA_HOST=f"127.0.0.1:{port}",
        OLLAMA_NO_CLOUD="1",
        OLLAMA_MODELS=str(dest),
        OLLAMA_NOPRUNE="1",
        OLLAMA_NUM_PARALLEL="1",
        OLLAMA_MAX_LOADED_MODELS="1",
    )
    proc = subprocess.Popen(
        [exe, "serve"],
        env=env,
        cwd=work,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    )
    try:
        for _ in range(100):
            if proc.poll() is not None:
                raise RuntimeError("local ollama stopped before trial")
            try:
                tags = request(port, "/api/tags")
            except ConnectionRefusedError:
                time.sleep(0.1)
                continue
            if [m["name"] for m in tags["models"]] != [name + ":latest"]:
                raise RuntimeError("unexpected model list in temporary service")
            yield port, name
            return
        raise TimeoutError("temporary ollama not ready")
    finally:
        if proc.poll() is None:
            os.killpg(proc.pid, signal.SIGTERM)
            try:
                proc.wait(6)
            except subprocess.TimeoutExpired:
                os.killpg(proc.pid, signal.SIGKILL)
                proc.wait()


def isolated_worker(base, *, models=None, vectors=None, structured=False):
    src = Path(os.environ["AF_TRIAL_MEMOS_SRC"]).resolve(strict=True)
    deps = os.environ.get("AF_SLIDE_MEMOS_DEPS", "")
    if deps:
        deps = str(Path(deps).resolve(strict=True))
    with tempfile.TemporaryDirectory(dir=base, prefix="memos-") as tmp:
        work = Path(tmp).resolve()

        if vectors:
            (work / "vectors.json").write_text(json.dumps(vectors, ensure_ascii=False))

        with (
            isolated_llm(work, models) if models else nullcontext((0, "")) as (
                port,
                name,
            )
        ):
            args = [
                sys.executable,
                "-IB",
                str(Path(__file__).with_name("evolution_worker.py").resolve()),
                str(src),
                deps,
                str(port),
                name,
                str(int(structured)),
            ]
            subprocess.run(
                args,
                cwd=work,
                env=_clean(work),
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                check=True,
                timeout=600,
            )
            return json.loads((work / "metrics.json").read_text())

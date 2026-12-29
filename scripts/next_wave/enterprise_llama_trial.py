"""One-shot comparison of an operator-pinned local GGUF using a private CPU server."""

import argparse
import hashlib
import json
import os
import re
import secrets
import socket
import subprocess
import tempfile
from http.client import HTTPConnection, HTTPException
from pathlib import Path
from time import monotonic, sleep

from enterprise_soak import measure
from forecast_io import ensure, fields, invalid
from shape_trial import GUIDE, SCHEMA, TOPICS, decode

# Lower token budget, same six independent binary classifications and pinned test data.
SHORT_GUIDE = (
    'Classify only target, ignore context_only. Output {"t":"000000"}. '
    "Set each bit for an explicit obligation, in this order: "
    "payment, acceptance, schedule, scope, liability, service. "
    "Mere discussion means 000000."
)
SHORT_SCHEMA = {
    "type": "object",
    "required": ["t"],
    "additionalProperties": False,
    "properties": {"t": {"type": "string", "pattern": "^[01]{6}$"}},
}


def bits(row):
    ensure(row["finish_reason"] == "stop" and not row["message"].get("tool_calls"))
    raw = row["message"]["content"]
    ensure(type(raw) is str and len(raw) < 80)
    data = json.loads(raw, object_pairs_hook=fields, parse_constant=invalid)
    ensure(
        type(data) is dict
        and set(data) == {"t"}
        and type(data["t"]) is str
        and re.fullmatch("[01]{6}", data["t"])
    )
    return {name for name, flag in zip(TOPICS, data["t"], strict=True) if flag == "1"}


def pinned(path, expected):
    ensure(path.is_absolute() and path.is_file())
    with path.open("rb") as fp:
        actual = hashlib.file_digest(fp, "sha256").hexdigest()
    ensure(expected == actual)
    return actual


def trial(binary, model, bin_sha, model_sha, n, *, compact=False):
    from inference import compare, rt

    server = binary.resolve(strict=True)
    weights = model.resolve(strict=True)
    ensure(server.name == "llama-server" and server != weights)
    pinned(server, bin_sha)
    pinned(weights, model_sha)
    with weights.open("rb") as fp:
        ensure(fp.read(4) == b"GGUF")
    host = "127.0.0.1"
    with socket.socket() as sock:
        sock.bind((host, 0))
        port = sock.getsockname()[1]
    key = secrets.token_hex(32)
    alias = "af-lab-" + secrets.token_hex(12)

    def call(path, payload=None):
        conn = HTTPConnection(host, port, timeout=90 if payload else 3)
        try:
            conn.request(
                "POST" if payload else "GET",
                path,
                json.dumps(payload) if payload else None,
                {"Content-Type": "application/json", "Authorization": "Bearer " + key},
            )
            res = conn.getresponse()
            data = res.read(65537)
            ensure(res.status == 200 and len(data) <= 65536)
            return json.loads(data, object_pairs_hook=fields, parse_constant=invalid)
        finally:
            conn.close()

    with tempfile.TemporaryDirectory() as lab:
        token_path = Path(lab) / "local"
        token_path.write_text(key + "\n")
        cmd = [
            str(server),
            "-m",
            str(weights),
            "--offline",
            "--no-webui",
            "--no-slots",
            "--no-warmup",
            "--no-mmproj",
            "--threads-http",
            "2",
            "--fit",
            "off",
            "--device",
            "none",
            "--no-op-offload",
            "-ngl",
            "0",
            "-np",
            "1",
            "-t",
            "1" if compact else "2",
            "-tb",
            "1" if compact else "2",
            "-c",
            "4096",
            "--reasoning",
            "off",
            "--host",
            host,
            "--port",
            str(port),
            "--alias",
            alias,
            "--api-key-file",
            str(token_path),
        ]
        start = monotonic()
        with subprocess.Popen(
            cmd,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            cwd=lab,
            env={"HOME": lab, "TMPDIR": lab, "LC_ALL": "C", "OMP_NUM_THREADS": "2"},
        ) as worker:
            try:
                while True:
                    ensure(worker.poll() is None and monotonic() - start < 180)
                    try:
                        if call("/v1/models")["data"][0]["id"] == alias:
                            break
                    except (ValueError, KeyError, OSError, HTTPException, IndexError):
                        pass
                    sleep(0.4)
                load = round((monotonic() - start) * 1000)

                def invoke(text):
                    if worker.poll() is not None:
                        return None, "unavailable", False
                    system = (
                        SHORT_GUIDE
                        if compact
                        else (
                            GUIDE
                            + " Only classify target. Ignore context_only when assigning the six topic flags."
                        )
                    )
                    ensure(len((system + text).encode()) + 1024 <= 4096)
                    try:
                        data = call(
                            "/v1/chat/completions",
                            {
                                "model": alias,
                                "stream": False,
                                "temperature": 0,
                                "max_tokens": 16 if compact else 192,
                                "messages": [
                                    {"role": "system", "content": system},
                                    {"role": "user", "content": text},
                                ],
                                "response_format": {
                                    "type": "json_schema",
                                    "json_schema": {
                                        "name": "labels",
                                        "strict": True,
                                        "schema": SHORT_SCHEMA if compact else SCHEMA,
                                    },
                                },
                            },
                        )
                        ensure(
                            worker.poll() is None
                            and data["model"] == alias
                            and len(data["choices"]) == 1
                        )
                        row = data["choices"][0]
                        if compact:
                            return bits(row), "ok", True
                        return (
                            decode(
                                {
                                    "done": True,
                                    "done_reason": row["finish_reason"],
                                    "model": alias,
                                    "message": row["message"],
                                },
                                alias,
                            ),
                            "ok",
                            True,
                        )
                    except TimeoutError:
                        return None, "timeout", False
                    except (OSError, HTTPException):
                        return None, "unavailable", False
                    except (ValueError, TypeError, KeyError, IndexError):
                        return None, "invalid", True

                def native(line):
                    return {
                        m["topic"] for m in rt.clauses.analyse(line, "rules")["matches"]
                    }

                report = measure(compare.CASES, n, invoke, native)
            finally:
                ended = monotonic()
                if worker.poll() is None:
                    worker.terminate()
                    try:
                        worker.wait(timeout=20)
                    except subprocess.TimeoutExpired:
                        worker.kill()
                        worker.wait()
        watch = round((monotonic() - ended) * 1000)
        with socket.socket() as sock:
            sock.settimeout(2)
            released = worker.poll() is not None and sock.connect_ex((host, port)) != 0
        return {
            **report,
            "schema": "af.local-fifo.1",
            "model": "operator-pinned-gguf",
            "runtime": "llama.cpp-cpu",
            "profile": "six-bits-single-thread"
            if compact
            else "six-booleans-two-threads",
            "model_digest": pinned(weights, model_sha),
            "runtime_digest": pinned(server, bin_sha),
            "manifest": compare.MANIFEST,
            "preload_ms": load,
            "elapsed_ms": round((ended - start) * 1000) - load,
            "release_observed": released,
            "watch_ms": watch,
        }


if __name__ == "__main__":
    os.environ.update(
        DATABASE_URL="sqlite://",
        LLM_PROVIDER="mock",
        STRATEGY_LLM_PROVIDER="mock",
        WECHAT_AGENT_AUTO_START="false",
        WECHAT_URL_SEARCH_ENABLED="false",
        LANGSMITH_TRACING="false",
        LANGCHAIN_TRACING_V2="false",
        RESEARCH_JOB_WORKER_ENABLED="false",
        PENDING_ITEM_RECOVERY_ENABLED="false",
    )
    parser = argparse.ArgumentParser()
    for name in ("binary", "gguf", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--compact", action="store_true")
    parser.add_argument("--binary-sha", required=True)
    parser.add_argument("--model-sha", required=True)
    parser.add_argument("--requests", type=int, choices=range(2, 201, 2), default=16)
    args = parser.parse_args()
    ensure(not args.output.exists() and not args.output.is_symlink())
    result = trial(
        args.binary,
        args.gguf,
        args.binary_sha,
        args.model_sha,
        args.requests,
        compact=args.compact,
    )
    with args.output.open("x") as f:
        json.dump(result, f, indent=2, allow_nan=False)
    print(json.dumps(result["groups"]))
    if not result["complete"] or not result["release_observed"]:
        raise SystemExit(1)

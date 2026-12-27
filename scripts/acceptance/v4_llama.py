"""One disposable CPU llama-server on macOS, using a pinned local GGUF and no network providers."""

import hashlib
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
from http.client import HTTPConnection
from pathlib import Path
from time import monotonic, sleep

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))
SHA = "889ea3b9143cdc32146c7d530ce5f3d452ec18069086f6f4167ce9ae72a9691f"


def checksum(file):
    with file.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def main():
    from app.services import commercial_v4_comparison as cmp
    from app.services import commercial_v4_runtime as rt

    llama = rt.llama
    if sys.platform != "darwin":
        raise SystemExit("requires macOS")
    with socket.socket() as check:
        check.bind((llama.HOST, llama.PORT))
    binary = Path(
        os.environ.get("AF_TRIAL_LLAMA_BINARY") or shutil.which("llama-server")
    ).resolve()
    weights = Path.home() / ".ollama/models/blobs" / ("sha256-" + SHA)
    output = ROOT / "output/acceptance"
    output.mkdir(parents=True, exist_ok=True)
    lines = [row[2] for row in cmp.CASES]
    if checksum(weights) != SHA or not rt.budget(lines)["fits"]:
        raise RuntimeError("invalid local model or context")
    with tempfile.TemporaryDirectory(dir="/private/tmp") as work:
        gguf = Path(work) / "qwen.gguf"
        subprocess.run(
            ["/bin/cp", "-c", str(weights), str(gguf)], check=True, timeout=20
        )
        gguf.chmod(0o600)
        pins = llama.Pins(0, binary, gguf, checksum(binary), SHA)
        environment = {
            "PATH": "/usr/bin:/bin",
            "HOME": work,
            "LLAMA_ARG_THREADS": "1",
            "LLAMA_ARG_THREADS_HTTP": "1",
            "LLAMA_ARG_N_GPU_LAYERS": "0",
            "LLAMA_ARG_REASONING": "off",
            "LLAMA_ARG_FIT": "off",
            "OMP_NUM_THREADS": "1",
            "VECLIB_MAXIMUM_THREADS": "1",
        }
        start = monotonic()
        with (output / "v4-llama.log").open("wb") as log:
            server = subprocess.Popen(
                pins.argv, env=environment, cwd=work, stdout=log, stderr=log
            )
        try:
            for name, value in {
                "ENABLED": "1",
                "PID": server.pid,
                "BINARY": binary,
                "MODEL": gguf,
                "BINARY_SHA256": pins.binary_sha,
                "MODEL_SHA256": SHA,
            }.items():
                os.environ[llama.PREFIX + name] = str(value)
            while server.poll() is None and monotonic() - start < 150:
                conn = HTTPConnection(llama.HOST, llama.PORT, timeout=2)
                try:
                    conn.request("GET", "/health")
                    if conn.getresponse().status == 200:
                        break
                except OSError:
                    pass
                finally:
                    conn.close()
                sleep(2)
            else:
                raise RuntimeError("startup")
            startup = cmp._time(start)
            config = rt.configuration(llama.NAME)
            result, identity = cmp._model(config, lines)
            report = {
                "synthetic": True,
                "manifest": cmp.MANIFEST,
                "startup_ms": startup,
                "configuration": config,
                "identity": identity,
                "llama": result,
            }
            (output / "v4-llama.json").write_text(
                json.dumps(report, ensure_ascii=False, indent=2) + "\n"
            )
            print(
                result["rows"][0]["error"] or "verified",
                result["missed"],
                result["false_positive"],
            )
            if not identity:
                raise SystemExit(1)
        finally:
            if server.poll() is None:
                server.terminate()
                try:
                    server.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    server.kill()
                    server.wait()


if __name__ == "__main__":
    main()

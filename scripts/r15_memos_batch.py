"""Synthetic-only BGE and MemOS evaluation. Optional local Qwen model in a disposable loopback process."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import socket
import subprocess
import tempfile
import time
from contextlib import contextmanager
from http.client import HTTPConnection
from pathlib import Path
from time import perf_counter

REVISION = "b5d9f5c027e87b6f0b6fa4b614f8f9cdc45ce0e8"
DEFAULT_MODEL = (
    Path.home()
    / ".cache/huggingface/hub/models--BAAI--bge-large-zh/snapshots"
    / REVISION
)
INSTRUCTION = "为这个句子生成表示以用于检索相关文章："


def encode(model_path, device, cards, queries, extras):
    import torch
    from transformers import AutoModel, AutoTokenizer

    torch.set_num_threads(4)
    started = perf_counter()
    tokenizer = AutoTokenizer.from_pretrained(model_path, local_files_only=True)
    model = (
        AutoModel.from_pretrained(model_path, local_files_only=True).eval().to(device)
    )
    ready = perf_counter()

    def batch(texts):
        chunks = []
        with torch.inference_mode():
            for lo in range(0, len(texts), 12):
                tokens = tokenizer(
                    texts[lo : lo + 12],
                    padding=True,
                    truncation=True,
                    max_length=512,
                    return_tensors="pt",
                ).to(device)
                matrix = model(**tokens).last_hidden_state[:, 0]
                chunks.append(
                    torch.nn.functional.normalize(matrix, dim=1).float().cpu()
                )
        return torch.cat(chunks).contiguous()

    documents = batch([c["title"] + "\n" + c["content"] for c in cards])
    supplemental = batch(extras) if extras else None
    built = perf_counter()
    vectors = batch([INSTRUCTION + q for q in queries])
    done = perf_counter()
    scores, ids = (vectors @ documents.T).topk(min(len(cards), 50))
    baseline = [
        [[cards[idx]["id"], round(score, 7)] for idx, score in zip(indices, row)]
        for indices, row in zip(ids.tolist(), scores.tolist())
    ]
    metrics = {
        "checkpoint": model_path.name,
        "dimensions": documents.shape[1],
        "query_prefix": INSTRUCTION,
        "device": device,
        "torch": torch.__version__,
        "load_s": round(ready - started, 3),
        "documents_s": round(built - ready, 3),
        "queries_s": round(done - built, 3),
        "cosine_batch_ms": round((perf_counter() - done) * 1000, 3),
    }
    tables = [documents, vectors] + ([supplemental] if supplemental is not None else [])
    return torch.cat(tables).numpy().astype("<f4"), baseline, metrics


@contextmanager
def local_filter(model, scratch, env):
    if not model:
        yield ""
        return
    path = model.resolve(strict=True)
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    with (scratch / "inference.log").open("wb") as logs:
        server = subprocess.Popen(
            [
                "llama-server",
                "--host",
                "127.0.0.1",
                "--port",
                str(port),
                "--offline",
                "--no-webui",
                "--no-warmup",
                "-m",
                str(path),
                "-c",
                "8192",
                "-np",
                "1",
                "-t",
                "4",
            ],
            cwd=scratch,
            env=env,
            stdout=logs,
            stderr=subprocess.STDOUT,
        )
        try:
            for _ in range(180):
                if server.poll() is not None:
                    raise RuntimeError(
                        "Local llama-server stopped before becoming ready"
                    )
                conn = HTTPConnection("127.0.0.1", port, timeout=1)
                try:
                    conn.request("GET", "/health")
                    if conn.getresponse().status == 200:
                        break
                except OSError:
                    pass
                finally:
                    conn.close()
                time.sleep(0.25)
            else:
                raise TimeoutError("Local llama-server startup timeout")
            yield str(port)
        finally:
            if server.poll() is None:
                server.terminate()
                try:
                    server.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    server.kill()
                    server.wait()


def validate_release(data):
    """Synthetic release is frozen independently. This is not tenant authentication."""
    cards, queries, cycle = data["cards"], data["queries"], data["cycle"]
    manifest = Path(__file__).resolve().parents[1] / "docs/r15/memos/release.json"
    release = json.loads(manifest.read_text(encoding="utf-8"))
    if set(cycle["approved"]) != set(release) or len(cycle["expected"]) != len(queries):
        raise ValueError("Unknown release list or wrong number of questions")
    if len(cards) != len(release) or {c["id"] for c in cards} != set(release):
        raise ValueError("No grant for requested record")
    for card in cards:
        source = json.dumps(
            card, sort_keys=True, ensure_ascii=False, separators=(",", ":")
        ).encode()
        if hashlib.sha256(source).hexdigest() != release[card["id"]]:
            raise ValueError("Unreviewed revision")
    for blocked in cycle["denied"]:
        if blocked["id"] in release or blocked["canary"] in json.dumps(
            [cards, queries]
        ):
            raise ValueError("Fixture contains a restricted release")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--input", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--plugin", type=Path, required=True)
    p.add_argument("--model", type=Path, default=DEFAULT_MODEL)
    p.add_argument("--device", choices=("cpu", "mps", "cuda"), default="cpu")
    p.add_argument(
        "--node",
        default="/opt/homebrew/opt/node@22/bin/node"
        if Path("/opt/homebrew/opt/node@22/bin/node").is_file()
        else "node",
    )
    p.add_argument("--loader", type=Path)
    p.add_argument(
        "--gguf",
        type=Path,
        help="Optional local Qwen3 model, only for the synthetic cycle",
    )
    args = p.parse_args()
    payload = args.input.read_bytes()
    data = json.loads(payload)
    cards, queries = data["cards"], data["queries"]
    if not cards or not queries or len({c["id"] for c in cards}) != len(cards):
        p.error("Expected non-empty cards with unique IDs and non-empty queries")
    if not all(isinstance(q, str) and q.strip() for q in queries):
        p.error("Queries must be nonempty strings")
    extras = []
    if "cycle" in data:
        validate_release(data)
        extras = [c[key] for c in cards for key in ("trace", "content", "world")]
    elif args.gguf:
        p.error("Local model evaluation requires the synthetic cycle fixture")
    plugin = args.plugin.resolve()
    loader = args.loader or plugin.parents[1] / "node_modules/tsx/dist/loader.mjs"
    with tempfile.TemporaryDirectory(prefix="af-r15-") as tmp:
        scratch = Path(tmp)
        os.environ.update(
            HF_HUB_OFFLINE="1",
            HF_HUB_DISABLE_TELEMETRY="1",
            TOKENIZERS_PARALLELISM="false",
            HF_HUB_DISABLE_PROGRESS_BARS="1",
        )
        vectors, cosine, stats = encode(
            args.model.resolve(), args.device, cards, queries, extras
        )
        vectors.tofile(scratch / "vectors.f32")
        (scratch / "input.json").write_bytes(payload)
        script = Path(__file__).resolve().with_suffix(".mjs")
        env = {"HOME": tmp, "TMPDIR": tmp, "PATH": os.environ["PATH"]}
        with local_filter(args.gguf, scratch, env) as port:
            subprocess.run(
                [
                    args.node,
                    "--import",
                    str(loader.resolve()),
                    str(script),
                    str(plugin),
                    tmp,
                    str(stats["dimensions"]),
                    port,
                ],
                check=True,
                cwd=tmp,
                env=env,
            )
        out = json.loads((scratch / "plugin.json").read_text())
    if args.gguf:
        with args.gguf.open("rb") as source:
            out["gguf_sha256"] = hashlib.file_digest(source, "sha256").hexdigest()
    for row, ranks, q in zip(out["results"], cosine, queries, strict=True):
        if row["query"] != q:
            raise ValueError("Plugin query order mismatch")
        row["cosine"] = ranks
    out.update(embedding=stats, input_sha256=hashlib.sha256(payload).hexdigest())
    args.output.write_text(
        json.dumps(out, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


if __name__ == "__main__":
    main()

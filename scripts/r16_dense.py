"""A process per *synthetic* project. Only previously authorized methods enter this process."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import selectors
import subprocess
import sys
from time import perf_counter


class Dense:
    """No HTTP, executable from the current interpreter only. Bounded wait; no retry."""
    def __init__(self):
        self.worker = None
        self.stats = {}
        self.dead = False

    def exchange(self, payload, deadline):
        proc = self.worker
        proc.stdin.write(json.dumps(payload, ensure_ascii=False) + "\n")
        proc.stdin.flush()
        with selectors.DefaultSelector() as poll:
            poll.register(proc.stdout, selectors.EVENT_READ)
            if not poll.select(deadline):
                self.dead = True
                proc.kill()
                raise TimeoutError("offline search deadline")
        line = proc.stdout.readline()
        if not line:
            self.dead = True
            raise ConnectionError("offline worker unavailable")
        return json.loads(line)

    def search(self, cards, query):
        if self.dead:
            raise ConnectionError("offline worker unavailable")
        if self.worker is None:
            from r15_memos_batch import DEFAULT_MODEL
            start = perf_counter()
            self.worker = subprocess.Popen(
                [sys.executable, "-I", str(Path(__file__).resolve()), str(DEFAULT_MODEL)],
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, encoding="utf-8",
                env={**{k: os.environ[k] for k in ("HOME","TMPDIR","LANG","PATH") if k in os.environ},
                     "HF_HUB_OFFLINE": "1", "HF_HUB_DISABLE_TELEMETRY": "1",
                     "TRANSFORMERS_OFFLINE": "1","TOKENIZERS_PARALLELISM": "false"})
            self.stats = self.exchange([c["content"] for c in cards], 480)
            self.stats["cold_ms"] = round(1000 * (perf_counter() - start), 3)
        hits = self.exchange(query, 15)
        if (len(hits) != 50 or len({i for i, _ in hits}) != 50
                or not all(0 <= i < len(cards) and -1.001 <= score <= 1.001 for i, score in hits)):
            raise ValueError("invalid vector snapshot")
        return [[cards[i]["id"], score] for i, score in hits]

    def close(self):
        if self.worker is not None:
            try:
                self.worker.communicate(timeout=10)
            except subprocess.TimeoutExpired:
                self.worker.kill()
                self.worker.communicate()


def main(model_dir):
    start = perf_counter()
    import torch
    from transformers import AutoModel, AutoTokenizer
    with (model_dir / "model.safetensors").open("rb") as f:
        fingerprint = hashlib.file_digest(f, "sha256").hexdigest()
    torch.set_num_threads(3)
    device = "mps" if torch.backends.mps.is_available() else "cpu"
    tok = AutoTokenizer.from_pretrained(model_dir, local_files_only=True, trust_remote_code=False)
    model = AutoModel.from_pretrained(model_dir, local_files_only=True, trust_remote_code=False,
                                      use_safetensors=True).eval().to(device)

    @torch.inference_mode()
    def embed(texts):
        args = tok(texts, return_tensors="pt", padding=True, truncation=True, max_length=512).to(device)
        return torch.nn.functional.normalize(model(**args).last_hidden_state[:, 0], dim=1).cpu()

    cards = json.loads(sys.stdin.readline())
    ready = perf_counter()
    vectors = torch.cat([embed(cards[i:i+16]) for i in range(0, len(cards), 16)])
    print(json.dumps(dict(checkpoint=model_dir.name, weights_sha256=fingerprint, device=device,
                           model_ms=round(1000*(ready-start), 3), index_ms=round(1000*(perf_counter()-ready), 3))),
          flush=True)
    for line in sys.stdin:
        query = json.loads(line)
        vector = embed(["为这个句子生成表示以用于检索相关文章：" + query])[0]
        scores, indices = (vectors @ vector).topk(50)
        print(json.dumps(list(zip(indices.tolist(), scores.tolist())), allow_nan=False), flush=True)


if __name__ == "__main__":
    main(Path(sys.argv[1]))

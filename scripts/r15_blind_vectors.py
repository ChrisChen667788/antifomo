"""Optional, isolated synthetic embedding snapshot. No model discovery or remote calls."""

import os

os.environ.update(
    HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1", HF_HUB_DISABLE_TELEMETRY="1", TOKENIZERS_PARALLELISM="false"
)
from pathlib import Path
import hashlib, json, sys, time
from r15_inheritance import fixture
from r15_memos_batch import INSTRUCTION, DEFAULT_MODEL


def run(dest, *, holdout=None, matrices=None):
    from r15_blind import cases, sha

    questions = cases() if holdout is None else holdout[0]
    import torch
    from transformers import AutoModel, AutoTokenizer

    device = "mps" if torch.backends.mps.is_available() else "cpu"
    torch.set_num_threads(3)
    tok = AutoTokenizer.from_pretrained(DEFAULT_MODEL, local_files_only=True)
    model = (
        AutoModel.from_pretrained(DEFAULT_MODEL, local_files_only=True, use_safetensors=True)
        .eval()
        .to(device)
    )

    @torch.inference_mode()
    def embed(text):
        inp = tok(text, return_tensors="pt", truncation=True, max_length=512, padding=True).to(device)
        return torch.nn.functional.normalize(model(**inp).last_hidden_state[:, 0], dim=1).cpu()

    started = time.perf_counter()
    all_cards = fixture(10000)["cards"]
    docs = torch.cat(
        [embed([c["content"] for c in all_cards[i : i + 16]]) for i in range(0, len(all_cards), 16)]
    )
    cost = time.perf_counter() - started
    pos = {r["id"]: i for i, r in enumerate(all_cards)}
    out = {
        "freeze": sha() if holdout is None else holdout[1],
        "checkpoint": DEFAULT_MODEL.name,
        "device": device,
        "build_s": cost,
        "sizes": {},
    }
    for n in (100, 1000, 10000):
        subset = fixture(n)["cards"]
        index = docs[[pos[r["id"]] for r in subset]]
        out["sizes"][str(n)] = {}
        queries = []
        for q in questions:
            start = time.perf_counter()
            v = embed([INSTRUCTION + q["query"]])
            queries.append(v)
            scores, idx = (index @ v[0]).topk(50)
            out["sizes"][str(n)][q["case_id"]] = {
                "ms": (time.perf_counter() - start) * 1000,
                "hits": [[subset[i]["id"], round(s, 7)] for s, i in zip(scores.tolist(), idx.tolist())],
            }
        if matrices is not None:
            torch.cat([index, *queries]).numpy().astype("<f4").tofile(matrices / f"vectors-{n}.f32")
        print(n, flush=True)
    dest.write_text(json.dumps(out))


if __name__ == "__main__":
    run(Path(sys.argv[1]))

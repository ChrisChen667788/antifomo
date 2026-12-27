"""Measure a real pinned open-source MemOS component with disposable synthetic rows.

Run as a stand-alone process after v4_retrieval.py. No cloud, LLM extraction,
personal memory, external service or production permissions are required.
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
from hashlib import sha256
from pathlib import Path
from time import monotonic
from uuid import UUID

from v4_retrieval import CASES, ROOT, measure, trials

PIN = "472d4043240243508c801c5ef161c11235a4a49dc17b71d8a0704d19c2ddeb26"


def verify(source):
    root = source / "memos"
    tree = sha256()
    for f in sorted(root.rglob("*.py")):
        tree.update(
            f.relative_to(root).as_posix().encode()
            + b"\0"
            + sha256(f.read_bytes()).digest()
        )
    if tree.hexdigest() != PIN:
        raise RuntimeError("unexpected MemOS source digest")


def block(event, args):
    if event in {
        "socket.connect",
        "socket.getaddrinfo",
        "socket.sendto",
        "subprocess.Popen",
        "os.system",
    }:
        raise PermissionError(event)


def run(work, source, report):
    os.chdir(work)
    os.environ.clear()
    os.environ.update(
        HOME=work,
        TMPDIR=work,
        PATH="/usr/bin:/bin",
        HF_HUB_OFFLINE="1",
        TRANSFORMERS_OFFLINE="1",
        OMP_NUM_THREADS="1",
        TOKENIZERS_PARALLELISM="false",
    )
    tempfile.tempdir = work
    sys.addaudithook(block)
    sys.path.insert(0, str(source))
    import jieba
    from app.services.commercial_v4_retrieval import _rrf
    from memos import __version__
    from memos.configs.memory import NaiveTextMemoryConfig
    from memos.memories.textual.naive import NaiveTextMemory
    from memos.memories.textual.tree_text_memory.retrieve.bm25_util import EnhancedBM25

    jieba.dt.tmp_dir = work
    jieba.dt.cache_file = "v4-jieba.cache"
    for cls in (NaiveTextMemory, EnhancedBM25):
        if (
            not Path(sys.modules[cls.__module__].__file__)
            .resolve()
            .is_relative_to(source)
        ):
            raise RuntimeError("unexpected component origin")
    config = NaiveTextMemoryConfig.model_validate(
        {
            "extractor_llm": {
                "backend": "openai",
                "config": {
                    "model_name_or_path": "disabled",
                    "api_base": "http://127.0.0.1:1/v1",
                    "api_key": "synthetic-disabled",
                },
            }
        }
    )
    store = NaiveTextMemory(config)
    ids = {str(UUID(int=i)): ref for i, (_, ref, _, _) in enumerate(CASES, 1)}
    store.add(
        [
            {"id": key, "memory": case[2], "metadata": {}}
            for key, case in zip(ids, CASES, strict=True)
        ]
    )
    store.dump(work)
    memory = NaiveTextMemory(config)
    memory.load(work)
    if {m.id: m.memory for m in memory.get_all()} != {
        k: c[2] for k, c in zip(ids, CASES, strict=True)
    }:
        raise RuntimeError("readback")
    bm = EnhancedBM25()
    corpus = [m.memory for m in memory.get_all()]
    named = "synthetic-" + sha256(json.dumps(corpus).encode()).hexdigest()
    rows = {"memos_bm25": [], "hybrid_plus_memos": []}
    for (role, ref, q), prior in zip(trials(), report["hybrid"]["rows"], strict=True):
        if (role, ref, q) != (prior["role"], prior["expected"], prior["question"]):
            raise RuntimeError("different task")
        start = monotonic()
        found = bm._search_docs(q, corpus, corpus_name=named, top_k=5, use_tfidf=True)
        if len(found) != 5:
            raise RuntimeError("BM25 unavailable")
        keys = [
            ids[memory.get_all()[m["doc_index"]].id]
            for m in found
            if m["combined_score"] > 0
        ]
        elapsed = round((monotonic() - start) * 1000)
        for arm, top in [
            ("memos_bm25", keys),
            ("hybrid_plus_memos", _rrf([prior["top"], keys])[:5]),
        ]:
            rows[arm].append(
                {
                    "role": role,
                    "expected": ref,
                    "question": q,
                    "top": top,
                    "memos_ms": elapsed,
                }
            )
    bm.clear_cache(named)
    memory.delete(list(ids))
    memory.dump(work)
    restored = NaiveTextMemory(config)
    restored.load(work)
    if (
        restored.get_all()
        or json.loads((Path(work) / config.memory_filename).read_text()) != []
    ):
        raise RuntimeError("purge")
    return {
        "source": PIN,
        "memos_version": __version__,
        "synthetic": True,
        "retrieval_only": True,
        "reloaded": len(corpus),
        "after_purge": 0,
        "index": report["index"],
        "lexical": report["lexical"],
        "hybrid": report["hybrid"],
        **{k: measure(v) for k, v in rows.items()},
    }


def main():
    path = ROOT / "output/acceptance"
    report = json.loads((path / "v4-retrieval.json").read_text())
    source = Path(os.environ["AF_TRIAL_MEMOS_SRC"]).resolve()
    verify(source)
    with tempfile.TemporaryDirectory() as work:
        try:
            result = run(work, source, report)
        finally:
            os.chdir(ROOT)
    (path / "v4-memos.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n"
    )
    print(
        {
            arm: {k: v for k, v in result[arm].items() if k != "rows"}
            for arm in ("memos_bm25", "hybrid_plus_memos")
        }
    )


if __name__ == "__main__":
    main()

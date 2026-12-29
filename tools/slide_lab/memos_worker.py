"""Pinned open-source MemOS trial. Spawn in a private directory, with no parent secrets."""

from __future__ import annotations

import json
import os
import sys
import time
from hashlib import sha256
from pathlib import Path
from uuid import UUID


def run(source, deps, work):
    # Reuse the approved source pin and Python network restrictions of the V4 experiment.
    root = Path(__file__).resolve().parents[2]
    sys.path.insert(0, str(root / "scripts" / "acceptance"))
    from v4_memos import PIN, block, verify

    sys.addaudithook(block)
    verify(source)
    if deps:
        sys.path.insert(0, deps)
    sys.path.insert(0, str(source))
    import jieba
    from memos import __version__
    from memos.configs.memory import NaiveTextMemoryConfig
    from memos.memories.textual.naive import NaiveTextMemory
    from memos.memories.textual.tree_text_memory.retrieve.bm25_util import EnhancedBM25

    for cls in (NaiveTextMemory, EnhancedBM25):
        if (
            not Path(sys.modules[cls.__module__].__file__)
            .resolve()
            .is_relative_to(source)
        ):
            raise RuntimeError("module origin")
    if __version__ != "2.0.36":
        raise RuntimeError("component version")
    jieba.dt.tmp_dir = str(work)
    jieba.dt.cache_file = "slide-tokens.cache"
    cfg = NaiveTextMemoryConfig.model_validate(
        {
            "extractor_llm": {
                "backend": "openai",
                "config": {
                    "model_name_or_path": "disabled",
                    "api_base": "http://127.0.0.1:1/v1",
                    "api_key": "disabled",
                },
            }
        }
    )
    data = json.load(sys.stdin)
    docs = data["docs"]
    ids = [str(UUID(int=i + 1)) for i in range(len(docs))]
    store = NaiveTextMemory(cfg)
    store.add(
        [{"id": i, "memory": d, "metadata": {}} for i, d in zip(ids, docs, strict=True)]
    )
    store.dump(str(work))
    memory = NaiveTextMemory(cfg)
    memory.load(str(work))
    rows = memory.get_all()
    if len(rows) != len(ids) or {r.id: r.memory for r in rows} != dict(
        zip(ids, docs, strict=True)
    ):
        raise RuntimeError("readback failed")
    retriever = EnhancedBM25()
    key = "slide-" + sha256(json.dumps(docs).encode()).hexdigest()
    ranked = []
    took = []
    for q in data["queries"]:
        t = time.perf_counter()
        hits = retriever._search_docs(
            q, docs, corpus_name=key, top_k=min(8, len(docs)), use_tfidf=True
        )
        if not hits:
            raise RuntimeError("retriever unavailable")
        ranked.append([int(r["doc_index"]) for r in hits if r["combined_score"] > 0])
        took.append(round((time.perf_counter() - t) * 1000, 3))
    retriever.clear_cache(key)
    memory.delete(ids)
    memory.dump(str(work))
    check = NaiveTextMemory(cfg)
    check.load(str(work))
    if check.get_all() or json.loads((work / cfg.memory_filename).read_text()) != []:
        raise RuntimeError("memory purge failed")
    (work / "response.json").write_text(
        json.dumps(
            {
                "version": __version__,
                "verified": PIN,
                "ranks": ranked,
                "readback": len(rows),
                "after_purge": 0,
                "search_ms": took,
            }
        )
    )


if __name__ == "__main__":
    os.umask(0o077)
    run(Path(sys.argv[1]).resolve(), sys.argv[2], Path.cwd())

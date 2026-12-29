"""Run only as an isolated child. No customer records, corpora, defaults or credentials."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from time import perf_counter


def run(source, deps, port, name, structured):
    root = Path(__file__).resolve().parents[2]
    sys.path[:0] = [
        str(root / "scripts/acceptance"),
        str(Path(__file__).resolve().parent),
    ]
    from evolution_cases import (
        PHASES,
        SCOPE,
        START,
        TOPICS,
        ids_for_day,
        projection,
        stream,
        visible,
    )
    from v4_memos import PIN, block, verify

    def sandbox(event, args):
        if port:
            if event == "socket.connect" and args[1] == ("127.0.0.1", port):
                return
            if event == "socket.getaddrinfo" and args[:2] == ("127.0.0.1", port):
                return
        block(event, args)

    sys.addaudithook(sandbox)
    verify(source)
    if deps:
        sys.path.insert(0, deps)
    sys.path.insert(0, str(source))
    import jieba
    from memos import __version__
    from memos.configs.memory import NaiveTextMemoryConfig
    from memos.memories.textual.naive import NaiveTextMemory
    from memos.memories.textual.tree_text_memory.retrieve.bm25_util import EnhancedBM25

    def check(*classes):
        if __version__ != "2.0.36" or any(
            not Path(sys.modules[c.__module__].__file__)
            .resolve()
            .is_relative_to(source)
            for c in classes
        ):
            raise RuntimeError("unexpected source or version")

    check(NaiveTextMemory, EnhancedBM25)
    work = Path.cwd()
    jieba.dt.tmp_dir = str(work)
    jieba.dt.cache_file = "tokens.cache"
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
    counts = {"add": 0, "update": 0, "delete": 0, "reload": 0, "scope_checks": 0}
    retriever = EnhancedBM25()
    store = NaiveTextMemory(cfg)
    report = {
        "version": __version__,
        "pin": PIN,
        "operations": counts,
        "probes": {},
        "snapshots": {},
    }
    # Local fence precedes the projection. Only anonymous identifiers and synthetic labels enter MemOS.
    target = dict(SCOPE, project="unseen-project", transfer=True)
    events = list(stream())
    report["bm25_controls"] = {
        "exact_first": 0,
        "topic_first": 0,
        "n": 0,
        "positive_paraphrase": 0,
    }
    vector_file = work / "vectors.json"
    if vector_file.exists():
        from memos.memories.textual.item import (
            PreferenceTextualMemoryMetadata,
            TextualMemoryItem,
        )
        from memos.reranker.cosine_local import CosineLocalReranker

        check(CosineLocalReranker)
        vectors = json.loads(vector_file.read_text())
        vector_file.unlink()
        reranker = CosineLocalReranker()
    else:
        vectors = {}
    mapping = {}
    for day in PHASES:
        group = [r for r in events if r["at"] == START + day * 86400]
        authorised = visible(group, target)
        counts["scope_checks"] += len(group) - len(authorised)
        for r in authorised:
            if r["withdraw"]:
                store.delete([mapping.pop(r["supersedes"])])
                counts["delete"] += 1
            elif r["supersedes"]:
                mapping[r["id"]] = mapping.pop(r["supersedes"])
                store.update(
                    mapping[r["id"]], {"memory": projection(r), "metadata": {}}
                )
                counts["update"] += 1
            else:
                mapping[r["id"]] = r["id"]
                store.add([{"id": r["id"], "memory": projection(r), "metadata": {}}])
                counts["add"] += 1
        store.dump(str(work))
        store = NaiveTextMemory(cfg)
        store.load(str(work))
        counts["reload"] += 1
        rows = {m.id: m.memory for m in store.get_all()}
        truth = ids_for_day(day)
        # NaiveTextMemory.update preserves the prior UUID. The app owns the event-to-slot map.
        if set(mapping) != set(truth.values()) or rows != {
            mapping[r["id"]]: projection(r) for r in events if r["id"] in mapping
        }:
            raise RuntimeError("inconsistent replay")
        keys = list(truth.values())
        docs = [rows[mapping[k]] for k in keys]
        queries = [q for t in TOPICS if t.cue in truth for q in t.prompts]
        start = perf_counter()
        ranked = []
        for q in queries:
            hits = retriever._search_docs(
                q, docs, corpus_name=str(day), top_k=min(8, len(docs)), use_tfidf=True
            )
            if not hits:
                raise RuntimeError("MemOS lexical ranker unavailable")
            report["bm25_controls"]["positive_paraphrase"] += int(
                any(h["combined_score"] > 0 for h in hits)
            )
            ranked.append(
                [keys[h["doc_index"]] for h in hits if h["combined_score"] > 0]
            )
        report["snapshots"][str(day)] = {
            "ids": keys,
            "bm25": ranked,
            "search_ms": round((perf_counter() - start) * 1000, 2),
        }
        # Positive controls are reported separately from held-out paraphrases.
        for idx, (cue, doc) in enumerate(zip(truth, docs, strict=True)):
            report["bm25_controls"]["n"] += 1
            for k, question in (
                ("exact_first", doc),
                ("topic_first", cue + "页如何设计"),
            ):
                controls = retriever._search_docs(
                    question, docs, corpus_name=str(day), top_k=1, use_tfidf=True
                )
                report["bm25_controls"][k] += int(
                    controls[0]["doc_index"] == idx
                    and controls[0]["combined_score"] > 0
                )
        if vectors:
            candidates = {
                key: TextualMemoryItem(
                    id=key,
                    memory=doc,
                    metadata=PreferenceTextualMemoryMetadata(embedding=vectors[doc]),
                )
                for key, doc in zip(keys, docs, strict=True)
            }
            for method, pools in (
                ("cosine", [keys] * len(queries)),
                ("bm25_cosine", ranked),
            ):
                results = []
                for q, pool in zip(queries, pools, strict=True):
                    pairs = reranker.rerank(
                        q, [candidates[k] for k in pool], 8, query_embedding=vectors[q]
                    )
                    if any(value in (0.0, 0.5) for _, value in pairs):
                        raise RuntimeError("missing embeddings")
                    results.append([r.id for r, value in pairs if value > 0])
                report["snapshots"][str(day)][method] = results
        retriever.clear_cache(str(day))
    store.delete([m.id for m in store.get_all()])
    store.dump(str(work))
    store = NaiveTextMemory(cfg)
    store.load(str(work))
    if store.get_all() or json.loads((work / cfg.memory_filename).read_text()) != []:
        raise RuntimeError("failed purge")
    report["purged"] = True
    if port:
        from memos.memories.textual.prefer_text_memory.adder import NaiveAdder
        from memos.memories.textual.prefer_text_memory.extractor import NaiveExtractor

        check(NaiveExtractor, NaiveAdder)
        report["probes"] = probes(port, name, NaiveExtractor, NaiveAdder, structured)
    (work / "metrics.json").write_text(json.dumps(report, ensure_ascii=False))


def schema_for(kind):
    """Constrain transport fields only. Never inject expected labels or the target ID."""
    text = {"type": "string"}
    if kind == "extract":
        fields = {"explicit_preference": text, "context_summary": text, "topic": text}
    else:
        fields = {
            "type": {"enum": ["UPDATE", "ADD", "DELETE"]},
            "target_id": {"type": ["string", "null"]},
            "new_preference": text,
            "new_context_summary": text,
        }
    rows = {
        "type": "array",
        "items": {
            "type": "object",
            "properties": fields,
            "required": list(fields),
            "additionalProperties": False,
        },
    }
    if kind == "extract":
        return rows
    return {
        "type": "object",
        "properties": {"trace": rows},
        "required": ["trace"],
        "additionalProperties": False,
    }


def probes(port, name, extractor, adder, structured):
    """Evaluate native model judgements independently from deterministic app operations."""
    from evolution_cases import TOPICS
    from evolution_runtime import request

    class Provider:
        def __init__(self):
            self.calls = 0

        def generate(self, messages):
            response = request(
                port,
                "/api/chat",
                {
                    "model": name,
                    "messages": messages,
                    "think": False,
                    "format": schema_for(self.kind) if structured else "json",
                    "stream": False,
                    "options": {
                        "temperature": 0,
                        "seed": 42,
                        "num_predict": 384,
                        "num_ctx": 4096,
                    },
                },
            )
            self.calls += 1
            return response["message"]["content"]

    service = Provider()

    # These fixtures are already segmented. Run the unmodified single-turn method
    # without constructing MemOS's unrelated document splitter (chonkie/GPT-2).
    class SingleTurn:
        llm_provider = service
        extract_explicit_preference = extractor.extract_explicit_preference

    reader, writer = SingleTurn(), adder(llm_provider=service)
    extraction, updates = [], []
    started = perf_counter()
    for i in (0, 3, 6, 7, 8, 11):
        topic = TOPICS[i]
        preference = (
            f"今后给我做{topic.cue}页，我明确偏好用{topic.second}，因为{topic.issue}。"
        )
        service.kind = "extract"
        result = reader.extract_explicit_preference("用户：" + preference)
        extracted = [
            r["preference"]
            for r in result or []
            if isinstance(r, dict) and isinstance(r.get("preference"), str)
        ]
        extraction.append(
            {
                "cue": topic.cue,
                "parsed": isinstance(result, list),
                "retained_tag": any(topic.second in r for r in extracted),
            }
        )
        for related in (True, False):
            prior = topic if related else TOPICS[(i + 5) % len(TOPICS)]
            old = {
                "id": "old",
                "context_summary": prior.issue,
                "preference": f"{prior.cue}页我偏好用{prior.first}。",
            }
            new = {
                "id": "new",
                "context_summary": topic.issue,
                "preference": preference,
            }
            service.kind = "trace"
            out = writer._judge_update_or_add_trace_op(
                json.dumps([new], ensure_ascii=False),
                json.dumps([old], ensure_ascii=False),
            )
            trace = out.get("trace") if isinstance(out, dict) else None
            one = (
                trace[0]
                if isinstance(trace, list)
                and len(trace) == 1
                and isinstance(trace[0], dict)
                else {}
            )
            expected = "UPDATE" if related else "ADD"
            op = (
                one.get("type")
                if one.get("type") in ("UPDATE", "ADD", "DELETE")
                else "invalid"
            )
            correct_target = one.get("target_id") == ("old" if related else None)
            retained = topic.second in str(one.get("new_preference") or "")
            updates.append(
                {
                    "cue": topic.cue,
                    "expected": expected,
                    "actual": op,
                    "correct_target": correct_target,
                    "retained_tag": retained,
                    "matched": op == expected and correct_target and retained,
                }
            )
    service.kind = "extract"
    negative = reader.extract_explicit_preference(
        "用户：请解释这页。\n助手：我喜欢把所有技术图画成时序图。"
    )
    if service.calls != 19:
        raise RuntimeError("missing inference calls")
    return {
        "response_format": "schema" if structured else "json",
        "reader": "NaiveExtractor.extract_explicit_preference (pre-segmented)",
        "writer": "NaiveAdder._judge_update_or_add_trace_op",
        "model": "qwen3.5:0.8b",
        "calls": service.calls,
        "seconds": round(perf_counter() - started, 2),
        "extraction": extraction,
        "assistant_control_parsed": isinstance(negative, list),
        "assistant_only_suppressed": negative == [],
        "operations": updates,
    }


if __name__ == "__main__":
    run(
        Path(sys.argv[1]).resolve(),
        sys.argv[2],
        int(sys.argv[3]),
        sys.argv[4],
        sys.argv[5] == "1",
    )

"""Exercise the actual MemOS product models and textual memory locally, with synthetic records."""

import argparse
import hashlib
from importlib.metadata import version
import json
import os
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
from uuid import UUID

ROOT = Path(__file__).resolve().parents[1]
PIN = "64388b50e2a15528bcdf032e65a1ac792bcf63ee"
CUBE = "offline-contract-cube"
CREDENTIAL = "isolated-client-placeholder"
CONTENT = "synthetic tender permits require an approved scope"
REMOTE_ID = "00000000-0000-4000-8000-000000000004"
SOURCE_FILES = [
    "api/product_models.py",
    "api/routers/server_router.py",
    "api/handlers/component_init.py",
    "api/handlers/memory_handler.py",
    "multi_mem_cube/single_cube.py",
    "memories/textual/naive.py",
]


def tree_hash(source):
    base = source / "src/memos"
    content = hashlib.sha256()
    for entry in sorted(
        base.rglob("*.py"), key=lambda f: f.relative_to(base).as_posix()
    ):
        content.update(
            entry.relative_to(base).as_posix().encode()
            + b"\0"
            + hashlib.sha256(entry.read_bytes()).digest()
        )
    return content.hexdigest()


def review(source, directory):
    from pydantic import ValidationError
    from app.schemas.commercial_memory import MemoryScope
    from app.services.commercial_memory import MemOSCoreProvider, MemoryBoundaryError
    from memos.api import product_models as pm
    from memos.api.handlers.memory_handler import handle_delete_memories
    from memos.configs.memory import NaiveTextMemoryConfig
    from memos.memories.textual.naive import NaiveTextMemory

    assert Path(pm.__file__).resolve().is_relative_to(source)
    assert (
        Path(sys.modules[NaiveTextMemory.__module__].__file__)
        .resolve()
        .is_relative_to(source)
    )
    scope = MemoryScope(
        space_id=UUID(int=1), actor_id=UUID(int=2), project_id=UUID(int=3)
    )
    record = SimpleNamespace(
        id=UUID(int=4),
        content=CONTENT,
        content_digest=hashlib.sha256(CONTENT.encode()).hexdigest(),
    )
    config = NaiveTextMemoryConfig.model_validate(
        {
            "extractor_llm": {
                "backend": "openai",
                "config": {
                    "model_name_or_path": "unused",
                    "api_base": "http://127.0.0.1:1/v1",
                    "api_key": CREDENTIAL,
                },
            }
        }
    )
    memory = NaiveTextMemory(config)
    calls = []

    def transport(method, path, body):
        assert method == "POST"
        if path == "/product/add":
            request = pm.APIADDRequest.model_validate(body)
            assert request.async_mode == "sync" and request.writable_cube_ids == [CUBE]
            assert (
                request.chat_history == [] and request.messages[0]["content"] == CONTENT
            )
            assert request.info["antifomo_operation_key"] == "synthetic-add"
            memory.add(
                [
                    {
                        "id": REMOTE_ID,
                        "memory": request.messages[0]["content"],
                        "metadata": {},
                    }
                ]
            )
            saved = memory.get(REMOTE_ID)
            # These envelopes are fixtures. The persistence and search calls really run upstream.
            response = pm.MemoryResponse(
                message="Synthetic synchronous response",
                data=[{"cube_id": CUBE, "memory_id": saved.id, "memory": saved.memory}],
            )
        elif path == "/product/search":
            request = pm.APISearchRequest.model_validate(body)
            assert request.readable_cube_ids == [CUBE] and request.top_k == 1
            items = memory.search(request.query, request.top_k)
            response = pm.SearchResponse(
                message="Synthetic search response",
                data={
                    "text_mem": [
                        {
                            "cube_id": CUBE,
                            "memories": [
                                item.model_dump(mode="json") for item in items
                            ],
                        }
                    ]
                },
            )
        elif path == "/product/delete_memory":
            request = pm.DeleteMemoryRequest.model_validate(body)
            assert request.writable_cube_ids == [CUBE] and request.memory_ids == [
                REMOTE_ID
            ]
            assert set(body) == {"writable_cube_ids", "memory_ids"}
            # The deployed tree store calls this method delete_by_memory_ids. Adapt that method name
            # to the upstream standalone text store, while executing the real product handler.
            response = handle_delete_memories(
                request,
                SimpleNamespace(
                    text_mem=SimpleNamespace(delete_by_memory_ids=memory.delete)
                ),
            )
        else:
            raise AssertionError(path)
        assert all(field in type(request).model_fields for field in body)
        calls.append(
            {
                "method": method,
                "path": path,
                "request_fields": sorted(body),
                "request_model": type(request).__name__,
                "response_model": type(response).__name__,
            }
        )
        return response.model_dump(mode="json")

    provider = MemOSCoreProvider(
        transport=transport,
        binding_key="synthetic",
        space_id=scope.space_id,
        project_id=scope.project_id,
        cube_id=CUBE,
        remote_user_id="offline-service-identity",
    )
    saved = provider.add(record, scope, "synthetic-add")
    assert saved == [REMOTE_ID]
    assert provider.search_ids(scope, "tender permits", 1) == saved
    memory.dump(directory)
    memory = NaiveTextMemory(config)
    memory.load(directory)
    assert provider.search_ids(scope, "tender permits", 1) == saved
    assert provider.delete(scope, saved, "synthetic-delete")
    assert provider.search_ids(scope, "tender permits", 1) == []
    memory.dump(directory)
    memory = NaiveTextMemory(config)
    memory.load(directory)
    assert memory.get_all() == []
    rejected = []
    for model, payload in [
        (pm.APIADDRequest, {"user_id": "u", "async_mode": "unsupported"}),
        (pm.APISearchRequest, {"user_id": "u", "query": "synthetic", "top_k": 0}),
        (pm.DeleteMemoryRequest, {"session_id": "a", "conversation_id": "b"}),
    ]:
        try:
            model.model_validate(payload)
        except ValidationError:
            rejected.append(model.__name__)
        else:
            raise AssertionError(model)
    n = len(calls)
    try:
        provider.search_ids(
            scope.model_copy(update={"project_id": UUID(int=5)}), "synthetic", 1
        )
    except MemoryBoundaryError:
        assert len(calls) == n
    else:
        raise AssertionError("Scope mismatch was accepted")

    def probe_router():
        try:
            import memos.api.routers.server_router
        except ValidationError as exc:
            return {
                "started": False,
                "error_type": type(exc).__name__,
                "model": exc.title,
                "invalid_fields": [
                    list(e["loc"]) for e in exc.errors(include_input=False)
                ],
            }
        except Exception as exc:
            return {
                "started": False,
                "error_type": type(exc).__name__,
                "message": str(exc)[:160],
            }
        return {"started": False, "router_imported": True, "http_tested": False}

    full = {"clean_env": probe_router()}
    os.environ.update(
        MEMRADER_MODEL="local-reader", MEMRADER_API_BASE="http://127.0.0.1:1/v1"
    )
    full["local_reader_configured"] = probe_router()
    return {
        "upstream_commit": PIN,
        "upstream_python_tree_sha256": tree_hash(source),
        "upstream_python_version": sys.modules["memos"].__version__,
        "upstream_files_sha256": {
            f: hashlib.sha256((source / "src/memos" / f).read_bytes()).hexdigest()
            for f in SOURCE_FILES
        },
        "dependencies": {
            p: version(p)
            for p in [
                "pydantic",
                "concurrent-log-handler",
                "portalocker",
                "prometheus-client",
                "ollama",
            ]
        },
        "input": "synthetic",
        "transport": "in-process fixture envelopes, no HTTP",
        "engine": "unmodified upstream NaiveTextMemory, explicit text insertion, lexical search, dump and reload",
        "calls": calls,
        "rejected_invalid_request_models": rejected,
        "mismatched_project_blocked_before_transport": True,
        "same_id_after_reopen": True,
        "absent_after_delete_and_reopen": True,
        "llm_extraction_calls": 0,
        "full_product": full,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    upstream = args.source.resolve()
    if (
        tree_hash(upstream)
        != "e382856f47d4178eaf184c44766b5132d877758042e27334a850f6274e4d2bc5"
    ):
        raise ValueError("The MemOS Python sources differ from the pinned archive")
    output = args.output.resolve()
    sys.path[:0] = [str(ROOT / "backend"), str(upstream / "src")]
    attempts = []

    def deny_network(event, args):
        if event in {"socket.connect", "socket.getaddrinfo"}:
            attempts.append(event)
            raise RuntimeError("Network disabled for the offline contract review")

    sys.addaudithook(deny_network)
    with tempfile.TemporaryDirectory(prefix="antifomo-memos-offline-") as folder:
        old_cwd = Path.cwd()
        os.chdir(folder)
        os.environ.update(
            MEMOS_BASE_PATH=folder,
            PYTHON_DOTENV_DISABLED="1",
            HF_HUB_OFFLINE="1",
            DATABASE_URL="sqlite://",
            WECHAT_AGENT_AUTO_START="false",
        )
        try:
            report = review(upstream, folder)
        finally:
            os.chdir(old_cwd)
    report["network_attempts_blocked"] = attempts
    report["network_requests_completed"] = 0
    with output.open("x") as file:
        json.dump(report, file, ensure_ascii=False, indent=2)
        file.write("\n")
    print(output)

"""Validate Anti-FOMO's actual requests against the pinned MemOS product models, offline."""

import argparse
import ast
import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile
import traceback
from types import ModuleType, SimpleNamespace
from uuid import UUID
from importlib.metadata import version

ROOT = Path(__file__).resolve().parents[1]
PIN = "3a16e5fe3048a209f722806f4123fa2e533588fd"
CUBE = "synthetic-contract-cube"
REMOTE_ID = "00000000-0000-4000-8000-000000000004"


def routes_from_source(router_file):
    module = ast.parse(router_file.read_text())
    routes = {}
    for node in module.body:
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        for deco in node.decorator_list:
            if (not isinstance(deco, ast.Call) or not isinstance(deco.func, ast.Attribute)
                    or deco.func.attr != "post" or not deco.args):
                continue
            suffix = ast.literal_eval(deco.args[0])
            if suffix in {"/search", "/add", "/delete_memory"}:
                response = next(kw.value.id for kw in deco.keywords if kw.arg == "response_model")
                routes["/product" + suffix] = (node.args.args[0].annotation.id, response)
    return routes


def check(source):
    from pydantic import ValidationError
    from app.schemas.commercial_memory import MemoryScope
    from app.services.commercial_memory import MemOSCoreProvider, MemoryBoundaryError

    # Skip only the root package initializer, which eagerly imports the entire scheduler and MOS.
    # All request/response classes, validators and their memos.* dependencies come from the pin.
    package = ModuleType("memos")
    package.__package__ = "memos"
    package.__path__ = [str(source / "src/memos")]
    sys.modules["memos"] = package
    from memos.api import product_models as pm

    router_file = source / "src/memos/api/routers/server_router.py"
    assert 'APIRouter(prefix="/product"' in router_file.read_text()
    routes = routes_from_source(router_file)
    assert len(routes) == 3
    assert Path(pm.__file__).resolve() == source / "src/memos/api/product_models.py"
    scope = MemoryScope(space_id=UUID(int=1), actor_id=UUID(int=2), project_id=UUID(int=3))
    content = "合成售前技能，演示前复核技术偏离条款。"
    record = SimpleNamespace(id=UUID(int=4), content=content,
                             content_digest=hashlib.sha256(content.encode()).hexdigest())
    calls = []
    payloads = {}

    def transport(method, path, body):
        assert method == "POST"
        req_name, resp_name = routes[path]
        req_type, resp_type = getattr(pm, req_name), getattr(pm, resp_name)
        parsed = req_type.model_validate(body)
        assert set(body) <= set(req_type.model_fields)
        values = parsed.model_dump(mode="json", include=set(body))
        assert values == body
        if path == "/product/add":
            assert parsed.writable_cube_ids == [CUBE] and parsed.async_mode == "sync"
            assert parsed.messages[0]["content"] == content
            assert parsed.info["antifomo_operation_key"] == "offline-add"
            data = [{"cube_id": CUBE, "memory_id": REMOTE_ID}]
        elif path == "/product/search":
            assert parsed.readable_cube_ids == [CUBE] and parsed.top_k == 1
            data = {"text_mem": [{"cube_id": CUBE, "memories": [{"id": REMOTE_ID}]}]}
        else:
            assert parsed.writable_cube_ids == [CUBE] and parsed.memory_ids == [REMOTE_ID]
            assert set(body) == {"writable_cube_ids", "memory_ids"}
            data = {"status": "success"}
        payloads[path] = dict(body)
        calls.append({"method": method, "path": path, "request_model": req_name,
                      "accepted_fields": sorted(body), "response_fixture_model": resp_name})
        return resp_type(message="Synthetic envelope", data=data).model_dump(mode="json")

    provider = MemOSCoreProvider(transport=transport, binding_key="synthetic",
                                 space_id=scope.space_id, project_id=scope.project_id,
                                 cube_id=CUBE, remote_user_id="synthetic-user")
    assert provider.add(record, scope, "offline-add") == [REMOTE_ID]
    assert provider.search_ids(scope, "技术偏离", 1) == [REMOTE_ID]
    assert provider.delete(scope, [REMOTE_ID], "offline-delete")
    negatives = []
    for path, fields in [
        ("/product/add", {"async_mode": "unsupported"}),
        ("/product/search", {"top_k": 0}),
        ("/product/delete_memory", {"session_id": "a", "conversation_id": "b"}),
    ]:
        model = getattr(pm, routes[path][0])
        try:
            model.model_validate(payloads[path] | fields)
        except ValidationError as exc:
            negatives.append({"path": path, "changed_fields": sorted(fields),
                              "errors": [error["type"] for error in exc.errors(include_input=False)]})
        else:
            raise AssertionError(f"Invalid control passed {path}")
    try:
        provider.search_ids(scope.model_copy(update={"project_id": UUID(int=5)}), "跨项目", 1)
    except MemoryBoundaryError:
        assert len(calls) == 3
    else:
        raise AssertionError("Cross-project request reached the transport")
    return {"source": "MemTensor/MemOS", "commit": PIN, "version": "2.0.36",
            "source_artifacts_sha256": {
                str(f.relative_to(source)): hashlib.sha256(f.read_bytes()).hexdigest()
                for f in [Path(pm.__file__), router_file]},
            "input": "synthetic-only", "pydantic": version("pydantic"),
            "python": sys.version.split()[0], "accepted_requests": calls,
            "negative_controls_rejected": negatives, "cross_project_blocked_before_transport": True,
            "transport": "in-process callback, synthetic responses validated by upstream models",
            "router_evidence": "static AST, POST path and model declarations only",
            "import_mode": "unmodified upstream modules; skipped memos package root eager engine initialization",
            "http_requests": 0, "server_started": False, "persistence_or_physical_delete_tested": False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--upstream", required=True, type=Path, help="MemTensor/MemOS git checkout containing the pinned commit")
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    output = args.output.resolve()
    tree = subprocess.check_output(["git", "-C", str(args.upstream), "archive", PIN, "src/memos"])
    with tempfile.TemporaryDirectory(prefix="antifomo-schema-probe-") as scratch:
        path = Path(scratch).resolve()
        with tarfile.open(fileobj=io.BytesIO(tree)) as archive:
            for member in archive:
                if not member.isfile():
                    continue
                target = (path / member.name).resolve()
                if not target.is_relative_to(path / "src/memos"):
                    raise ValueError(member.name)
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(archive.extractfile(member).read())
        os.chdir(path)
        sys.path.insert(0, str(ROOT / "backend"))
        os.environ.update(MEMOS_BASE_PATH=scratch, PYTHON_DOTENV_DISABLED="1", HF_HUB_OFFLINE="1",
                          DATABASE_URL="sqlite://", WECHAT_AGENT_AUTO_START="false")
        attempts = []

        def deny_network(event, args):
            if event in {"socket.getaddrinfo", "socket.connect", "socket.bind"}:
                origin = traceback.extract_stack(limit=5)[-3:-1]
                attempts.append({"blocked_event": event, "caller": [f"{Path(frame.filename).name}:{frame.name}" for frame in origin]})
                raise RuntimeError("Network unavailable in this schema probe")

        sys.addaudithook(deny_network)
        report = check(path)
        report["network_attempts"] = attempts
        output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    print(output)


if __name__ == "__main__":
    main()

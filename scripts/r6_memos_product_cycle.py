"""Verify a new synthetic record on a dedicated, anonymous loopback MemOS/Neo4j/Qdrant stack."""

import argparse
from dataclasses import replace
import hashlib
import json
import os
from pathlib import Path
import secrets
import sys
import time
from types import SimpleNamespace
from uuid import uuid4

import requests


def run(args):
    from app.schemas.commercial_memory import MemoryScope
    from app.services.commercial_memory_transport import (
        MemoryBindingSettings,
        provider_from_settings,
    )

    session = requests.Session()
    session.trust_env = False

    def url(port, path):
        if not 1 <= port <= 65535:
            raise ValueError("A dedicated loopback port is required")
        return f"http://127.0.0.1:{port}" + path

    def request(port, path, body=None):
        response = (
            session.get(url(port, path), timeout=10)
            if body is None
            else session.post(url(port, path), json=body, timeout=30)
        )
        response.raise_for_status()
        return response.json()

    scope = MemoryScope(space_id=uuid4(), project_id=uuid4(), actor_id=uuid4())
    cube = "offline-" + str(uuid4())
    marker = "LANTERN-" + uuid4().hex[:8].upper()
    subject = "synthetic-contract-review"
    content = f"Synthetic procurement: the Lantern supplier needs a delivery signoff witness. Its acceptance evidence code is {marker}."
    record = SimpleNamespace(
        id=uuid4(),
        content=content,
        content_digest=hashlib.sha256(content.encode()).hexdigest(),
    )
    settings = MemoryBindingSettings(
        provider="memos",
        binding_key="isolated-memos-review",
        space_id=scope.space_id,
        project_id=scope.project_id,
        enabled=True,
        base_url=url(args.product_port, ""),
        token=secrets.token_urlsafe(32),
        allow_anonymous_loopback=False,
        remote_user_id=subject,
        cube_id=cube,
        timeout_seconds=60,
        memos_add_mode=getattr(args, "add_mode", None),
        memos_search_mode=getattr(args, "search_mode", None),
        processing_authorized=True,
    )
    actual = provider_from_settings(settings)
    report = {
        "scope": "fresh isolated synthetic cube",
        "cube": cube,
        "source_record_id": str(record.id),
        "marker": marker,
        "input": content,
        "binding_timeout_seconds": settings.timeout_seconds,
        "health": request(args.product_port, "/health"),
        "add_mode": settings.memos_add_mode,
        "search_mode": settings.memos_search_mode,
        "calls": [],
    }

    def trace(method, path, body):
        started = time.monotonic()
        value = actual.transport(method, path, body)
        projected = {
            "path": path,
            "code": value.get("code"),
            "wall_seconds": round(time.monotonic() - started, 3),
        }
        data = value.get("data")
        if isinstance(data, list):
            projected["records"] = [
                {
                    k: v
                    for k, v in i.items()
                    if k in ("memory", "memory_id", "cube_id", "memory_type")
                }
                for i in data
            ]
        elif isinstance(data, dict):
            if "status" in data:
                projected["status"] = data["status"]
            if "text_mem" in data:
                projected["text_mem"] = [
                    {
                        "cube": g.get("cube_id"),
                        "ids": [
                            i.get("id", i.get("memory_id"))
                            for i in g.get("memories", [])
                        ],
                    }
                    for g in data["text_mem"]
                ]
        report["calls"].append(projected)
        return value

    def storage(ids, expected_marker=marker):
        by_id = request(args.product_port, "/product/get_memory_by_ids", ids)
        rows = by_id.get("data", {}).get("memories", [])
        graph = request(
            args.neo4j_http_port,
            "/db/neo4j/tx/commit",
            {
                "statements": [
                    {
                        "statement": "MATCH (n:Memory) WHERE n.id IN $ids AND n.user_name = $cube RETURN n.id",
                        "parameters": {"cube": cube, "ids": ids},
                    }
                ]
            },
        )
        if graph["errors"]:
            raise RuntimeError(graph["errors"][0]["code"])
        graph_ids = [r["row"][0] for r in graph["results"][0]["data"]]
        vector = request(
            args.qdrant_port,
            "/collections/neo4j_vec_db/points",
            {"ids": ids, "with_payload": True, "with_vector": True},
        )["result"]
        points = []
        for point in vector:
            payload = point.get("payload") or {}
            text = payload.get("memory") or ""
            points.append(
                {
                    "id": point["id"],
                    "points_to_test_cube": payload.get("user_name") == cube,
                    "vector_dimensions": len(point.get("vector") or []),
                    "payload_text_length": len(text),
                    "payload_contains_test_marker": expected_marker.lower()
                    in text.lower(),
                    "payload_text_sha256": hashlib.sha256(text.encode()).hexdigest(),
                }
            )
        return {
            "product_get_memory_by_ids_count": len(rows),
            "neo4j_matching_ids": graph_ids,
            "qdrant_points": points,
        }

    def fast_fixture_write(method, path, body):
        # Used only to seed an isolated positive control without relying on stochastic fine extraction.
        return trace(
            method, path, {**body, "mode": "fast"} if path == "/product/add" else body
        )

    binding = replace(actual, transport=trace)
    try:
        ids = binding.add(record, scope, "synthetic-add-" + str(record.id))
        report["own_receipt_ids"] = ids
        report["before_delete"] = storage(ids)
        query = f"Lantern supplier delivery signoff witness acceptance evidence code {marker}"
        report["recall_before"] = binding.search_ids(scope, query, 5)
        # The negative control performs only an ordinary search in a second, empty synthetic cube.
        empty = replace(binding, cube_id="empty-" + str(uuid4()))
        report["empty_cube_recall"] = empty.search_ids(scope, query, 5)
        report["binding_delete_result"] = binding.delete(
            scope, ids, "synthetic-delete-" + str(record.id)
        )
        report["recall_after"] = binding.search_ids(scope, query, 5)
        report["after_delete"] = storage(ids)
        if args.prove_isolated_cleanup:
            residue = report["after_delete"]
            if (
                len(ids) != 1
                or residue["neo4j_matching_ids"]
                or len(residue["qdrant_points"]) != 1
            ):
                raise ValueError(
                    "Expected one graph-deleted synthetic point with residual vector"
                )
            (point,) = residue["qdrant_points"]
            if (
                point["id"] != ids[0]
                or not point["points_to_test_cube"]
                or not point["payload_contains_test_marker"]
            ):
                raise ValueError(
                    "Residual point does not match this run's generated subject, cube and marker"
                )
            valid = "ORCHID-" + uuid4().hex[:8].upper()
            control_text = f"Synthetic procurement control: the Orchid customer needs a signed training checklist. Its reference is {valid}."
            control = SimpleNamespace(
                id=uuid4(),
                content=control_text,
                content_digest=hashlib.sha256(control_text.encode()).hexdigest(),
            )
            control_ids = replace(binding, transport=fast_fixture_write).add(
                control, scope, "synthetic-control-" + str(control.id)
            )
            if len(control_ids) != 1 or set(ids) & set(control_ids):
                raise ValueError(
                    "Expected one distinct positive control in the same cube"
                )
            control_query = (
                f"Orchid customer signed training checklist reference {valid}"
            )
            proof = {
                "control_receipt_ids": control_ids,
                "control_before": storage(control_ids, valid),
                "control_recall_before": binding.search_ids(scope, control_query, 5),
            }
            report["isolated_operator_cleanup"] = proof
            control_points = proof["control_before"]["qdrant_points"]
            if not (
                proof["control_before"]["neo4j_matching_ids"] == control_ids
                and len(control_points) == 1
                and control_points[0]["id"] == control_ids[0]
                and control_points[0]["points_to_test_cube"]
                and set(control_ids) <= set(proof["control_recall_before"])
            ):
                raise ValueError(
                    "Positive control must be present and searchable before the isolated cleanup"
                )
            # This separate operator path only accepts the ID generated by add above, in this process.
            # Both the ID and the freshly generated cube must match for the database to remove the point.
            proof["qdrant_operation"] = request(
                args.qdrant_port,
                "/collections/neo4j_vec_db/points/delete?wait=true",
                {
                    "filter": {
                        "must": [
                            {"has_id": [ids[0]]},
                            {"key": "user_name", "match": {"value": cube}},
                        ]
                    }
                },
            )["result"]
            proof["target_after"] = storage(ids)
            proof["target_recall_after"] = binding.search_ids(scope, query, 5)
            proof["control_after"] = storage(control_ids, valid)
            proof["control_recall_after"] = binding.search_ids(scope, control_query, 5)
            proof["verified"] = (
                proof["qdrant_operation"]["status"] == "completed"
                and not proof["target_after"]["neo4j_matching_ids"]
                and not proof["target_after"]["qdrant_points"]
                and not set(ids) & set(proof["target_recall_after"])
                and proof["control_after"] == proof["control_before"]
                and set(control_ids) <= set(proof["control_recall_after"])
            )
            if not proof["verified"]:
                raise ValueError(
                    "Store or search proof did not match the expected result"
                )
    except Exception as exc:
        report["error_type"] = type(exc).__name__
        report["error"] = str(exc)[:200]
    with args.output.open("x") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
        f.write("\n")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ["product", "neo4j-http", "qdrant"]:
        parser.add_argument("--" + name + "-port", required=True, type=int)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--add-mode", choices=["fast", "fine"])
    parser.add_argument("--search-mode", choices=["fast", "fine", "mixture"])
    parser.add_argument(
        "--prove-isolated-cleanup",
        action="store_true",
        help="Remove this run's own verified residual point on the dedicated test stack, with a positive control",
    )
    options = parser.parse_args()
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
    os.environ.update(DATABASE_URL="sqlite://", WECHAT_AGENT_AUTO_START="false")
    result = run(options)
    print(options.output)
    if "error" in result:
        raise SystemExit(2)

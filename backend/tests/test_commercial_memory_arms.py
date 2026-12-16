"""Rehearse selection, bounded provider protocols and failure modes without network calls."""

from datetime import UTC, datetime, timedelta
import json
import os
from pathlib import Path
from time import perf_counter

from app.services.commercial_memory import MemmyProvider, MemOSCoreProvider
from test_commercial_memory import approved, candidate, context


class IsolatedMemoryTransport:
    """Tracks actual approval/add/search/delete requests; the search double is deliberately broad."""

    def __init__(self, name):
        self.name = name
        self.ids = []
        self.adds = self.searches = self.deletes = 0

    def __call__(self, method, path, data):
        if path.endswith("/add"):
            self.adds += 1
            remote = f"{self.name}-{self.adds}"
            self.ids.append(remote)
            if self.name == "memmy":
                return {"id": remote, "status": "activated"}
            return {"code": 200, "data": [{"memory_id": remote, "cube_id": "replay-cube"}]}
        if path.endswith("/search"):
            self.searches += 1
            # Include an unregistered ID so response sanitation is exercised in every provider arm.
            ids = [*self.ids, "unknown-external-row"]
            if self.name == "memmy":
                return {"debug": {"sourceMemoryIds": ids}, "injectedContext": "untrusted external sentence"}
            return {
                "code": 200,
                "data": {
                    "text_mem": [
                        {
                            "cube_id": "replay-cube",
                            "memories": [{"id": i, "memory": "unused provider text"} for i in ids],
                        }
                    ]
                },
            }
        if self.name == "memmy":
            assert method == "DELETE"
            ident = path.rsplit("/", 1)[-1]
            self.ids.remove(ident)
            self.deletes += 1
            return {"ok": True, "id": ident, "status": "deleted"}
        assert path == "/product/delete_memory" and data["writable_cube_ids"] == ["replay-cube"]
        for ident in data["memory_ids"]:
            self.ids.remove(ident)
        self.deletes += 1
        return {"code": 200, "data": {"status": "success"}}


def test_four_arms_with_counterexamples_and_deletion(context, monkeypatch):
    db, service, scope, principal, _ = context
    legs = {name: IsolatedMemoryTransport(name) for name in ("memmy", "memos")}
    service.providers = {
        "memmy": MemmyProvider(
            transport=legs["memmy"],
            binding_key="test-person",
            space_id=scope.space_id,
            owner_user_id=principal.user_id,
            processing_authorized=True,
        ),
        "memos": MemOSCoreProvider(
            transport=legs["memos"],
            binding_key="test-team",
            space_id=scope.space_id,
            cube_id="replay-cube",
            remote_user_id="replay-subject",
        ),
    }
    rows = {}
    for label, provider, audience, message in [
        ("personal", "memmy", "personal", "销售会后续接：上次约定数据负责人带回样本，下一次先确认脱敏授权。"),
        ("team", "memos", "project", "售前验证：工业设备项目接口验收需要客户提供测试环境和质量阈值。"),
        ("expired", "memos", "project", "已过期条款：旧版免测接口证明，禁止用于本项目。"),
    ]:
        expiry = datetime.now(UTC) + timedelta(hours=1) if label == "expired" else None
        row = approved(
            context,
            candidate(key=label, destination=provider, audience=audience, content=message, expires_at=expiry),
        )
        rows[label] = row
        service.publish(db, scope=scope, principal=principal, memory_id=row.id)

    class AfterExpiry(datetime):
        @classmethod
        def now(cls, tz=None):
            return super().now(tz) + timedelta(hours=2)

    monkeypatch.setattr("app.services.commercial_memory.datetime", AfterExpiry)
    labels = {str(row.id): name for name, row in rows.items()}
    cases = [
        ("sales", "销售会后确认上次样本授权", {"personal"}),
        ("sa", "工业设备接口验收测试环境", {"team"}),
        ("both_roles", "样本授权与设备接口验收都要准备", {"personal", "team"}),
        ("out_of_scope", "另一行业是否已经取得合格资质证明？", set()),
        ("expired_condition", "旧版免测接口证明是否仍然可用？", set()),
    ]
    metrics = {}
    for arm, selected in [("none", set()), ("memmy", {"memmy"}), ("memos", {"memos"}), ("both", set(legs))]:
        calls_before = sum(v.searches for v in legs.values())
        results = []
        for role, query, eligible in cases:
            searches_before = sum(v.searches for v in legs.values())
            start = perf_counter()
            result = service.recall(
                db,
                scope=scope,
                principal=principal,
                query=query,
                limit=4,
                destinations={"local", *selected},
                use_providers=bool(selected),
            )
            if role in ("out_of_scope", "expired_condition"):
                # R16 routes requests to confirm qualification or a stale approval
                # to current evidence before an intentionally broad provider can rank.
                assert result.choice in ("clarify", "source_required") and not result.items
                assert sum(v.searches for v in legs.values()) == searches_before
            labels_found = {labels[str(r.id)] for r in result.items}
            assert "expired" not in labels_found
            assert all(r.content == rows[labels[str(r.id)]].content for r in result.items)
            results.append(
                {
                    "case": role,
                    "matched": len(labels_found & eligible),
                    "expected": len(eligible),
                    "irrelevant": len(labels_found - eligible),
                    "returned": len(labels_found),
                    "elapsed_ms": round((perf_counter() - start) * 1000, 1),
                }
            )
        metrics[arm] = {
            "cases": results,
            "provider_search_calls": sum(v.searches for v in legs.values()) - calls_before,
        }
    assert metrics["none"]["provider_search_calls"] == 0
    assert metrics["both"]["cases"][2]["matched"] == 2
    assert metrics["both"]["provider_search_calls"] > 0
    assert all(run["cases"][3]["irrelevant"] == 0 for run in metrics.values())
    for label, row in rows.items():
        service.revoke(db, scope=scope, principal=principal, memory_id=row.id, reason="end test")
        assert (
            service.delete_projection(db, scope=scope, principal=principal, memory_id=row.id).status == ("delete_unknown" if row.destination == "memos" else "deleted")
        )
    after = service.recall(db, scope=scope, principal=principal, query="样本", use_providers=True)
    assert not after.items
    assert not any(t.ids for t in legs.values())
    path = os.environ.get("R5_MEMORY_RECEIPT")
    if path:
        receipt = {
            "milestone": "2.16",
            "mode": "offline protocol doubles exercising actual Memmy/MemOS adapters and local SQL",
            "frozen_case_count": len(cases),
            "per_query_limit": 4,
            "model_calls": 0,
            "human_raters": 0,
            "scope": "No external data transfer, model output, provider retrieval quality, or end-user uplift measured.",
            "deletion": {
                "memmy": legs["memmy"].deletes,
                "memos": legs["memos"].deletes,
                "after_recall_count": len(after.items),
            },
            "runs": metrics,
            "selection": "Keep provider calls disabled by default; broad recall returned out-of-scope experience.",
        }
        Path(path).write_text(json.dumps(receipt, ensure_ascii=False, indent=2) + "\n")

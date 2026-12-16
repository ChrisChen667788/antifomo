"""Fail an isolated Product test double during four-role workbench requests."""
from __future__ import annotations

import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
import json
import os
from pathlib import Path
import secrets
from tempfile import TemporaryDirectory
from time import perf_counter
from zoneinfo import ZoneInfo

from r14_memory_load import (
    CUBE, FOREIGN_TEXT, ROLES, accounts, ok, pg_rehearsal, prepare, product_double,
    review_procedure, sessions, upgrade,
)


def exercise(folder, url):
    upgrade(url, "head")
    ids, logins = accounts(url)
    env = dict(os.environ, DATABASE_URL=str(url), COMMERCIAL_MEMORY_CONFIG_PATH="")
    with sessions(env, folder, logins) as initial:
        src, project, other_project, ref = prepare(initial, ids)
    root = "/api/commercial/spaces/" + ids["space"] + "/memories"
    scope = "?project_id=" + project
    cards = {}
    measurements = []
    with product_double() as (base, state):
        config = folder / "binding.json"
        config.write_text(json.dumps({"version": 1, "bindings": [{
            "provider": "memos", "binding_key": "r15-synthetic", "space_id": ids["space"],
            "project_id": project, "enabled": True, "base_url": base, "token": secrets.token_urlsafe(32),
            "cube_id": CUBE, "remote_user_id": "isolated-actor", "timeout_seconds": 1.5,
            "query_export_enabled": True, "record_export_enabled": True,
            "processing_authorized": True, "approved_source_refs": [ref],
        }]}))
        config.chmod(0o600)
        env["COMMERCIAL_MEMORY_CONFIG_PATH"] = str(config)
        with sessions(env, folder, logins) as call:
            for actor, (_, title, body) in ROLES.items():
                content = f"{title}：\n适用情形：{title}\n办理步骤：{body}"
                candidate = ok(call(actor, "POST", root + "/candidates" + scope, {
                    "audience": "project", "destination": "memos", "kind": "procedure",
                    "content": content, "idempotency_key": "r15-" + actor, "source_refs": [ref],
                }))
                target = root + "/" + candidate["id"]
                reviewer = "editor" if actor == "admin" else "admin"
                cards[actor] = review_procedure(call, actor, reviewer, target, candidate, scope)
                assert ok(call(reviewer, "POST", target + "/publish" + scope))["status"] == "written"

            def recall(actor, query, assisted=True, project_id=project):
                request = {"query": query, "limit": 1}
                if assisted:
                    request["use_providers"] = True
                response = call(actor, "POST", root + "/recall?project_id=" + project_id, request)
                assert FOREIGN_TEXT not in response.text
                return response

            def check(actor, mode):
                title = ROLES[actor][1]
                start = perf_counter()
                data = ok(recall(actor, title, mode != "default"))
                elapsed = round((perf_counter() - start) * 1000, 2)
                row, = data["items"]
                assert all(row[k] == cards[actor][k] for k in ("id", "content", "content_digest", "source_refs"))
                if mode == "default":
                    assert data["provider_status"] == {}
                elif mode in ("http503", "timeout"):
                    assert data["provider_status"]["memos"] == "unavailable_local_fallback"
                else:
                    assert data["provider_status"]["memos"] == "ranked_registered_ids_only"
                expected = "provider_ranked" if mode == "normal" else "local_lexical"
                assert row["retrieval_mode"] == expected
                return {"persona": ROLES[actor][0], "mode": mode, "selected": title,
                        "retrieval": expected, "provider": data["provider_status"].get("memos"), "ms": elapsed}

            feedback_checks = 0
            for mode in ("default", "http503", "timeout", "wrong_cube", "unregistered", "irrelevant_registered", "normal"):
                state["mode"] = mode
                before = len(state["calls"])
                actors = list(ROLES)
                if mode == "irrelevant_registered":
                    actors.remove("service")  # the double always returns service's own valid card
                with ThreadPoolExecutor(max_workers=4) as pool:
                    measurements.extend(pool.map(lambda actor: check(actor, mode), actors))
                assert len(state["calls"]) - before == (0 if mode == "default" else len(actors))
                if mode in ("http503", "timeout"):
                    for actor in actors:
                        target = root + "/" + cards[actor]["id"] + "/feedback" + scope
                        payload = {"outcome": "useful", "task_ref": f"synthetic-{mode}-{actor}"}
                        first = ok(call(actor, "POST", target, payload))
                        assert first["id"] == ok(call(actor, "POST", target, payload))["id"]
                        feedback_checks += 1

            before = len(state["calls"])
            assert recall("outside", "预算归口").status_code == 403
            assert ok(recall("editor", "预算归口", project_id=other_project))["items"] == []
            assert ok(recall("service", "本合同的银行账号"))["items"] == []
            assert len(state["calls"]) == before

            state["mode"] = "held"
            with ThreadPoolExecutor(max_workers=1) as pool:
                for change, actor in (("revoke", "editor"), ("narrow", "delivery")):
                    state["entered"].clear()
                    state["release"].clear()
                    future = pool.submit(recall, actor, ROLES[actor][1])
                    try:
                        assert state["entered"].wait(5)
                        if change == "revoke":
                            target = root + "/" + cards[actor]["id"] + "/revoke" + scope
                            ok(call("admin", "POST", target, {"reason": "演练途中撤回"}))
                        else:
                            ok(call("admin", "PATCH", "/api/intelligence/sources/" + src["id"], {
                                **src["config"], "entry_url": src["config"]["entry_url"] + "active/",
                                "path_prefixes": ["/active/"], "expected_revision": src["revision"],
                            }))
                    finally:
                        state["release"].set()
                    output = ok(future.result())
                    assert output["items"] == [] and output["provider_status"]["memos"] == "ranked_registered_ids_only"
            before = len(state["calls"])
            for actor, (_, title, _) in ROLES.items():
                assert ok(recall(actor, title))["items"] == []
            assert len(state["calls"]) == before
        return {
            "checked_at": datetime.now(ZoneInfo("Asia/Shanghai")).isoformat(timespec="seconds"),
            "scope": "Isolated PostgreSQL and authenticated workbench, synthetic actors, Product HTTP double. No real MemOS engine or end-to-end business acceptance.",
            "checks": measurements,
            "outage_matches": sum(m["mode"] in ("http503", "timeout") for m in measurements),
            "feedback_outage_idempotent_pairs": feedback_checks,
            "project_space_and_fact_denied_without_export": True,
            "mid_search_revoke_hidden": True, "mid_search_narrow_hidden": True,
            "calls_after_narrowing": len(state["calls"]) - before,
            "double_request_counts": dict(Counter(route for route, _ in state["calls"])),
        }


def main():
    if not __debug__:
        raise RuntimeError("Run without -O to enforce the acceptance checks.")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pg-bin", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    with TemporaryDirectory(prefix="af-r15-failure-", dir="/tmp") as tmp:
        folder = Path(tmp)
        result = pg_rehearsal(folder, args.pg_bin.resolve(), lambda url, _: exercise(folder, url))
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    print({key: value for key, value in result.items() if key != "checks"})


if __name__ == "__main__":
    main()

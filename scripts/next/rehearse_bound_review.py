"""Exercise an offline format switch, frozen writes and exact review recovery."""

import argparse
import json
import sqlite3
import sys
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from uuid import UUID

sys.path.insert(0, str(Path(__file__).resolve().parent))
from rehearse_reference_restore import (
    TABLES,
    backup,
    bind_copy,
    inspect,
    isolate,
    reconcile,
    require,
)


def trial(folder):
    source, url, bootstrap = isolate(folder)
    import pytest
    from app.core.config import get_settings
    from app.db.session import engine
    from app.services.commercial_bound_review import review_copy
    from app.services.commercial_identity import Principal
    from fastapi import HTTPException
    from pydantic import ValidationError
    from test_commercial_r12_bid import build_workflow
    from test_commercial_reference_inventory import request
    from test_r5_commercial_journey import migrated_team
    from test_r12_radar import db_factory
    from test_r21_channels import ok

    settings = get_settings()
    require(
        settings.database_url == bootstrap and settings.commercial_team_mode,
        "not_isolated",
    )
    require(
        not settings.wechat_agent_auto_start
        and settings.commercial_reference_rehearsal,
        "bad_mode",
    )
    before = folder / "before.sqlite"
    trial_db = folder / "review-trial.sqlite"
    after = folder / "after.sqlite"
    try:
        with (
            pytest.MonkeyPatch.context() as patch,
            closing(migrated_team(url, patch)) as team,
        ):
            w = build_workflow(next(team))
            target = w["send"]("split", **w["clause"])["criteria"][0]["id"]
            original = w["send"](
                "assess",
                target=target,
                result="full",
                note="已核对测试来源",
                use_row_proof=True,
            )
            d = SimpleNamespace(
                url=w["url"].split("/response-book/")[0] + "/bidroom", req=w["req"]
            )

            def map_group(kind):
                plan = ok(request(d, kind))
                return ok(request(d, kind, plan))

            notice = map_group("notice")
            approved = map_group("formal")
            require(
                approved["mapped"] == 2
                and not approved["blocked"]
                and notice["mapped"] > 0,
                "incomplete_mapping",
            )
            actor = Principal(UUID(w["people"]["admin"]))
            oid = UUID(w["op"]["id"])
            bid = UUID(w["url"].rsplit("/", 1)[1])
            command = {
                "action": "review",
                "decision": "accept",
                "target": target,
                "reason": "复查隔离样例",
                "expected_revision": original["revision"],
                "bid_revision": original["bid_revision"],
                "references": approved["references"],
                "inventory_id": approved["plan_id"],
                "idempotency_key": "trial-review-001",
            }
            initial = inspect(source)
            backup(source, before)
            reconcile(before, initial)
            backup(before, trial_db)
            reconcile(trial_db, initial)

            def execute(**extra):
                with db_factory()() as db:
                    return review_copy(
                        db,
                        actor,
                        oid,
                        bid,
                        {**command, **extra},
                        disposable_copy=trial_db,
                    )

            def refused(code, **extra):
                with pytest.raises(HTTPException) as e:
                    execute(**extra)
                require(e.value.status_code == code, "wrong_refusal")

            refused(403)  # The source database must never be used for the new writer.
            with bind_copy(trial_db):
                with pytest.raises(ValidationError):
                    execute(page=3)
                with pytest.raises(ValidationError):
                    execute(references=[3])
                refused(
                    409, references=[approved["references"][0], notice["references"][0]]
                )
                refused(409, references=[approved["references"][0]] * 2)
                refused(409, target="11111111-1111-1111-1111-111111111111")
                refused(409, inventory_id="0" * 64)
                reconcile(trial_db, initial)
                reviewed = execute()
                require(
                    reviewed["revision"] == original["revision"] + 1, "not_one_review"
                )
                require(
                    reviewed["criteria"][0]["review"]["decision"] == "accept",
                    "missing_decision",
                )
                require(execute() == reviewed, "command_not_idempotent")
                refused(409, reason="same key with modified input")
                patch.setattr(settings, "commercial_reference_rehearsal", False)
                refused(403, idempotency_key="blocked-after-freeze")
                legacy = w["read"]()
                require(
                    legacy["criteria"] == reviewed["criteria"], "legacy_review_changed"
                )
                require("last_bound_review" not in legacy, "private_reference_exposed")
                require(not legacy["receipts"], "accidental_signature")
                frozen = inspect(trial_db)
                require(
                    frozen[TABLES[1]][0] == initial[TABLES[1]][0] + 1, "excess_events"
                )
                backup(trial_db, after)
                reconcile(after, frozen)
            reconcile(source, initial)
            reconcile(before, initial)

            from reference_event_recovery import recover

            # A syntactically valid copy with a second unrelated modification
            # must be rejected even if its own checksums are recomputed.
            fault = folder / "fault.sqlite"
            backup(after, fault)
            with closing(sqlite3.connect(fault)) as db:
                changed = db.execute(
                    "UPDATE commercial_reference_mappings SET text_digest=? WHERE id=?",
                    ("0" * 64, command["references"][0]),
                )
                require(changed.rowcount == 1, "missing_fault_target")
                db.commit()
            with pytest.raises(RuntimeError, match="unexpected_revision_delta"):
                recover(folder, before, fault, initial, inspect(fault))
            replay = recover(folder, before, after, initial, frozen)
            with pytest.raises(FileExistsError):
                recover(folder, before, after, initial, frozen)
            reconcile(replay, frozen)
            with bind_copy(replay):
                view = w["read"]()
                require(
                    view["criteria"] == legacy["criteria"]
                    and view["revision"] == legacy["revision"],
                    "recovery_changed",
                )
                require(not view["receipts"], "replay_signed")
            reconcile(source, initial)
            reconcile(before, initial)
            reconcile(after, frozen)
            return {
                "scope": "single offline formal review in synthetic SQLite",
                "before": original["revision"],
                "after": reviewed["revision"],
                "recovered": view["revision"],
                "references": len(command["references"]),
                "accepted_events": 1,
                "new_signatures": 0,
                "page_rejected": True,
                "mixed_source_rejected": True,
                "duplicate_review_idempotent": True,
                "writes_frozen": True,
                "legacy_read_after_freeze": True,
                "original_event_recovered": True,
                "unexpected_delta_rejected": True,
                "overwrite_rejected": True,
                "original_database_unchanged": True,
                "production_cutover": False,
            }
    finally:
        engine.dispose()


if __name__ == "__main__":
    argparse.ArgumentParser(description=__doc__, allow_abbrev=False).parse_args()
    require(__debug__, "run_without_python_optimization")
    with TemporaryDirectory(prefix="af-bound-review-") as temp:
        print(json.dumps(trial(Path(temp).resolve()), indent=2))

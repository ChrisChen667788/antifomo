"""Only synthetic notices, isolated migrated databases and local service calls."""

import re
from base64 import b64encode
from hashlib import sha256
from uuid import UUID

import pytest
from app.db.session import get_db
from app.main import app
from app.schemas.commercial_signal_evidence import AttachmentImport
from app.services import commercial_notice_candidates as notices
from app.services.commercial_identity import Principal
from fastapi import HTTPException
from test_commercial_r7_radar import SOURCES, capture, ok
from test_r5_commercial_journey import team  # noqa: F401
from test_r21_channels import channel  # noqa: F401


def inspect(c, who="admin"):
    actor = Principal(UUID(c["ids"][who]))
    for db in app.dependency_overrides[get_db]():
        return notices.collect(db, actor, UUID(c["deal"]["id"]))


def test_only_authorised_notice_spans_are_projected(channel):  # noqa: F811
    c = channel
    first = inspect(c)
    assert first and first == inspect(c)
    assert all(r["source_kind"] == "notice_span" and not r["reason"] for r in first)
    assert sha256("模拟的海外采购项目，交由销售跟踪。".encode()).hexdigest() in {
        r["text_digest"] for r in first
    }
    for row in first:
        assert set(row) == {
            "legacy_key",
            "text_digest",
            "locator_digest",
            "document_digest",
            "source_kind",
            "reason",
        }
        assert all(
            re.fullmatch("[0-9a-f]{64}", value)
            for key, value in row.items()
            if key.endswith(("digest", "key"))
        )
    capture(c["req"], c["source"], "其他项目", "other", "不应进入")
    assert inspect(c) == first
    with pytest.raises(HTTPException) as denied:
        inspect(c, "editor")
    assert denied.value.status_code == 403
    source = c["source"]
    ok(
        c["req"](
            "admin",
            "PATCH",
            f"{SOURCES}/{source['id']}",
            {
                **source["config"],
                "expected_revision": source["revision"],
                "access_revoked": True,
            },
        )
    )
    with pytest.raises(HTTPException) as revoked:
        inspect(c)
    assert revoked.value.status_code == 403


def test_attachment_revision_scope_and_body_only(channel):  # noqa: F811
    c = channel
    original = inspect(c)
    source = c["source"]
    path = f"{SOURCES}/{source['id']}"
    widened = ok(
        c["req"](
            "admin",
            "PATCH",
            path,
            {
                **source["config"],
                "expected_revision": source["revision"],
                "readable_scope": "body_and_attachments",
            },
        )
    )
    sid = UUID(c["deal"]["signal_id"])
    actor = Principal(UUID(c["ids"]["admin"]))
    raw = "封皮\f本包授权书".encode()
    for db in app.dependency_overrides[get_db]():
        signal = notices.intel.get_signal(db, actor, sid)
        attachment = notices.files.add_attachment(
            db,
            actor,
            sid,
            AttachmentImport(
                revision_id=signal["revision_id"],
                url="https://procurement.example/a.txt",
                filename="secret.txt",
                page_no=2,
                expected_version=0,
                content_base64=b64encode(raw).decode(),
            ),
        )
    result = inspect(c)
    new = [r for r in result if r["source_kind"] == "notice_attachment"]
    assert len(new) == 1 and new[0]["document_digest"] == sha256(raw).hexdigest()
    assert new[0]["text_digest"] == sha256("本包授权书".encode()).hexdigest()
    assert attachment["id"] not in str(result) and "secret" not in str(result)
    capture(c["req"], widened, "测试投标", "published", "新增修订\n新增修订", key="r2")
    changed = inspect(c)
    assert all(entry in changed for entry in result)
    assert len(changed) > len(result)
    assert len({r["legacy_key"] for r in changed}) == len(changed)
    ok(
        c["req"](
            "admin",
            "PATCH",
            path,
            {
                **widened["config"],
                "expected_revision": widened["revision"],
                "readable_scope": "body_only",
            },
        )
    )
    restored = inspect(c)
    assert all(r["source_kind"] == "notice_span" for r in restored)
    assert all(r in restored for r in original)


def test_unreadable_or_unlocated_extracts_never_become_ready():
    item = {
        "id": "x",
        "version": 1,
        "locator": {"kind": "page", "page_no": 2},
        "page_no": 2,
        "text": "abc",
        "sha256": "a" * 64,
        "parse_status": "parsed",
    }
    good = notices._attachment(["space"], item)
    assert not good["reason"]
    for key, value in [
        ("sha256", ""),
        ("text", ""),
        ("page_no", 1),
        ("parse_status", "invalid"),
    ]:
        row = notices._attachment(["space"], {**item, key: value})
        assert row["reason"] and row["legacy_key"] == good["legacy_key"]
        assert "text_digest" not in row
    span = notices._span(
        ["space"],
        {"revision_id": "r", "content_sha256": "a" * 64},
        {"id": "x", "revision_id": "r", "char_start": 0, "char_end": 3, "text": "abc"},
    )
    assert not span["reason"] and span["legacy_key"] != good["legacy_key"]
    assert notices._attachment(["other"], item)["legacy_key"] != good["legacy_key"]


def test_space_owner_without_project_job_cannot_read_candidates(channel):  # noqa: F811
    c = channel
    board = ok(c["req"]("admin", "GET", c["url"].replace("/channels", "/bidroom")))
    assert board["roles"]
    for role in board["roles"]:
        c["staff"]("admin", role, "deny")
    with pytest.raises(HTTPException) as denied:
        inspect(c)
    assert denied.value.status_code == 403

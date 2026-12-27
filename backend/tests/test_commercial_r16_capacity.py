"""The offline capacity verifier must reject suppressed positives and false grants."""
from __future__ import annotations

from pathlib import Path

import pytest


def test_rebuild_expected_sets_without_trusting_the_subject(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2] / "scripts"))
    from r16_capacity_report import check_reads, expected_digest

    # Fixture #7 belongs only to the owner. Both readers should see #8.
    public = expected_digest(10_000, "peer", target=8)
    hidden = expected_digest(10_000, "peer", target=7)
    allowed = expected_digest(10_000, "peer")
    assert public == expected_digest(10_000, "owner", target=8)
    assert hidden != expected_digest(10_000, "owner", target=7)
    valid = dict(status=200, actor="peer", target=8, target_error=0, duplicates=0,
                 ok=True, missing=0, leaked=0, first={"sha256": public},
                 expected_sha256=public, result_sha256=public, full_expected_sha256=allowed)
    check_reads([valid], 10_000)
    for invalid in (
        {"target": 7},
        {"expected_sha256": hidden, "result_sha256": hidden, "first": {"sha256": hidden}},
        {"full_expected_sha256": expected_digest(10_000, "owner")},
        {"duplicates": 1}, {"leaked": 1}, {"missing": 1},
    ):
        with pytest.raises(AssertionError):
            check_reads([{**valid, **invalid}], 10_000)

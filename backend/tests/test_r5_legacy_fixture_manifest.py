"""Replay frozen R5 inputs through the same rules and formal gate as legacy reports."""

import hashlib
import json
from pathlib import Path

import pytest

from app.schemas.research import ResearchReportResponse
from app.services.research.action_cards import build_research_action_cards
from app.services.research.clarification import require_formal_research_delivery
from app.services.research.delivery_truth import apply_delivery_truth
from app.services.research.report_runtime_dependencies import action_card_dependencies
from app.services.research.report_runtime_owner_factory import build_report_runtime_owner_ports

ROOT = Path(__file__).resolve().parents[2]
MANIFEST = json.loads((ROOT / "docs/r5/legacy-fixture-manifest.json").read_text())


@pytest.mark.parametrize("sample", MANIFEST["samples"], ids=lambda item: item["sample"])
def test_legacy_contract_is_reproducible(sample):
    payload = (ROOT / sample["path"]).read_bytes()
    assert hashlib.sha256(payload).hexdigest() == sample["sha256"]
    if "compiled_sha256" not in sample:
        return
    report = apply_delivery_truth(ResearchReportResponse.model_validate_json(payload))
    if sample["formal_allowed"]:
        assert require_formal_research_delivery(report).clarification_packet.formal_delivery_allowed
    else:
        with pytest.raises(ValueError):
            require_formal_research_delivery(report)
    cards = build_research_action_cards(report, deps=action_card_dependencies(build_report_runtime_owner_ports()))
    assert [card.action_type for card in cards] == sample["card_types"]
    canonical = json.dumps(
        [card.model_dump(mode="json") for card in cards], ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode()
    assert hashlib.sha256(canonical).hexdigest() == sample["compiled_sha256"]

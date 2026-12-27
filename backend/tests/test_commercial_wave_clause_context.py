"""Distinguish descriptions of a market from actual payment conditions."""

import pytest
from app.services.commercial_clause_check import analyse


@pytest.mark.parametrize(
    "line",
    [
        "They work in the payments sector.",
        "Payment-industry certification will be needed.",
        "Build tools for the PAYMENTS    ECOSYSTEM.",
        "Our target markets include the payment industries.",
        "支付行业需要稳定运行。",
        "客户属于支付产业。",
    ],
)
def test_payment_vertical_is_not_an_obligation(line):
    assert "payment" in analyse(line, "rules")["unmatched"]


@pytest.mark.parametrize(
    "line",
    [
        "Payments are due in instalments.",
        "PAYMENT: USD 28,500",
        "The payments sector customer shall make payment in 30 days.",
        "Payment for industry data is due on the 5th.",
        "Payments, industry rules permitting, must be made in May.",
        "支付行业客户须支付首款。",
        "乙方于验收后支付服务费。",
    ],
)
def test_actual_obligations_survive_in_sector_context(line):
    assert "payment" not in analyse(line, "rules")["unmatched"]

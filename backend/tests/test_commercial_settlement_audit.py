"""Run the real CLI on synthetic detached files. No credentials or live systems."""

import hashlib
import json
import subprocess
import sys
from copy import deepcopy
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID

import pytest
from app.services.commercial_settlement_audit import Rejected, compare
from pydantic import ValidationError

CLI = Path(__file__).resolve().parents[2] / "scripts/acceptance/v5_settlement.py"
ORG, ACCOUNT = UUID(int=1), UUID(int=2)
AS_OF = datetime(2026, 6, 1, tzinfo=UTC)


def cli(*args, status=0):
    result = subprocess.run(
        [sys.executable, "-B", str(CLI), *args],
        capture_output=True,
        timeout=10,
        check=False,
    )
    assert result.returncode == status, result.stdout
    assert result.stderr == b""
    return result.stdout


def data(obj):
    return json.dumps(obj).encode()


@pytest.fixture(scope="module")
def source():
    return [cli("example", key) for key in ["plan", "statement", "fx"]]


@pytest.fixture
def trial(source):
    return [json.loads(x) for x in source]


def encoded(trial):
    plan, bank, fx = deepcopy(trial)
    plan["statement_sha256"] = hashlib.sha256(data(bank)).hexdigest()
    plan["fx_sha256"] = hashlib.sha256(data(fx)).hexdigest() if fx else None
    return data(plan), data(bank), data(fx) if fx else None


def run(trial):
    a, b, c = encoded(trial)
    return compare(a, b, fx_data=c, organization=ORG, account=ACCOUNT, as_of=AS_OF)


def files(tmp_path, source):
    args = ["compare", "--organization", str(ORG), "--account", str(ACCOUNT)]
    for name, content in zip(["plan", "statement", "fx"], source, strict=True):
        if content is None:
            continue
        file = tmp_path / (name + "-never-publish.json")
        file.write_bytes(content)
        args.extend(["--" + name, str(file)])
    return args


def test_example_cli_is_read_only_and_redacted(tmp_path, source):
    example = json.loads(cli("demo"))
    assert example["input"] == "synthetic_demo"
    args = files(tmp_path, source)
    prior = {f: f.read_bytes() for f in tmp_path.iterdir()}
    result = cli(*args)
    assert prior == {f: f.read_bytes() for f in tmp_path.iterdir()}
    report = json.loads(result)
    assert report == {**example, "input": "supplied_files"}
    assert report["status"] == "review_required" and not report["posting_allowed"]
    assert not report["originals_verified"]
    assert report["statement_totals"] == [
        {
            "currency": "CNY",
            "credit_minor": 71950,
            "debit_minor": 18050,
            "net_minor": 53900,
            "included_fee_minor": 100,
        }
    ]
    assert (
        str(ORG).encode() not in result
        and b"B1" not in result
        and b"a" * 64 not in result
    )


def test_cli_returns_only_field_names_and_row_positions_on_mismatch(tmp_path, trial):
    trial[1]["rows"][0]["amount"] += 1
    trial[1]["rows"].reverse()
    result = cli(*files(tmp_path, encoded(trial)), status=1)
    report = json.loads(result)
    assert report["status"] == "differences" and not report["statement_totals"]
    assert report["issues"] == [
        {"row": 1, "statement_row": 2, "fields": ["converted_amount"]},
        {"row": 2, "statement_row": 1, "fields": ["original_unresolved"]},
    ]
    assert b"B1" not in result and b"71951" not in result


def test_invalid_file_or_argument_does_not_echo_content(tmp_path, trial):
    trial[0]["rows"][0]["private"] = "NeverExpose"
    args = files(tmp_path, encoded(trial))
    for command in (args, args + ["--NeverExpose"], args[:-1] + ["NeverExpose"]):
        result = cli(*command, status=2)
        assert not json.loads(result)["posting_allowed"]
        assert b"NeverExpose" not in result and b"never-publish" not in result


@pytest.mark.parametrize(
    ("slot", "expected"), [(1, "statement_digest"), (2, "fx_digest")]
)
def test_altered_bytes_are_rejected(source, slot, expected):
    inputs = source.copy()
    inputs[slot] += b"\n"
    with pytest.raises(Rejected, match=expected):
        compare(
            inputs[0],
            inputs[1],
            fx_data=inputs[2],
            organization=ORG,
            account=ACCOUNT,
            as_of=AS_OF,
        )


def test_ambiguous_duplicate_json_key(source):
    with pytest.raises(Rejected, match="duplicate_json_field"):
        compare(
            b'{"rows":[],"rows":[]}',
            source[1],
            organization=ORG,
            account=ACCOUNT,
            as_of=AS_OF,
        )


@pytest.mark.parametrize(
    ("slot", "field", "value", "reason"),
    [
        (0, "organization", str(ACCOUNT), "scope"),
        (1, "account", str(ORG), "scope"),
        (2, "organization", str(ACCOUNT), "scope"),
        (1, "window_start", "2026-05-01T00:01:00Z", "window_mismatch"),
        (0, "window_end", "2026-06-01T00:00:01Z", "invalid_window"),
    ],
)
def test_account_org_and_period_are_not_interchangeable(
    trial, slot, field, value, reason
):
    trial[slot][field] = value
    with pytest.raises(Rejected, match=reason):
        run(trial)


@pytest.mark.parametrize(
    ("slot", "reason"),
    [
        (0, "reused_bank_reference"),
        (1, "duplicate_statement_reference"),
        (2, "duplicate_quote"),
    ],
)
def test_reuse_across_projects_and_case_only_collisions(trial, slot, reason):
    rows = trial[slot]["rows"]
    other = dict(rows[0], bank_reference="b1")
    if slot == 0:
        other["project"] = str(UUID(int=111))
    rows.append(other)
    with pytest.raises(Rejected, match=reason):
        run(trial)


@pytest.mark.parametrize(
    ("slot", "field", "value"),
    [
        (0, "amount", True),
        (0, "amount", 1.0),
        (1, "amount", -1),
        (1, "booked", "2026-05-01T12:00:00"),
        (0, "booked", 1777777777),
        (0, "receipt", "P1 "),
        (2, "denominator", 0),
        (2, "fee_minor", -1),
    ],
)
def test_strict_minor_units_references_and_time(trial, slot, field, value):
    trial[slot]["rows"][0][field] = value
    with pytest.raises(ValidationError):
        run(trial)


@pytest.mark.parametrize(
    ("slot", "n", "field", "value", "reason"),
    [
        (1, 0, "booked", "2026-05-01T12:00:01Z", "booking_time"),
        (1, 0, "booked", "2026-06-01T00:00:00Z", "outside_window"),
        (1, 0, "direction", "debit", "direction"),
        (0, 0, "evidence", "c" * 64, "original_evidence"),
        (0, 0, "fx_evidence", None, "fx_evidence"),
        (2, 0, "source", "GBP", "fx_direction"),
        (2, 0, "valid_until", "2026-05-01T12:00:00Z", "fx_window"),
        (2, 0, "fee_minor", 72000, "invalid_net"),
        (2, 1, "fee_minor", 51, "converted_amount"),
        (0, 1, "reverse", "none", "missing_original"),
        (0, 1, "project", str(ACCOUNT), "missing_original"),
        (0, 1, "contract", "C2", "invalid_original"),
        (0, 1, "phase", 2, "invalid_original"),
        (1, 1, "reverse_reference", "B9", "original_bank_reference"),
    ],
)
def test_no_approximate_matching(trial, slot, n, field, value, reason):
    trial[slot]["rows"][n][field] = value
    result = run(trial)
    assert result["status"] == "differences" and not result["statement_totals"]
    assert reason in {x for it in result["issues"] for x in it["fields"]}


def test_extra_rows_missing_quotes_and_no_matching_by_amount(trial):
    trial[1]["rows"][0]["bank_reference"] = "new"
    trial[2]["rows"].pop()
    report = run(trial)
    assert report["statement_only"] == [1] and report["unused_fx"] == [1]
    assert "missing_statement" in report["issues"][0]["fields"]
    assert "missing_fx" in report["issues"][1]["fields"]


def test_duplicate_receipt_and_cumulative_reversal(trial):
    receipt = trial[0]["rows"][1]
    trial[0]["rows"].append(dict(receipt, bank_reference="B3", amount=7501))
    with pytest.raises(Rejected, match="duplicate_receipt"):
        run(trial)
    trial[0]["rows"][2]["receipt"] = "P3"
    report = run(trial)
    assert report["issues"][0]["fields"] == ["reversal_total"]
    assert all(
        "original_unresolved" in issue["fields"] for issue in report["issues"][1:]
    )


def test_mixed_currencies_separate_totals_and_time_zone_equivalence(trial):
    plan, bank, _ = trial
    domestic = dict(
        plan["rows"][0], bank_reference="B3", receipt="P3", fx_evidence=None
    )
    plan["rows"].append(domestic)
    bank["rows"].append(
        {
            "bank_reference": "B3",
            "booked": "2026-05-01T20:00:00+08:00",
            "currency": "USD",
            "amount": 10000,
            "direction": "credit",
        }
    )
    result = run(trial)
    assert [x["currency"] for x in result["statement_totals"]] == ["CNY", "USD"]
    bank["rows"][2]["amount"] += 1
    assert run(trial)["issues"][0]["fields"] == ["amount"]


@pytest.mark.parametrize(("amount", "net"), [(5, 2), (7, 4)])
def test_half_even_in_minor_units(trial, amount, net):
    for doc in trial:
        doc["rows"].pop()
    trial[0]["rows"][0]["amount"] = amount
    trial[1]["rows"][0]["amount"] = net
    trial[2]["rows"][0].update(numerator=1, denominator=2, fee_minor=0)
    assert run(trial)["status"] == "review_required"


def test_domestic_without_fx_and_unexpected_fx(trial):
    for item, entry in zip(trial[0]["rows"], trial[1]["rows"], strict=True):
        item["fx_evidence"] = None
        entry.update(currency=item["currency"], amount=item["amount"])
    assert run(trial)["issues"][0]["fields"] == ["unexpected_fx"]
    trial[2] = None
    assert run(trial)["status"] == "review_required"


def test_explicit_original_files_are_digested_but_not_authenticated(tmp_path, source):
    args = files(tmp_path, source)
    originals = []
    for tag in ("bank-original", "fx-original"):
        file = tmp_path / tag
        file.write_bytes(cli("example", tag))
        args.extend(["--" + tag, str(file)])
        originals.append(file)
    report = json.loads(cli(*args))
    assert report["file_digests"] == {"bank": "matched", "fx": "matched"}
    assert not report["originals_verified"] and not report["posting_allowed"]
    for item, code in zip(
        originals, ["bank_original_mismatch", "fx_original_mismatch"], strict=True
    ):
        previous = item.read_bytes()
        item.write_bytes(b"UNEXPECTED")
        assert json.loads(cli(*args, status=2))["error"] == code
        item.write_bytes(previous)


def test_mixed_currency_within_one_contract_rejected(trial):
    trial[0]["rows"][1]["currency"] = "EUR"
    with pytest.raises(Rejected, match="inconsistent_contract_currency"):
        run(trial)

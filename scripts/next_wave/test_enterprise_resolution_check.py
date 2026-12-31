from copy import deepcopy

import enterprise_resolution_check as check
import enterprise_upgrade as migration
import pytest
from test_enterprise_operations_upgrade import _opts
from test_enterprise_resolution_upgrade import v12


def test_1449_evidence_must_be_complete_and_current(tmp_path):
    rows = check.contract()
    assert len(rows) == len({r["case"] for r in rows}) == 100
    assert check.matrix(rows) == (check.DOCS / "matrix.md").read_text()
    start = v12()
    _, receipt = migration.rehearse(start, target_generation=14, **_opts(start))
    check.check_restore(receipt)
    broken = deepcopy(receipt)
    broken["stations"][2]["objects"] -= 1
    with pytest.raises(ValueError):
        check.check_restore(broken)
    path = tmp_path / "missing.xml"
    suite = '<testsuite tests="1" failures="0" errors="0" skipped="0"><testcase classname="other" name="test_one"/></testsuite>'
    path.write_text(suite)
    with pytest.raises(ValueError):
        check.report([path], receipt)
    with pytest.raises(ValueError):
        check.verified([path, path])
    for bad in ("error", "failure", "skipped"):
        path.write_text(
            "<testsuites>"
            + suite
            + suite.replace("other", "next").replace(
                "/></testsuite>", f"><{bad}/></testcase></testsuite>"
            )
            + "</testsuites>"
        )
        with pytest.raises(ValueError):
            check.verified([path])

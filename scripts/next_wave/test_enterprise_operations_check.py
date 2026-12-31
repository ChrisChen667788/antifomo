from copy import deepcopy

import enterprise_operations_check as check
import enterprise_upgrade as migration
import pytest
from test_enterprise_operations_upgrade import _field, _opts


def test_1049_version_map_restore_and_refusal(tmp_path):
    entries = check.contract()
    assert len(entries) == 100 and len({v["version"] for v in entries}) == 100
    package = _field()
    _, receipt = migration.rehearse(package, target_generation=10, **_opts(package))
    check.check_restore(receipt)
    changed = deepcopy(receipt)
    changed["stations"][2]["objects"] -= 1
    with pytest.raises(ValueError):
        check.check_restore(changed)
    path = tmp_path / "empty.xml"
    path.write_text(
        '<testsuites><testsuite tests="1" failures="0" errors="0" skipped="0"><testcase classname="other" name="test_one"/></testsuite></testsuites>'
    )
    with pytest.raises(ValueError):
        check.report([path], receipt)
    with pytest.raises(ValueError):
        check.verified([path, path])
    path.write_text(
        path.read_text().replace("/></testsuite>", "><skipped/></testcase></testsuite>")
    )
    with pytest.raises(ValueError):
        check.verified([path])

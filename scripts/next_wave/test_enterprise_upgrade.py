from copy import deepcopy

import enterprise_ops as ops
import pytest
from enterprise_restore import read_package
from enterprise_upgrade import publish, run
from test_enterprise_ops import context, reseal, sample


def migrate(package, direction="forward", **kw):
    return run(
        package,
        direction=direction,
        expected=package["digest"],
        space=package["space"],
        region=package["region"],
        **kw,
    )


def test_649_isolated_upgrade_and_exact_rollback(tmp_path):
    src = sample(context(), 27)
    old = deepcopy(src)
    new, receipt = migrate(src)
    assert src == old and receipt["roundtrip"] and not receipt["activated"]
    assert [r["objects"] for r in receipt["stations"]] == [12, 16, 12]
    assert all(r["attachments"] == 27 for r in receipt["stations"])
    out = tmp_path / "candidate.json"
    publish(new, out)
    with pytest.raises(FileExistsError):
        publish(src, out)
    assert migrate(read_package(out), "rollback", original=src["digest"])[0] == src


@pytest.mark.parametrize("key", ["region", "desk", "tools", "source", "coach"])
def test_649_rollback_refuses_divergence(key):
    src = sample(context(), 1)
    new, _ = migrate(src)
    row = new["projects"][0]
    if key == "source":
        row["source"]["title"] = "changed"
        row["source_hash"] = ops.digest(row["source"])
    elif key == "coach":
        row["modules"][key] = {}
    else:
        row["modules"][key] = {
            "data": {},
            "revision": 1,
            "digest": ops.digest([row["project"], key, 1, {}]),
        }
    reseal(new)
    with pytest.raises(ValueError):
        migrate(new, "rollback", original=src["digest"])


@pytest.mark.parametrize("key", ["space", "region", "expected"])
def test_649_other_tenant_and_unsigned_package(key):
    src = sample(context(), 1)
    opts = {"space": src["space"], "region": src["region"], "expected": src["digest"]}
    opts[key] = "other"
    with pytest.raises(ValueError):
        run(src, **opts, direction="forward")

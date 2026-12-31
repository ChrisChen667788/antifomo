"""V15/16 snapshots must both restore and reject any partial downgrade."""

import json
import sqlite3
from contextlib import closing
from copy import deepcopy

import enterprise_ops as ops
import enterprise_upgrade as upgrade
import pytest
from test_enterprise_operations_upgrade import _field, _items, _opts
from test_enterprise_ops import context, reseal, verify


def v14():
    sample = _field()
    old, _ = upgrade.rehearse(sample, target_generation=14, **_opts(sample))
    items = _items(old)
    items[1][2]["variance"] = (1, {"period": "FY26", "reviewed": True})
    return ops.snapshot(dict(context(), _generation=14), items)


def test_1646_new_modules_restore_data_and_are_mandatory(tmp_path):
    snap = v14()
    for generation, names in [
        (15, ("vocabulary", "finder")),
        (16, ("trace", "briefing")),
    ]:
        rows = _items(snap)
        for k in names:
            rows[0][2][k] = (1, {"check": [k, "核准", 0]})
            rows[1][2][k] = (0, {})
        with pytest.raises(ValueError):
            ops.snapshot(dict(context(), _generation=generation - 1), rows)
        snap = ops.snapshot(dict(context(), _generation=generation), rows)
        assert snap["schema"] == f"af.partition.{generation - 4}"
        output = tmp_path / f"trial-{generation}.db"
        receipt = verify(snap, path=output)
        assert (
            receipt["attachments"] == 27
            and receipt["objects"] == (generation * 2 - 4) * 2
        )
        with closing(sqlite3.connect(output)) as db:
            for project, _, data in rows:
                actual = {
                    name: (rev, json.loads(payload))
                    for name, rev, payload in db.execute(
                        "select kind,revision,payload from objects where project=? and kind!='source'",
                        (project,),
                    )
                }
                assert actual == data
        for key in names:
            broken = deepcopy(snap)
            del broken["projects"][1]["modules"][key]
            reseal(broken)
            with pytest.raises(ValueError):
                verify(broken)


def test_1647_v14_roundtrip_and_reject_edited_reversion():
    original = v14()
    before = ops.raw(original)
    latest, receipt = upgrade.rehearse(
        original, target_generation=16, **_opts(original)
    )
    assert before == ops.raw(original)
    assert [r["objects"] for r in receipt["stations"]] == [48, 52, 56, 52, 48]
    assert receipt["stations"] == receipt["stations"][::-1]
    assert all(r["attachments"] == 27 for r in receipt["stations"])
    for generation, keys in [
        (16, ["trace", "briefing"]),
        (15, ["vocabulary", "finder"]),
    ]:
        expected = receipt["stations"][generation - 15]["digest"]
        for key in keys:
            # Even a deleted draft represents a new revision that must not be dropped.
            items = _items(latest)
            items[1][2][key] = (1, {})
            altered = ops.snapshot(dict(context(), _generation=generation), items)
            with pytest.raises(ValueError):
                upgrade.convert(
                    altered, **_opts(altered), direction="rollback", original=expected
                )
        latest = upgrade.convert(
            latest, **_opts(latest), direction="rollback", original=expected
        )
    assert ops.raw(latest) == before
    for bad in [True, 5, 14, 5 + len(ops.SCHEMAS)]:
        with pytest.raises(ValueError):
            upgrade.rehearse(original, target_generation=bad, **_opts(original))

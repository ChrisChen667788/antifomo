"""V9 / V10 partition compatibility, closed on omissions and changed rollback data."""

import json
import sqlite3
from contextlib import closing
from copy import deepcopy

import enterprise_ops as ops
import enterprise_upgrade as upgrade
import pytest
from enterprise_restore import read_package
from test_enterprise_ops import context, reseal, sample, verify


def _items(package):
    return [
        (
            r["project"],
            r["source"],
            {
                name: (obj["revision"], obj["data"])
                for name, obj in r["modules"].items()
            },
        )
        for r in package["projects"]
    ]


def _opts(package):
    return {k: package[k] for k in ("region", "space")} | {
        "expected": package["digest"]
    }


def _field():
    ctx = context()
    items = _items(sample(ctx, 27))
    for project, _, modules in items:
        modules.update(dict.fromkeys(set(ops.FIELD) - set(ops.MODULES), (0, {})))
        modules["fulfil"] = (2, {"summary": "合成交接", "ref": project})
    return ops.snapshot(dict(ctx, _generation=8), items)


def test_1046_reader_pin_exact_shape_and_latest_records(tmp_path):
    package = _field()
    for generation, added in [
        (9, ("sourcing", "strategy")),
        (10, ("success", "actions")),
    ]:
        items = _items(package)
        for name in added:
            items[0][2][name] = (0, {})
            items[1][2][name] = (3, {"ref": name, "approved": False})
        with pytest.raises(ValueError):
            ops.snapshot(dict(context(), _generation=generation - 1), items)
        with pytest.raises(ValueError):
            ops.snapshot(dict(context(), _generation=generation), _items(package))
        package = ops.snapshot(dict(context(), _generation=generation), items)
        assert package["schema"] == f"af.partition.{generation - 4}"
        output = tmp_path / f"v{generation}.sqlite"
        result = verify(package, path=output)
        assert result["attachments"] == 27 and result["objects"] == 2 * (
            14 if generation == 9 else 16
        )
        with closing(sqlite3.connect(output)) as db:
            rows = {
                kind: (revision, json.loads(payload))
                for kind, revision, payload in db.execute(
                    "select kind,revision,payload from objects where project=?",
                    (items[1][0],),
                )
            }
            assert "coach" not in rows
            assert {key: rows[key] for key in items[1][2]} == items[1][2]
        for key in added:
            partial = deepcopy(package)
            del partial["projects"][1]["modules"][key]
            reseal(partial)
            with pytest.raises(ValueError):
                verify(partial)
            relabelled = {**package, "schema": f"af.partition.{generation - 5}"}
            reseal(relabelled)
            with pytest.raises(ValueError):
                verify(relabelled)


def test_1047_rehearse_each_hop_and_refuse_loss(tmp_path):
    source = _field()
    before = ops.raw(source)
    new, receipt = upgrade.rehearse(source, target_generation=10, **_opts(source))
    assert ops.raw(source) == before
    assert [x["objects"] for x in receipt["stations"]] == [24, 28, 32, 28, 24]
    assert all(x["attachments"] == 27 for x in receipt["stations"])
    assert receipt["stations"] == receipt["stations"][::-1] and not receipt["activated"]
    assert receipt["roundtrip"] and not receipt["production_approved"]
    out = tmp_path / "candidate.json"
    upgrade.publish(new, out)
    assert read_package(out) == new
    with pytest.raises(ValueError):
        upgrade.rehearse(source, **(_opts(source) | {"expected": "0" * 64}))
    with pytest.raises(ValueError):
        upgrade.rehearse(new, target_generation=10, **_opts(new))
    for generation, added in [
        (10, ("success", "actions")),
        (9, ("sourcing", "strategy")),
    ]:
        original = receipt["stations"][generation - 9]["digest"]
        for key in added:
            items = _items(new)
            for contents in ({}, {"edited": True}):
                items[-1][2][key] = (1, contents)
                changed = ops.snapshot(dict(context(), _generation=generation), items)
                with pytest.raises(ValueError):
                    upgrade.convert(
                        changed,
                        **_opts(changed),
                        direction="rollback",
                        original=original,
                    )
        new = upgrade.convert(
            new, **_opts(new), direction="rollback", original=original
        )
    assert ops.raw(new) == before

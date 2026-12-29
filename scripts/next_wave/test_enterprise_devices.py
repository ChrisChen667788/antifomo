"""Bindings use synthetic fixture bytes only, never real device approvals."""

import json
from hashlib import sha256

import enterprise_devices as d
import pytest

BUILD = "ab" * 20


def write(path, value):
    raw = value if isinstance(value, bytes) else json.dumps(value).encode()
    path.write_bytes(raw)
    return sha256(raw).hexdigest()


def export(device):
    sample = {"width": 320, "font_px": 16, "lines": 4, "height": 95, "overflow": False}
    events = {
        "large_text": {"before": sample, "after": dict(sample, font_px=20.5)},
        "touch": {"hits": [1, 2, 3], "smallest_target_px": 44},
        "ime": {
            "compositionstart": 1,
            "compositionupdate": 2,
            "compositionend": 1,
            "deferred_enter": 1,
            "matches": True,
            "composing": False,
        },
        "safari": {"opened": True, "returned": True},
        "voiceover": {"order": [1, 2, 3, 4]},
    }
    return {
        "schema": "af-device-trial/1",
        "release": "6.42.0",
        "candidate": BUILD,
        "origin": "declared",
        "started": "2026-12-29T00:01:00.000Z",
        "finished": "2026-12-29T00:03:00.000Z",
        "device": device,
        "system_version": "18.3",
        "actions": [
            {
                "action": k,
                "events": events[k],
                "issues": [],
                "missing": False,
                "requires_review": False,
                "observer": "confirmed",
            }
            for k in d.ACTIONS[device]
        ],
        **dict.fromkeys(d.FLAGS, False),
    }


@pytest.fixture
def bundle(tmp_path):
    manifest = {"schema": "af.device-bindings.1", "candidate": BUILD, "devices": {}}
    for dev, keys in d.ACTIONS.items():
        manifest["devices"][dev] = {
            "system_version": "18.3",
            "trial": write(tmp_path / (dev + ".json"), export(dev)),
            "proofs": {
                k: write(
                    tmp_path / (dev + "-" + k + ".proof"),
                    ("synthetic-boundary-test:" + dev + k).encode(),
                )
                for k in keys
            },
        }

    def check():
        return d.check(tmp_path, BUILD, write(tmp_path / "manifest.json", manifest))

    return tmp_path, manifest, check


def test_642_correctly_bound_declarations_still_require_human_review(bundle):
    root, _, check = bundle
    review = check()
    assert len(review["evidence"]) == 8 and review["status"] == "manual_review_required"
    assert all(review[k] is False for k in d.FLAGS)
    assert "synthetic-boundary-test" not in json.dumps(review)
    with pytest.raises(ValueError):
        d.check(root, BUILD, "f" * 64)
    with pytest.raises(ValueError):
        d.check(root, "f" * 40, review["manifest_sha256"])
    (root / "ios.json").write_text("{}")
    with pytest.raises(ValueError):
        check()


@pytest.mark.parametrize(
    "change",
    [
        {"origin": "simulated"},
        {"origin": "automation"},
        {"candidate": None},
        {"candidate": "c" * 40},
        {"system_version": "18.4"},
        {"device": "ios"},
        {"finished": "2026-12-28T22:00:00Z"},
        {"actions": []},
        {"unknown": "never"},
        *[{k: True} for k in d.FLAGS],
    ],
)
def test_642_spoofed_missing_or_unbound_exports_fail_even_when_rehashed(bundle, change):
    root, manifest, check = bundle
    row = export("android")
    row.update(change)
    manifest["devices"]["android"]["trial"] = write(root / "android.json", row)
    with pytest.raises(ValueError):
        check()


@pytest.mark.parametrize(
    ("dev", "action", "change"),
    [
        ("mac", "safari", {"observer": "blocked"}),
        ("mac", "safari", {"events": {"opened": False, "returned": True}}),
        ("mac", "voiceover", {"events": {"order": [1, 3, 2, 4]}}),
        ("ios", "touch", {"events": {"hits": [1, 2, 3], "smallest_target_px": 43}}),
        (
            "android",
            "touch",
            {"events": {"hits": [True, 2, 3], "smallest_target_px": 54}},
        ),
        ("ios", "large_text", {"missing": True}),
        ("ios", "ime", {"issues": ["合成事件非系统触发"]}),
        ("ios", "ime", {"requires_review": True}),
        (
            "ios",
            "ime",
            {
                "events": {
                    "matches": True,
                    "composing": False,
                    "compositionstart": 2,
                    "compositionend": 1,
                }
            },
        ),
        (
            "ios",
            "ime",
            {
                "events": {
                    "matches": 1,
                    "composing": False,
                    "compositionstart": 1,
                    "compositionend": 1,
                }
            },
        ),
        ("mac", "voiceover", {"action": "safari"}),
    ],
)
def test_642_browser_counters_checked_despite_claimed_confirmation(
    bundle, dev, action, change
):
    root, manifest, check = bundle
    row = export(dev)
    row["actions"][d.ACTIONS[dev].index(action)].update(change)
    manifest["devices"][dev]["trial"] = write(root / (dev + ".json"), row)
    with pytest.raises(ValueError):
        check()


@pytest.mark.parametrize(
    "change", [{"overflow": True}, {"width": 319}, {"font_px": 15.9}, {"lines": 0}]
)
def test_642_large_text_requires_measured_increase_same_width_no_overflow(
    bundle, change
):
    root, manifest, check = bundle
    row = export("ios")
    row["actions"][0]["events"]["after"].update(change)
    manifest["devices"]["ios"]["trial"] = write(root / "ios.json", row)
    with pytest.raises(ValueError):
        check()


def test_642_duplicate_keys_and_incomplete_manifest_rejected(bundle):
    root, manifest, check = bundle
    row = json.dumps(export("mac")).replace(
        '{"schema"', '{"origin":"automation","schema"'
    )
    manifest["devices"]["mac"]["trial"] = write(root / "mac.json", row.encode())
    with pytest.raises(ValueError):
        check()
    del manifest["devices"]["mac"]
    with pytest.raises(ValueError):
        check()


def test_642_changing_summary_path_name_cannot_reuse_evidence(bundle):
    root, manifest, check = bundle
    target = root / "ios-ime.proof"
    target.write_bytes(b"changed")
    with pytest.raises(ValueError):
        check()
    for name in ("ios.json", "android-ime.proof", "mac.json"):
        manifest["devices"]["ios"]["proofs"]["ime"] = write(
            target, (root / name).read_bytes()
        )
        with pytest.raises(ValueError):
            check()
    target.unlink()
    target.symlink_to(root / "mac.json")
    with pytest.raises(ValueError):
        check()

"""Validate pinned af-device-trial/1 exports for review. Never assert device authenticity."""

import json
import math
import os
import re
import stat
from hashlib import sha256
from pathlib import Path

from forecast_io import Parser, ensure, fields, instant, invalid, run

ACTIONS = {
    "ios": ("large_text", "touch", "ime"),
    "android": ("large_text", "touch", "ime"),
    "mac": ("safari", "voiceover"),
}
FLAGS = ("physical", "passed", "proof_authenticity_verified", "production_approved")
MAX_JSON = 64 * 1024
MAX_PROOF = 64 * 1024 * 1024


def _read(directory, name, expected, *, proof=False):
    """Only fixed, locally constructed filenames. Hash the same bytes we consume."""
    ensure(isinstance(expected, str) and re.fullmatch("[0-9a-f]{64}", expected))
    limit = MAX_PROOF if proof else MAX_JSON
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    ensure(not (directory / name).is_symlink())
    with os.fdopen(os.open(directory / name, flags), "rb") as src:
        info = os.fstat(src.fileno())
        ensure(stat.S_ISREG(info.st_mode) and 0 < info.st_size <= limit)
        h = sha256()
        total = 0
        data = bytearray()
        while chunk := src.read(65536):
            total += len(chunk)
            ensure(total <= limit)
            h.update(chunk)
            if not proof:
                data.extend(chunk)
        ensure(total == info.st_size and h.hexdigest() == expected)
    if not proof:
        item = json.loads(
            data.decode("utf-8"), object_pairs_hook=fields, parse_constant=invalid
        )
        ensure(type(item) is dict)
        return item


def _int(n):
    ensure(type(n) is int and 0 < n <= 1000000)


def _order(seq, length):
    ensure(type(seq) is list and len(seq) == length)
    for i, x in enumerate(seq, 1):
        ensure(type(x) is int and x == i)


def _metrics(m):
    ensure(
        type(m) is dict
        and set(m) == {"width", "font_px", "lines", "height", "overflow"}
    )
    for field in ("width", "lines", "height"):
        _int(m[field])
    size = m["font_px"]
    ensure(
        type(size) in (float, int)
        and 0 < size <= 10000
        and math.isfinite(size)
        and m["overflow"] is False
    )


def _events(action, e):
    ensure(type(e) is dict)
    if action == "large_text":
        ensure(set(e) == {"before", "after"})
        b, a = e["before"], e["after"]
        _metrics(b)
        _metrics(a)
        ensure(a["font_px"] > b["font_px"] and a["width"] == b["width"])
    elif action == "touch":
        ensure(set(e) == {"hits", "smallest_target_px"})
        _order(e["hits"], 3)
        _int(e["smallest_target_px"])
        ensure(e["smallest_target_px"] >= 44)
    elif action == "ime":
        required = {"compositionstart", "compositionend", "composing", "matches"}
        ensure(required <= set(e) <= required | {"compositionupdate", "deferred_enter"})
        for k in set(e) - {"composing", "matches"}:
            _int(e[k])
        ensure(
            e["compositionstart"] == e["compositionend"]
            and e["composing"] is False
            and e["matches"] is True
        )
    elif action == "safari":
        ensure(
            set(e) == {"opened", "returned"}
            and e["opened"] is True
            and e["returned"] is True
        )
    else:
        ensure(action == "voiceover" and set(e) == {"order"})
        _order(e["order"], 4)


def _trial(item, device, version, candidate):
    ensure(
        set(item)
        == {
            "schema",
            "release",
            "device",
            "system_version",
            "candidate",
            "started",
            "finished",
            "origin",
            "actions",
            *FLAGS,
        }
    )
    ensure(item["schema"] == "af-device-trial/1" and item["release"] == "6.42.0")
    ensure(
        item["candidate"] == candidate
        and item["device"] == device
        and item["system_version"] == version
    )
    ensure(item["origin"] == "declared" and all(item[k] is False for k in FLAGS))
    ensure(instant(item["finished"]) > instant(item["started"]))
    rows = item["actions"]
    ensure(type(rows) is list and len(rows) == len(ACTIONS[device]))
    for action, row in zip(ACTIONS[device], rows, strict=True):
        ensure(
            type(row) is dict
            and set(row)
            == {"action", "events", "issues", "missing", "observer", "requires_review"}
        )
        ensure(
            row["action"] == action
            and row["issues"] == []
            and row["observer"] == "confirmed"
        )
        ensure(row["missing"] is False and row["requires_review"] is False)
        _events(action, row["events"])


def check(directory, candidate, manifest_sha256):
    root = Path(directory)
    ensure(root.is_dir() and not root.is_symlink())
    ensure(isinstance(candidate, str) and re.fullmatch("[0-9a-f]{40}", candidate))
    manifest = _read(root, "manifest.json", manifest_sha256)
    ensure(
        set(manifest) == {"schema", "candidate", "devices"}
        and manifest["schema"] == "af.device-bindings.1"
    )
    devices = manifest["devices"]
    ensure(
        manifest["candidate"] == candidate
        and type(devices) is dict
        and set(devices) == set(ACTIONS)
    )
    rows = []
    seen = {manifest_sha256}
    for dev, actions in ACTIONS.items():
        plan = devices[dev]
        ensure(
            type(plan) is dict and set(plan) == {"system_version", "trial", "proofs"}
        )
        version = plan["system_version"]
        ensure(
            isinstance(version, str)
            and re.fullmatch(r"[0-9]{1,4}(\.[0-9]{1,4}){0,3}", version)
        )
        exported = plan["trial"]
        ensure(isinstance(exported, str) and exported not in seen)
        trial = _read(root, dev + ".json", exported)
        _trial(trial, dev, version, candidate)
        seen.add(exported)
        proofs = plan["proofs"]
        ensure(type(proofs) is dict and set(proofs) == set(actions))
        for action in actions:
            proof = proofs[action]
            ensure(isinstance(proof, str) and proof not in seen)
            _read(root, dev + "-" + action + ".proof", proof, proof=True)
            seen.add(proof)
            rows.append(
                {
                    "device": dev,
                    "action": action,
                    "system_version": version,
                    "trial_sha256": exported,
                    "proof_sha256": proof,
                }
            )
    return {
        "schema": "af.device-review.1",
        "candidate": candidate,
        "manifest_sha256": manifest_sha256,
        "status": "manual_review_required",
        "evidence": rows,
        **dict.fromkeys(FLAGS, False),
    }


def main():
    parser = Parser(description=__doc__)
    parser.add_argument("directory")
    parser.add_argument("--candidate", required=True)
    parser.add_argument("--manifest-sha256", required=True)
    args = parser.parse_args()
    return check(args.directory, args.candidate, args.manifest_sha256)


if __name__ == "__main__":
    run(main)

"""Recheck the R21 candidate receipts, screenshots and optional native package offline."""

import hashlib
import json
import sys
import zipfile
from pathlib import Path

from bundle import render

BASE = Path(__file__).resolve().parents[1]
ROOT = BASE.parents[1]


def read(path):
    return json.loads((BASE / path).read_bytes())


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def code_digest():
    # Keep the paths in the same order as check_commercial_release.source_digest.
    entries = read("release/code.json")
    assert sorted(set(entries)) == entries
    h = hashlib.sha256()
    for name in sorted(entries, key=Path):
        p = ROOT / name
        assert p.resolve().is_relative_to(ROOT) and p.is_file()
        h.update(name.encode() + b"\x00" + bytes.fromhex(sha(p)))
    return {"files": len(entries), "sha256": h.hexdigest()}


def replay():
    if not __debug__:
        raise RuntimeError("Run verification without Python -O")
    ui = read("global/report.json")
    assert len(ui["checks"]) == len(ui["widths"]) == 18 and not ui["errors"]
    for key in (
        "createdAndQualifiedForDiscovery",
        "visitConfirmed",
        "projectRoleEnforced",
        "draftPreserved",
        "saved",
        "clipboardVerified",
        "isolated",
        "signedOut",
    ):
        assert ui[key] is True
    screens = {}
    for name, (width, full) in zip(ui["checks"], ui["widths"], strict=True):
        path = BASE / "global" / (name + ".png")
        image = path.read_bytes()
        assert image.startswith(b"\x89PNG\r\n\x1a\n") and width == full == int.from_bytes(
            image[16:20], "big"
        )
        screens[name] = sha(path)
    assert len(set(screens.values())) == len(list(BASE.rglob("*.png"))) == 18
    offline = read("release/offline.json")
    assert hashlib.sha256(render().encode()).hexdigest() == offline["html_sha256"]
    assert {r["width"] for r in offline["runs"]} == {390, 1440}
    assert all(
        r["languages"] == 2 and r["open_close"] == 36 and not r["errors"] and not r["requests_outside_page"]
        for r in offline["runs"]
    )
    sg = read("global/sg.json")
    assert sg["sha256"] == sha(ROOT / sg["source"])
    assert sg["checked_views"] == 3 * sg["synthetic_scenarios"] == 111
    assert (
        sg["views_with_checked_timestamps"] + sg["views_without_timestamps"] == 111
        and sg["private_marker_leaks"] == 0
    )
    cast = read("promises/contract.json")
    assert cast["stages"] == ["lead", "discovery", "qualified", "solution", "proposal", "won"]
    assert (
        cast["handoff_stage"] == "proposal"
        and cast["shift_preserved_start"]
        and not cast["authorised_to_send"]
    )
    assert cast["native_cases_created"] == 2 and cast["linked_native_cases"] == 1
    assert (
        cast["next_project_after_approval"]["sales"]["no_change"] == 1
        and not cast["next_project_after_revocation"]
    )
    batches = read("channels/public.json")["cohorts"]
    assert [sum(b[k] for b in batches) for k in ["fetched", "kept"]] == [100, 67]
    assert sum(b["totals"]["lot_rows"] for b in batches) == 161
    sys.path.insert(0, str(BASE / "channels"))
    from compare import compare

    observed = json.loads(json.dumps(compare(read("channels/comparison.json"))))
    assert observed == read("channels/comparison-summary.json")
    assert observed["attempted"] == 28 and observed["sum"]["checked"] == 26
    assert observed["sum"]["downloaded_amendments"] == 4 and observed["sum"]["amendments"] == 3
    assert sorted(observed["differences"].values()) == [["HTTP 429"], ["ValueError"]]
    replayed = read("channels/labels.json")
    assert replayed["source_sha256"] == sha(ROOT / "backend/app/services/commercial_channels_uk.py")
    assert replayed["sample_sha256"] == sha(BASE / "channels/comparison.json")
    assert replayed["case"]["notices"] == 21 and replayed["case"]["matched_cancelled_lot_rows"] == 185
    assert replayed["all_reconstructed"]["decision_screen"] == 35
    updates = read("people/contention.json")["rounds"]
    assert set(updates) == {"sqlite", "postgresql"}
    for checks in updates.values():
        assert [r["action"] for r in checks] == ["grant", "deny"] * 3
        assert all(r["ok"] == 1 and r["conflict"] == 7 and r["replay_new_revisions"] == 0 for r in checks)
    return screens


def package(archive=None):
    installs = [read("release/" + mode + ".json") for mode in ("install", "recover")]
    assert all(
        r["ok"] and not r["release_approved"] and r["environment"]["version"] == "2.252.2" for r in installs
    )
    assert installs[0]["archive_sha256"] == installs[1]["archive_sha256"]
    exercise = installs[1]["exercise"]
    assert (
        exercise["stale_acl_rejected"]
        and exercise["corruption"]["isolated"]
        and exercise["readonly"]["write_blocked"]
    )
    for name in ("empty", "restored", "rollback"):
        steps = exercise["paths"][name]["steps"]
        assert len(steps) == 7 and all(s["result"] == "passed" for s in steps)
    if archive:
        assert sha(archive) == installs[0]["archive_sha256"]
        with zipfile.ZipFile(archive) as z:
            assert z.testzip() is None
            assert json.loads(z.read("CANDIDATE.json"))["version"] == "2.252.2"
            assert len(set(z.namelist())) == len(z.namelist()) == exercise["files"] + 1
            for name in z.namelist():
                if name != "CANDIDATE.json":
                    assert z.read(name) == (ROOT / name).read_bytes(), name
    return installs[0]["archive_sha256"]


def main():
    from collections import Counter

    screenshots = replay()
    archive = package(Path(sys.argv[1]) if len(sys.argv) > 1 else None)
    suite = read("release/verified.json")
    assert suite["status"] == "passed" and suite["stable_tree"]
    assert suite["source_before"] == suite["source_after"] == code_digest()
    assert len(suite["steps"]) == 6 and all(step["exit_code"] == 0 for step in suite["steps"])
    assert not any(int(suite["backend"][k]) for k in ("failures", "errors", "skipped"))
    cases = suite["backend_cases"]
    assert len(cases) == int(suite["backend"]["tests"]) and all(c["status"] == "passed" for c in cases)
    front = suite["frontend_suites"]
    assert all(f["status"] == "passed" for f in front)
    count = sum(f["count"] for f in front)
    assert count == suite["frontend"]["numTotalTests"] == suite["frontend"]["numPassedTests"]
    features = read("release/installed-cases.json")
    assert features["archive_sha256"] == archive
    current = Counter(
        (c["suite"], c["name"])
        for c in cases
        if c["suite"].startswith("tests.test_r21_") or c["suite"].startswith("test_r21_")
    )
    assert current and current == Counter((c["suite"], c["name"]) for c in features["backend"])
    assert features["front"] == {
        Path(t["file"]).name: t["count"] for t in front if Path(t["file"]).name.startswith("r21-")
    }
    print(
        json.dumps(
            dict(
                version="2.252.2",
                backend=len(cases),
                frontend=count,
                excluded_files=len(suite["excluded_files"]),
                source=code_digest(),
                native_sha256=archive,
                native_checked=len(sys.argv) > 1,
                installed_backend=sum(current.values()),
                installed_frontend=sum(features["front"].values()),
                screen_count=len(screenshots),
                screens=screenshots,
                portable_html_sha256=read("release/offline.json")["html_sha256"],
            ),
            indent=2,
        )
    )


if __name__ == "__main__":
    main()

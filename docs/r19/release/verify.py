"""Offline verification for R19. Pass the optional native zip to compare each file."""

import hashlib
import io
import json
import re
import runpy
import shutil
import subprocess
import sys
import tempfile
import zipfile
from contextlib import redirect_stdout
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
ROOT = BASE.parents[1]


def read(name):
    return json.loads((BASE / name).read_bytes())


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def search():
    seal = read("search/seal.json")
    assert sha(BASE / "search/holdout.tsv") == seal["expected_sha256"]
    first = read("search/validation.json")
    assert first["bank_sha256"] == seal["expected_sha256"] and not first["passed"]
    old = seal["sha256"]
    boundary = read("search/boundary.json")
    patched = read("search/postfix.json")
    assert patched["input"] == first["bank_sha256"]
    assert sha(BASE / "search/boundary.tsv") == boundary["input"]
    current = boundary["implementation"]
    assert current == patched["implementation"]
    assert old.keys() == current.keys()
    changed = "backend/app/services/commercial_experience_boundary.py"
    assert [k for k in current if current[k] != old[k]] == [changed]
    for k in current:
        assert sha(ROOT / k) == current[k], k
    with tempfile.TemporaryDirectory() as folder:
        local = Path(folder) / changed
        local.parent.mkdir(parents=True)
        shutil.copyfile(ROOT / changed, local)
        subprocess.run(
            ["git", "apply", "-R", str(BASE / "search/material-guard.patch")], cwd=folder, check=True
        )
        assert sha(local) == old[changed]
    for variant in ("original", "transfer"):
        for study, count in [(boundary, 20), (patched, 40)]:
            group = study["trial"][variant]
            assert len(group["rows"]) == count
            assert not group["unsafe_options"]
            for k in ("baseline", "task", "final"):
                assert not group[k]["false_positives"]
                assert not any(not r["expected"] and (r[k]["top"] or r["offered"]) for r in group["rows"])
                assert [
                    r["index"] for r in group["rows"] if r["expected"] and r["expected"] == r[k]["top"]
                ] == group[k]["correct"]
        assert len(boundary["trial"][variant]["task"]["correct"]) == 8
        assert len(patched["trial"][variant]["final"]["correct"]) == 26
    return first["passed"]


def capture_checks():
    count = 0
    for name, directory in (
        ("service/report.json", "service"),
        ("radar/radar.json", "radar"),
        ("sales/report.json", "sales/screens"),
    ):
        data = read(name)
        assert not data["errors"]
        assert all(doc <= width + 1 for width, doc in data["widths"])
        count += len(data["checks"])
        for check in data["checks"]:
            image = BASE / directory / (check + ".png")
            if directory == "radar" and check not in ("timeline", "mobile", "attachment"):
                continue
            raw = image.read_bytes()
            assert raw.startswith(b"\x89PNG\r\n\x1a\n")
            expected = 390 if "mobile" in check else 1440
            if directory == "radar" and expected == 390:
                expected *= 2
            assert int.from_bytes(raw[16:20], "big") == expected
    assert count == 23
    assert len(list(BASE.rglob("*.png"))) == 20
    return count


def main():
    if not __debug__:
        raise RuntimeError("Run without Python -O")
    expected = [f"2.{i}.{j}" for i in range(219, 244) for j in (1, 2)]
    indices = []
    for group in ("search", "radar", "sales", "service"):
        page = (BASE / group / "README.md").read_text()
        indices.extend(re.findall(r"^\| (2\.\d+\.[12]) \|", page, re.M))
    assert indices == expected
    assert all(tag in (BASE / "README.md").read_text() for tag in expected)
    for page in BASE.rglob("*.md"):
        for link in re.findall(r"\]\(([^)]+)\)", page.read_text()):
            if ":" not in link and not link.startswith("#"):
                assert (page.parent / link.split("#")[0]).is_file(), (page, link)
    switched = search()
    with redirect_stdout(io.StringIO()):
        runpy.run_path(str(BASE / "radar/recount.py"))
    holdout = read("radar/next.json")
    audit = runpy.run_path(str(BASE / "radar/audit_next.py"))
    assert holdout["counts"] == audit["recount"](holdout)
    for name, digest in holdout["manifest"]["frozen"].items():
        assert sha(ROOT / name) == digest, name
    count = capture_checks()
    calendar = read("service/calendars.json")
    for name, digest in calendar["input"].items():
        assert sha(ROOT / "src/components/commercial" / name) == digest
    figures = read("service/figures.json")
    assert sha(ROOT / "backend/app/services/commercial_impact.py") == figures["sha256"]
    assert all(read("service/visibility.json").values())
    suite = read("release/verified.json")
    assert suite["status"] == "passed" and suite["stable_tree"]
    assert suite["source_before"] == suite["source_after"]
    assert len(suite["steps"]) == 6 and not any(s["exit_code"] for s in suite["steps"])
    assert suite["frontend"]["numTotalTests"] == suite["frontend"]["numPassedTests"]
    assert not any(int(suite["backend"][k]) for k in ("failures", "errors", "skipped"))
    installs = [read("release/" + mode + ".json") for mode in ("install", "recover")]
    assert all(r["ok"] and not r["release_approved"] for r in installs)
    assert installs[0]["archive_sha256"] == installs[1]["archive_sha256"]
    exercise = installs[1]["exercise"]
    assert (
        exercise["stale_acl_rejected"]
        and exercise["corruption"]["isolated"]
        and exercise["readonly"]["write_blocked"]
    )
    for path in ("empty", "restored", "rollback"):
        steps = exercise["paths"][path]["steps"]
        assert len(steps) == 7 and all(s["result"] == "passed" for s in steps)
    if len(sys.argv) > 1:
        archive = Path(sys.argv[1])
        assert sha(archive) == installs[0]["archive_sha256"]
        with zipfile.ZipFile(archive) as z:
            assert z.testzip() is None
            manifest = json.loads(z.read("CANDIDATE.json"))
            assert manifest["version"] == expected[-1]
            assert len(z.namelist()) == exercise["files"] + 1
            for name in z.namelist():
                if name != "CANDIDATE.json":
                    assert z.read(name) == (ROOT / name).read_bytes(), name
    print(
        json.dumps(
            dict(
                increments=len(indices),
                native_compared=len(sys.argv) > 1,
                native_entries_except_manifest=exercise["files"],
                browser_checks=count,
                published_screenshots=20,
                calendars=calendar["calendars"],
                cost_scenarios=figures["scenarios"],
                public_documents=sum(
                    len(read(p)["rows"]) for p in ("../r18/radar/public.json", "radar/fresh.json")
                )
                + len(holdout["manifest"]["rows"])
                - holdout["counts"]["duplicates"],
                second_cohort=holdout["counts"]["priority"],
                search_default_switch_passed=switched,
                backend=int(suite["backend"]["tests"]),
                frontend=suite["frontend"]["numPassedTests"],
                archive_sha256=installs[0]["archive_sha256"],
            ),
            indent=2,
        )
    )


if __name__ == "__main__":
    main()

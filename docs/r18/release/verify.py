"""Verify the R18 evidence bundle from a checkout, offline. Optional native zip as argv[1]."""
import hashlib
import json
from pathlib import Path
import re
import runpy
import sys
import zipfile

BASE = Path(__file__).resolve().parents[1]
ROOT = BASE.parents[1]


def read(name):
    return json.loads((BASE / name).read_bytes())


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    if not __debug__:
        raise RuntimeError("Run without Python -O")
    expected = [f"2.{i}.{j}" for i in range(194, 219) for j in (1, 2)]
    indices = []
    for group in ("search", "radar", "presales", "service"):
        page = (BASE / group / "README.md").read_text()
        indices.extend(re.findall(r"^\| (2\.\d+\.[12]) \|", page, re.M))
    assert indices == expected
    main_table = (BASE / "README.md").read_text()
    assert all(tag in main_table for tag in expected)
    for page in BASE.rglob("*.md"):
        for link in re.findall(r"\]\(([^)]+)\)", page.read_text()):
            if ":" not in link and not link.startswith("#"):
                assert (page.parent / link.split("#")[0]).is_file(), (page, link)
    seal = read("search/seal.json")
    assert sha(BASE / "search/holdout.tsv") == seal["expected_sha256"]
    for name, digest in seal["sha256"].items():
        assert sha(ROOT / name) == digest, name
    study = read("search/validation.json")
    assert study["bank_sha256"] == seal["expected_sha256"] and study["count"] == 40
    tally = runpy.run_path(str(BASE / "radar/recount.py"))["recount"]
    public = read("radar/public.json")
    assert tally(public) == read("radar/results.json")
    captures = 0
    for name, directory in (("service/report.json", "service"), ("radar/radar.json", "radar"),
                            ("presales/report.json", "presales/screens")):
        data = read(name)
        assert not data["errors"] and len(data["checks"]) == len(data["widths"])
        for check, (width, document) in zip(data["checks"], data["widths"]):
            raw = (BASE / directory / (check + ".png")).read_bytes()
            assert raw.startswith(b"\x89PNG\r\n\x1a\n") and document <= width + 1
            scale = 2 if directory == "radar" and width == 390 else 1
            assert int.from_bytes(raw[16:20], "big") == width * scale
            captures += 1
    stress = read("service/schedule.json")
    assert sha(ROOT / "src/components/commercial/r18-plan.ts") == stress["source_sha256"]
    suite = read("release/verified.json")
    assert suite["status"] == "passed" and suite["stable_tree"]
    assert suite["source_before"] == suite["source_after"]
    assert not any(s["exit_code"] for s in suite["steps"])
    assert suite["frontend"]["numTotalTests"] == suite["frontend"]["numPassedTests"]
    assert not any(int(suite["backend"][k]) for k in ("failures", "errors", "skipped"))
    installs = [read("release/" + mode + ".json") for mode in ("install", "recover")]
    assert all(r["ok"] and not r["release_approved"] for r in installs)
    assert installs[0]["archive_sha256"] == installs[1]["archive_sha256"]
    if len(sys.argv) > 1:
        archive = Path(sys.argv[1])
        assert sha(archive) == installs[0]["archive_sha256"]
        with zipfile.ZipFile(archive) as z:
            assert z.testzip() is None
            manifest = json.loads(z.read("CANDIDATE.json"))
            assert manifest["version"] == expected[-1]
            for name in z.namelist():
                if name != "CANDIDATE.json":
                    assert z.read(name) == (ROOT / name).read_bytes(), name
    print(json.dumps({
        "increments": len(indices), "native_compared": len(sys.argv) > 1,
        "browser_checks": captures, "graphs": stress["graphs"],
        "domestic_distinct_documents": len(public["rows"]),
        "search_default_switch_passed": study["summary"]["passed"],
        "backend": int(suite["backend"]["tests"]), "frontend": suite["frontend"]["numPassedTests"],
        "archive_sha256": installs[0]["archive_sha256"],
    }, indent=2))


if __name__ == "__main__":
    main()

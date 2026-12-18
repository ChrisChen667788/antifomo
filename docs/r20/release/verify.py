"""Recheck the R20 candidate receipts, screenshots and optional native package offline."""

import hashlib
import json
import re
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


def captures():
    current = read("ux/report.json")["verified"]
    assert current["rows"] == 10 and current["today"] == 1 and all(current.values())
    project = read("project/report.json")["project"]
    assert project["tools"] == 17 and project["retained_project"] and project["focus_restored"]
    assert all(read("organization/report.json")["duty"].values())
    global_ui = read("global/report.json")
    assert global_ui["no_external_action"] and global_ui["english"] and global_ui["escapeFocus"]
    page = (BASE / "showcase.html").read_text()
    seen = {}
    for group, count in (("ux", 9), ("organization", 5), ("project", 5), ("global", 2), ("ux/before", 2)):
        data = read(f"{group}/report.json")
        assert len(data["checks"]) == len(data["widths"]) == count and not data["errors"]
        for name, (width, doc) in zip(data["checks"], data["widths"], strict=True):
            assert width in (390, 1440) and 0 < doc <= width
            path = f"{group}/{name}.png"
            image = BASE / path
            raw = image.read_bytes()
            assert raw.startswith(b"\x89PNG\r\n\x1a\n")
            assert int.from_bytes(raw[16:20], "big") == width, path
            if group == "ux/before":
                assert sha(BASE / f"ux/{name}.png") != sha(image)
            else:
                assert page.count(f'"{group}/{name}"') == 1, name
            seen[path] = sha(image)
    assert len(seen) == len(list(BASE.rglob("*.png"))) == 23
    assert len(set(seen.values())) == 23
    return seen


def capacity():
    runs = []
    for path in ("baseline", "capacity"):
        d = read(f"organization/{path}.json")
        assert d["other_space_http"] == 403
        assert d["seed"] == {"live": 80, "private_account_source": 10, "expired": 10}
        calls = {}
        for role, size in (("sa", 80), ("requester", 100)):
            r = d[role]
            assert r["unique"] == size and not any(r[k] for k in ("missing", "duplicates", "unexpected"))
            assert [p["page"] for p in r["pages"]] == list(range(1, size // 20 + 1))
            assert all(p["rows"] == 20 for p in r["pages"])
            calls[role] = sum(p["selects"] for p in r["pages"])
        runs.append(calls)
    assert runs == [dict(sa=3600, requester=4499), dict(sa=2406, requester=3470)]
    for scenario, sa, first in (("team-before", 3600, 653), ("team", 2622, 506)):
        data = read(f"organization/{scenario}.json")
        assert data["live_requesters"] == 10 and data["other_space_http"] == 403
        check = {}
        for who, rows, count in (("sa", 80, sa), ("requester", 28, first)):
            result = data[who]
            assert result["unique"] == rows == sum(t["rows"] for t in result["pages"])
            assert not any(result[k] for k in ("missing", "duplicates", "unexpected"))
            assert sum(t["selects"] for t in result["pages"]) == count
            check[who] = count
        runs.append(check)
    return dict(single=runs[:2], team=runs[2:])


def main():
    if not __debug__:
        raise RuntimeError("Run without Python -O")
    expected = [f"2.{i}.{j}" for i in range(244, 247) for j in (1, 2)]
    assert re.findall(r"^\| (2\.\d+\.[12]) \|", (BASE / "README.md").read_text(), re.M) == expected
    for page in BASE.rglob("*.md"):
        for link in re.findall(r"\]\(([^)]+)\)", page.read_text()):
            if ":" not in link and not link.startswith("#"):
                assert (page.parent / link.split("#")[0]).is_file(), (page, link)
    screens = captures()
    offline = read("release/offline.json")
    assert offline["offline"] and not offline["problems"]
    assert [(v["width"], v["height"], v["scheme"], v["images"]) for v in offline["checks"]] == [
        (1440, 990, "light", 23),
        (390, 844, "dark", 23),
    ]
    times = read("global/time.json")
    assert times["sha256"] == sha(ROOT / "src/components/commercial/r20-handoff-data.ts")
    assert times["hours"] == 49 * len(times["windows"])
    assert times["comparisons"] == times["hours"] * len(times["coverage"]) == 4312
    suite = read("release/verified.json")
    assert suite["status"] == "passed" and suite["stable_tree"]
    assert suite["source_before"] == suite["source_after"] == code_digest()
    assert len(suite["steps"]) == 6 and all(step["exit_code"] == 0 for step in suite["steps"])
    assert not any(int(suite["backend"][k]) for k in ("failures", "errors", "skipped"))
    cases = suite["backend_cases"]
    assert all(c["status"] == "passed" for c in cases)
    assert len(cases) == int(suite["backend"]["tests"])
    front = suite["frontend_suites"]
    assert all(f["status"] == "passed" for f in front)
    count = sum(f["count"] for f in front)
    assert count == suite["frontend"]["numTotalTests"] == suite["frontend"]["numPassedTests"]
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
            assert json.loads(z.read("CANDIDATE.json"))["version"] == expected[-1]
            assert len(set(z.namelist())) == len(z.namelist()) == exercise["files"] + 1
            assert "public/commercial-art/relay-20.webp" in z.namelist()
            for name in z.namelist():
                if name != "CANDIDATE.json":
                    assert z.read(name) == (ROOT / name).read_bytes(), name
    print(
        json.dumps(
            dict(
                version=expected[-1],
                increments=len(expected),
                native_compared=len(sys.argv) > 1,
                native_entries_except_manifest=exercise["files"],
                archive_sha256=installs[0]["archive_sha256"],
                queue_selects=capacity(),
                backend=len(cases),
                frontend=count,
                source=suite["source_before"],
                time_comparisons=times["comparisons"],
                browser_checks=len(screens) - 2,
                previous_screens=2,
                portable_html_sha256=hashlib.sha256(render().encode()).hexdigest(),
                screenshots=screens,
            ),
            indent=2,
        )
    )


if __name__ == "__main__":
    main()

"""Verify the candidate offline. Optional arguments are the native zip and portable tour."""

import json
import re
import sys
from collections import defaultdict
from hashlib import sha256
from pathlib import Path
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
DOCS = HERE.parent
ROOT = HERE.parents[2]


def read(name):
    return json.loads((HERE / name).read_text())


def fingerprint(path):
    return sha256(path.read_bytes()).hexdigest()


def code():
    names = read("code.json")
    assert names == sorted(set(names))
    h = sha256()
    for name in sorted(names, key=Path):
        p = ROOT / name
        assert (
            p.is_file() and not p.is_symlink() and p.resolve().is_relative_to(ROOT)
        ), name
        h.update(name.encode() + b"\x00" + sha256(p.read_bytes()).digest())
    return {"files": len(names), "sha256": h.hexdigest()}


def screens(portable):
    ui, collection = read("../ui/report.json"), read("offline.json")
    assert len(ui["checks"]) == len(ui["widths"]) == 31 and not ui["errors"]
    assert all(
        ui[k] is True
        for k in (
            "draftPreserved",
            "projectRoleEnforced",
            "isolated",
            "visitConfirmed",
            "signedOut",
            "clipboardVerified",
        )
    )
    assert all(
        ui["r22"][k] is True
        for k in ("correction", "queued", "pinAndResume", "localOnly")
    )
    assert set(ui["checks"]) == set(collection["screens"])
    for name, (viewport, content) in zip(ui["checks"], ui["widths"], strict=True):
        png = DOCS / "ui" / (name + ".png")
        assert content == viewport == int.from_bytes(png.read_bytes()[16:20], "big")
        assert fingerprint(png) == collection["screens"][name]
    assert sum(k.startswith("r22-") for k in ui["checks"]) == 13
    assert fingerprint(DOCS / "showcase.html") == collection["relative"]
    if portable:
        assert fingerprint(portable) == collection["single"]
    assert {(v["type"], v["width"]) for v in collection["views"]} == {
        (t, w) for t in ("single", "relative") for w in (390, 1440)
    }
    for v in collection["views"]:
        assert (
            not v["failed"]
            and v["count"] == 31
            and v["zoom"]
            and v["reset"]
            and v["wrap"]
        )
    return len(ui["checks"])


def native(archive):
    a, b = read("install.json"), read("recover.json")
    assert (
        a["archive_sha256"]
        == b["archive_sha256"]
        == read("installed-cases.json")["archive_sha256"]
    )
    for item in (a, b):
        assert (
            item["ok"]
            and not item["release_approved"]
            and item["environment"]["version"] == "2.302.2"
        )
        assert all(item["environment"]["checks"].values())
    x = b["exercise"]
    assert (
        x["readonly"]["write_blocked"]
        and x["stale_acl_rejected"]
        and x["corruption"]["isolated"]
    )
    for path in ("empty", "restored", "rollback"):
        p = x["paths"][path]
        assert (
            p["expected_steps"] == p["steps_passed"] == 7
            and not p["network_connects"]
            and not p["memory_requests"]
        )
    if archive:
        assert fingerprint(archive) == a["archive_sha256"]
        with ZipFile(archive) as z:
            assert len(z.namelist()) == len(set(z.namelist())) == x["files"] + 1
            assert json.loads(z.read("CANDIDATE.json"))["version"] == "2.302.2"
            for f in z.namelist():
                if f != "CANDIDATE.json":
                    path = (ROOT / f).resolve()
                    assert (
                        path.is_relative_to(ROOT) and z.read(f) == path.read_bytes()
                    ), f
    return a["archive_sha256"]


def index(tests):
    modules = [
        ("bids", "投标核对"),
        ("deals", "客户推进"),
        ("service", "验收与服务"),
        ("coaching", "我的待办与岗位带教"),
    ]
    lines = [
        "# 2.253–2.302 · 逐版核验",
        "",
        "以下按业务任务列出集成候选中的后端用例。每个版本均有直接对应的通过记录。参数化用例按实际执行次数计入，名称只列一次。各模块还有前端交互测试，见[验收说明](README.md)。",
    ]
    ordered = []
    for module, title in modules:
        lines.extend(
            [
                "",
                f"## [{title}](../{module}/README.md)",
                "",
                "| 版本 | 本版交付 | 通过数 | 后端用例 |",
                "| --- | --- | ---: | --- |",
            ]
        )
        for n, task in re.findall(
            r"^\| 2\.(\d{3}) \| ([^|]+)",
            (DOCS / module / "README.md").read_text(),
            re.MULTILINE,
        ):
            version = int(n)
            ordered.append(version)
            detail = task.strip()
            if detail.startswith("**"):
                detail = detail.split("**")[1].rstrip("。")
            cases = tests[version]
            assert cases, version
            names = "<br>".join(f"`{x}`" for x in sorted(set(cases)))
            lines.append(f"| 2.{n} | {detail} | {len(cases)} | {names} |")
    assert ordered == sorted(tests) == list(range(253, 303))
    return "\n".join(lines) + "\n"


def main():
    if not __debug__:
        raise ValueError("Run without -O")
    trial = read("trial.json")
    assert trial["one_project"] and trial["synthetic"] and not trial["external_action"]
    assert len(set(trial["roles"])) == 7
    assert len(set(trial["checkpoints"])) == 17
    assert [v for v in trial["checkpoints"] if v.startswith("stage_")] == [
        "stage_discovery",
        "stage_qualified",
        "stage_solution",
        "stage_proposal",
        "stage_won",
    ]
    assert {"stage", "handoff", "signed", "paid"} <= set(trial["changed_fields"])
    assert "reopen_invalidated_renewal_handoff" in trial["checkpoints"]
    groups = read("node.json")
    assert [g["group"] for g in groups] == [
        "competitive:monitor:test",
        "public_url_guard",
    ]
    for g in groups:
        assert g["counts"]["tests"] == g["counts"]["pass"] == len(g["cases"])
        assert not any(g["counts"][k] for k in ("fail", "skipped", "cancelled", "todo"))
    suite = read("verified.json")
    assert suite["status"] == "passed" and suite["stable_tree"]
    assert suite["source_before"] == suite["source_after"] == code()
    assert len(suite["steps"]) == 6 and not any(x["exit_code"] for x in suite["steps"])
    allcases = suite["backend_cases"]
    assert len(allcases) == int(suite["backend"]["tests"])
    assert all(x["status"] in ("passed", "skipped") for x in allcases)
    skipped = {x["name"] for x in allcases if x["status"] == "skipped"}
    assert len(skipped) == int(suite["backend"]["skipped"])
    pg = read("pg/result.json")
    assert pg["passed"] == len(pg["entries"]) == 12
    assert all(
        t["migration"] == "20261213_0052" and t["revisions"] for t in pg["entries"]
    )
    for name, value in pg["source_sha256"].items():
        assert fingerprint(ROOT / "backend" / name) == value
    supplemental = set()
    for f in ["pg/migration.json", "pg/envelope.json"]:
        item = read(f)
        file, name = item["test"].split("::")
        assert (
            item["status"] == "passed"
            and item["passed"] == item["tests"] == 1
            and not sum(item[k] for k in ("failures", "errors", "skipped"))
        )
        assert fingerprint(ROOT / file) == item["test_sha256"]
        assert any(
            c["name"] == name and c["suite"].endswith(Path(file).stem) for c in allcases
        )
        supplemental.add(name)
    assert skipped <= supplemental
    cases = defaultdict(list)
    for c in allcases:
        if c["suite"].split(".")[-1].startswith("test_r22_"):
            assert c["status"] == "passed"
            cases[int(re.match(r"^test_(\d{3})_", c["name"])[1])].append(c["name"])
    installed = read("installed-cases.json")
    newcases = sorted(n for values in cases.values() for n in values)
    assert installed["backend"] == newcases
    assert all(t["test"] in newcases for t in pg["entries"])
    front = suite["frontend"]
    fs = suite["frontend_suites"]
    assert all(t["status"] == "passed" for t in fs)
    assert (
        sum(t["count"] for t in fs) == front["numTotalTests"] == front["numPassedTests"]
    )
    current = {
        Path(t["file"]).name: t["count"]
        for t in fs
        if Path(t["file"]).name.startswith("r22-")
    }
    assert len(current) == 4 and current == installed["frontend"]
    write = "--index" in sys.argv[1:]
    args = [Path(v) for v in sys.argv[1:] if v != "--index"]
    package = native(args[0] if args else None)
    count = screens(args[1] if len(args) > 1 else None)
    table = index(cases)
    if write:
        (HERE / "versions.md").write_text(table)
    assert (HERE / "versions.md").read_text() == table
    print(
        json.dumps(
            {
                "version": "2.302.2",
                "milestones": len(cases),
                "backend_main": len(allcases) - len(skipped),
                "backend_supplemental": len(skipped),
                "backend_unique": len(allcases),
                "frontend": front["numPassedTests"],
                "excluded_files": len(suite["excluded_files"]),
                "r22_backend": len(newcases),
                "r22_frontend": sum(current.values()),
                "pg_overlap": len(pg["entries"]),
                "node": sum(len(g["cases"]) for g in groups),
                "workflow_checkpoints": len(trial["checkpoints"]),
                "screen_count": count,
                "source": code(),
                "native_sha256": package,
                "checked_native": bool(args),
                "checked_portable": len(args) > 1,
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()

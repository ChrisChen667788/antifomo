"""Capture the file set selected by the repository check and installed-case identities."""

import ast
import json
import sys
import xml.etree.ElementTree as ET
from hashlib import sha256
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
src = ROOT / "scripts/check_commercial_release.py"


def files():
    # Read the two literal selections. Importing the runner would start a second run.
    module = ast.parse(src.read_text())
    (digest,) = [
        f
        for f in module.body
        if isinstance(f, ast.FunctionDef) and f.name == "source_digest"
    ]
    (mapping,) = [
        ast.literal_eval(n)
        for n in ast.walk(digest)
        if isinstance(n, ast.Dict)
        and any(isinstance(k, ast.Constant) and k.value == "src" for k in n.keys)
    ]
    paths = {
        p
        for root, patterns in mapping.items()
        for pattern in patterns
        for p in (ROOT / root).rglob(pattern)
    }
    (fixed,) = [
        ast.literal_eval(n)
        for n in ast.walk(digest)
        if isinstance(n, ast.Tuple)
        and any(
            isinstance(k, ast.Constant) and k.value == "package.json" for k in n.elts
        )
    ]
    paths.update(ROOT / name for name in fixed)
    h = sha256()
    names = []
    for p in sorted(paths):
        if (
            p.is_symlink()
            or not p.is_file()
            or set(p.parts) & {".venv", "node_modules", "__pycache__"}
        ):
            continue
        name = p.relative_to(ROOT).as_posix()
        h.update(name.encode() + bytes([0]) + sha256(p.read_bytes()).digest())
        names.append(name)
    assert {"files": len(names), "sha256": h.hexdigest()} == json.loads(
        (HERE / "verified.json").read_text()
    )["source_after"]
    return sorted(names)


def installed(folder):
    tree = ET.parse(folder / "installed-back.xml")
    cases = tree.findall(".//testcase")
    assert cases and not any(list(t) for t in cases)
    front = json.loads((folder / "installed-front.json").read_text())
    assert front["success"] and front["numTotalTests"] == front["numPassedTests"]
    assert all(f["status"] == "passed" for f in front["testResults"])
    return {
        "backend": sorted(t.get("name").split("[")[0] for t in cases),
        "frontend": {
            Path(f["name"]).name: len(f["assertionResults"])
            for f in front["testResults"]
        },
        "archive_sha256": json.loads((folder / "install.json").read_text())[
            "archive_sha256"
        ],
    }


if __name__ == "__main__":
    data = installed(Path(sys.argv[1]))
    for filename, value in [("code", files()), ("installed-cases", data)]:
        (HERE / (filename + ".json")).write_text(json.dumps(value, indent=2) + "\n")

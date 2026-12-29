"""Prepare and exercise a local, pinned macOS CPython 3.11 installation offline."""

import argparse
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic

HERE = Path(__file__).resolve().parent
LOCK = HERE.parents[1] / "backend/requirements-r15.lock"
SANDBOX = Path("/usr/bin/sandbox-exec")
CHECK = HERE / "check_offline.py"


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def digest(path):
    h = sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def norm(name):
    return re.sub(r"[._-]+", "-", name).lower()


def inventory(folder):
    """Exact closure including all Python dependencies. No source builds or URLs."""
    pins = {
        norm(k): v
        for k, v in re.findall(
            r"^([A-Za-z0-9_.-]+)==(\S+)", LOCK.read_text(), re.MULTILINE
        )
    }
    require(folder.is_dir() and not folder.is_symlink() and pins, "invalid_media")
    rows = {}
    for path in sorted(folder.glob("*.whl")):
        parts = path.name[:-4].split("-")
        require(
            len(parts) in (5, 6)
            and all(re.fullmatch(r"[a-zA-Z0-9._+!]+", s) for s in parts)
            and path.is_file()
            and not path.is_symlink(),
            "invalid_wheel",
        )
        package = norm(parts[0])
        require(package not in rows and pins.get(package) == parts[1], "unexpected_pin")
        rows[package] = {"file": path.name, "sha256": digest(path), "version": parts[1]}
    require(rows.keys() == pins.keys(), "missing_wheel")
    return {
        "schema": "af.enterprise.offline-media.1",
        "lock": digest(LOCK),
        "wheels": rows,
    }


def raw(data):
    return (json.dumps(data, sort_keys=True, indent=2, allow_nan=False) + "\n").encode()


def verify(folder, approved_sha256):
    before = inventory(folder)
    require(sha256(raw(before)).hexdigest() == approved_sha256, "media_changed")
    return before


def safe_base():
    path = Path(os.getenv("AF_OFFLINE_TMP", "/private/tmp")).resolve(strict=True)
    require(
        path.is_dir()
        and not any(c in str(path) for c in ('"', chr(92), chr(10), chr(13))),
        "invalid_offline_root",
    )
    return path


def _runner(stage, argv, *, cwd, env, timeout=900):
    try:
        result = subprocess.run(
            argv,
            cwd=cwd,
            env=env,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            timeout=timeout,
            check=False,
        )
    except subprocess.TimeoutExpired:
        raise ValueError(stage + "_timeout") from None
    # No raw diagnostics. Some commands include local paths, metadata or case identifiers.
    require(result.returncode == 0, stage + "_failed")
    return result.stdout


def install(folder, medium, work):
    uv = shutil.which("uv")
    require(uv and Path(uv).is_absolute(), "missing_uv")
    target = work / "runtime"
    require(not target.exists() and not target.is_symlink(), "existing_environment")
    env = {
        "HOME": str(work),
        "CFFIXED_USER_HOME": str(work),
        "TMPDIR": str(work),
        "UV_CACHE_DIR": str(work / "uv-cache"),
        "LANG": "en_US.UTF-8",
        "PATH": "/usr/bin:/bin",
    }
    policy = f'(version 1)(allow default)(deny network*)(deny file-write*)(allow file-write* (subpath "{work}") (literal "/dev/null"))'
    command = [str(SANDBOX), "-p", policy]
    opts = [uv, "--offline", "--no-config", "--no-python-downloads"]
    python = str(target / "bin/python")

    def launch(name, args):
        return _runner(name, [*command, *args], cwd=work, env=env)

    probe = """import socket,errno
with socket.socket() as sock:
    assert sock.connect_ex(('127.0.0.1',1)) in (errno.EPERM,errno.EACCES)
"""
    launch("network_probe", [sys.executable, "-IB", "-c", probe])
    launch("venv", [*opts, "venv", "--python", sys.executable, str(target)])
    listing = """import sys,json,importlib.metadata as m
assert sys.prefix!=sys.base_prefix and sys.version_info[:2]==(3,11)
print(json.dumps([[d.name,d.version] for d in m.distributions()]))
"""

    def packages():
        values = json.loads(launch("inventory", [python, "-IB", "-c", listing]))
        rows = {norm(k): v for k, v in values}
        require(len(rows) == len(values), "duplicate_distribution")
        return rows

    require(not packages(), "nonempty_environment")
    # Copy into the private workspace, verify the bytes actually consumed, and only install these files.
    wheels = work / "wheels"
    wheels.mkdir()
    inputs = []
    for info in medium["wheels"].values():
        wheel = wheels / info["file"]
        shutil.copyfile(folder / info["file"], wheel)
        require(digest(wheel) == info["sha256"], "media_changed")
        inputs.append(str(wheel))
    launch(
        "install",
        [
            *opts,
            "pip",
            "install",
            "--no-index",
            "--no-build",
            "--no-deps",
            "--link-mode",
            "hardlink",
            "--python",
            python,
            *inputs,
        ],
    )
    launch("dependencies", [*opts, "pip", "check", "--python", python])
    require(
        packages() == {k: v["version"] for k, v in medium["wheels"].items()},
        "installed_version_mismatch",
    )
    return python


def exercise(folder, approved_sha256):
    require(sys.platform == "darwin" and SANDBOX.is_file(), "requires_macos_sandbox")
    require(
        sys.version_info[:2] == (3, 11) and sys.flags.isolated and __debug__,
        "requires_isolated_python_311",
    )
    base = safe_base()
    medium = verify(folder, approved_sha256)
    with TemporaryDirectory(prefix="af547-", dir=base) as tmp:
        work = Path(tmp).resolve()
        start = monotonic()
        python = install(folder, medium, work)
        elapsed = monotonic()
        output = work / "journey.json"
        # check_offline launches its own network-denied sandbox and a fresh profile.
        env = {
            "PATH": os.environ["PATH"],
            "HOME": str(Path.home()),
            "TMPDIR": str(work),
            "AF_OFFLINE_TMP": str(base),
            "AF_OFFLINE_TIMEOUT": "1200",
            "AF_OFFLINE_VISIT": "1",
            "LANG": "en_US.UTF-8",
        }
        _runner(
            "journey",
            [python, "-IB", str(CHECK), "--output", str(output)],
            cwd=work,
            env=env,
            timeout=1500,
        )
        data = json.loads(output.read_bytes())
        spec = importlib.util.spec_from_file_location("check_offline", CHECK)
        check = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(check)
        check.validate(data)
        check.validate_visit(data)
        return {
            "schema": "af.enterprise.offline.1",
            "synthetic": True,
            "production_accepted": False,
            "fresh_python_install": True,
            "python_runtime_preinstalled": True,
            "office_and_poppler_preinstalled": True,
            "package_count": len(medium["wheels"]),
            "media_sha256": approved_sha256,
            "lock_sha256": medium["lock"],
            "install_ms": round((elapsed - start) * 1000),
            "journey_ms": round((monotonic() - elapsed) * 1000),
            "install_sandbox": "macOS deny network*",
            "journey": data,
        }


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("mode", choices=("catalog", "accept"))
    cli.add_argument("wheels", type=Path)
    cli.add_argument("--sha256")
    cli.add_argument("--output", required=True, type=Path)
    a = cli.parse_args()
    require(not a.output.exists() and not a.output.is_symlink(), "output_exists")
    if a.mode == "catalog":
        data = inventory(a.wheels)
    else:
        require(
            a.sha256 and re.fullmatch("[0-9a-f]{64}", a.sha256),
            "approved_digest_required",
        )
        data = exercise(a.wheels, a.sha256)
    with a.output.open("xb") as f:
        f.write(raw(data))
    print(digest(a.output))


if __name__ == "__main__":
    main()

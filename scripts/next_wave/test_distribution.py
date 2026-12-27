import json
import subprocess
from pathlib import Path

import verify_distribution as dist

A = "a" * 40
B = "b" * 40


def snapshot(sha=A, branch="main"):
    return dist.refs(
        f"ref: refs/heads/{branch}\tHEAD\n{sha}\tHEAD\n{sha}\trefs/heads/main\n{sha}\trefs/heads/master\n"
    )


def test_stale_mirror_is_never_green():
    assert dist.evaluate(A, "github", snapshot())["state"] == "aligned"
    assert dist.evaluate(A, "atomgit", snapshot(B))["state"] == "different_commit"
    assert dist.evaluate(A, "atomgit", snapshot(A, "master"))["state"] == "ref_mismatch"


def test_modelscope_requires_both_heads():
    seen = snapshot(B, "master")
    seen["refs/heads/main"] = A
    assert dist.evaluate(A, "modelscope", seen)["state"] == "ref_mismatch"

    def missing(*args):
        raise ValueError("no object")

    assert (
        dist.evaluate(A, "modelscope", snapshot(B, "master"), missing)["state"]
        == "unverified_tree"
    )


def test_ref_failure_isolated_and_error_redacted():
    def runner(cmd, *args):
        if cmd == "rev-parse":
            return A
        if "github.com" in args[1]:
            return f"ref: refs/heads/main\tHEAD\n{A}\tHEAD\n{A}\trefs/heads/main\n"
        raise ValueError("private upstream output")

    result = dist.check(A, runner)
    assert not result["aligned"] and result["sites"]["github"]["state"] == "aligned"
    assert "private" not in json.dumps(result)


def test_exact_tree_policy(tmp_path: Path):
    def run(*args):
        return (
            subprocess.check_output(
                [
                    "git",
                    "-c",
                    "user.email=test@example.invalid",
                    "-c",
                    "user.name=Fixture",
                    "-c",
                    "commit.gpgSign=false",
                    *args,
                ],
                cwd=tmp_path,
            )
            .decode()
            .strip()
        )

    def commit(name, data):
        (tmp_path / name).write_text(data)
        run("add", name)
        run("commit", "-qm", "sample")
        return run("rev-parse", "HEAD")

    run("init", "-q")
    origin = commit("package.json", '{"version":"3.0.0-rc.1"}')
    ms = commit("README.md", "mirror")
    assert dist.compare(origin, ms, tmp_path)["aligned"]
    other = commit("worker.py", "print(42)")
    modified = dist.compare(origin, other, tmp_path)
    assert not modified["aligned"] and modified["unexpected_changes"] == 1

    assert dist.relationship(origin, ms, tmp_path) == "ahead"
    assert dist.relationship(other, origin, tmp_path) == "behind"
    assert dist.relationship(other, other, tmp_path) == "same"
    assert dist.relationship(other, B, tmp_path) == "unknown"
    run("checkout", "-qb", "alternative", origin)
    alt = commit("preview.md", "parallel")
    assert dist.relationship(other, alt, tmp_path) == "diverged"
    assert dist.relationship("--all", alt, tmp_path) == "unknown"

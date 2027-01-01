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

    # Nested galleries require absolute URLs on ModelScope. A caption change,
    # a different image, missing file or changed mode must still fail comparison.
    (tmp_path / dist.GALLERY).parent.mkdir(parents=True)
    text = "[Guide](../../guide.md) ![Review](proof.png) [Top](#top) [Web](https://example.org)"
    base = commit(dist.GALLERY, text)
    expected = (
        "[Guide](https://modelscope.cn/models/haozi667788/antifomo/file/view/master/docs/guide.md) "
        "![Review](https://modelscope.cn/api/v1/models/haozi667788/antifomo/repo?"
        "Revision=master&FilePath=docs/media/rc11/proof.png) [Top](#top) [Web](https://example.org)"
    )
    adapted = commit(dist.GALLERY, expected)
    assert dist.compare(base, adapted, tmp_path)["aligned"]
    for change in (expected + "!", expected.replace("proof.png", "other.png")):
        assert not dist.compare(base, commit(dist.GALLERY, change), tmp_path)["aligned"]
    commit(dist.GALLERY, expected)
    run("update-index", "--chmod=+x", dist.GALLERY)
    run("commit", "-qm", "changed mode")
    assert not dist.compare(base, run("rev-parse", "HEAD"), tmp_path)["aligned"]
    run("rm", "--cached", "-q", dist.GALLERY)
    run("commit", "-qm", "removed gallery")
    assert not dist.compare(base, run("rev-parse", "HEAD"), tmp_path)["aligned"]


def test_gallery_rewrite_is_idempotent():
    original = (dist.ROOT / dist.GALLERY).read_text(encoding="utf-8")
    transformed = dist.modelscope_gallery(original)
    assert "FilePath=docs/media/rc11/evidence.png" in transformed
    assert dist.modelscope_gallery(transformed) == transformed
    assert "file/view/master/README.en.md" in transformed


def test_logic_gallery_is_an_exact_rewrite_only(tmp_path: Path):
    def run(*args):
        return subprocess.check_output(["git", *args], cwd=tmp_path).decode().strip()

    def stage(path, content):
        target = tmp_path / path
        target.parent.mkdir(exist_ok=True, parents=True)
        target.write_text(content, encoding="utf8")
        run("add", "--", path)

    def compare():
        return dist.compare(base, run("write-tree"), tmp_path)

    gallery = "docs/media/logic-24/gallery.md"
    assert dist.GALLERIES == {dist.GALLERY, gallery}
    assert dist.GALLERIES.isdisjoint(dist.ADAPTED)
    text = (
        "[Guide](../../logic-wave/README.md#trial) "
        "[![Review](./payment.gif)](payment.mp4) ![Result](verified.png) "
        "[Capture](../../../scripts/next_wave/capture_release.mjs) "
        "[Top](#start) [Web](https://example.org)"
    )
    raw = (
        "https://modelscope.cn/api/v1/models/haozi667788/antifomo/"
        "repo?Revision=master&FilePath="
    )
    media = raw + "docs/media/logic-24/"
    expected = (
        "[Guide](https://modelscope.cn/models/haozi667788/antifomo/file/view/"
        "master/docs/logic-wave/README.md#trial) "
        f"[![Review]({media}payment.gif)]({media}payment.mp4) "
        f"![Result]({media}verified.png) "
        f"[Capture]({raw}scripts/next_wave/capture_release.mjs) "
        "[Top](#start) [Web](https://example.org)"
    )
    assert dist.modelscope_gallery(text, gallery) == expected
    assert dist.modelscope_gallery(expected, gallery) == expected
    run("init", "-q")
    stage("package.json", '{"version":"3.0.0-rc.12"}')
    stage(dist.GALLERY, "![Proof](proof.png)")
    legacy = run("write-tree")
    stage(gallery, text)
    base = run("write-tree")
    stage(dist.GALLERY, dist.modelscope_gallery("![Proof](proof.png)"))
    stage(gallery, expected)
    assert compare() == {
        "version": "3.0.0-rc.12",
        "presentation_changes": 2,
        "unexpected_changes": 0,
        "aligned": True,
    }
    # The mirror may not add a gallery absent from its GitHub source.
    assert not dist.compare(legacy, run("write-tree"), tmp_path)["aligned"]
    for altered in (
        expected + "\n",
        expected.replace("verified.png", "another.png"),
        expected.replace("logic-24/", "rc11/"),
        expected.replace("payment.mp4", "handoff.mp4"),
        expected.replace("master", "main"),
        expected.replace("[Guide]", "[Edited]"),
    ):
        stage(gallery, altered)
        assert compare()["unexpected_changes"] == 1
    stage(gallery, expected)
    run("update-index", "--chmod=+x", gallery)
    assert not compare()["aligned"]
    run("update-index", "--chmod=-x", gallery)
    assert compare()["aligned"]
    stage("docs/media/logic-25/gallery.md", expected)
    assert compare()["unexpected_changes"] == 1
    run("rm", "-qf", "--cached", "docs/media/logic-25/gallery.md", gallery)
    assert not compare()["aligned"]


def test_gitcode_is_verified_independently(monkeypatch):
    # A stale or unnamed fourth endpoint cannot inherit a passing AtomGit check.
    monkeypatch.setattr(dist, "relationship", lambda base, head: "behind")
    sites = {name: snapshot(A, branch) for name, (_, branch) in dist.HOSTS.items()}
    assert set(sites) == {"github", "atomgit", "gitcode", "modelscope"}

    def runner(cmd, *args):
        if cmd == "rev-parse":
            return A
        name = next(key for key, (url, _) in dist.HOSTS.items() if url == args[1])
        return "".join(
            f"ref: {value}\tHEAD\n" if key == "default" else f"{value}\t{key}\n"
            for key, value in sites[name].items()
        )

    original = dist.evaluate

    def observe(base, name, remote):
        return original(base, name, remote, lambda *_: {"aligned": True})

    monkeypatch.setattr(dist, "evaluate", observe)
    assert dist.check(A, runner)["aligned"]
    sites["gitcode"] = snapshot(B)
    report = dist.check(A, runner)
    assert not report["aligned"]
    assert report["sites"]["gitcode"]["state"] == "different_commit"
    assert report["sites"]["atomgit"]["state"] == "aligned"
    sites["gitcode"] = snapshot(A, "master")
    assert dist.check(A, runner)["sites"]["gitcode"]["state"] == "ref_mismatch"

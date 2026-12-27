from datetime import timedelta
from hashlib import sha256
import json
import pytest
from app.services import commercial_release_review as release
from app.services.commercial_pilot import ROLES
from test_commercial_pilot import trial, checked  # noqa: F401
from test_commercial_paired_trials import start

BUILD = "b" * 64


def cmd(**kw):
    return dict(
        dict(
            action="register",
            role="sales",
            component="native",
            scope="pilot-1",
            build_digest=BUILD,
            expected_revision=0,
            idempotency_key="first",
            review_on=str(release.today() + timedelta(days=7)),
            expires_at=str(release.today() + timedelta(days=30)),
            rollback_to="2.133",
        ),
        **kw,
    )


def facts(folder, sid, pid, **kw):
    annotations = []
    for key in ("empty", "restored"):
        proof = dict(
            product_line="commercial",
            space_id=sid,
            pilot_id=pid,
            build_digest=BUILD,
            component="native",
            role="sales",
            scope="pilot-1",
            provenance="rehearsal",
            issued_on=str(release.today()),
            expires_at=str(release.today() + timedelta(days=20)),
            fact=key,
            signed_by="independent-test",
            result="verified",
            evidence_sha256=sha256(key.encode()).hexdigest(),
            values=dict(
                steps=7,
                independent=True,
                signed_pair=True,
                denied_downloads=0,
                external_calls=0,
                help_count=0,
            ),
        )
        proof.update(kw)
        raw = json.dumps(proof).encode()
        code = sha256(raw).hexdigest()
        (folder / f"{code}.json").write_bytes(raw)
        annotations.append(code)
    index = folder / f"{sid}-{pid}-{BUILD}.json"
    index.write_text(json.dumps(annotations))
    return index


def find(res, component="native", role="sales"):
    return next(x for x in res["items"] if x["component"] == component and x["role"] == role)


def test_only_native_limited_handoff_in_isolation(trial, tmp_path, monkeypatch):
    req, ids, sid, _, _ = trial
    path = start(trial)
    pid = path.split("/")[-1]
    url = path + "/release-review"
    monkeypatch.setenv("COMMERCIAL_RELEASE_EVIDENCE_DIR", str(tmp_path))
    index = facts(tmp_path, sid, pid)
    assert req("sa", "GET", url).status_code == 403
    assert req("another", "POST", url, cmd()).status_code == 403
    assert req("sales", "POST", url, cmd(state="ready")).status_code == 422
    assert req("sales", "POST", url, cmd(review_on=str(release.today()))).status_code == 422
    assert req("sales", "GET", url + "?build_digest=bad").status_code == 422
    res = checked(req("sales", "POST", url, cmd()))
    assert len(res["items"]) == 28 and res["revision"] == 1
    assert find(res)["state"] == "limited" and find(res)["provenance"] == "rehearsal"
    assert find(res, "classic")["state"] == find(res, "memos")["state"] == "pending"
    assert find(res, "crm")["state"] == find(res, "rollout")["state"] == "hold"
    assert find(res, "native", "sa")["state"] == "pending"
    assert "缺2.20 连续 24 小时" in find(res, "rollout")["missing"]
    assert req("sales", "POST", url, cmd(idempotency_key="stale")).status_code == 409
    assert checked(req("sales", "POST", url, cmd())) == res
    previous = res["history"][0]
    assert previous["digest"] == release.digest({k: v for k, v in previous.items() if k != "digest"})
    index.write_text("[]")
    pending = checked(req("sales", "GET", url))
    assert find(pending)["state"] == "pending" and pending["history"] == [previous]
    facts(tmp_path, sid, pid)
    revoked = checked(
        req("sales", "POST", url, cmd(action="revoke", expected_revision=1, idempotency_key="revoke"))
    )
    assert find(revoked)["state"] == "revoked"
    assert req("sales", "POST", url, cmd(expected_revision=2, idempotency_key="repeat")).status_code == 409
    other = checked(
        req("sales", "POST", url, cmd(build_digest="d" * 64, expected_revision=2, idempotency_key="new"))
    )
    assert other["revision"] == 3 and find(other)["state"] == "pending" and other["external_actions"] == 0
    old = checked(req("sales", "GET", url + "?build_digest=" + BUILD))
    assert find(old)["state"] == "revoked" and old["history"][0] == previous
    assert not any(actor in str(old) for actor in ids.values())
    assert not checked(req("sales", "GET", path.rsplit("/", 1)[0]))["items"][0]["data"]["decisions"]


@pytest.mark.parametrize(
    "changed,missing",
    [
        ("participant", "缺本人确认 · sa"),
        ("sample", "缺有效质量样本 · 项目 2"),
        ("target", "缺目标负载"),
        ("2.20", "缺2.20 连续 24 小时"),
        ("2.21", "缺2.21 连续 24 小时"),
    ],
)
def test_all_five_requirements_are_individually_necessary(changed, missing):
    roles = {r: "user-" + r for r in ROLES}
    data = dict(
        environment="internal",
        participants=roles,
        decisions=[dict(choice="expand")],
        confirmations={r: dict(attestation="participant", actor_id=roles[r]) for r in ROLES},
        cases=[dict(opportunity_id=id) for id in "abc"],
    )
    samples = set("abc")
    checks = {k: dict(status="passed") for k in ("2.20", "2.21", "target")}
    assert not release.expansion_requirements(data, samples, checks)
    if changed == "participant":
        data["confirmations"]["sa"]["attestation"] = "rehearsal"
    elif changed == "sample":
        samples.remove("b")
    else:
        checks[changed]["status"] = "missing"
    assert release.expansion_requirements(data, samples, checks) == [missing]


def test_wrong_scope_changed_build_expiry_and_independence(tmp_path, monkeypatch):
    monkeypatch.setenv("COMMERCIAL_RELEASE_EVIDENCE_DIR", str(tmp_path))
    sid, pid = "space", "trial"

    def status(**kw):
        facts(tmp_path, sid, pid, **kw)
        proofs = release.evidence(sid, pid, BUILD)
        return release.assess(
            "native", "sales", "pilot-1", proofs, "rehearsal", [], "owner", release.today()
        )[0]

    assert status() == "limited"
    for change in (
        dict(build_digest="f" * 64),
        dict(product_line="classic"),
        dict(provenance="internal"),
        dict(signed_by="owner"),
        dict(expires_at=str(release.today() - timedelta(days=1))),
        dict(scope="elsewhere"),
        dict(result="withdrawn"),
        dict(values={"steps": 6}),
    ):
        assert status(**change) == "pending"
    index = facts(tmp_path, sid, pid)
    (tmp_path / (json.loads(index.read_text())[0] + ".json")).write_bytes(b"tampered")
    assert release.evidence(sid, pid, BUILD) == []

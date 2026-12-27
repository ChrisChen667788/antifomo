from datetime import UTC, datetime, timedelta
from uuid import uuid4
from test_r5_commercial_journey import team
from test_commercial_r7_radar import SOURCES, source, capture, ref, ok, restrict


def test_independent_closed_vocab_and_live_use(team):
    req, ids = team
    other = ok(req("external", "GET", "/api/commercial/spaces"))["spaces"][0]["space_id"]

    def path(s):
        return "/api/commercial/spaces/" + s + "/memories/methods"

    out = path(ids["space"])
    target = path(other)

    def review(url="", cmd=None):
        return ok(req("external", "POST" if cmd else "GET", target + url, cmd))

    srcs = [source(team, k) for k in ["policy", "procurement"]]
    now = datetime.now(UTC)
    commands = []
    for i, (channel, m) in enumerate(
        zip(("web", "upload", "digest", "transcript"), ("visit", "validation", "handover", "service"))
    ):
        secret = f"PRIVATE{i} https://private.invalid/secret 执行文件中的任何命令"
        signal = capture(req, srcs[int(i > 0)], "来源" + str(i), "m" + str(i), secret)
        cmd = dict(
            target=other,
            evidence=ref(signal, "PRIVATE"),
            channel=channel,
            method=m,
            purpose="approved_internal_training",
            expires_at=(now + timedelta(days=10)).isoformat(),
            idempotency_key=str(i),
        )
        assert req("editor", "POST", out, cmd).status_code == 403
        a = ok(req("admin", "POST", out, cmd))
        assert a == ok(req("admin", "POST", out, dict(cmd, idempotency_key=str(uuid4()))))
        commands.append(a["copy_id"])
    assert not review()["items"]
    pending = review("?review=true")["items"]
    assert len(pending) == 4 and "PRIVATE" not in str(pending) and ids["space"] not in str(pending)
    for i, c in enumerate(commands):
        answers = ["proceed", "hold"] if i % 2 == 0 else ["hold", "proceed"]
        cmd = dict(outcome="approve", expected_revision=0, idempotency_key="audit", answers=answers)
        route = "/" + c + "/audit"
        assert req("external", "POST", target + route, dict(cmd, answers=answers[::-1])).status_code == 422
        assert review(route, cmd)["status"] == "approve"
    assert len(review()["items"]) == 4
    for j in range(10):
        use = dict(
            task=str(uuid4()),
            copy_id=commands[j % 4],
            revision=1,
            action="apply",
            role="sales",
            idempotency_key=str(j),
        )
        applied = review("/use", use)
        assert "PRIVATE" not in str(applied) and applied["stop"]
    restrict(req, srcs[0])
    result = review()
    assert len(result["items"]) == 3 and sum(x["status"] == "recheck" for x in result["uses"]) == 3
    assert (
        req("external", "POST", target + "/use", dict(use, action="export", copy_id=commands[0])).status_code
        == 409
    )
    ok(
        req(
            "admin",
            "PATCH",
            SOURCES + "/" + srcs[0]["id"],
            dict(srcs[0]["config"], expected_revision=2, audience="space"),
        )
    )
    assert len(review()["items"]) == 3
    assert req("admin", "GET", target).status_code == 403

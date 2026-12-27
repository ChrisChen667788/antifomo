"""Only for the disposable r16_pipeline_fixture team."""

from datetime import timedelta


def seed(call, path, case, client, accounts, headers):
    from app.services.commercial_r12_success import business_date

    result = client.post(
        "/api/commercial/auth/login", json={k: accounts["service"][k] for k in ("username", "password")}
    )
    result.raise_for_status()
    headers["service"] = {"Authorization": "Bearer " + result.json()["access_token"]}
    url = path.replace("service-cases", "success-plans")
    row = call(
        "service",
        "POST",
        url,
        dict(
            ticket=dict(id=case["id"], revision=case["revision"]),
            title="接口回执复测与续约",
            commitments=["复核回执完整性", "保留失败样本"],
            expected_revision=0,
            idempotency_key="plan",
        ),
    )
    url += "/" + row["id"]
    for fields in [
        dict(action="targets", adoption=70, reliability=90),
        *[
            dict(
                action="observe",
                active=9 - i,
                eligible=10,
                successful=60 - i,
                requests=60,
                observed_on=str(business_date() - timedelta(days=i)),
                evidence=f"合成回执核查批次 {9 - i}",
            )
            for i in (3, 1)
        ],
    ]:
        row = call(
            "service",
            "POST",
            url,
            dict(
                idempotency_key="step-" + str(row["revision"]), expected_revision=row["revision"], **fields
            ),
        )

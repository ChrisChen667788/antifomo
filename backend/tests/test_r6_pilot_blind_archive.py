"""Check the ordinary pilot export and successful-request retry projections against the live trial."""

import io
import json
from zipfile import ZipFile

from test_commercial_pilot import checked, pilot_payload, prepare, trial


def test_one_vote_remains_blind_in_zip_and_retry_after_source_revision(trial):
    req, ids, sid, _, _ = trial
    signal, projects = prepare(trial)
    base = f"/api/commercial/spaces/{sid}/pilot"
    state = checked(
        req("sales", "POST", base, pilot_payload(ids, projects, "rehearsal"))
    )
    url = base + "/" + state["id"]
    for role in ids:
        state = checked(
            req(
                role,
                "POST",
                url + "/confirm",
                {
                    "expected_revision": state["revision"],
                    "idempotency_key": role,
                    "attestation": "rehearsal",
                    "note": "合成四岗确认",
                },
            )
        )
    span = signal["spans"][0]
    pair = {
        "expected_revision": state["revision"],
        "idempotency_key": "comparison",
        "capability": "harness",
        "opportunity_id": projects[0],
        "source": {
            "signal_id": signal["id"],
            "revision_id": signal["revision_id"],
            "span_id": span["id"],
            "quote": span["text"],
        },
        "question": "哪段原文要求核查现场设备？",
        "provenance": "rehearsal",
        "baseline": {"answer": "待复核", "latency_ms": 5, "cost_fen": 1},
        "candidate": {"answer": "详见设备条款", "latency_ms": 12, "cost_fen": 2},
    }
    state = checked(req("sales", "POST", url + "/option-comparisons", pair))
    vote = {
        "comparison_id": state["data"]["option_comparisons"][0]["id"],
        "idempotency_key": "vote",
        "expected_revision": state["revision"],
        "a": "correct",
        "b": "insufficient",
        "reason": "据原文独立判断",
    }
    vote_result = checked(req("sa", "POST", url + "/option-votes", vote))
    assert "methods" not in vote_result["data"]["option_comparisons"][0]

    def all_exported_pairs():
        response = req("sales", "GET", base + "/archive")
        assert response.is_success, response.text
        pairs = []
        with ZipFile(io.BytesIO(response.content)) as bundle:
            manifest = json.loads(bundle.read("manifest.json"))
            for obj in manifest["objects"]:
                if obj["id"] != state["id"]:
                    continue
                for token in set(obj["views"].values()):
                    pairs.extend(
                        json.loads(bundle.read("blobs/" + token))["data"].get(
                            "option_comparisons", []
                        )
                    )
        return pairs

    archived = all_exported_pairs()
    assert archived and all(
        not ({"methods", "measurements", "votes"} & set(p)) for p in archived
    )
    next_signal = checked(
        req(
            "sales",
            "POST",
            "/api/intelligence/sources/" + signal["source_id"] + "/imports",
            {
                "idempotency_key": "replace-clause",
                "title": signal["title"],
                "url": signal["url"],
                "authorization_ref": "synthetic",
                "body": "更新后须核对设备的型号及授权批次。",
            },
        )
    )["signals"][0]
    assert next_signal["revision_id"] != signal["revision_id"]
    # Saved receipt can be retried, but stale quoted content is removed from each role's current projection.
    assert not checked(req("sa", "POST", url + "/option-votes", vote))["data"][
        "option_comparisons"
    ]
    assert not checked(req("sales", "POST", url + "/option-comparisons", pair))["data"][
        "option_comparisons"
    ]
    assert not all_exported_pairs()

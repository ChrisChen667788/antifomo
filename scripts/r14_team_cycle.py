"""Two-week R13 pilot extended with reviewed local skills. Pass --mode candidate --out FILE."""

import json
import os
import tempfile
from collections import Counter
from contextlib import ExitStack
from dataclasses import replace
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
from uuid import UUID

os.environ["COMMERCIAL_MEMORY_CONFIG_PATH"] = ""
from r13_team_trial import ARGS, DAYS, PROJECTS, app, check, run
from test_commercial_memory_role_workflows import review_procedure

# Each question occurs exactly once in the four simulated projects.
CASES = [
    (
        "权限审计",
        "授权样本",
        "这单先问谁拍板？",
        "电子版能不能交？",
        "现场怎么证明做到了？",
        "客户何时能停机？",
    ),
    (
        "检索留痕",
        "检索记录",
        "立项的钱归哪个部门管？",
        "缺证明时能直接答应吗？",
        "接手后要拿什么复测？",
        "报障后该向谁反馈？",
    ),
    (
        "运维审计",
        "告警记录",
        "首访先找哪位预算负责人？",
        "标书里让补的报告怎么核？",
        "验收怎么按追踪号回放？",
        "回访怎么避开维护窗口？",
    ),
    (
        "采购审计",
        "审批记录",
        "找谁核实经费？",
        "本包要求和我们的回复有出入怎么办？",
        "投标时答应的如何核对？",
        "第一次回电话前查什么？",
    ),
]
ROLES = ["销售", "售前", "交付", "服务"]
ARTIFACTS = ["首访下一步", "内部条款核对项", "接收复核理由", "工单首响记录"]


def instructions(index):
    topic, sample, *_ = CASES[index - 1]
    return [
        (
            "首访预算负责人",
            "意向尚未核实",
            "未见正式采购安排时，先核实立项窗口",
            f"首访请预算负责人确认{topic}的经费归口和立项窗口。",
        ),
        (
            "标包要求核对",
            "准备本包响应",
            "缺证明或原文变更时退回补证",
            f"对照标包要求和现行答疑核对{topic}材料，缺证明时补证。",
        ),
        (
            "追踪号回放验收",
            "接收签发承诺",
            "版本不符时退回移交",
            f"核对签发版本，验收时按追踪号回放一份{sample}。",
        ),
        (
            "回访维护窗口",
            "接到工单",
            "维护窗口未经确认时暂停安排",
            f"回访先核实{topic}维护窗口和联系人，记录遗留事项。",
        ),
    ]


def read_outputs(c, send, sa):
    root, w = c["root"], c["w"]
    meetings = send(sa, "GET", root + "/meetings")["items"]
    assert len(meetings) == 1
    book = send("delivery", "GET", w["url"])
    assert len(book["criteria"]) == 1
    projects = send("service", "GET", root + "/delivery-projects")["items"]
    project = next(p for p in projects if p["id"] == c["freeze"]["id"])
    item = next(t for t in project["data"]["items"] if t["id"] == c["item"]["id"])
    case = send(sa, "GET", root + "/service-cases/" + c["case"])
    replies = [e for e in case["data"]["events"] if e["action"] == "respond"]
    assert len(replies) == 1
    return [
        meetings[0]["data"]["next_action"],
        book["criteria"][0]["check"],
        item["review_reason"],
        replies[0]["note"],
    ]


def enable_plugin(send, index, space_id, pid, evidence, address):
    from app.services.commercial_memory_transport import MemoryBindingSettings

    if index == 1:
        send(
            "delivery",
            "PUT",
            "/api/organization/profile",
            {
                "space_id": space_id,
                "expected_revision": 0,
                "idempotency_key": "r14-cycle-profile",
                "profile": {
                    "name": "合成商业团队",
                    "domains": [{"key": "ai", "name": "企业数字化"}],
                    "memory_policy": {
                        "memmy_enabled": False,
                        "memos_enabled": True,
                        "team_promotion_enabled": True,
                    },
                },
            },
        )
    binding = MemoryBindingSettings(
        provider="memos",
        enabled=True,
        binding_key=f"r14-cycle-{index}",
        space_id=space_id,
        project_id=pid,
        base_url=address[0],
        token=address[1],
        cube_id="r14-synthetic",
        remote_user_id="r14-synthetic",
        processing_authorized=True,
        query_export_enabled=True,
        record_export_enabled=True,
        approved_source_refs=(evidence,),
    )
    runtime = app.state.commercial_memory_runtime
    app.state.commercial_memory_runtime = replace(
        runtime,
        bindings=(*runtime.bindings, binding),
        opportunity_projects=(*runtime.opportunity_projects, (UUID(pid), UUID(pid))),
    )


def main():
    assert ARGS.mode == "candidate" and __debug__, "Run in candidate mode without -O"
    rows = []
    projects = {}
    began = datetime.now(timezone.utc)
    counts = Counter()
    plugin_path = os.environ.get("R14_CYCLE_PLUGIN_DIR")
    endpoints = {}
    probe_counts = Counter()
    log_paths = {}
    revoked = set()

    def exercise(day, i, c, request, space_id):
        sales, sa = f"s{i}", f"a{i}"
        authors = ["service", sales, sa, "delivery"]
        reviewers = ["delivery", "delivery", sales, sa]
        consumers = [sales, sa, "delivery", "service"]
        w = c["w"]
        root = f"/api/commercial/spaces/{space_id}/memories"
        scope = "?project_id=" + w["op"]["id"]

        def raw(actor, method, path, body=None):
            res = request(actor, method, path, body)
            counts[res.status_code] += 1
            return res

        def send(actor, method, path, body=None):
            return check(raw(actor, method, path, body))

        def search(k, query, where=scope):
            found = send(
                consumers[k],
                "POST",
                root + "/recall" + where,
                {"query": query, "limit": 4, "use_providers": bool(plugin_path)},
            )
            status = found["provider_status"]
            if status:
                assert plugin_path and status == {
                    "memos": "ranked_registered_ids_only"
                }, status
                probe_counts["searches"] += 1
                upstream = json.loads(log_paths[where].read_text().splitlines()[-1])
                assert query == upstream["query"]
                visible = [
                    x["id"]
                    for x in found["items"]
                    if x["retrieval_mode"] == "provider_ranked"
                ]
                assert [uid for uid in upstream["ids"] if uid not in revoked] == visible
                if revoked.intersection(upstream["ids"]):
                    probe_counts["searches_with_filtered_stale_ids"] += 1
            elif plugin_path and day in (2, 4, 7, 9) and not revoked:
                raise AssertionError("Provider skipped on a published project")
            assert (
                found["evidence_class"] == "reviewed_experience_not_authoritative_fact"
            )
            return found["items"]

        if day == 0:
            projects[i] = scope
            c["cards"] = []
            c["outcomes"] = []
            sig = w["notice"]
            evidence = {
                "resource_type": "evidence",
                "resource_id": sig["revision_id"],
                "revision": sig["version"],
                "content_digest": sig["content_sha256"],
            }
            if plugin_path:
                enable_plugin(send, i, space_id, w["op"]["id"], evidence, endpoints[i])
                log_paths[scope] = Path(temp) / str(i) / "queries.jsonl"
            config = send(sa, "GET", root + "/configuration" + scope)
            assert config["configured_providers"] == (["memos"] if plugin_path else [])
            assert config["local_source_guard_configured"]
            for k, (phrase, applies, stop, instruction) in enumerate(instructions(i)):
                # Follow the current MemoryPanel picker feed before using a known, authorized pin.
                choices = send(
                    authors[k], "GET", "/api/intelligence/signals?space_id=" + space_id
                )
                in_picker = sig["revision_id"] in {
                    item["revision_id"] for item in choices
                }
                primary = send(
                    authors[k], "GET", "/api/intelligence/signals/" + sig["id"]
                )
                assert primary["revision_id"] == sig["revision_id"]
                text = (
                    f"适用岗位：{ROLES[k]}\n适用情形：{applies}\n停止或转人工的条件：{stop}\n"
                    f"办理步骤：\n{instruction}\n交给下一岗的产物：{ARTIFACTS[k]}"
                )
                proposal = {
                    "audience": "project",
                    "destination": "memos" if plugin_path else "local",
                    "kind": "procedure",
                    "idempotency_key": f"r14-{i}-{k}",
                    "content": text,
                    "source_refs": [evidence],
                }
                if not in_picker and choices:
                    wrong = choices[0]
                    wrong_ref = {
                        "resource_type": "evidence",
                        "resource_id": wrong["revision_id"],
                        "revision": wrong["version"],
                        "content_digest": wrong["content_sha256"],
                    }
                    bad = dict(
                        proposal,
                        source_refs=[wrong_ref],
                        idempotency_key=f"wrong-{i}-{k}",
                    )
                    assert (
                        raw(
                            authors[k], "POST", root + "/candidates" + scope, bad
                        ).status_code
                        == 403
                    )
                record = send(
                    authors[k], "POST", root + "/candidates" + scope, proposal
                )
                c["cards"].append(record)
                assert record["status"] == "candidate" and not search(k, phrase)
                row = {
                    "case": i,
                    "project": PROJECTS[i - 1],
                    "author": authors[k],
                    "reviewer": reviewers[k],
                    "recipient": consumers[k],
                    "role": ROLES[k],
                    "output": ARTIFACTS[k],
                    "proposed_on": str(DAYS[day]),
                    "hidden_while_pending": True,
                    "picker_count": len(choices),
                    "primary_in_picker": in_picker,
                    "primary_detail_readable": True,
                    "unrelated_first_pick_denied": bool(not in_picker and choices),
                    "source_revision": evidence["revision"],
                    "source_sha256": evidence["content_digest"],
                    "memory_sha256": record["content_digest"],
                }
                c["outcomes"].append(row)
                rows.append(row)
            return

        cards, outcomes = c["cards"], c["outcomes"]
        if day == 1:
            for k, record in enumerate(cards):
                url = root + "/" + record["id"]
                reviewed = review_procedure(
                    raw, authors[k], reviewers[k], url, record, scope
                )
                assert reviewed["reviewer_user_id"] != reviewed["owner_user_id"]
                assert reviewed["status"] == "approved"
                assert len({authors[k], reviewers[k], consumers[k]}) == 3
                outcomes[k].update(
                    approved_on=str(DAYS[day]), independently_approved=True
                )
                if plugin_path:
                    receipt = send(reviewers[k], "POST", url + "/publish" + scope)
                    assert (
                        receipt["status"] == "written"
                        and receipt["remote_id_count"] == 1
                    )
                    outcomes[k]["published"] = True
                    probe_counts["published"] += 1
            return

        if day == 5:
            bundle = raw(
                sa, "GET", w["url"] + "/download?receipt_id=" + c["receipt"]["id"]
            )
            assert (
                bundle.is_success
                and sha256(bundle.content).hexdigest() == c["receipt"]["sha256"]
            )
            assert "提交可核验的审计报告。" in bundle.text
            c["approved_export"] = bundle.text
            return
        if day not in (2, 4, 7, 9):
            return
        k = (2, 4, 7, 9).index(day)
        record, row = cards[k], outcomes[k]
        question = CASES[i - 1][k + 2]
        phrase = instructions(i)[k][0]
        matches = search(k, question)
        ids = [x["id"] for x in matches]
        rank = ids.index(record["id"]) + 1 if record["id"] in ids else None
        assert set(ids) <= {card["id"] for card in cards}
        targeted = search(k, phrase)
        targeted_ids = [x["id"] for x in targeted]
        assert record["id"] in targeted_ids
        selected = targeted_ids.index(record["id"])
        hit = matches[0] if rank == 1 else targeted[selected]
        assert hit["content_digest"] == record["content_digest"]
        assert hit["source_refs"] == record["source_refs"]
        if not plugin_path:
            assert hit["retrieval_mode"] == "local_lexical"
        else:
            row.update(
                natural_provider_count=sum(
                    hit["retrieval_mode"] == "provider_ranked" for hit in matches
                ),
                keyword_provider_count=sum(
                    hit["retrieval_mode"] == "provider_ranked" for hit in targeted
                ),
                adopted_mode=hit["retrieval_mode"],
                keyword_rank=selected + 1,
            )
        instruction = hit["content"].split("办理步骤：\n", 1)[1].split("\n交给", 1)[0]
        other = projects[i % 4 + 1]
        outside = search(k, phrase, other)
        assert record["id"] not in {item["id"] for item in outside}
        assert (
            raw(consumers[k], "GET", root + "/" + record["id"] + other).status_code
            == 404
        )
        row.update(
            used_on=str(DAYS[day]),
            question=question,
            natural_rank=rank,
            natural_hit_count=len(ids),
            first_returned_role=matches[0]["content"].splitlines()[0] if ids else None,
            keyword=phrase,
            keyword_top1=selected == 0,
            used_retry=rank != 1,
            step_from_returned_card=instruction,
            source_pin_matched=True,
            other_project_hidden=True,
        )

        if k == 0:
            c["meeting_next_action"] = instruction
        elif k == 1:
            w["clause"]["check"] = instruction
        elif k == 2:
            c["handoff_review"] = instruction
        else:
            detail = c["root"] + "/service-cases/" + c["case"]
            case = send("service", "GET", detail)
            send(
                "service",
                "POST",
                detail + "/events",
                {
                    "expected_revision": case["revision"],
                    "action": "respond",
                    "note": instruction,
                    "idempotency_key": "respond-" + str(i),
                },
            )
            outputs = read_outputs(c, send, sa)
            bundle = raw(
                sa, "GET", w["url"] + "/download?receipt_id=" + c["receipt"]["id"]
            )
            assert bundle.status_code == 409
            assert all(text not in c["approved_export"] for text in outputs)
            for k, (card, outcome) in enumerate(zip(cards, outcomes)):
                assert outputs[k] == outcome["step_from_returned_card"]
                outcome.update(
                    output_verified_by=[sa, "delivery", "service", sa][k],
                    output_reread=True,
                    signed_export_excludes_internal_steps=True,
                )
                url = root + "/" + card["id"]
                feedback = {"outcome": "useful", "task_ref": f"r14-{i}-{k}"}
                first = send(consumers[k], "POST", url + "/feedback" + scope, feedback)
                again = send(consumers[k], "POST", url + "/feedback" + scope, feedback)
                assert first["memory_id"] == again["memory_id"] == card["id"]
                outcome["repeated_feedback_new_id"] = first["id"] != again["id"]
                result = send(
                    authors[k],
                    "POST",
                    url + "/revoke" + scope,
                    {"reason": "合成演练结束，停止推荐旧做法"},
                )
                assert result["status"] == "revoked"
                revoked.add(card["id"])
                if plugin_path:
                    receipt = send(authors[k], "GET", url + "/receipt" + scope)
                    assert receipt["status"] == "delete_pending"
                    probe_counts["delete_pending"] += 1
                assert raw(consumers[k], "GET", url + scope).status_code == 404
                assert card["id"] not in {
                    x["id"] for x in search(k, outcome["keyword"])
                }
                assert card["id"] not in {
                    x["id"] for x in send(consumers[k], "GET", root + scope)["items"]
                }
                outcome.update(
                    revoked_on=str(DAYS[day]),
                    revocation_hidden_in_list_detail_and_recall=True,
                )
            after = read_outputs(c, send, sa)
            for k, outcome in enumerate(outcomes):
                outcome["copied_text_still_in_output_after_revoke"] = (
                    after[k] == outputs[k]
                )

    with tempfile.TemporaryDirectory(prefix="r14-cycle-") as temp, ExitStack() as stack:
        if plugin_path:
            from r14_paired import bridge

            for i in range(1, 5):
                directory = Path(temp) / str(i)
                directory.mkdir()
                endpoints[i] = stack.enter_context(
                    bridge(Path(plugin_path).resolve(), directory)
                )
            assert len({address[0] for address in endpoints.values()}) == 4
        result = run(Path(temp), before_day=exercise)
        if plugin_path:
            logs = [path.read_text().splitlines() for path in log_paths.values()]
            assert probe_counts["searches"] == sum(map(len, logs))
            result["plugin"] = {
                **probe_counts,
                "isolated_bridges": len(endpoints),
                "queries_per_project": list(map(len, logs)),
                "runtime": json.loads((Path(temp) / "1/bridge.json").read_text()),
            }
    assert len(result["tasks"]) == 48 and all(t["success"] for t in result["tasks"])
    assert len(rows) == 16
    result.update(
        started_at=began.isoformat(),
        seed="R14-assisted-skill-cycle-v1"
        if plugin_path
        else "R14-local-skill-cycle-v1",
        scripted_skills=rows,
        scope=(
            "In-process HTTP with migrated SQLite. "
            + (
                "Isolated loopback MemOS skill plugin bridges. "
                if plugin_path
                else "No providers. "
            )
            + "Authenticated callers mimic manual transfer. "
            "Each project uses separate procedures linked to the primary notice. Approval is scripted. "
            "No natural-language generation. Repeated feedback is intentional. No employee participation."
        ),
        extra_calls_status=dict(counts),
        primary_visible_in_picker=sum(x["primary_in_picker"] for x in rows),
        unrelated_first_pick_denied=sum(x["unrelated_first_pick_denied"] for x in rows),
        natural_first=sum(x["natural_rank"] == 1 for x in rows),
        natural_empty=sum(not x["natural_hit_count"] for x in rows),
        natural_first_wrong=sum(
            x["natural_rank"] != 1 and bool(x["natural_hit_count"]) for x in rows
        ),
        targeted_first=sum(x["keyword_top1"] for x in rows),
        retry_count=sum(x["used_retry"] for x in rows),
        feedback_retries_with_new_id=sum(x["repeated_feedback_new_id"] for x in rows),
        copied_after_revoke=sum(
            x["copied_text_still_in_output_after_revoke"] for x in rows
        ),
    )
    ARGS.out.parent.mkdir(parents=True, exist_ok=True)
    ARGS.out.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    print({key: value for key, value in result.items() if isinstance(value, int)})


if __name__ == "__main__":
    main()

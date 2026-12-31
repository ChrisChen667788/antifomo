"""Synthetic, request-local handovers. No model, account or network is required."""

import json
from copy import deepcopy

from enterprise_obligations23 import refine, trace
from enterprise_structured import route
from test_enterprise_lifecycle import assert_consistent


def tasks(text, label, role="交付"):
    return [r for r in trace(text, role) if r["label"] == label]


def states(text, label):
    return [(r["owner"], r["status"]) for r in tasks(text, label)]


def check(text, expected, role="交付"):
    result = route(text, role=role)
    assert_consistent(text, result, expected)
    return result


def test_2300_owner_per_object():
    """分项归属｜同岗两项测算分别保留首次分句和当前状态"""
    text = "售前估算迁移人天，售前估算安装人天。迁移测算已提交。交接还有什么？"
    rows = tasks(text, "estimate")
    assert [(r["origin"], r["part"], r["status"]) for r in rows] == [
        (1, 3, "closed"),
        (2, 2, "active"),
    ]
    check(text, "estimate")


def test_2301_source_scoped_move():
    """转出岗匹配｜同一任务由两岗独立承担时仅移交指定岗的记录"""
    text = "售前估算安装工时，交付估算安装工时。售前把安装测算转给服务组。"
    assert states(text, "estimate") == [("服务", "transferred"), ("交付", "active")]
    check(text + "只看售前的待办。", "")
    check(text + "只看交付的待办。", "estimate")


def test_2302_unqualified_transfer():
    """转交歧义｜两岗各有同类待办时无来源的单项转交不覆盖双方"""
    text = "售前估算部署工时，销售估算巡检工时。测算转给服务组。"
    assert states(text, "estimate") == [("售前", "active"), ("销售", "active")]


def test_2303_aggregate_move():
    """整批转交｜明确全部转交时保留每项独立的起始位置"""
    text = "售前估算巡检人天，交付估算安装人天。工时测算全部转给服务组。"
    assert [(r["owner"], r["origin"], r["part"]) for r in tasks(text, "estimate")] == [
        ("服务", 1, 3),
        ("服务", 2, 3),
    ]


def test_2304_stale_sender():
    """过期转交｜第二次转交的发起岗已失去该任务时保留首次接手人"""
    text = "销售负责报价，销售把报价转给售前，销售又把报价转给服务。"
    (row,) = tasks(text, "estimate")
    assert (row["owner"], row["part"]) == ("售前", 2)


def test_2305_hypothetical_assignment():
    """附条件改派｜条件与后续结果分句都不能直接改变当前经办人"""
    text = "售前估算工时，如果明天客户同意，就把测算交给交付。"
    assert states(text, "estimate") == [("售前", "active")]
    check(text + "只看交付的待办。", "")


def test_2306_transfer_refusal():
    """拒绝接手｜明确拒绝转交后继续保留原岗位和原分句"""
    text = "交付负责修复登录故障，主管不同意把登录故障转给服务组。"
    assert tasks(text, "rework")[0]["part"] == 1
    check(text + "只看交付的待办。", "rework")


def test_2307_external_takeback():
    """外部转回｜外部接管期间从内部待办移除，转回指定岗时恢复"""
    text = "售前负责报价，报价转给客户自行处理。"
    assert states(text, "estimate") == [("外部", "external")]
    check(text + "交接还剩什么？", "")
    text += "报价转回销售组。"
    assert states(text, "estimate") == [("销售", "transferred")]
    check(text + "只看销售待办。", "estimate")


def test_2308_speaker_assignment():
    """本人接回｜只在明确交给本人时才用查看岗位解析接手人"""
    text = "服务组负责修复登录故障，登录故障转给我。"
    assert tasks(text, "rework", "售前")[0]["owner"] == "售前"
    assert tasks(text, "rework", "销售")[0]["owner"] == "销售"
    assert tasks(text.split("，")[0], "rework", "销售")[0]["owner"] == "服务"


def test_2309_joint_focus():
    """联合岗位视角｜只看两岗时保留两岗任务并排除第三岗"""
    text = "服务组负责返工，售前估算人天，销售负责合同外加项。只看销售和服务组的待办。"
    check(text, "scope rework", "售前")


def test_2310_quote_without_scope():
    """重新询价｜暂停后重新索价恢复估价，增购意向不推定免费扩项"""
    text = "客户提出增购巡检的询价，经理叫停。现在又要报价，请算下季度的服务费。"
    check(text, "estimate")
    assert tasks(text, "estimate")[0]["status"] == "active"


def test_2311_reprice_existing_sheet():
    """旧表重算｜沿用历史报价底稿和按新规模核价可在同一分句成立"""
    text = "报价改由售前组负责。请照上期项目的报价清单重新核一下总价。"
    check(text, "estimate reuse")
    assert {r["owner"] for r in trace(text)} == {"售前"}


def test_2312_asset_only():
    """报价材料｜索取旧报价模板不产生新的计价任务"""
    text = "交接时请沿用去年投标的报价模板。数字先不要改。"
    assert not tasks(text, "estimate")
    check(text, "reuse")


def test_2313_quote_after_closure():
    """已交稿后追版｜交稿和拒绝新版本结束原测算，明确重报可恢复"""
    text = "售前的安装工时测算已提交，客户说不再需要第二版。"
    check(text + "交接有哪些待办？", "")
    check(text + "今天客户又要求重新报价。交接有哪些待办？", "estimate")


def test_2314_price_assignment_is_not_receipt():
    """交稿与派工｜把测算交给某岗负责仍待测算，提交结果才结项"""
    text = "安装工时测算已交给交付负责。"
    assert states(text, "estimate") == [("交付", "transferred")]
    assert states(text + "交付已提交安装测算结果。", "estimate") == [("交付", "closed")]


def test_2315_no_optimistic_promise():
    """预计交稿｜未来的提交承诺不关闭已分配的报价"""
    text = "销售负责报价，预计明天提交报价。"
    assert states(text, "estimate") == [("销售", "active")]
    check(text + "交接还剩什么？", "estimate")


def test_2316_cancel_quote_only():
    """询价单独撤销｜撤销报价后仍保留明确要求整理的历史材料"""
    text = "售前要报价，服务组还要沿用去年的操作手册。客户撤销询价。交接要保留哪些事？"
    check(text, "reuse")


def test_2317_replace_one_asset():
    """部分换新｜同岗同时复用两种材料，重写其中一份不影响另一份"""
    text = "服务组要复用旧手册和旧脚本。手册改为从零编写。"
    assert states(text, "reuse") == [("服务", "closed"), ("服务", "active")]
    check(text + "只看服务组待办。", "reuse")


def test_2318_cancel_reuse_without_quote():
    """底稿停用｜取消旧材料沿用不撤销另行安排的报价"""
    text = "销售负责报价，售前沿用去年的模板。主管取消复用模板。交接有哪些任务？"
    check(text, "estimate")


def test_2319_costed_service_and_gate():
    """计价前提｜续服估价、旧清单和未确认数量三项并存"""
    text = "续约报价改由服务组负责，请照上期的运维清单核算新一年的服务费。客户还没确认网点数量。"
    check(text, "estimate reuse dependency")
    assert tasks(text, "dependency")[0]["condition"] == "data"


def test_2320_undo_withdrawal():
    """撤销撤回｜明确取消刚才的撤回决定时按原任务恢复"""
    text = "销售跟进合同外的培训加项。客户撤回，随后取消刚才的撤回。"
    (row,) = tasks(text, "scope")
    assert (row["origin"], row["part"], row["owner"], row["status"]) == (
        1,
        3,
        "销售",
        "active",
    )
    check(text + "交接还有什么任务？", "scope")


def test_2321_no_double_negative():
    """否定撤销｜并未取消撤回时不得恢复增项"""
    text = "客户要求免费加做巡检，随后撤回。主管并未取消之前的撤回。"
    assert states(text, "scope") == [("未指定", "closed")]
    check(text + "交接还有什么任务？", "")


def test_2322_scope_and_existing_bug():
    """新老工作并存｜重新坚持赠送的功能与原有功能故障分别保留"""
    text = "客户要求免费加短信，后来不要了，今天又坚持必须送。登录故障仍要修复。"
    out = check(text, "scope rework")
    assert "scope" in out["events"][2]["causes"]
    assert "scope" not in out["events"][0]["causes"]


def test_2323_covered_after_review():
    """清单纠偏｜复核发现原清单已有该项时只保留真实故障"""
    text = "销售以为客户临时要加登录功能。核对验收清单才发现原本就有。现在登录闪退，需要修复。"
    check(text, "rework")


def test_2324_original_limits():
    """回归合同｜按合同原数量执行后撤掉多出的免费任务"""
    text = "甲方想免费加培训。最终确定照合同只做一场。"
    check(text, "")
    assert states(text, "scope") == [("未指定", "closed")]


def test_2325_paid_addendum():
    """付费改签｜双方确认另行付费后不把已解决争议列为未决增项"""
    text = (
        "客户要求追加接口，双方已确认另行付费。交付负责修复登录故障。交班还要做什么？"
    )
    check(text, "rework")


def test_2326_exclusive_costing():
    """专属测算｜只为新增项安排的估算随增项撤回而结束"""
    text = "客户要做合同外巡检，售前专为这项增补估算人天。客户撤回增项。"
    assert states(text, "estimate") == [("售前", "closed")]
    check(text + "交班还要做什么？", "")


def test_2327_independent_costing():
    """独立测算｜主项目工时不随另一项合同外任务撤回"""
    text = "销售跟进合同外的培训，交付独立估算安装人天。客户撤回培训增项。"
    assert states(text, "estimate") == [("交付", "active")]
    check(text + "交接还有什么任务？", "estimate")


def test_2328_project_restart():
    """重启边界｜恢复项目运行不重开已暂停的报价或已取消的加项"""
    text = "客户取消合同外巡检，销售的报价任务也暂停。项目重新启动。"
    assert [r["status"] for r in trace(text)] == ["closed", "closed"]
    check(text + "交接还有什么？", "")


def test_2329_distinct_changes():
    """分别取消｜两项增补只撤销其中一项，证据定位在仍有效的对象"""
    text = "销售跟进合同外巡检，销售跟进合同外培训。客户撤回巡检加项。"
    assert states(text, "scope") == [("销售", "closed"), ("销售", "active")]
    result = check(text + "只看销售的待办。", "scope")
    assert [r["part"] for r in result["events"] if "scope" in r["causes"]] == [2]


def test_2330_parallel_defects():
    """并发故障｜同组两项修复同时开展时只关闭已修好的故障"""
    text = "交付负责登录故障，交付负责导出故障。登录故障已修复。"
    assert states(text, "rework") == [("交付", "closed"), ("交付", "active")]
    out = check(text + "只看交付待办。", "rework")
    assert [r["part"] for r in out["events"] if "rework" in r["causes"]] == [2]


def test_2331_defect_id():
    """工单编号｜同类工单按编号核销，两个编号均不出现在证据里"""
    text = "服务组负责工单A913故障，服务组负责工单B275故障。工单B275已修复。"
    assert states(text, "rework") == [("服务", "active"), ("服务", "closed")]
    assert all(x not in json.dumps(trace(text)) for x in ("913", "275"))


def test_2332_ambiguous_completion():
    """不明确的修复回执｜无对象的单项完成不能批量核销并行故障"""
    text = "交付负责登录故障，交付负责打印故障。一项故障已经修好。"
    assert [r["status"] for r in tasks(text, "rework")] == ["active", "active"]
    check(text + "交接有哪些待办？", "rework")


def test_2333_all_repairs_complete():
    """全部修复｜明确全量修复时逐项关闭并指向共同结果分句"""
    text = "交付负责登录故障，交付负责打印故障。故障都已修复。"
    assert [(r["status"], r["part"]) for r in tasks(text, "rework")] == [
        ("closed", 3),
        ("closed", 3),
    ]
    check(text + "交接有哪些待办？", "")


def test_2334_recurrence_after_verification():
    """复验后复发｜只重开明确复发的故障并保留原责任岗"""
    text = "服务组修复同步故障，交付修复登录故障。全部复验通过。同步故障再次报错。"
    assert states(text, "rework") == [("服务", "active"), ("交付", "closed")]
    check(text + "只看服务组待办。", "rework")


def test_2335_verification_blocked():
    """待复验｜故障修复后复验被阻塞，复验和缺失的资料同时保留"""
    text = "交付修复登录故障，登录故障已经修好。客户还没提供测试账号，目前无法复验。"
    check(text + "有哪些待办？", "dependency rework")
    assert tasks(text, "rework")[0]["part"] == 4


def test_2336_verified_remediation():
    """补交后验证｜复验确认漏项已补齐时解除返工任务"""
    text = "迁移故障导致附件漏迁。复验确认附件已补齐。交接还剩什么？"
    check(text, "")
    assert states(text, "rework") == [("未指定", "closed")]


def test_2337_repair_cost_only():
    """估算修复工时｜仅测算修复工时不直接给估算人派修复任务"""
    text = "售前估算修复登录故障需要多少人天。"
    assert states(text, "estimate") == [("售前", "active")]
    assert not tasks(text, "rework")


def test_2338_closed_bug_new_terms():
    """修毕后新需求｜故障已修好后仍独立识别新的免费要求及其工时"""
    text = "打印本来就写在合同里，打印故障刚修好。客户要求白送合同外的短信功能，请算算要多少人天。"
    check(text, "scope estimate")


def test_2339_separate_retest_owner():
    """复验交接｜已分派的复验转交后只有新经办岗保留该项"""
    text = "交付负责修复登录故障。登录故障已修好，登录还需复验。登录复验转给服务组。"
    assert states(text, "rework") == [("服务", "transferred")]
    check(text + "只看交付待办。", "")
    check(text + "只看服务组待办。", "rework")


def test_2340_supplier_disambiguation():
    """供应方隔离｜同一账号由两方提供，指定一方的回执只消除该项"""
    text = "销售等客户发账号，交付等厂家发账号。厂家账号已收到。"
    assert states(text, "dependency") == [("销售", "waiting"), ("交付", "satisfied")]
    check(text + "只看销售的待办。", "dependency")
    check(text + "只看交付的待办。", "")


def test_2341_ambiguous_receipt():
    """回执歧义｜同物不同来源时只有材料名的回执不自动解除所有条件"""
    text = "客户没给证书，供应商没给证书。证书已收到。"
    assert [r["status"] for r in tasks(text, "dependency")] == ["waiting", "waiting"]
    check(text + "交接还有什么？", "dependency")


def test_2342_incomplete_receipt():
    """部分到件｜部分材料到达时不将整批标为齐备"""
    text = "销售等客户交材料。刚收到部分材料。"
    assert states(text, "dependency") == [("销售", "waiting")]
    check(text + "只看销售待办。", "dependency")


def test_2343_conditional_receipt():
    """门槛与事实｜拿到后才能开始不算已收到，后续实际收到才解除"""
    text = "交付等厂家发证书。收到证书后才能启动。"
    assert states(text, "dependency") == [("交付", "waiting")]
    assert states(text + "厂家证书已收到。", "dependency") == [("交付", "satisfied")]


def test_2344_access_revocation():
    """授权失效｜已开通后又失效的权限重新进入待办并保留跟进人"""
    text = "售前等客户开通权限，权限已开通。权限刚刚又过期。"
    (row,) = tasks(text, "dependency")
    assert (
        row["origin"],
        row["part"],
        row["owner"],
        row["status"],
        row["condition"],
    ) == (1, 3, "售前", "waiting", "access")
    check(text + "只看售前的待办。", "dependency")


def test_2345_followup_owner():
    """催办转交｜调换催办人不等于收到材料，原提供方仍可解除阻塞"""
    text = "交付等客户发证书，证书催办转给销售组。"
    assert states(text, "dependency") == [("销售", "waiting")]
    check(text + "只看销售的待办。", "dependency")
    check(text + "只看交付的待办。", "")
    assert states(text + "客户证书已收到。", "dependency") == [("销售", "satisfied")]


def test_2346_either_not_all():
    """可替代凭据｜任选一种时单项满足即可，要求两项时仍缺第二份"""
    first = "交付等客户发账号或证书，任选一项即可。账号已收到。"
    both = "交付等客户发账号和证书，两项都要。账号已收到。"
    assert [r["status"] for r in tasks(first, "dependency")] == ["satisfied", "closed"]
    assert [r["status"] for r in tasks(both, "dependency")] == ["satisfied", "waiting"]
    check(first + "交接还有什么任务？", "")
    check(both + "交接还有什么任务？", "dependency")


def test_2347_waive_specific_gate():
    """单项豁免｜取消一个材料门槛后另一材料的等待仍有效"""
    text = "服务组等客户提供账号和证书。现在不用再等账号。"
    assert [r["status"] for r in tasks(text, "dependency")] == ["closed", "waiting"]
    check(text + "交接还剩什么？", "dependency")


def test_2348_quote_and_gate_lifecycle():
    """解阻与结项分离｜数量确认仅解除外部条件，报价仍待经办岗完成"""
    text = "销售负责报价，客户还没确认站点数量。站点数量已经确认。"
    assert states(text, "dependency") == [("未指定", "satisfied")]
    check(text + "交接还剩什么？", "estimate")


def test_2349_protected_decisions():
    """人工与项目优先｜项目正例、人工选定、复核排除和受保护的拒绝均不可反转"""
    text = "销售负责报价，经理取消报价。售前负责复用旧模板。交接还有哪些待办？"
    for source in ("manual", "project", "reviewed", "selected"):
        result = route(text)
        result["routes"] = {"estimate": source}
        result["excluded"] = ["reuse"]
        expected = deepcopy(result)
        assert refine(text, result, "销售", {"reuse"}) == expected


def test_conditional_or_negated_price_requests_do_not_reverse_pause():
    prefix = "销售负责报价，主管暂停了报价。"
    for suffix in ("若客户要求恢复报价，才让销售重报。", "客户并未要求恢复报价。"):
        text = prefix + suffix + "交班还有什么待办？"
        assert states(text, "estimate") == [("销售", "closed")]
        check(text, "")


def test_estimate_resumes_after_other_owner_speaks():
    text = "售前要估算工时，主管取消估算，客户要求今天再估一次。交接有哪些任务？"
    assert states(text, "estimate") == [("售前", "active")]
    check(text, "estimate")


def test_ui_owner_is_scoped_even_when_cause_matches_both_teams():
    text = "服务组负责修复登录故障，交付组负责修复打印故障。只看交付组还有什么待办？"
    assert states(text, "rework") == [("交付", "active")]
    check(text, "rework")


def test_asset_is_resumed_independently_of_more_recent_costing():
    text = "服务组复用上期巡检模板，随后撤销。售前负责测算，主管恢复复用上期巡检模板。交接有哪些任务？"
    assert states(text, "reuse") == [("服务", "active")]
    assert tasks(text, "reuse")[0]["part"] == 4
    check(text, "reuse estimate")


def test_reply_from_two_assignees_is_not_an_external_gate():
    text = "销售跟进客户合同外的免费培训，售前测算培训人天。两组都还没回复我。交接有哪些任务？"
    check(text, "scope estimate")
    check(text + "客户还没提供课件资料。", "scope estimate dependency")


def test_trace_is_a_closed_vocabulary_without_personal_identifiers():
    text = "雾岭大厦工单F123456交给服务组修复，销售等客户交材料。客户只承诺下周发。"
    rows = trace(text)
    assert len(rows) == 2
    for row in rows:
        assert set(row) == {"label", "owner", "origin", "part", "status", "condition"}
        assert row["owner"] in ("销售", "服务")
        assert row["status"] in ("waiting", "transferred")
        assert row["label"] in ("dependency", "rework")
        assert row["condition"] in ("material", "")
        assert 1 <= row["origin"] <= row["part"] <= 3
    assert not any(
        k in json.dumps(rows, ensure_ascii=False)
        for k in ("雾岭", "123456", "客户", "下周")
    )


def test_explicit_reversal_is_ignored_in_non_business_purposes():
    text = "举例说明“服务组恢复报价”是什么意思？"
    assert trace(text) == []
    assert not route(text)["routes"]


def test_refinement_does_not_touch_ledger_results():
    text = "销售负责报价，客户又要求恢复合同外的培训。预算三万元，实付两万元。"
    result = route(text)
    assert result["comparison"]["status"] != "absent"
    expected = deepcopy(result)
    assert refine(text, result, "交付") == expected


def test_provided_equipment_does_not_transfer_repair():
    text = "上次交给甲方的读卡器失灵得修，另一个项目还在等厂家提供测试证书。交接还有哪些任务？"
    assert states(text, "rework") == [("未指定", "active")]
    check(text, "rework dependency")
    delegated = "交付负责登录故障，登录故障转给甲方自行修复。只看交付的待办。"
    assert states(delegated.split("只看")[0], "rework") == [("外部", "external")]
    check(delegated, "")


def test_retroactive_receipt_cannot_close_another_supplier():
    first = "原先要等的入场证已经收到了。"
    assert states(first, "dependency") == [("未指定", "satisfied")]
    check(first + "现在交班还有哪些任务？", "")
    check(first + "另一个场地还卡在物业没发钥匙。交接还有哪些任务？", "dependency")
    assert not any(
        row["status"] == "satisfied"
        for row in tasks("之前要等的授权函明天才会收到。", "dependency")
    )


def test_completed_work_confirms_approval_but_a_future_condition_does_not():
    text = "实施组之前卡在机房入场证。"
    assert states(text + "昨天获批后已经完工。", "dependency") == [
        ("交付", "satisfied")
    ]
    assert states(text + "预计明天获批后才能开工。", "dependency") == [
        ("交付", "waiting")
    ]


def test_ticket_closure_requires_confirmation_and_can_be_reopened():
    first = "服务组负责登录故障，客户确认可以结单。"
    assert states(first, "rework") == [("服务", "closed")]
    again = first + "登录故障重新开了返修单。"
    assert states(again, "rework") == [("服务", "active")]
    check(again + "交班还要做什么？", "rework")
    assert states("服务组负责登录故障，客户是否同意关单？", "rework") == [
        ("服务", "active")
    ]


def test_signed_correction_closes_only_identified_defect():
    text = "服务组负责同步故障，服务组负责打印故障。同步故障已经改好并签字了。"
    assert states(text, "rework") == [("服务", "closed"), ("服务", "active")]
    check(text + "交班还有哪些待办？", "rework")


def test_price_intent_with_separate_external_blocker():
    text = "售前要估算下期设备租赁的费用。这个月安装还卡在物业没批入场证。"
    out = check(text, "estimate dependency")
    assert out["comparison"]["status"] == "absent"
    assert out["guidance"]["origin"] != "ledger"


def test_price_of_increment_does_not_imply_unpaid_extension():
    text = "客户今天只问从普通版升级到专业版还要多花多少钱。请销售核算增购费用。"
    check(text, "estimate")


def test_cancelled_extension_does_not_cancel_existing_repair():
    text = "新加开机海报的要求取消了。麻烦把合同原本承诺的打印功能修好。"
    assert states(text, "scope") == [("未指定", "closed")]
    check(text, "rework")


def test_declined_prior_artifact_does_not_hide_external_wait():
    text = "本期部署不用去年的模板了。客户信息部还没把测试样本发来，交付现在没法继续。"
    assert states(text, "reuse") == [("未指定", "closed")]
    assert states(text, "dependency") == [("未指定", "waiting")]
    check(text, "dependency")


def test_unscoped_order_reference_cannot_remove_other_repair():
    text = "售前负责核算安装人天，服务负责修复打印故障。前一条不用算了，后一条已修复并回访确认。"
    check(text + "交班时还有哪些待办？", "")


def test_requested_asset_is_distinct_from_a_quoted_field():
    text = "交接本里写着“参考旧的设计”，请把上次项目的架构图拿来，继续用于本次提案。"
    (row,) = tasks(text, "reuse")
    assert (row["origin"], row["part"]) == (2, 3)
    assert not trace("交接页写着“沿用历史脚本”，这个字段名是什么意思？")


def test_parallel_repair_reuse_and_still_missing_material():
    text = "售前要沿用上次的手册、把已经上线的演示页面闪退修好。演练还卡在主办方没给入场码。"
    check(text, "reuse rework dependency")
    assert tasks(text, "dependency")[0]["status"] == "waiting"


def test_contract_terms_inside_previous_quote_are_not_a_pricing_task():
    text = "客户要把报价中没有列过的上门培训一起做了。销售怎么跟进？"
    assert not tasks(text, "estimate")
    check(text, "scope")
    combined = "会议纪要提醒不在报价里，客户要求免费加做。请沿用去年的提醒模板。"
    assert not tasks(combined, "estimate")
    check(combined, "scope reuse")


def test_proposed_batch_transfer_cannot_override_original_assignments():
    text = "交付组负责登录故障，服务组负责打印故障。两项修复都转给销售申请，尚未批准。"
    assert states(text, "rework") == [("交付", "active"), ("服务", "active")]


def test_approval_precondition_is_not_a_grant():
    text = "交付等园区发入场证。获批后就施工。"
    assert states(text, "dependency") == [("交付", "waiting")]


def test_requested_signoff_is_not_a_signed_repair():
    text = "服务组负责登录故障。需要改好并签字。"
    assert states(text, "rework") == [("服务", "active")]


def test_reinstated_request_is_not_undone_by_quoted_history():
    text = "原先资料已经补齐。甲方把上周撤掉的巡检又提了回来，签的协议里没有这一项。"
    check(text, "scope")
    check(text + "客户随后正式撤回巡检加项。交接还有哪些任务？", "")


def test_replacement_delivery_terms_trigger_fresh_quote():
    text = "客户认可原合同的总数量。原来报的价作废，改成送到三个站点，运输费要多少？"
    check(text, "estimate")
    assert tasks(text, "estimate")[-1]["status"] == "active"


def test_deadline_for_correction_is_a_separate_estimate():
    text = "上次提交的验收函把编号写反了。请把它更正后重发，最快几天能交新版？"
    out = check(text, "rework estimate")
    assert "estimate" in out["events"][-1]["causes"]


def test_gate_survives_new_scope_inference():
    text = "原单只包大厅。客户现在还要我们布置地下车库，需要物业先批进场许可，获批才能施工。"
    check(text, "scope dependency")
    assert tasks(text, "dependency")[0]["condition"] == "access"


def test_reuse_is_a_waiting_task_while_permission_is_pending():
    text = "售前要把去年拍摄的视频放进明天的方案。厂商的授权还没批，暂时用不了。"
    check(text, "reuse dependency")
    assert states(text, "reuse") == [("售前", "active")]
    check(text + "主管决定取消复用。交班还剩什么？", "dependency")


def test_prior_version_is_not_adoption_without_current_intent():
    assert not tasks("去年项目的视频还在共享盘里。销售要重新报价。", "reuse")
    assert not tasks("上个月的视频现在不能用。需要另找素材。", "reuse")
    assert tasks("上次培训的录像还能用，从中剪出一版供新人参考。", "reuse")


def test_omission_repair_can_reuse_an_existing_section():
    text = "上次提交的安装手册遗漏关机步骤。把上期那一节拿来，调整后补进新手册。"
    check(text, "reuse rework")


def test_ticket_closure_must_be_a_statement():
    check("返修的显示器交还用户，用户已经试过，维修单已关闭。", "")
    pending = "销售要修复现场故障。如果维修单已关闭，就结束。"
    assert states(pending, "rework") == [("销售", "active")]


def test_delivered_document_correction_is_distinct_from_money_movement():
    text = (
        "客户收到的结算通知少写了一位数。款项已到账，不用再汇款。请把通知更正后重发。"
    )
    check(text, "rework")


def test_same_defect_present_after_attempted_repair():
    text = "刚修好的打印机依旧打不开，得回去修好。物业还没批进场许可，现场进不去。"
    check(text, "dependency rework")
    assert tasks(text, "rework")[0]["status"] == "active"


def test_access_is_outstanding_despite_unrelated_arrival():
    text = "安装人员都已经到齐，但园区还没把机房打开，进不去安装。"
    check(text, "dependency")
    assert tasks(text, "dependency")[0]["condition"] == "access"


def test_signoff_does_not_close_still_required_changes():
    text = "服务组负责登录故障，服务组负责打印故障。两个问题都得改好。交接有哪些待办？"
    assert all(t["status"] == "active" for t in tasks(text, "rework"))
    check(text, "rework")


def test_pending_permission_can_be_satisfied_after_asset_selection():
    text = "要把去年演示的视频放进本期课件。授权函还没下来，暂时用不了。"
    check(text + "交接还需跟进哪些事情？", "reuse dependency")
    done = text + "授权函已经收到。交接还需跟进哪些事情？"
    assert tasks(done, "dependency")[0]["status"] == "satisfied"
    check(done, "reuse")

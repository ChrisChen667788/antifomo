"""Evaluate the contents of reviewed receipts. No connector calls, grants or retries."""
from math import isfinite

# These fields describe signed observations. They do not switch a connector on.
REQUIRED = {
    "memos": {
        "deletion": (
            ("核销对象或对照样本缺失", ("matched_ids", "control_readable", "graph_absent", "vector_absent")),
            ("异常写入未核清", ("queue_drained", "timeout_reconciled", "empty_receipt_checked", "inflight_revoked")),
            ("个人与组织隔离未证实", ("personal_isolated", "disabled_silent", "offline_passed",
                                  "timeout_passed", "unavailable_passed")),
        ),
        "transfer": (
            ("新项目对照不完整", ("frozen_questions", "distinct_projects", "paired_roles", "local_baseline",
                             "plain_hybrid", "skill_only", "three_tiers", "model_filter", "feedback_pair")),
        ),
    },
    "crm": {
        "permission": (
            ("缺只读映射及工单状态写权限", ("read_confirmed", "mapping_confirmed", "status_only", "sandbox_passed")),
        ),
        "reconciliation": (
            ("需先查写入结果再核销", ("idempotency_checked", "unknown_reconciled", "revocation_checked")),
        ),
    },
    "mobile": {
        "consent": (("设备授权或副本核销不完整", ("user_consented", "expiry_checked", "revocation_checked")),),
        "loss": (("缺真机失联恢复和冲突处置记录", ("physical_device", "background_checked", "weak_network",
                                            "lost_reply_checked", "owner_resolves_conflict")),),
    },
}


def count(values, key, minimum):
    value = values.get(key)
    return (type(value) in (float, int) and isfinite(value)
            and value == int(value) and value >= minimum)


def gaps(component, receipts):
    """Missing whole documents are already handled in REGISTRY."""
    errors = []
    for tag, groups in REQUIRED.get(component, {}).items():
        if tag not in receipts:
            continue
        values = receipts[tag][1].values
        errors.extend(message for message, keys in groups if not all(values.get(k) is True for k in keys))
        if tag == "deletion":
            if not count(values, "deleted_ids", 1) or not count(values, "controls", 1):
                errors.append("缺逐条删除或保留对照计数")
        if tag == "transfer" and not count(values, "unseen_cases", 72):
            errors.append("独立新项目题不足 72 道")
        if tag == "permission" and not (values.get("production_scope") is True or
                                       values.get("production_scope") is False):
            errors.append("未区分沙箱与生产范围")
        if tag == "loss":
            minutes = values.get("reentry_minutes")
            if not count(values, "lost_drafts", 1) or type(minutes) not in (float, int) or not (
                    isfinite(minutes) and minutes > 0):
                errors.append("未证实丢稿重录损失，保持单设备")
        zero_fields = {
            "deletion": ("unresolved_ids", "calls_while_disabled"),
            "reconciliation": ("mismatches", "duplicate_writes", "unauthorized_fields", "unresolved"),
            "loss": ("duplicate_revisions",),
        }.get(tag, ())
        if any(not count(values, key, 0) or values[key] != 0 for key in zero_fields):
            errors.append("存在异常或缺少零异常计数")
    if component in REQUIRED:
        evidence = [proof.evidence_sha256 for _, proof in receipts.values()]
        if len(set(evidence)) != len(evidence):
            errors.append("独立凭据不可重复使用")
    return errors

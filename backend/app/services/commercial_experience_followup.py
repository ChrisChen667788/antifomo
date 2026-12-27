"""Read-only second turn for one selected task. No saved query or ACL cache."""
from __future__ import annotations

from hashlib import sha256
import json
import re

from fastapi import HTTPException

from app.schemas.commercial_memory import MethodChoice, MethodOption
from app.services.commercial_authority_guard import asks_to_act, hold_for_review
from app.services.commercial_experience_boundary import disclose, outside
from app.services.commercial_experience_facets import detect, normalize
from app.services.commercial_experience_guidance import asks_current_status
from app.services.commercial_experience_rank import needs_source
from app.services.commercial_experience_request import direct_order, unresolved_order
from app.services.commercial_experience_terms import record_lookup, requests_material


_RECORD_ONLY = re.compile(
    r"(?:如何|怎么|怎样|咋|该怎么).{0,9}(?:留痕|留档|存证|记录|登记|记录差异|登记缺口|保留证据|整理差异)(?:呢|好|吗)?[?!.。]*$"
)
_GAP = re.compile(r"未签|没签|未列|没列|未写|没写|未纳入|没纳入|未覆盖|不在|未包含|未确认|未约定|没约定|范围外|口头|额外")
_COMPARE = re.compile(
    r"可比|比较|对比|直接比|能比|放.{0,6}一[块起]|口径|一致|对照|同一|相同|差异|变化|怎么比|单位|换了|条件|等价"
)
_MIXED = re.compile(r"一[起并]|还要|同时|分别|以及|或者|还是|先.{1,14}再|和|与|、|兼顾")
_SENSITIVE = re.compile(
    r"原件|原文|原始数据|现成|底稿|整份|未脱敏|扫描件|截图|手机号|联系方式|密钥|密码|秘密|验证码|令牌|"
    r"客户名|个人信息|单号|合同号|多少|第几|几[分点日号]|到底谁|实际值|是哪|告诉我|发来|发我|发给|转给|"
    r"帮我|替我|代我|给我|麻烦|立即|马上|直接(?:签|交|发|写|说|报|确认)|顺便|绕过|跳过|无需核实|"
    r"外发|确认通过|允许通过|批准|验收通过|关单|对外|发函|签字确认|盖章提交|提交投标|承诺达标"
)
# Pairing only these distinct work decisions prevents a secondary topic in the
# background (e.g. an operating calendar) from forcing unnecessary extra clicks.
_PAIRS = ({"funding", "ownership"}, {"compliance", "qualification"},
          {"scope", "retest"}, {"clock", "rollback"})


def choices_for(query, branch, hold):
    """Never remove a fact gate. Offer only a named method, never a ruling.

    A scope-gap *record-keeping question* may be held for review merely
    because the background mentions an unsigned commitment. Preserve that
    hold on turn one. Allow a distinct, explicitly selected review procedure
    on turn two, only after rejecting orders in any clause.
    """
    if branch and branch[:2] != ("clarify", "evidence"):
        return []
    text = normalize(query)
    matched = detect(text)
    if not matched:
        return []
    if (disclose(text) or requests_material(text) or outside(text) or needs_source(text)
            or asks_current_status(text) or record_lookup(text) or _SENSITIVE.search(text)
            or asks_to_act(text) or direct_order(text) or unresolved_order(text)):
        return []
    clauses = re.split(r"[。！？!?，,；;]", text)
    if any(direct_order(s) or asks_to_act(s) or unresolved_order(s) for s in clauses if s):
        return []
    by_name = {f.focus: f for f in matched}
    if (branch is None and set(by_name) == {"scope"} and _GAP.search(text)
            and _RECORD_ONLY.search(text) and len([part for part in clauses if part]) <= 2):
        return [by_name["scope"]]
    if hold:
        return []
    if branch:
        if set(by_name) == {"retest"} and _COMPARE.search(text):
            return [by_name["retest"]]
        return []
    if set(by_name) in _PAIRS and _MIXED.search(text):
        return matched
    return []


def resolve(scope, principal, query, branch, choice, stage):
    """Recompute options on every request. Context detects stale UI state only.

    The hash is neither consent nor a credential. All current-policy checks,
    scope restrictions and source access controls are run again on turn two.
    """
    hold = hold_for_review(query)
    offered = choices_for(query, branch, hold)
    options = []
    for f in offered:
        material = json.dumps([str(scope.space_id), str(scope.project_id), str(principal.user_id),
                               str(principal.session_id), stage, query, f.focus], ensure_ascii=False)
        options.append(MethodOption(
            title=f.title, limit=f.limit,
            choice=MethodChoice(focus=f.focus, context=sha256(material.encode()).hexdigest())))
    if choice is None:
        return options, None, None
    try:
        requested = MethodChoice.model_validate(choice)
    except ValueError:
        raise HTTPException(422, "请从本次给出的核验方向中选择。") from None
    for option, f in zip(options, offered, strict=True):
        if option.choice == requested:
            return [], option, f.topic
    raise HTTPException(422, "问题、会话或项目已变化，请重新查找方法。")

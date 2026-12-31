"""Bind scoped project events after local classification, without retaining text."""

import re
from dataclasses import dataclass, field

from enterprise_frames import ASSET, PARTY, RESOURCE, WRONG, parse
from enterprise_purpose import discourse_purpose

# A gate belongs to a resource, not to every predicate in the question. Its
# owner can be implicit in the following clause ("他们", "那边", "还没发").
_OWNER = re.compile(
    PARTY + r"|供应方|设备商|合作方|网络组|信息部|那边|另一家公司|承建方|外协方"
)
_TEAM = re.compile(r"我们|我方|咱们|我司|项目组|本团队|自己")
_RESOURCE = re.compile(
    RESOURCE
    + r"|字段表|字段映射|域名|点表|批文|样品|专线|沙箱|放行|文档|手册|凭据|账号表|秘钥|数据包|资质|入场证"
)
_MISSING = re.compile(
    r"(?:没(?:有)?|未|不肯|拒绝|不愿|还不|迟迟不)(?:给|发|批|交|传|开|准备|提供|提交|到|放行|办妥|下发|寄|送|签|回复|确认|拿到|补)"
    r"|过期|失效|撤销|收回|撤了|撤掉|关停|拿不到|缺了|还缺|不齐|缺少|没放行|不放行|没权限"
)
_WAIT = re.compile(
    r"(?:还|正|在|得|要|只能|必须|继续|先|需要)等(?:着|待|到)?|"
    r"等(?:待|到|着)?(?:他们|对方|客户|那边|甲方|厂商|第三方)|取决于|卡在|依赖于"
)
_HANDOVER = re.compile(
    r"补齐|补交|补发|给齐|发来|选定|确认|放行|批|许可|授权|签字|开通|办好|发放|给出|交付|提供|盖章|送到|到位|拿到|收到"
)
_EFFECT = re.compile(
    r"不能|没法|无法|开不了|不了工|进不去|连不上|卡住|停工|停摆|干等|推迟|延后|往后[挪移推]|顺延|才能|才好|方可"
)
_DONE = re.compile(
    r"(?:已(?:经)?|刚刚?|现在|后来|终于|总算|都|全部).{0,5}(?:到位|拿到|收到|交付|送达|给到|签收|到手|开好|办好|给了|发来了|发了|发过来|送到了|开通|解决|能联调|补上|发齐|交齐|给齐|补齐|齐了|获批|下发|批下|批准|办妥|放行|恢复|打通|解禁|不缺|解除|能进|可以联调)|"
    r"(?:开通|给齐|补齐|发齐|交齐|放行|到齐|批下来|拿到|收齐|到位|办好|送达|开好|解决|发来|交来|补上)了|"
    r"不用再?等|无需再?等|不再受阻|不再等|不再需要等|不缺了|照常施工"
)
_DISMISS = re.compile(
    r"不问|不看|不查|别查|不讨论|排除|忽略|不关注|不要看|不考虑|不涉及|不关心"
)
_CONDITIONAL = re.compile(
    r"如果|一旦|等到|要是|只有|假如|倘若|只要|待.{0,8}后|才能|方可|才可|才会|才行"
)
_THEM = re.compile(r"他们|对面|那边|对方|该方")
_FUTURE = re.compile(
    r"计划|答应|承诺|预计|估计|打算|有望|可能|明天|后天|下周|下月|将会|尚待|说要"
)
_CHANGE = re.compile(r"改口|后来|刚刚|随后|目前|现在|这次|结果|但是|最终|改成")
_SKIP_CAUSE = {
    "scope": re.compile("增项|变更|加项|范围|新需求|额外"),
    "dependency": re.compile("依赖|卡点|等候|阻塞|阻碍"),
    "rework": re.compile("返工|返修|重测|复测|缺陷|复验"),
    "reuse": re.compile("复用|沿用|旧模板|旧方案"),
    "estimate": re.compile("估算|估工|人天|工期"),
}


@dataclass
class Gates:
    active: dict[tuple[str, str], set[int]] = field(default_factory=dict)
    closed: set[tuple[str, str]] = field(default_factory=set)
    external_fixes: set[int] = field(default_factory=set)
    effects: set[int] = field(default_factory=set)
    internal: bool = False
    resolved: bool = False


def _gates(frames):
    state = Gates()
    last_resource, last_owner, supplier = "", "", ""
    resource_part = owner_part = 0
    for f in frames:
        q = f.text
        if _DISMISS.search(q) or f.intent == "definition":
            continue
        # Before "才能" the party handing over a resource owns the gate.
        # An instruction to wait for our own team is not an external gate.
        pre = re.split("才能|方可|才可以", q, 1)[0]
        actor = re.split("等(?:待|着|到)?", pre, 1)[-1]
        external = _OWNER.search(actor)
        team = _TEAM.search(actor)
        if (external and re.search("拿到|收到|取到|等到", actor)) or _THEM.search(
            actor
        ):
            last_owner = "external"
            owner_part = f.part
        elif external or team:
            last_owner = (
                "team"
                if team and (not external or team.start() < external.start())
                else "external"
            )
            owner_part = f.part
        owner = last_owner if f.part - owner_part <= 2 else ""
        named = external and external[0] not in {"那边", "对方", "对面"}
        if named and owner == "external":
            supplier = external[0]
        # Use the object head in compound credentials (e.g. network access).
        resource = re.search("权限|审批", pre) or _RESOURCE.search(pre)
        if resource:
            last_resource, resource_part = resource[0], f.part
            if last_resource == "放行" and not re.search("通道|现场|入场", pre):
                last_resource = "审批"
        item = last_resource if f.part - resource_part <= 2 else ""
        key = (supplier if owner == "external" else "", item)
        missing = _MISSING.search(re.sub("没签(?:过|的|进|入)|没列入", "", pre))
        waiting = _WAIT.search(pre)
        condition = _CONDITIONAL.search(q) and _HANDOVER.search(pre)
        if _DONE.search(q) and not (
            missing or waiting or _CONDITIONAL.search(q) or _FUTURE.search(q)
        ):
            # The customer's access and a vendor's access may have the
            # same name. An unspecified completion closes a unique matching
            # item only, unless the speaker explicitly closes the whole set.
            candidates = [
                k
                for k in state.active
                if (not resource or k[1] == item)
                and (not named or not k[0] or k[0] == supplier)
            ]
            if len(candidates) == 1 or re.search("都|全部|不用再等|不再受阻|已恢复", q):
                for matched in candidates:
                    state.closed.add(matched)
                    del state.active[matched]
                    state.resolved = True
            elif not candidates and resource:
                state.closed.add(key)
            continue
        if "dependency" in f.denied:
            continue
        if _EFFECT.search(q) and (
            key in state.active or (item and any(k[1] == item for k in state.active))
        ):
            state.effects.add(f.part)
        if owner == "team":
            if re.search(
                "等(?:待|着)?(?:我们|咱们|我方|我司)|(?:我们|我方|我司).{0,10}(?:没给|没交|补齐|漏了)",
                pre,
            ):
                state.internal = True
            continue
        if (missing and item and owner == "external") or (
            (waiting or condition)
            and owner == "external"
            and (item or _HANDOVER.search(pre))
        ):
            state.active.setdefault(key, set()).add(f.part)
            state.closed.discard(key)
            if (waiting or condition) and re.search("补齐|补交|补发", pre):
                state.external_fixes.add(f.part)
        # A newly missing prerequisite survives an earlier completion.
        elif (
            item
            and missing
            and re.search("还没|尚未|又没|还缺|仍未|还未|依旧", pre)
            and (
                state.closed
                or re.search(
                    "没批|未批|没发|未发|没给|未给|没开|未开|未提供|没提供", pre
                )
            )
        ):
            state.active.setdefault(key, set()).add(f.part)
    return state


def dependency_open(frames):
    """A completed earlier step cannot close a distinct pending gate."""
    gates = _gates(frames)
    if gates.active and (
        gates.closed
        or gates.resolved
        or any(re.search("不受影响的|不受阻的|能先做|先做别的", f.text) for f in frames)
    ):
        return True
    if gates.closed:
        return False
    return None


_BOUNDARY = re.compile(
    r"(?:约定|范围|标书|清单|合同|协议|报价|原单|最初|当初|原来|签的|签时|签约|签了|签的时候)"
    r".{0,10}(?:没(?:有)?[含包列算写报签]|未[包列写含]|不[含包]|只[含约定包买卖签做报接])|"
    r"没签进|(?:超出?|不在).{0,5}(?:合同|原定|报价|约定|协议|清单)范围|合同外|范围外"
)
_WANT = re.compile(
    r"想(?:让|要|做|把|加|也|打包)|要求|点名|提出|希望|追加|新提|临时|额外|再加|要加|又要|"
    r"也[做接要]|加上|送给|赠送|附送|搭送|免费加|顺带|顺便"
)
_NO_CHARGE = re.compile(
    r"白送|免费|附送|赠送|不.{0,3}加[钱价]|不另收费|不付费|不花钱|无偿"
)
_WITHDRAW = re.compile(
    r"(?:取消|撤回|作废|不再要|不用加|撤销|不加了|不做了|不要了|不用做了|取消了).{0,6}(?:增项|加项|追加|要求|需求|变更|这项|这个|$)"
)
_DEFECT = re.compile(
    WRONG + r"|毛病|缺陷|bug\b|错误|偏了|丢单|漏打|漏发|异常|断音|故障"
)
_FIXED = re.compile(
    r"修好了?|修复|补完|修完|改完|改好|改正|纠正|补救|处理好|反复修|得修|来修|要修|重做|重跑|复测|重新测试|回归测试"
)
_TEST = re.compile(r"回归|重验|重测|复测|验收|复验|核验|验证|再测|重跑")
_ORIGIN = re.compile(
    r"上回|上个|以前|现成|原有|去年|样板|老[版店]|旧[版店]|之前|配好|已有|先前|前期|现有|上次|做好的|当时"
)
_ASSET = re.compile(
    ASSET
    + r"|岗位权限|角色权限|配置项|样本|环境|场景|字典|脚本|成品|页面|菜单|版式|布局|图表|界面|母版|底稿"
)
_ADAPT = re.compile(
    r"复制过|拷贝到|整套复制|迁过去|照搬|沿用|拿来|套用|接着用|挪过去|复用"
)
_EFFORT = re.compile(
    r"(?:几|多少)(?:个|名|位)?(?:人|工程师|顾问|工作日|小时|工日|开发|同事|实施)|估.{0,7}(?:人力|工时|工作量|工期)"
)
_ADAPT_PART = re.compile(
    r"(?:拿|用|调|把|借|搬|从).{0,18}(?:换|替换|改[成下动造一几]|挪|修改|调整|改[^错完])|"
    r"(?:挪|搬|借|拷|抄).{0,8}(?:改|替换|改造)"
)
_FORECAST = re.compile(
    r"(?:帮(?:忙|我)?|请|先|再|需要|得|要|麻烦).{0,5}(?:估一估|估一下|估算|估出|估下|估个|预估|评估|测算)"
    r".{0,24}(?:用工量|人天|人日|工时|工作量|人手|人力|工期)"
)
_COVERAGE = re.compile(
    r"(?:原本|本来|原来|原先|一直|早已|已经).{0,6}(?:在|属于|列入|写进|包含在).{0,5}(?:协议|合同|条款|原单|报价|清单|范围)"
)
_REJECT_USE = re.compile(
    r"(?:别|不要|禁止|不能|不准|不让|不许|没有)(?:再|直接)?(?:拿来|搬来|复制|套用|借用|复用|照搬|使用|沿用)|"
    r"(?:不适用|不适合|派不上用场|无法使用|用不了)"
)
_EN_SCOPE = re.compile(r"\b(?:out of|outside (?:the )?(?:agreed )?) ?scope\b")
_EN_WAIT = re.compile(r"\b(?:blocked (?:on|by)|waiting (?:on|for)|dependent on)\b")


def _bindings(frames, purpose, gates):
    """Collect independently supported causes and their source positions."""
    evidence = {}
    remove = set()

    def add(cause, *parts):
        for f in parts:
            if cause not in f.denied and not _DISMISS.search(f.text):
                evidence.setdefault(cause, set()).add(f.part)
                remove.discard(cause)

    boundary = defect = origin = None
    for f in frames:
        q = f.text
        if not q:
            continue
        if _DISMISS.search(q):
            remove.update(k for k, pattern in _SKIP_CAUSE.items() if pattern.search(q))
            continue
        if _COVERAGE.search(q) and not re.search(
            "不在|不是|是否|算不算|没有|另外|以外|之外|不属于", q
        ):
            remove.add("scope")
            boundary = None
            continue
        if _BOUNDARY.search(q) and "scope" not in f.denied:
            boundary = f
        if (
            _WITHDRAW.search(q)
            and not _CONDITIONAL.search(q)
            and (
                (
                    boundary
                    or "scope" in evidence
                    or any("scope" in prior.evidence for prior in frames[: f.part - 1])
                    or re.search("需求|增项|追加|变更|加项|这个要求", q)
                )
                and not re.search(
                    "权限|账号|审批|部署|窗口|复验|复测|会议|申请|验收|维护|上线", q
                )
            )
        ):
            evidence.pop("scope", None)
            remove.add("scope")
            boundary = None
            continue
        if (
            origin
            and re.search(
                "不能再?用|不再[沿复]用|无法沿用|放弃[沿复]用|决定不用|不打算再用|旧.{0,8}用不了",
                q,
            )
            and not re.search("能不能|可不可以|是否", q)
        ):
            remove.add("reuse")
            origin = None
        if (
            defect
            and re.search("误报|误判|看错了|并无缺陷|其实没有问题|实际没有问题", q)
            and _CHANGE.search(q)
        ):
            remove.add("rework")
            defect = None
            continue
        if _WANT.search(q) and not re.search(
            "没有要求|没提|没要求|不[想再]做|没让|不想要|不需要|不再追加|没有免费|不打算|无需|没新增",
            q,
        ):
            if boundary and f.part - boundary.part <= 3:
                add("scope", boundary, f)
            elif _NO_CHARGE.search(q) and (
                re.search("客户|甲方|业主|老板|采购", q)
                or ("scope" in remove and "scope" in f.evidence)
            ):
                add("scope", f)
        if (
            _EN_SCOPE.search(q)
            and not re.search(r"\b(?:not|never|ignore|exclude)\b", q)
            and (
                _EN_WAIT.search(q)
                or re.search(r"\b(?:request|contract|client|project)\b", q)
            )
        ):
            add("scope", f)
            if _EN_WAIT.search(q):
                add("dependency", f)
        if purpose == "retrospective" and (
            "scope" in f.evidence or _BOUNDARY.search(q)
        ):
            add("scope", f)
        if _FORECAST.search(q) and not re.search(
            "不用|别|无需|不必|不再|不需要|已估|本来|填报|写在|误差", q
        ):
            add("estimate", f)
        if purpose == "exercise" and _EFFORT.search(q):
            add("estimate", f)
        if _DEFECT.search(q) and not re.search(
            "没出错|没有缺陷|没有问题|没问题|没毛病|不是故障|无故障", q
        ):
            defect = f
        if _ORIGIN.search(q) or re.search("旧(?:模板|脚本|方案|资料|代码|接口)", q):
            origin = f
        reject_use = _REJECT_USE.search(q.replace("能不能", "能"))
        if reject_use and (_ASSET.search(q) or origin):
            remove.add("reuse")
            origin = None
        if (
            origin
            and f.part - origin.part <= 2
            and (_ADAPT.search(q) or _ADAPT_PART.search(q))
            and _ASSET.search(origin.text + q)
            and not re.search(
                "不准|不再|没有用|不能用|无法|不用旧|没采用|不允许|不让|放弃",
                q.replace("能不能用", "能用"),
            )
        ):
            add("reuse", f)
        if defect and f.part - defect.part <= 2 and _FIXED.search(q):
            if not re.search("省得|免得|避免|无需|不用|不必|没必要|不需要|不重做", q):
                add("rework", defect, f)
        elif (
            defect
            and f.part - defect.part <= 2
            and _TEST.search(q)
            and _FIXED.search(defect.text)
        ):
            add("rework", defect, f)

    if gates.active:
        evidence["dependency"] = set().union(*gates.active.values())
        if (
            gates.external_fixes
            and "rework" not in evidence
            and not any(
                "rework" in f.evidence or re.search("返工|返修|复验|复测|重做", f.text)
                for f in frames
                if f.part not in gates.external_fixes
            )
        ):
            remove.add("rework")
    elif gates.resolved or gates.internal:
        remove.add("dependency")
    return evidence, remove


def reconcile(text, result, role, *, protect=()):
    """Keep reviewed choices, denials, and numeric conclusions authoritative."""
    frames = parse(text)
    if not frames or len(frames) != len(result["events"]):
        return result
    body = "，".join(f.text for f in frames)
    purpose = discourse_purpose(body)
    if purpose == "skip":
        return result
    guide, routes = result["guidance"], result["routes"]
    gates = _gates(frames)
    evidence, remove = _bindings(frames, purpose, gates)
    if purpose == "parity_filter" and result["comparison"]["status"] == "absent":
        # "Find examples that matched plan" is a filter, not a claim about
        # the current project's accounts. No amounts or equality are inferred.
        evidence["stable"] = {
            f.part for f in frames if re.search("实耗|实际|决算", f.text)
        }
    staffing = (
        result["comparison"]["status"] == "absent"
        and guide["kind"] not in {"definition", "field", "report"}
        and re.search("需要|要排|要留|应配|得投|要几|得排|要备|应排", body)
        and re.search("(?:多少|几[个人位]?)(?:个)?(?:人天|人日|工时)", body)
        and re.search("值守|演练|上线|培训|排期|实施|部署", body)
    )
    if staffing:
        evidence["estimate"] = {
            f.part for f in frames if re.search("人天|人日|工时", f.text)
        }
    # Metadata needs a complete project predicate. Bare labels, quoted
    # examples and fiscal measurements cannot constitute a work request.
    if (
        guide["kind"] in {"definition", "field", "report", "unrelated"}
        and purpose == "ordinary"
        and not staffing
        and not (
            ("scope" in evidence and ("rework" in evidence or _BOUNDARY.search(body)))
            or (
                "rework" in evidence
                and re.search("字段映射|系统|交付|项目|验收|接口", body)
            )
            or (
                "reuse" in evidence
                and (
                    re.search("租户|门店|部署|客户|现场|项目", body)
                    or (
                        _ADAPT_PART.search(body)
                        and re.search(
                            "少[做搭写画建]|省得|免得|省.{0,4}(?:天|小时|工时|时间)",
                            body,
                        )
                    )
                )
            )
            or ("dependency" in evidence and _EFFECT.search(body))
        )
    ):
        return result
    # An undecided internal plan is not itself evidence that a third
    # party is preventing work. Revocation is not a failed deliverable.
    if (
        not gates.active
        and "scope" in evidence
        and any(
            re.fullmatch(
                "(?:还没|尚未|还未|未)(?:定|确定|敲定)(?:排期|工期|日期|时间)", f.text
            )
            for f in frames
        )
        and not re.search("等|审批|卡住|没给|没发|未给|要看|没批|不肯|不给", body)
    ):
        remove.add("dependency")
    if (
        gates.active
        and routes.get("rework") == "learned"
        and re.search("收回|撤销|撤了|关停", body)
        and not (_DEFECT.search(body) or _FIXED.search(body) or _TEST.search(body))
    ):
        remove.add("rework")
    if (
        gates.active
        and routes.get("rework") in {"pattern", "learned"}
        and (
            re.search(
                "(?:报告|文档|手册|材料|清单).{0,8}(?:修改|更新|调整)(?:完成|完毕|好了)",
                body,
            )
            and not (
                _DEFECT.search(body)
                or _FIXED.search(re.sub("修改(?:完成|完毕|好了)", "", body))
                or re.search("退回|重做|返工|重新|返修|整改", body)
            )
        )
    ):
        remove.add("rework")
    # A financial reversal can be described as a return. Require evidence
    # of a defective deliverable before suggesting operational rework.
    if (
        result["comparison"]["status"] != "absent"
        and re.search("差价|退[款费]|原路退|退回.{0,8}元|冲正", body)
        and not re.search(
            "重做|复验|返工|返修|打回|验收失败|交付错误|修复|不合格|重测|退回修改", body
        )
    ):
        remove.add("rework")
    if re.search(
        "(?:别看|不查|不看|忽略|跳过|先不谈).{0,5}(?:增项|需求变更|新增|追加|超范围)",
        body,
    ) and not re.search("(?:改为|只看|只查).{0,5}(?:增项|追加|超范围)", body):
        remove.add("scope")
    if (
        re.search(
            r"(?:只查|只看|只关心|改查)[^。!?！？;；]{0,14}(?:漏估|低估|工时估算|人力测算)",
            text,
        )
        and routes.get("rework") == "learned"
        and not re.search("返工|重做|打回|重算|修复|返修|重新", text)
    ):
        remove.add("rework")
    if (
        "scope" in routes
        and routes.get("dependency") == "learned"
        and not gates.active
        and re.search("无偿|免费|白送", body)
        and not re.search(
            "等|卡住|没|不让|无法|未|缺少|办不了|不通|不肯|进不去|不给|就差|还差", body
        )
    ):
        remove.add("dependency")
    # Repairing an existing deliverable and adapting an asset do not add
    # scope unless a separate agreement or request provides that evidence.
    if (
        routes.get("scope") in {"relation", "event", "learned"}
        and "scope" not in evidence
        and not re.search(
            "合同|协议|约定|范围|未签|增项|变更|追加|额外|加做|新提|顺便|白送|免费|临时|又要|不加钱|另要|新增|加一|再加|多做|原单|新加|原价|之外|以外|另提|另加|多要|顺带",
            body,
        )
        and (
            (
                "rework" in routes
                and re.search("退回|打回|驳回", body)
                and re.search("重新|复核|重提|再交|再送审", body)
            )
            or (
                "reuse" in evidence
                and _ADAPT_PART.search(body)
                and re.search("省|少[搭画做建写]|免得", body)
            )
        )
    ):
        remove.add("scope")
    # A script that cannot run for lack of access is the affected work,
    # not evidence of using a prior asset.
    if (
        gates.active
        and "reuse" not in evidence
        and re.search(
            "(?:脚本|程序|工具|系统|接口).{0,8}(?:没法|不能|无法|运行不了|跑不了|执行不了|跑不动)",
            body,
        )
        and not (
            _ORIGIN.search(body)
            or _ADAPT.search(body)
            or re.search("省|免得|利旧|老项目|旧的|已有", body)
        )
    ):
        remove.add("reuse")
    # Time saved by adapting an existing asset is not a staffing forecast.
    if (
        "reuse" in evidence
        and routes.get("estimate") == "learned"
        and re.search("省.{0,5}(?:周|小时|天|工时|人日)", body)
        and not re.search("估|多少|多久|预留|人力|几个人|几天|还需|需要", body)
    ):
        remove.add("estimate")
    locked = set(protect) | set(result["excluded"])
    locked.update(
        k for k, v in routes.items() if v in {"project", "reviewed", "selected"}
    )
    accepted = (evidence.keys() - locked) - remove
    remove = (remove & routes.keys()) - locked
    if not (accepted or remove):
        return result
    for key in remove:
        routes.pop(key)
    for key in sorted(accepted):
        routes.setdefault(key, "event")
    result["excluded"] = sorted(set(result["excluded"]) | remove)
    if routes and guide["origin"] != "ledger":
        guide.update(
            kind="business", reason="按各分句的事项、前置条件与执行方查找复盘。"
        )
        guide.update(question="", origin="", options=[])
    segments = []
    for f, row in zip(frames, result["events"]):
        causes = {x for x in row["causes"] if x in routes}
        causes.update(k for k in accepted if f.part in evidence[k])
        if "dependency" in accepted:
            if f.part in evidence["dependency"]:
                row.update(actor="external", link="condition", object="access")
            else:
                if gates.closed:
                    causes.discard("dependency")
                if f.part in gates.effects:
                    row["link"] = "consequence"
        if (
            "dependency" in accepted
            and f.part in gates.effects
            and row["link"] == "consequence"
        ):
            causes.add("dependency")
        if "stable" in accepted and "stable" in causes:
            row.update(object="cost", period="prior")
        if causes == {"reuse"}:
            row["object"] = "asset"
        if causes:
            row["kind"] = "business"
        row["causes"] = sorted(causes)
        segments.append(
            {
                "part": f.part,
                "accepted": row["causes"],
                "excluded": sorted(set(f.denied) - causes),
            }
        )
    result["segments"] = segments
    return result

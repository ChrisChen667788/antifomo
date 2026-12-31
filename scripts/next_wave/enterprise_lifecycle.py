"""Resolve a handover in request order. Never persist subjects or input text."""

import re
from dataclasses import dataclass

from enterprise_frames import ASSET, PARTY, RESOURCE, WRONG, parse
from enterprise_intent_context import _PARTS
from enterprise_purpose import discourse_purpose

LABEL = {
    "scope": "新增范围",
    "dependency": "外部依赖",
    "estimate": "工作量估算",
    "reuse": "成果复用",
    "rework": "返工复验",
}
TOPIC = {
    "scope": re.compile(
        "合同(?:之|以)?外|范围外|加项|增项|扩项|新增|扩围|追加|增补|变更|免费加|白送|另加|超范围|加需求|要求加|怎么谈|还[得要]谈"
    ),
    "dependency": re.compile(
        "催|依赖|阻塞|卡点|还缺|仍缺|等交|等批|卡在|没给|没交|没发|没开|没批|推动.{0,6}交接"
    ),
    "estimate": re.compile(
        "估算|估工|测算|估计|补估|重估|漏估|人[手力天日月时]|工作量|工期|工时|排人|几个人|多少人"
    ),
    "reuse": re.compile(
        "复用|套用|沿用|接着用|继续用|借用|照搬|利旧|用旧|拿旧|改用以前|旧版|旧模板|旧设计|直接套|用回|照旧用|仍用|用到原有"
    ),
    "rework": re.compile(
        "纠错|修错|返工|返修|修复|复验|复测|重测|打回|退回修改|缺陷|重验|验收失败|还要修|重[接印贴编译排填]|重新导出|[贴接画放写]反"
    ),
}
OWNER = re.compile(PARTY + "|设备商|服务商|网络组|机房")
ACCESS = re.compile(
    r"名单|施工证|入场许可|日志|流水|清样|原件|底表|明细表|规范|专线|截图|手册|副本|复印件|接口说明|接口权限|接口文档|测试密钥|测试证书|账号|审批|素材|样图|作业票|编码表|样品|资质|放行|授权书|条码|扳手|底单|入场证|测试号|"
    + RESOURCE
)
ASSETS = re.compile(
    ASSET
    + r"|环境|版式|视频|录像|手册|原型|表单|设计稿|检查表|设计|素材|母版|文案|映射|提纲|插图|公式|宏|模具|刀版"
)
LABOR = re.compile(
    "排班|排人|人[手力天日月时]|工作量|工期|工时|人数|用工|估算|估工|工日|排期"
)
DEFECT = re.compile(
    WRONG + "|缺陷|返工|返修|重测|复验|复测|漏报|修复|纠错|错表|返场|退回修改"
)
WITHDRAW = re.compile(
    r"撤[回销掉消了]|取消|作废|收回(?:了)?(?:需求|要求|提议)|放弃|不再[提要做加]|不[加做要]了|不需要了|不用[再做加]?了|不必[再做加]?了|不[再用]做了|暂缓|搁置|不提了|叫停"
)
COVERED = re.compile(
    "本[来就].{0,5}(?:合同|约定|报价|范围)|已(?:经)?.{0,4}(?:纳入|包含在|列入|写进|签了补充)|"
    "(?:合同|原单|报价|协议).{0,4}(?:已含|包含了|已经包含|本就含|原本就有)|确认按原(?:约定|合同|协议)|恢复原(?:约定|合同|协议)|无需变更|不算增项"
)
DONE_EFFORT = re.compile(
    r"核[完清好定准]|估[完好准]|算[清好完定]|排(?:定|好|妥|完|齐)|定(?:了|好|下|妥)|敲定|确定了|已(?:经)?确定|已(?:经)?确认|已落实|不用再估|已出结果|已定|有数了|不再估"
)
ACCEPTED = re.compile(
    r"(?:复验|复测|验收|回归|重测|验证|复核|再验|测试).{0,8}(?:已解决|已修复|已改好|确认无误)|"
    r"(?:复验|复测|验收|回归|重测|验证|复核|再验|测试)(?:也|都|已|已经|最终|顺利|再次|全部|又|均)*(?:通过|合格|过了|完成|完了|成功|没问题)|"
    r"通过了?(?:复测|复验|验收|回归|复核|验证)|已(?:经)?.{0,6}并(?:核过|核对完|确认无误)|验过了|复[验测]了|已(?:经)?[结销]案|已(?:经)?闭环|不必再验|(?:确认|原来是|其实是|属于|才发现是)(?:误报|误判)|无需返工"
)
REPLACE = re.compile(
    r"从[头零](?:开始)?[写画建搭做编设]|重新[做设计制写拍搭画编]|重[拍写制画建]|全新(?:绘制|制作|设计|开发|编写)|另起炉灶|弃用|停用|不用旧|不再用|用不了|不适用|不能[复套沿]?用|无法[复套沿]?用|不[复套沿]用"
)
SUPPLIED = re.compile(
    r"(?:已(?:经)?|刚(?:刚|才)?|现在|今天|后来|都|终于|全部|全).{0,5}"
    r"(?:给了|发了|发出|发(?=名单|凭证|批文|文档|清单|原件)|交了|开了|批了|有了|到了|开好|拿到|收到|发来|补上|交齐|给齐|拿齐|发齐|交付|送达|补齐|提供|到手|获批|开通|恢复|下发|到位|放行|生效|解禁|打通|批准|办好|解锁|签收|收货)|"
    r"(?:刚到|已到)(?:了|手|齐|$)|(?:到手|到齐|收齐|开好|开通|补齐|给齐|交齐|发来|提供|放行|批下来|恢复|批准|办妥)了|"
    r"无需再?等|不用再?等|不再[等卡]|取消.{0,5}(?:依赖|限制)|不再依赖|不再受阻"
)
BLOCKED = re.compile(
    r"还缺|仍缺|在等|等着|要等|尚未|仍未|还没|还未|仍没|没[交给发开批到办]|未[交给发开批到办]|拿不到|还[得要]等|还[得要]催|还[得要]追|卡在|没法进|不放行|等不到|被卡"
)
REVOKED = re.compile(
    "撤[回销掉了](?!.{0,14}(?:要求|加项|增项|功能|需求|提议|报价))|收回|失效|过期|关停|冻结|取消授权|封了|作废|被停|关了"
)
FOCUS = re.compile(
    r"只(?:想|需|需要|用|要|打算)?(?:再|先)?(?:估|算算|跟进|问|查|看|谈|听|关注|考虑|关心|处理|保留|参考|了解|讨论|复盘|请教|找|剩)|仅(?:需要|需|想)?(?:问|看|查|保留|剩|估|算)|改(?:问|查|看)"
)
SKIP = re.compile(
    "不看|不谈|不查|不问|别查|不关心|先放下|不用管|别管|跳过|忽略|先不考虑"
)
HYPOTHETICAL = re.compile(
    r"如果|要是|假如|假设|倘若|只要|一旦|万一|等到|只有|才能|方可|才可|才会|"
    r"或许|可能|估计|预计|承诺|答应|计划|有望|将会|准备|打算|明天|下周|下月|待确认|是否|会不会|能否|会[不会]?吗|了吗|了没|还没|尚未|没有|并未|并非|还未|未曾|并不|没[有撤取放定通完]"
)
REOPEN = re.compile(
    "又|再度|重新|再次|仍|还是|依旧|改口|反悔|恢复|其实|实际|现在|改成|又提|又想|仍想|另[要想一]|还得|还要|还在"
)


@dataclass(frozen=True)
class Update:
    """Empty positions withdraw a route. Otherwise replace its evidence."""

    parts: tuple[int, ...]
    reason: str


def eligible(result, frames):
    return (
        bool(frames)
        and len(frames) == len(result.get("events", ()))
        and (
            result["guidance"]["kind"] in {"business", "uncertain"}
            or (
                result["guidance"]["kind"] == "unrelated"
                and sum(bool(f.evidence) for f in frames) >= 2
                and all(f.intent in {"business", "uncertain"} for f in frames)
            )
        )
        and (
            result["comparison"]["status"] == "absent"
            or bool(result["routes"].keys() & LABEL.keys())
        )
        and (
            bool(result["routes"])
            or discourse_purpose("，".join(f.text for f in frames)) != "skip"
        )
    )


def project(result, frames, protect, changes):
    """Project only effective updates into all public views, preserving ledger decisions."""
    routes = result["routes"]
    locked = set(protect) | {
        k for k, v in routes.items() if v in {"project", "reviewed", "selected"}
    }
    updates = {
        k: d
        for k, d in changes.items()
        if k in LABEL and k not in locked and (d.parts or k in routes)
    }
    if not updates:
        return result
    excluded = set(result["excluded"])
    notes = [
        t
        for t in result.get("transitions", ())
        if not any(t.startswith(LABEL[k]) for k in updates)
    ]
    for k, d in updates.items():
        if d.parts:
            routes.setdefault(k, "event")
        else:
            routes.pop(k, None)
            excluded.add(k)
        notes.append(LABEL[k] + d.reason)
    result["excluded"] = sorted(excluded - routes.keys())
    result["transitions"] = notes
    segments = []
    for f, row in zip(frames, result["events"]):
        causes = (set(row["causes"]) & routes.keys()) - updates.keys()
        causes.update(k for k, d in updates.items() if f.part in d.parts)
        row["causes"] = sorted(causes)
        if causes:
            row["kind"] = "business"
        if "dependency" in updates and "dependency" in causes:
            if row["link"] != "consequence":
                row.update(actor="external", link="condition", object="access")
        elif len(causes) == 1 and causes & updates.keys():
            row["object"] = {
                "scope": "terms",
                "reuse": "asset",
                "rework": "acceptance",
                "estimate": "labor",
            }[next(iter(causes))]
        segments.append(
            {
                "part": f.part,
                "accepted": row["causes"],
                "excluded": sorted(set(f.denied) - causes),
            }
        )
    result["segments"] = segments
    if result["guidance"]["origin"] != "ledger":
        result["guidance"].update(
            kind="business",
            origin="",
            options=[],
            question="",
            reason="按最新确认的事项查找复盘。"
            if routes
            else "此前事项已排除，当前没有其他复盘请求。",
        )
    return result


def _focus_part(raw):
    # The shared splitter discards a few exclusivity markers. Recover their
    # position without joining quoted examples back into the evidence.
    start = part = focus = 0
    for match in _PARTS.finditer(raw):
        if not match["cut"]:
            continue
        if raw[start : match.start()].strip():
            part += 1
        if FOCUS.fullmatch(match["cut"]):
            focus = part + 1
        start = match.end()
    return focus


def topics(q):
    return {k for k, pattern in TOPIC.items() if pattern.search(q)}


def _closed(q, seen, previous):
    closed = {}
    asset = ASSETS.search(q) or re.search("旧|老版|原有|现成|复用|沿用|借用", q)
    access = ACCESS.search(q)
    if (
        "estimate" in seen
        and LABOR.search(q)
        and DONE_EFFORT.search(q)
        and not re.search(
            "多少|几[天人个]|实耗|实付|之前|拟定|待定|未定|尚未|还没|没有确定|未确定", q
        )
    ):
        closed["estimate"] = "已确定，移除原估算请求。"
    if "estimate" in seen and (
        re.search(
            "(?<!分)别(?:再)?估|不用(?:再)?[估算]|不必再算|先不估|暂停估|不用报工|不需要估",
            q,
        )
        and (LABOR.search(q) or "估" in q or ("estimate" in previous and not topics(q)))
        or LABOR.search(q)
        and re.search(
            "撤掉|先放下|自己算|先搁置|取消.{0,5}(?:估算|测算|估工)|(?:估算|测算|估工).{0,4}取消",
            q,
        )
        and not re.search("恢复|又提|重新启动", q)
        or previous == {"estimate"}
        and "scope" not in seen
        and WITHDRAW.search(q)
        and not (
            topics(q)
            or ACCESS.search(q)
            or ASSETS.search(q)
            or re.search("功能|要求|需求|申请|提议|上线|变更|会议|培训", q)
        )
    ):
        closed["estimate"] = "已暂停或撤回估算请求。"
    if (
        "estimate" in seen
        and (
            re.search(
                "(?:撤[销掉回了]|取消|暂停|终止).{0,5}(?:测算|估算|重估|估工|估时)", q
            )
            or re.search(
                "(?:测算|估算|估工|估时).{0,6}(?:转交|改由|交由|改让|移交).{0,6}(?:客户|甲方|对方|业主)",
                q,
            )
            or re.search(
                "(?:客户|甲方|对方|业主).{0,5}(?:自行|自己|负责|接手).{0,5}(?:测算|估算|估工|重估|核算)",
                q,
            )
        )
        and not re.search("恢复|重开|重新启动|重新估|重算", q)
    ):
        closed["estimate"] = "估算请求已撤回或移交外部负责。"
    if (
        "rework" in seen
        and ACCEPTED.search(q)
        and not re.search(
            "怎么|如何|要不要|能不能|待复|要复|另一[批项件个]|别的项目|其他项目", q
        )
    ):
        closed["rework"] = "已通过复核或无需处理。"
    if (
        "reuse" in seen
        and (
            REPLACE.search(q)
            or WITHDRAW.search(q)
            or re.search(
                "(?:要求|决定|改为|改成|确认).{0,4}(?:用新|用全新|从零|另建|另做)", q
            )
        )
        and not re.search("得重[写画制]|要重[写画制]|需要重[写画制]", q)
        and (asset or ("reuse" in previous and not access and not topics(q)))
        and not re.search(
            "省|免|避免|不用重|能不能|无需重|不必重|不从|没从|不用从|没必要|不必再?从|不需要再?从|无需再?从",
            q,
        )
    ):
        closed["reuse"] = "已放弃原成果，移除复用请求。"
    if (
        "scope" in seen
        and not re.search(
            "取消(?:按钮|键|入口|选项|菜单)|(?:人员|人|队|同事|工人).{0,6}撤回(?:来|去)",
            q,
        )
        and (
            COVERED.search(q)
            or WITHDRAW.search(q)
            and "estimate" not in closed
            or re.search("(?:客户|甲方|他们|对方).{0,6}自己[做写画拍]", q)
        )
        and (
            re.search(
                "加项|增项|扩项|需求|要求|功能|变更|追加|提议|不[加做]了|不用加",
                q,
            )
            or not (
                access
                or LABOR.search(q)
                or DEFECT.search(q)
                or closed.keys() & {"reuse", "estimate"}
            )
        )
        and not re.search(
            "收回.{0,6}(?:账号|权限|证书)|撤销授权|取消审批|取消复验|取消验收", q
        )
    ):
        closed["scope"] = "已撤回或确认在约定内。"
    if (
        "dependency" in seen
        and (
            SUPPLIED.search(q)
            or re.search(
                "(?:审批|许可|批复).{0,6}已(?:经)?通过|名单已(?:经)?确认|证发下来了|(?:资料|文件)发下来了",
                q,
            )
        )
        and not (
            BLOCKED.search(q)
            or REVOKED.search(q)
            or re.search(
                "仅仅|只是|仅是|只有|并非|不是|部分|一部分|不完整|只收到|只给|只发", q
            )
        )
        and (
            access
            or re.search("证发下来了", q)
            or "dependency" in previous
            or re.search("不用再?等|不再受阻|无需再?等", q)
        )
    ):
        closed["dependency"] = "前置条件已满足或解除。"
    return closed


def _open(q, seen, current):
    explicit = topics(q)
    if "scope" in seen and re.search(
        "要[再加]|还是[得要]加|恢复.{0,6}(?:需求|要求)|再提|又提|坚持要|加回来|又改回来|(?:又|再次|重新).{0,5}提(?:了)?出|恢复原要求",
        q,
    ):
        explicit.add("scope")
    if (
        "dependency" in seen
        and REVOKED.search(q)
        and (
            ACCESS.search(q)
            or (not explicit and not re.search("需求|要求|功能|加项|客户撤|甲方撤", q))
        )
    ):
        explicit.add("dependency")
    if "rework" in seen and re.search(
        "仍有错|又错|仍要修|复发|又被退|没通过|没过|还得修", q
    ):
        explicit.add("rework")
    if "estimate" in seen and re.search(
        "还要估|还得估|再估|估计作废|原估失效|测算接着做", q
    ):
        explicit.add("estimate")
    if "reuse" in seen and re.search(
        "改用|还是用|继续套|恢复使用|仍然能用|照旧沿用|继续用", q
    ):
        explicit.add("reuse")
    if REOPEN.search(q) or re.search(
        "补估|复盘|求助|怎么|请教|如何|还想|想借用|要求|想加|接着做|继续用|照旧", q
    ):
        return explicit - set(current.denied)
    return set(current.evidence) & explicit


# A requested change to a deliverable can be stated by replacing its shape,
# coverage, count or acceptance terms, without using the word "scope".
_CUSTOMER = re.compile(OWNER.pattern + "|双方|委托方|渠道方|主办方|采购方|经销商")
_TERMS = re.compile("合同|协议|原定|原先|原订单|交付|约定|原单|标书|原报价")
_REVISE = re.compile(
    "改成|改为|扩大到|扩到|扩展到|改作|增加到|调整为|变成|变更为|改过范围"
)
_BOUNDARY = re.compile(
    "(?:原单|订单|合同|约定|原定|原先|标书).{0,10}(?:没列|没写|不交付|不供应|只供|只做|只含|不提供|之外)"
)
_ASK_MORE = re.compile("要一|加上|要补到|要求再|再加|另加|要增加|追加|还想要|再来一")
_BAD = re.compile(
    "[弄放设贴接写填录算印用画编拼]错|[写贴装印接排放画]反|设[低高]了|弄混|过期单价|错误|算重|有误"
)
_REDO = re.compile(
    "重新(?:导出|印|编|制作|绘制|排|出)|重[印编译画填排贴装接做拍写]|补拍|再跑一遍|回去改"
)
_OLD = re.compile(
    "原有|以前|上(?:个|次|季|届|回|批|一版)|老款|旧的|旧版|现成|去年|之前|原来"
)
_APPLY = re.compile(
    "套用|借用|调出来改|用到|沿用|复用|拿来|直接套|用回|接着用|想用|准备用"
)
_SAVING = re.compile("省(?:点|掉|去|些|下|了|事|手工)|少[做写搭配画]|节省|调出来改")
_UNRELATED = re.compile(
    "情节|演练设定|培训示例|假设题|模拟题|我家|家里|家用|作业题|算术题|选择题|造句|怎么填|怎么点|字段名|改颜色|提示语|下拉|统计一下|按钮在哪|列名|练习题|个人预算|小说|定义|名词|什么意思"
)


def _proposals(frames, body):
    """Return clause-local evidence; withdrawals and focus apply afterwards."""
    proposals = {}
    if _UNRELATED.search(body):
        return proposals
    previous = ""
    for f in frames:
        q = f.text
        if not q or f.intent == "definition" or SKIP.search(q):
            previous = ""
            continue
        pair = previous + "，" + q
        keys = set()
        if not re.search(
            "没有要求|不需要|已经取消|不想|没要求|没提出|没有新增|并未|如果|假如|假设|要是|不再|无需|不必|不用|避免|别再",
            q,
        ):
            if (
                _CUSTOMER.search(q)
                and _REVISE.search(q)
                and (_TERMS.search(q) or re.search("扩大到|改过范围|扩到", q))
                and not re.search(
                    "预算|费用|价格|工时|成本|折扣|金额|单价|报价|发票|实付|元|万元|界面|按钮|字段|改名",
                    q,
                )
                or _CUSTOMER.search(pair)
                and _BOUNDARY.search(pair)
                and _ASK_MORE.search(q)
            ):
                keys.add("scope")
            if (
                _BAD.search(pair)
                and _REDO.search(q)
                and not re.search("省去|省掉|免得|节省|省了|免去|省下", q)
            ):
                keys.add("rework")
            if ASSETS.search(q) and (
                _OLD.search(q)
                and _APPLY.search(q)
                and _SAVING.search(q)
                or re.search(
                    "(?:确认|已决定|决定|后来).{0,4}(?:改用|沿用|切换到|复用|继续用).{0,5}(?:旧|已有|原有|现成)",
                    q,
                )
                or re.search("旧项目|老项目|上个项目|现有项目|上个版本|先前项目", q)
                and re.search(
                    "想(?:沿用|复用|借用|套用)|准备(?:复用|沿用)|打算(?:沿用|复用)", q
                )
            ):
                keys.add("reuse")
            if (
                re.search("(?:请|帮忙|麻烦|帮我).{0,5}(?:估|算算)", q)
                and re.search(
                    "校对|翻译|制作|编写|排版|设计|录入|盘点|部署|实施|调试|开发", q
                )
                and re.search("几[个名位]?人|多少人|多少工时", q)
            ):
                keys.add("estimate")
            if re.search(
                "(?:要|得|需|请|负责).{0,6}(?:报出|提交|核算|给出|上报).{0,12}(?:预计|预估|估计|预排).{0,5}(?:工时|人力|人日|人天|工作量|工期)",
                q,
            ):
                keys.add("estimate")
            if (
                LABOR.search(q)
                and re.search("估算|测算|重算|预估|核算", q)
                and re.search("交给|转给|移交|交由|由.{0,6}负责|转到.{0,5}手上", q)
            ):
                keys.add("estimate")
        if (
            (
                _CUSTOMER.search(q)
                and ACCESS.search(q)
                or _CUSTOMER.search(previous)
                and ACCESS.search(previous)
                and re.search(
                    "会给|承诺|答应|负责|要发|答复|提供|补交|送交|会交|发给|说给",
                    previous,
                )
                and not re.search("我们|我方|我司|团队|自己", q)
            )
            and re.search("仍未|还没|迟迟没|尚未|仍然没|依旧没|还是没|依然没有|还未", q)
            and f.part < len(frames)
            and re.search(
                "停着|停工|无法|没法|只能等|开不了|停了|卡住|动不了|被迫延期|没开工|进不去",
                frames[f.part].text,
            )
        ):
            keys.add("dependency")
        keys -= set(f.denied)
        if keys:
            proposals[f.part] = keys
        previous = q
    return proposals


# Conditional work differs from work already blocked by a missing resource.
# Keep all independent assertions, even when the same action is hypothetical
# elsewhere in the handover.
_IF = re.compile(
    "如果|只有|假如|假使|倘若|要是|一旦|只在|除非|若(?=客户|厂家|对方|甲方|业主|项目|验收|测试)"
)
_PENDING = re.compile(
    "(?:还没|未|没有|没|尚无|待)(?:有)?(?:批准|同意|确认|通过|决定|出结果|结果|定下来|点头|答复|签字)"
)
_CONFIRMED = re.compile(
    "(?:已(?:经)?|刚刚|后来|终于|正式).{0,4}(?:批准|同意|确认|通过|点头|签字|发生|失败)"
)
_GATE = re.compile(
    "无法|没法|只能等|卡住|没给|没发|缺少|还缺|当前缺|缺.{0,8}(?:证书|账号|签字|权限|许可|密钥)|给不了|受阻|停着|停工|被迫|等.{0,7}(?:发|交|批|给|开)|动不了|进不去"
)
_LATER = re.compile(
    "(?:以后|下期|有预算|有钱|有余力|等.{0,5}有空|下次|后续|明年).{0,9}(?:再谈|再考虑|再讨论|再决定|再说|再议)|暂不考虑|留待以后|等有.{0,8}再提"
)


def _conditional_changes(frames, routes):
    conditional = set()
    asserted = set()
    uncertain = set()
    inactive = set()
    linked = False
    triggered = False
    pending = False
    for f in frames:
        q = f.text
        if not q or f.intent == "definition":
            linked = False
            continue
        possible = bool(_IF.search(q))
        then = linked and bool(re.match("那就|就|才|则|到时|我们就|再", q))
        linked = possible
        here = (topics(q) | set(f.evidence)) & routes - set(f.denied) - {"dependency"}
        if possible or then:
            conditional.update(here)
            if pending:
                uncertain.update(here)
            continue
        if _LATER.search(q):
            inactive.update(here)
            continue
        if _PENDING.search(q):
            pending = True
            uncertain.update(conditional)
        elif _CONFIRMED.search(q):
            pending = False
            triggered |= bool(conditional)
            uncertain.clear()
        if not SKIP.search(q) and not WITHDRAW.search(q):
            asserted.update(here)
    changes = {
        k: Update((), "已推迟讨论，暂不作为当前任务。") for k in inactive - asserted
    }
    for k in uncertain - asserted:
        changes[k] = Update((), "尚未触发约定的执行条件。")
    if (
        (uncertain or triggered)
        and "dependency" in routes
        and not any(
            _GATE.search(f.text)
            or ACCESS.search(f.text)
            and BLOCKED.search(f.text)
            and not _PENDING.search(f.text)
            for f in frames
        )
    ):
        changes["dependency"] = Update((), "条件性安排没有单独的外部阻塞依据。")
    return changes


def _substituted(frames):
    """Require both a matching substitute and proof that work has resumed."""
    waiting = set()
    switched = False
    for f in frames:
        q = f.text
        if _IF.search(q) or SKIP.search(q):
            continue
        assets = set(ASSETS.findall(q))
        if OWNER.search(q) and re.search("等|没发|没给|没交|未批|尚未|还缺", q):
            waiting.update(assets)
            switched = False
        elif (
            waiting & assets
            and re.search("直接用|改用|替代|换用|沿用|复用|先用", q)
            and not re.search("不能|不再|用不了|不可以", q)
        ):
            switched = True
        if (
            switched
            and re.search(
                "(?:已经|刚刚|已|现在).{0,7}(?:开工|开始|动工|恢复|开做|继续|用上)", q
            )
            and not re.search("不能|没|无法|还要等|计划", q)
        ):
            return not any(
                _GATE.search(p.text) or BLOCKED.search(p.text) and ACCESS.search(p.text)
                for p in frames[f.part :]
            )
    return False


_DENIED_ACCESS = re.compile(
    "(?:申请|审批|授权|权限).{0,8}(?:被退回|退回了|被驳回|未通过|没通过|被拒绝|被拒|失败)"
)
_DEFECT_FIX = re.compile(
    "返修|修复|重做|重新提交|返工|复验|复测|验收|修正|更正|整改|修改后|重编|重交"
)


def _handover_constraints(frames, routes, body):
    """A failed access request and a rejected deliverable have different owners."""
    changes = {}
    for f in frames:
        q = f.text
        if (
            ACCESS.search(q)
            and re.search("只(?:是|有|给|发|收到)|仅是|仅仅", q)
            and re.search("收到|发来|交来|送来|给的", q)
            and not SKIP.search(q)
            and not _IF.search(q)
        ):
            earlier = [
                x
                for x in frames[: f.part - 1]
                if OWNER.search(x.text)
                and ACCESS.search(x.text)
                and BLOCKED.search(x.text)
                and "dependency" not in x.denied
            ]
            if (
                earlier
                and any(
                    _GATE.search(x.text)
                    or re.search("开不了|仍得等|继续等|还得等", x.text)
                    for x in frames[f.part :]
                )
                and not any(
                    SUPPLIED.search(x.text) and not HYPOTHETICAL.search(x.text)
                    for x in frames[f.part :]
                )
            ):
                changes["dependency"] = Update(
                    (earlier[-1].part,), "收到的材料未满足原交付条件。"
                )
        if _DENIED_ACCESS.search(q) and not (_IF.search(q) or SKIP.search(q)):
            blocked = tuple(
                x.part
                for x in frames[f.part : f.part + 2]
                if ACCESS.search(x.text)
                and re.search("拿不到|没法|不能|无法|没有|没拿到|还得等|仍得等", x.text)
            )
            if blocked and not any(
                SUPPLIED.search(x.text) and not HYPOTHETICAL.search(x.text)
                for x in frames[f.part :]
            ):
                changes["dependency"] = Update(
                    (f.part, *blocked), "申请未通过，相关工作仍受阻。"
                )
                if not _DEFECT_FIX.search(body) and not _BAD.search(body):
                    changes["rework"] = Update((), "退回的是前置申请，未发现交付错误。")
    # An internal correction awaiting action is neither a new requirement
    # nor a resource owed by a counterparty.
    if (
        "rework" in routes
        and re.search("退回|打回|驳回", body)
        and re.search("尚未修改|没改完|仍未修改|还没改|尚未修复|没修完", body)
    ):
        if not re.search(
            "卡住|等着|要等|依赖|还缺|没给|没发|没批|没开|没交|无法|待批|未提供|没有提供|拿不到|被卡|停工",
            body,
        ):
            changes["dependency"] = Update((), "待修改的交付物由本方处理。")
        if not re.search(
            "合同|报价|额外|白送|加项|增项|范围|另加|新增|追加|变更|多做|免费|另做",
            body,
        ):
            changes["scope"] = Update((), "修改原交付物未改变约定范围。")
    return changes


def advance(raw, result, role, protect=()):
    """Chronological updates to previously identified business intents."""
    frames = parse(raw)
    body = "，".join(f.text for f in frames)
    proposals = _proposals(frames, body)
    # A renewed demand for free work is a fresh scope event. Its previous
    # withdrawal does not supersede an explicit later request.
    for f in frames:
        if (
            re.search("客户|甲方|业主|买方", f.text)
            and re.search(
                "(?:再次|重新|又|再度)(?:提出|要求|要|希望|申请).{0,6}(?:免费|无偿|不加价)",
                f.text,
            )
            and not re.search(
                "如果|假设|要是|不再|没有|取消|撤回|撤销|拒绝|举例|假如|可能|并未|未曾|不想",
                f.text,
            )
            and any(
                WITHDRAW.search(prev.text)
                and re.search("免费|无偿|合同外|范围外|不加价", prev.text)
                for prev in frames[: f.part - 1]
            )
        ):
            proposals.setdefault(f.part, set()).add("scope")
    if not eligible(result, frames) and not (
        proposals
        and len(frames) == len(result["events"])
        and result["comparison"]["status"] == "absent"
        and result["guidance"]["kind"] in {"report", "unrelated", "uncertain"}
    ):
        return result
    routes = set(result["routes"])
    seen, previous, changes = set(), set(), {}
    focus = _focus_part(raw)
    gates = set()
    for f, row in zip(frames, result["events"]):
        q = f.text
        if not q or f.intent == "definition":
            continue
        if FOCUS.search(q):
            focus = max(focus, f.part)
        local = proposals.get(f.part, set())
        hints = topics(q) | set(f.evidence) | set(row["causes"]) | local
        if ASSETS.search(q) and re.search("用老项目|用旧|借用|复用|沿用", q):
            hints.add("reuse")
        for k in sorted(local):
            if k not in routes or k in changes:
                changes[k] = Update((f.part,), "按交付目标和实际动作保留。")
        item, owner = ACCESS.search(q), OWNER.search(q)
        # Repetition without an owner does not introduce a second supplier.
        if (
            item
            and (BLOCKED.search(q) or "才能" in q or "方可" in q)
            and (owner or not any(g[1] == item[0] for g in gates))
        ):
            gates.add((owner[0] if owner else "", item[0]))
        if (
            "dependency" in seen
            and item
            and BLOCKED.search(q)
            and re.search("没影|没着落|没消息|仍未|还没到", q)
            and "dependency" in result["excluded"]
            and not SKIP.search(q)
            and not re.search("我方|我们|我司|团队", q)
            and any(
                item[0] in x.text and BLOCKED.search(x.text)
                for x in frames[: f.part - 1]
            )
        ):
            changes["dependency"] = Update((f.part,), "仍有其他交付条件未满足。")
        if SKIP.search(q):
            for k in topics(q) & routes:
                changes[k] = Update((), "已从本次查询中排除。")
        elif not HYPOTHETICAL.search(re.sub("(?<=通过的)只有", "仅有", q)):
            closed = _closed(q, seen | hints, previous)
            if (
                f.part > 1
                and re.search("假如|如果|一旦|倘若|要是|万一", frames[f.part - 2].text)
                and re.match("就|那|则|才", q)
            ):
                closed.clear()
            if "dependency" not in seen and not gates:
                closed.pop("dependency", None)
            if (
                "scope" in seen
                and re.search("决定恢复|改回原(?:来|有|先)|按原约定|回到原方案", q)
                and not re.search(
                    "恢复(?:需求|加项|追加)|恢复.{0,5}(?:账号|权限|访问)", q
                )
            ):
                closed["scope"] = "已恢复原约定。"
            if (
                "rework" in seen
                and re.search("已(?:经)?(?:改好|修好|重印|重排|重编|重新导出)", q)
                and not re.search("怎么|如何|复验|再测|再验|但|还要|需要", q)
            ):
                earlier = "，".join(
                    x.text for x in frames[: f.part - 1] if _REDO.search(x.text)
                )
                if any(word in earlier for word in ASSETS.findall(q)):
                    closed["rework"] = "此前要求的修改已完成。"
            if "dependency" in closed:
                matches = {
                    g
                    for g in gates
                    if (not owner or not g[0] or g[0] == owner[0])
                    and (not item or g[1] == item[0])
                }
                if len(matches) == 1 or re.search("都|全", q):
                    gates -= matches
                if item and item[0] == "审批" and "已通过" in q:
                    gates = {g for g in gates if g[1] != "放行"}
                if "证发下来" in q:
                    gates = {g for g in gates if g[1] not in {"入场证", "证件"}}
                if gates and not re.search("无需再?等|不用再?等", q):
                    closed.pop("dependency")
            for k, reason in closed.items():
                if k in routes or k in seen or k in hints:
                    changes[k] = Update((), reason)
            if (
                "estimate" in closed
                and "scope" not in closed
                and "scope" in seen
                and "scope" in result["excluded"]
                and "scope" not in changes
                and not re.search("需求|增项|变更|加项", q)
            ):
                earlier = tuple(
                    x.part
                    for x in frames[: f.part - 1]
                    if "scope" in x.evidence and not WITHDRAW.search(x.text)
                )
                if earlier:
                    changes["scope"] = Update(
                        earlier, "撤回的是估算任务，新增要求保留。"
                    )
            for k in _open(q, seen, f) - closed.keys():
                if k in changes or (
                    k in result["excluded"]
                    and (
                        (
                            k in seen
                            and REOPEN.search(q)
                            and k in f.evidence
                            and not re.search("实际|支出|实付|用了|结算|报销", q)
                        )
                        or (
                            k == "reuse"
                            and "reuse" in f.evidence
                            and re.search("想借用|想复用|想沿用|想套用", q)
                        )
                    )
                ):
                    changes[k] = Update((f.part,), "有新的明确请求，按后续表述处理。")
        elif (
            "scope" in seen
            and WITHDRAW.search(q)
            and "scope" not in routes
            and "scope" not in changes
            and not re.search("已撤|已取消", q)
        ):
            parts = tuple(p.part for p in frames[: f.part - 1] if "scope" in p.evidence)
            if parts:
                changes["scope"] = Update(parts, "尚未确认撤回，保留原请求。")
        # A new unmet prerequisite can be negative in form ("尚未提供")
        # while still being a positive statement of an outstanding dependency.
        if (
            "dependency" in changes
            and "dependency" in hints
            and item
            and BLOCKED.search(q)
            and not SKIP.search(q)
            and "dependency" not in f.denied
            and (owner or "dependency" in row["causes"])
        ):
            changes["dependency"] = Update((f.part,), "仍有前置条件未满足。")
        previous = hints
        seen.update(hints)

    # Re-estimating missed labor and replacing a prior artifact are not,
    # by themselves, proof of a defect in delivered work.
    if (
        "rework" in routes
        and not DEFECT.search(body)
        and not _BAD.search(body)
        and (
            ("estimate" in routes and re.search("漏算|漏估|漏排|重新估|补估", body))
            or ("reuse" in changes and REPLACE.search(body))
        )
        and not re.search("重做|重跑|有误|修好|改正|退回|回炉|整改|修正", body)
    ):
        changes["rework"] = Update((), "缺少已交付成果出错的依据。")

    if (
        "dependency" in routes
        and "scope" in seen
        and re.search("(?:还没|尚未|并未|没有|还未)(?:撤|取|放弃)", body)
        and not re.search(
            "卡住|等批|等交|联调|阻塞|还得等|未提供|没给|未给|没交|没发|没开|没批|未批|权限|账号|授权|证书|进不了|催",
            body,
        )
    ):
        changes["dependency"] = Update((), "未撤回的请求本身不构成阻塞。")

    if (
        "reuse" in routes
        and re.search("模板|脚本|文件|方案", body)
        and re.search("不能上线|无法上线|不能发布|无法发布", body)
        and not (_OLD.search(body) or _APPLY.search(body) or _SAVING.search(body))
    ):
        changes["reuse"] = Update((), "受阻交付物没有沿用旧成果的依据。")
    if (
        "scope" in routes
        and "estimate" in routes
        and re.search("追加(?:多少|几).{0,3}(?:人时|人天|工时|人日)", body)
        and not re.search("合同|新增需求|范围|变更|原单|免费|额外要求", body)
    ):
        changes["scope"] = Update((), "追加的是工作量，未说明新增交付内容。")
    if (
        "rework" in routes
        and re.search("又改回来|又改口|重新加回|又.{0,4}加回来", body)
        and not (DEFECT.search(body) or _BAD.search(body) or _REDO.search(body))
    ):
        changes["rework"] = Update((), "恢复原要求未涉及交付错误。")
    if (
        result["routes"].get("reuse") == "learned"
        and "rework" in changes
        and not changes["rework"].parts
        and not (
            _APPLY.search(body)
            or _SAVING.search(body)
            or re.search("拿旧|老项目|旧版|之前的|照搬|沿袭|利旧|搬过来|借鉴", body)
        )
    ):
        changes["reuse"] = Update((), "历史交付记录未说明复用旧成果。")
    changes.update(_handover_constraints(frames, routes, body))
    if "dependency" in routes and "reuse" in routes and _substituted(frames):
        changes["dependency"] = Update((), "已改用可用成果并开始工作。")
    changes.update(_conditional_changes(frames, routes))
    if (
        "dependency" in routes
        and re.search(
            "(?:我们|我方|我司|团队).{0,4}(?:还没|未|尚未|没有)(?:有)?(?:提供|给|发|开|交|提交|上传)",
            body,
        )
        and not any(
            OWNER.search(f.text)
            and BLOCKED.search(f.text)
            and not re.search("我们|我方|我司|团队", f.text)
            for f in frames
        )
    ):
        changes["dependency"] = Update((), "当前待交付事项由本方负责。")
    if focus and focus <= len(frames):
        target = set()
        for f in frames[focus - 1 :]:
            if not SKIP.search(f.text) and f.intent != "definition":
                target.update(topics(f.text) - set(f.denied))
                target.update(proposals.get(f.part, set()))
                target.update(f.evidence)
        if target & (routes | changes.keys()):
            for k in (routes | changes.keys()) - target:
                if k in LABEL and (k not in changes or changes[k].parts):
                    changes[k] = Update((), "不在这次指定的查询范围内。")
    return project(result, frames, protect, changes)

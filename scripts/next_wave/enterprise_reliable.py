"""V19. Separate what the user needs from the subject of their text.

The only personalized output is an explicit choice. Neither a nearest neighbour
nor another project's vocabulary can silently populate the result list.
"""

import re
from unicodedata import normalize

from enterprise_calibration import EXCLUDE, apply
from enterprise_intent_context import interpret
from enterprise_reasoning import route as previous
from enterprise_request_model import WORK, predict, purpose
from enterprise_settlement import settlement
from enterprise_vocabulary import NEG, matches

# Evidence of work in colloquial descriptions. The gap is bounded to avoid
# connecting a resource in one statement to an unrelated verb much later.
_EXTERNAL = r"(?:监理|供电局|电网|设计院|设备商|园区|承建方|代理商|经销商|业主|总包|集成商|运营商|总部|银行|厂商|供应商|客户|物业|支付公司|承包商|集团|甲方|渠道|上游|对方|第三方|伙伴|外包|机构|厂家|信息科|外协)"
_INPUT = r"(?:资料|到货|底账|网关|回执|保函|通行证|进港证|进场证|用印|进场函|许可|文件|授权|日志|协议|批文|签名|盖章|账号|审批|访问权|数据|名单|串码|凭据|许可|窗口|接口|环境|设备|硬件|到货|通道|网络|原件|证书|编号|样本|测试库|白名单)"
_MISSING = r"(?:还没|一直没|迟迟没|未能|尚未|不给|没能|没(?!买|有买|订|签约|有买过|有采购|[有出]?(?:问题|故障|异常))|一直不|迟迟不|仍未|还缺|缺少|等不到|等着|等(?!于))"
_TIME = r"(?:人月|人日|人天|工日|小时|人时|钟头|工时|工作日|天|个人|人力|工程师|人手)"
_REQUEST = re.compile(
    r"(?:要|预计|估|需|得|再派|大概|留|安排|投入|打算|准备|还得|花|占|出).{0,10}(?:多少|几).{0,5}"
    + _TIME
    + r"|够不够|差多少|配几|预估|工作量|怎么估|低估|高估|估错|算少|还需|算下.{0,6}人|人手|估工|how many|estimate (?:the )?effort"
)
_RELATIONS = {
    "dependency": re.compile(
        rf"(?:还没|尚未|仍未|迟迟没)(?:下发|颁发|发放|批准|开通|签发|签署|发给|开好)[^，,。;；]{{0,12}}{_INPUT}|"
        rf"(?:{_INPUT}|材料).{{0,16}}(?:没准信|什么时候才|迟迟不来|没法拿到|何时才能)|"
        rf"{_EXTERNAL}[^，,。;；]{{0,12}}(?:不拍板|不回传|不放行|不同意接入|不发|不给|未签发|没签|不出具)[^。;；]{{0,14}}(?:没法|无法|卡|阻|不下去|不动|不能|只能等)|"
        r"(?:还没把|未把|迟迟没把|一直没把)[^，,。;；]{1,14}(?:给我们|发来|交给|发给|传来|交过来|传给)|"
        rf"{_EXTERNAL}[^，,。;；]{{0,12}}{_MISSING}[^，,。;；]{{0,12}}(?:给|送|交|来|开|放行|批|下发|提供|发|到|导出|排到|回传|签|授权|回复|准备好|交付)|"
        rf"(?:还没|尚未|一直没|迟迟没|仍未)(?:批|给|下发|开通|收到|拿到|提供|交付)[^，,。;；]{{0,6}}{_INPUT}|"
        rf"{_INPUT}[^，,。;；]{{0,9}}{_MISSING}[^，,。;；]{{0,6}}(?:批|下来|到|给|拿到|开|放行|下发|收到|就绪|送来|齐|通|签发|交|出具|出(?!错|现))|"
        rf"(?:得等|等到|要等|还等|还在等|正等|还缺|就差|卡在|卡着|只等|等着).{{0,10}}(?:{_EXTERNAL}|{_INPUT})|"
        rf"(?:^|[，,。])等.{{0,9}}{_EXTERNAL}.{{0,20}}(?:才|才能|之后)|{_INPUT}.{{0,9}}(?:压在|卡在|盖不了|迟迟不)|"
        r"(?:被|等).{0,8}(?:拨通|放行|放通|开权限|开通|提供资料|提供数据|批复|签批|解锁|批准).{0,12}(?:再|才|后)"
    ),
    "scope": re.compile(
        r"(?:合同|项目|委托|原约定|原定范围|报价|原单|协议|清单)(?:以|之)?外(?:还要|再|多|新提|新增|加)|"
        r"(?:按原价|价格不变|费用照旧|原报价|原来的价)[^，,。;；]{0,8}(?:再|额外|多|加上|带上)|"
        r"(?:只含|只包|只写|只说|只报|仅限).{0,30}(?:也一起|也给|也开|再带|也顺带|再上一|也要上|另外做)|"
        r"(?:谈|提|要不要签|走)(?:合同)?增补(?!协议号|清单号|编号)|白送|免费做|白做|白用|不另付|不另算|不给加钱|不加价|不让调价|不增预算|不增加费用|零费用新增|顺带(?:做|开|加)|"
        r"(?:没买|没订|未采购|不在原|没签|没报过|没包含|没承诺).{0,13}(?:算进|也要|送|补上|也做|顺手|拉进|开通)|"
        r"(?:原来|只签|只约定|只报|原合同|原报价|只含|只包|只覆盖).{0,18}(?:又想|另外加|也要|额外|还要).{0,8}(?:接入|接进|加|送|搭|做|开通|上线)"
    ),
    "rework": re.compile(
        r"(?:做|配|灌|导|接|填|写|传|录|装|算|画|对|挂|套|贴|标|映射|同步|顺序|方向)(?:错了|反了|颠倒|串了|重了)|"
        r"(?:漏[读响行项记报传]|毛病|错误|失灵|故障).{0,8}(?:得修|要修|得改|要改|重测|得重)|修故障|(?:压|装|贴|接|写|配)(?:歪|反|错)了.{0,10}(?:拆|重|再)|"
        r"(?:漏项|错误|故障|缺陷|问题|异常|错单|漏单|报错)[^，,。;；]{0,8}(?:得修|要修|修复|改掉|重验|补齐|补录|修正|纠正)|"
        r"挂错|套错|重配|重贴|改完再|改好再|修完再|补了重验|重新(?:配|洗|核验|跑一|刷一)|"
        r"修利索|热修|重导|修复后|错账|纠错|回滚重|回归(?:验证|检查|用例|没过|未过|测)|"
        r"(?:问题|故障|异常|缺陷|错误).{0,9}(?:改过|修过|修好|重开|重跑|改完|又来|还有|重现)|"
        r"(?:修过|修完|已修|已解决|已关闭|修好了).{0,22}(?:再.{0,6}一遍|又|还是|重现|验证|是否正常)"
    ),
    "estimate": re.compile(
        rf"(?:还得|大概要|平均得|要搭进去|得备|得占|预估|还需|要占|需要|得用|要投|抽调).{{0,5}}(?:多少|几)个?{_TIME}|"
        r"(?:运维|现场|人力|开发|资源|人员|投入).{0,5}(?:粗估|粗算|初估)|估(?:一估|个|算)?(?:剩余|后续|总|实施|开发).{0,4}(?:人日|人周|工时|人天)|"
        r"(?:还需不需要|还需要|要不要|需不需要|还要不要|是否还要)(?:再)?(?:加人|增派|增援|补人|加派)|"
        r"(?:工程师|人手|人力|资源|实施人员).{0,7}缺口.{0,10}(?:算|估)|(?:估|算).{0,8}(?:人力|人手|工程师|人员)缺口"
    ),
    "reuse": re.compile(
        r"(?:用|拿|套|搬|复用).{0,10}(?:工具|程序|材料|策略|脚本|接口|底稿|方法).{0,10}(?:省|少干|少做|少写|减少)|"
        r"(?:克隆|复制|搬用|照抄|移植|借鉴).{0,18}(?:少|省|避免|不再|不用|不必)|"
        r"(?:老项目|上个项目|之前|上次|已有|现成|原来).{0,12}(?:工具|规则|服务|底图|资料|集成包|模型|配置|模板|策略).{0,8}(?:少干|省|少做|不用再|少写)|"
        r"(?:方案库|案例库|组件库|脚本库|知识库|模板库|素材库|资产库|现成的).{0,9}(?:挑|套用|借|照搬|拿|直接|改改|挪用|改造)|"
        r"(?:拿|搬|用上|套用|沿用|借用|照搬|套|调).{0,5}(?:上[一个次家]|旧的|原来的|以前|已交付|现成).{0,9}(?:代码|方案|脚本|组件|文档|模板|模块|底稿|框架)"
    ),
}
_PAST = re.compile(
    r"实际|已报|报齐|结算|核对|结项|结清|报工|批的是|用尽|实录|实耗|计划.{0,10}实|预算执行率|开工前|用光|填了|完事|没算进|漏记|没记|还没报|还没算|未结|还没结"
)
_CUES = {
    "dependency": r"卡|等|拖|批不|没到|缺资料|进不去|走不了",
    "rework": r"故障|回归|打回|重来|返工|返修|返场|验证|再跑|修|改了",
    "scope": r"多做|加点|顺便|范围|送|白给|变更|额外|临时",
    "estimate": r"报价|人手|工期|排期|人天|耗时|人力|多久",
    "reuse": r"旧的|以前|上次|现成|省工|沿用|套用|复用",
}
_EXPLAIN = {
    "dependency": "还在等哪一方交付什么？",
    "rework": "是已有交付出了问题，需要修复或复测吗？",
    "scope": "这项工作在已签范围外，还是原来就已包含？",
    "estimate": "是要估算接下来需要的人手或工时吗？",
    "reuse": "是希望沿用已有成果来减少工作量吗？",
}


def consensus(peers, text, role):
    if not peers or len(peers) > 30 or EXCLUDE.search(text) or NEG.search(text):
        return []
    support = {}
    for peer in peers:
        for entry in peer["entries"]:
            if entry["role"] != role or not matches(entry["phrase"], text):
                continue
            if any(matches(x, text) for x in entry["exceptions"]):
                return []
            if entry["add"] not in _CUES or not apply([entry], text, role)["add"]:
                return []
            support.setdefault((entry["phrase"], entry["add"]), set()).add(
                peer["source"]
            )
    if len({k for _, k in support}) != 1:
        return []
    # A coincident title in unrelated prose is not a request for help.
    if not any(
        text.strip("。，?？!！ ") == phrase for phrase, _ in support
    ) and not re.search(
        r"客户|单子|工单|交付|项目|进场|合同|验收|方案|售后|接手|复盘|经验|求助|如何应对|怎么(?:办|处理|做|推进)|下一步|what should|how to",
        text,
    ):
        return []
    return sorted({k for (_, k), sources in support.items() if len(sources) >= 2})


def route(raw, entries=(), model=None, *, role="交付", corrections=(), peers=()):
    intent = interpret(raw)
    text = intent["focus"]
    scores = predict(text) if text else {}
    if text and text == raw and (request := purpose(text, scores)):
        intent = {
            "kind": request,
            "reason": {
                "field": "更像是在询问界面操作，未自动推荐项目经验。",
                "report": "更像是在查记录或统计，未自动推荐项目经验。",
                "definition": "更像是在询问术语含义，未自动推荐项目经验。",
            }[request],
        }
        text = ""
    guide = {
        "kind": intent["kind"],
        "reason": intent["reason"],
        "question": "",
        "options": [],
        "origin": "",
    }
    if not text:
        return {
            "routes": {},
            "excluded": [],
            "model": "not_needed",
            "fallback_blocked": True,
            "segments": [],
            "comparison": {
                "status": "absent",
                "scope": "unknown",
                "basis": "",
                "clarify": "",
            },
            "guidance": guide,
        }

    result = previous(text, entries, role=role, corrections=corrections)
    if model is not None:
        result["model"] = "not_needed"
    whole = previous(raw) if text != raw else result
    if text != raw:
        result["excluded"] = sorted(
            set(result["excluded"]) | (set(whole["excluded"]) - set(result["routes"]))
        )
    result["guidance"] = guide
    balance = result["comparison"] = settlement(
        raw, text, result["comparison"], whole["comparison"]
    )
    routes = result["routes"]
    veto = set(result["excluded"])
    body = normalize("NFKC", text).casefold()
    tentative = [k for k, src in routes.items() if src == "similar"]
    for k in tentative:
        routes.pop(k)
    if (
        re.search("不用等|无需等|不需要等|不必等|无需再等", body)
        and "dependency" not in routes
    ):
        veto.add("dependency")
    for k, pattern in _RELATIONS.items():
        if (
            k not in veto
            and pattern.search(body)
            and k not in apply(corrections, body, role)["remove"]
        ):
            routes.setdefault(k, "relation")
    if (
        "stable" not in veto
        and balance["scope"] == "budget"
        and balance["status"] == "equal"
    ):
        routes["stable"] = "balance"
    else:
        routes.pop("stable", None)
    if (
        routes.get("estimate") not in ("project", "reviewed")
        and not _REQUEST.search(body)
        and (
            balance["status"] == "equal"
            or _PAST.search(body)
            or ("scope" in routes and re.search("每周|每月|驻点|值守", body))
        )
    ):
        routes.pop("estimate", None)
    if (
        routes.get("reuse") not in ("project", "reviewed")
        and re.search("原来.{0,5}报价", body)
        and not re.search("套用|沿用|复用|省|模板|现成", body)
    ):
        routes.pop("reuse", None)
    if (
        routes.get("estimate") not in ("project", "reviewed")
        and not _REQUEST.search(body)
        and (
            ("dependency" in routes and "工期" in body)
            or balance["status"] == "ambiguous"
            and re.search("重复|偏差为零|初稿|金额|目标|结算", body)
        )
    ):
        routes.pop("estimate", None)
    if (
        routes.get("reuse") not in ("project", "reviewed")
        and re.search("省出来的时间|共用的.{0,5}工时", body)
        and not re.search("沿用|复用|套用|资产|脚本|模板", body)
    ):
        routes.pop("reuse", None)
    if (
        balance["status"] == "ambiguous"
        and routes.get("estimate") not in ("project", "reviewed")
        and re.search(r"换算|单位|按几小时|每天折|怎么折", body)
        and not re.search(r"预估|估算|要投|怎么估|需要几|还需几", body)
    ):
        routes.pop("estimate", None)
    # A legacy template can be the object of conversion, not an asset that
    # saves effort. A clone need not mean rework.
    if (
        routes.get("reuse") not in ("project", "reviewed")
        and re.search(
            r"(?:老|旧|历史|原始).{0,10}(?:模板|数据|表格|格式).{0,12}(?:逐[条张项个]|迁移|映射|重做|废弃|重建|清理)",
            body,
        )
        and not re.search("沿用|复用|套用|省工", body)
    ):
        routes.pop("reuse", None)
    if (
        "reuse" in routes
        and routes.get("rework") not in ("project", "reviewed")
        and re.search(r"(?:克隆|复制|套用).{0,18}(?:少配|少做|少写|省掉)", body)
        and not _RELATIONS["rework"].search(body)
        and not re.search("返工|缺陷|复测|重验|重做", body)
    ):
        routes.pop("rework", None)
    if (
        routes.get("reuse") == "phrase"
        and balance["scope"] == "budget"
        and re.search("脚本|模板", body)
        and not re.search(
            "省|沿用|复用|接着用|拿来|套用|节约|照搬|用上|已有|现成|之前|少做|上次|上个项目|前次|拿上|上家",
            body,
        )
    ):
        routes.pop("reuse")
    if (
        routes.get("dependency") == "relation"
        and "rework" in routes
        and re.search("怎么让客户确认|如何让.{0,6}确认", body)
        and not re.search("卡住|没|未|不批|等待|还在等|迟迟", body)
    ):
        routes.pop("dependency")
    # Learn complementary work predicates only. No model vote can establish
    # equality or reactivate a rejected rule. Weak cues trigger clarification.
    predicted = []
    if (
        scores
        and not (veto or EXCLUDE.search(body) or NEG.search(body))
        and not any(
            m["role"] == role and matches(m["phrase"], body) for m in corrections
        )
    ):
        for label in sorted(WORK, key=scores.get, reverse=True):
            margin = scores[label]
            if label in routes or margin < 0.1:
                continue
            if (
                label == "estimate"
                and balance["status"] != "absent"
                and not _REQUEST.search(body)
            ):
                continue
            if (
                label == "reuse"
                and balance["status"] != "absent"
                and not re.search("沿用|复用|拿来|套用|省工|模板|上一个|上次", body)
            ):
                continue
            if (
                margin >= 0.32
                and len(body) >= 8
                and (intent["kind"] == "business" or margin >= 0.58)
                and (
                    balance["status"] == "absent"
                    or _RELATIONS[label].search(body)
                    or re.search(_CUES[label], body)
                )
            ):
                routes[label] = "learned"
            else:
                predicted.append(label)
    # Pooling a bill or computing savings isn't reuse of an existing asset.
    if (
        routes.get("reuse") not in ("project", "reviewed")
        and re.search(
            r"(?:共用|合用|共享).{0,6}(?:账号|账户|账单|额度)|省了?(?:几|多少)(?:个点|%|元|块)",
            body,
        )
        and not re.search("复用|沿用|套用|拿来|省工|模板|脚本|组件", body)
    ):
        routes.pop("reuse", None)
        predicted = [label for label in predicted if label != "reuse"]
    for step in result["segments"]:
        step["accepted"] = [k for k in step["accepted"] if k in routes]

    # Ask for the missing ledger facts even when a separate work issue is clear.
    if balance["clarify"] and (
        not routes
        or re.search(
            r"预算|实耗|报齐|批复|对账|结算|结清|持平|支出|实付|[0-9]+元", body
        )
    ):
        guide.update(question=balance["clarify"], origin="ledger")
    if routes:
        if guide["kind"] == "uncertain":
            guide.update(kind="business", reason="已根据项目用语或工作关系识别事项。")
        return result
    if (
        balance["status"] != "absent"
        or veto
        or NEG.search(body)
        or EXCLUDE.search(body)
    ):
        result["fallback_blocked"] = True
        if balance["status"] == "different":
            guide.update(reason="已核对出差额，未归入预算持平。")
        return result

    blocked_here = any(
        row["role"] == role and matches(row["phrase"], body) for row in corrections
    )
    shared = [] if blocked_here else consensus(peers, body, role)
    if shared:
        guide.update(
            origin="peers",
            options=shared,
            question="多个授权项目对这类说法的理解一致。也按这个分类查本项目的经验吗？",
        )
        return result
    if model is not None and not blocked_here and not result["fallback_blocked"]:
        candidate = previous(text, entries, model, role=role, corrections=corrections)
        result["model"] = candidate["model"]
        tentative = [
            k
            for k, src in candidate["routes"].items()
            if src in ("similar", "semantic")
        ]
    cues = [k for k, p in _CUES.items() if re.search(p, body)]
    options = list(dict.fromkeys(tentative + predicted + cues))[:2]
    guide.update(
        options=options,
        origin="similar" if tentative else "clarify",
        question=_EXPLAIN[options[0]]
        if len(options) == 1
        else "你想查哪类项目经验？"
        if options
        else "请补充谁遇到了什么问题，以及你希望核对什么。",
    )
    return result

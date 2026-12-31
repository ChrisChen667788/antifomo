"""Reconcile named work, assignments and external prerequisites within one request.

This pass projects only confirmed changes or independently actionable work. It
does not compare amounts, look up project state, or make a cross-turn assignment.
"""

import re

import enterprise_chain_state as chain
import enterprise_lifecycle as life
import enterprise_responsibility as resp
from enterprise_frames import parse
from enterprise_library import clean
from enterprise_obligations23_state import Register
from enterprise_responsibility import Owner

# These are object heads, not labels. A bare object mention cannot start work.
_SUBJECT = re.compile(
    r"(?:[a-z0-9甲乙丙丁一二三四]+号?|[东西南北]区)(?:工单|项目|站点|模块|仓|区|组|单)|"
    r"(?:工单|缺陷|问题|任务|项目)[a-z0-9甲乙丙丁一二三四]+|"
    r"周报|月报|短信|邮件|通知|巡检|上门|培训|演示|登录|注册|导出|导入|支付|同步|"
    r"打印|迁移|部署|安装|测试|调试|联调|开发|运维|接口|看板|报表|工单|手册|模板|脚本|课件|清单|底稿|图纸"
)
_TEAM = re.compile(
    r"直销组|渠道组|区域支持组|技术支持组|运维组|服务组|客服组|实施组|销售组|售前组|交付组|"
    r"销售|商务|客户经理|售前|(?<![没未已需能要])交付(?!的(?:产品|版本)|物|件|后|给|过|了|量|完)|"
    r"售后|客服|服务(?!商|器|费|合同|期|项|台账|包|清单|质量|标准|时长|内容|价格)"
)
_TEAMS = {
    **resp._ALIASES,
    "直销组": Owner.SALES,
    "渠道组": Owner.SALES,
    "区域支持组": Owner.SERVICE,
    "技术支持组": Owner.SERVICE,
}
_MOVE = re.compile(resp._TRANSFER.pattern + "|交接给|转手给|转回|接替|交还给|归到")
_DECLINE = re.compile(
    r"没(?:有)?|并未|不曾|尚未|不再|并非|未能|未曾|拒绝|不要|不同意|不准|禁止|否认|没有必要"
)
_PENDING = re.compile(
    r"如果|假如|假设|以后有预算|等有预算|若|一旦|除非|万一|可能会|拟(?:转|移|改|交)|考虑|打算|"
    r"计划(?:把|转|改|交|由)|准备(?:把|转|改|交)|预计|待确认|尚未决定|是否|能否|要不要|会不会|了吗"
)
_HANDOFF = re.compile(
    resp._HANDOVER.pattern
    + "|手上还有|还有哪[一几]?[件项条]|还归谁|其余事项|目前谁|现在谁"
)
_ALL = re.compile(r"都|一并|一起|同时转|全部|各自|这[两三四]项|上述各项|整包")
_REVERSE = re.compile(
    r"(?:取消|收回|撤销|撤回|作废|推翻)(?:了|刚才|之前|原先|此前|上次|昨天|的|那次|这次)*"
    r"(?:撤回|撤单|取消|暂停|停用|叫停|搁置|放弃|撤销)"
)
_REOPEN = re.compile(
    r"再估|再算一次|重报|再报价|继续查|继续$|接着做|要补上|改回来|恢复|重开|重启|重提|重新(?:开[了启]?|下单|确认|启用|提出|要求|申请|报价|测算|估算)|"
    r"(?:还|仍|又|再度|再次|坚持|改口|照旧|继续).{0,8}(?:送|做|加|要|提|给|用|报|算|估|修)|"
    r"加回|提了?回|拿回来|照做|照办|按原计划执行"
)
_CLOSE = re.compile(
    resp._PAUSE.pattern
    + r"|(?:已|刚|现已|只)撤(?:了|掉|消|$|(?=[，。；,.!！]))|不用算了|停了|先放下|不再需要|不必|不再(?:用|沿用|复用)|放一边|不要了|暂不考虑|先不报|不报价"
)
_SCOPE = re.compile(
    r"合同(?:以|之)?外|合同.{0,4}(?:没|不|未)(?:有|含|包含|涵盖|约定|签|写)|"
    r"范围外|不在.{0,6}范围|原.{0,5}(?:不含|没包)|增项|加项|新增需求|变更单|"
    r"(?:免费|无偿|额外|临时|顺便).{0,5}(?:加|做|送|提供|扩)|白送|白拿|另加|追加|加做|新加.{0,10}(?:要求|需求)"
)
_COVERED = re.compile(
    r"(?:按|照|恢复|回到|改回).{0,3}(?:原合同|原约定|原协议|原范围|合同内|合同只)|"
    r"(?:翻|核|查|对照).{0,6}(?:验收清单|原合同|协议).{0,15}(?:原本就|本来就|已含|已列)|"
    r"(?:确认|同意|决定|已经|双方已).{0,12}(?:另签付费|签了补充|另行付费|纳入原合同)|"
    r"(?:合同|验收清单|原协议).{0,4}(?:原本就|本来就|已包含|已含|已明确|明确包含)"
)
_PRICE = re.compile(
    r"(?:(?<!纪)要|请|出|给|做|报|索取|申请|重新|恢复|取消|暂停|撤回|撤销|重启|叫停|接手|负责).{0,5}(?:报价|询价|估价)(?!单|表|模板|底稿|框架|里|内|中|上|之外|以外|范围|清单|文件|条款|明细)|"
    r"(?:扩到|增加到|升到|升级|扩容|扩展|增购).{0,14}(?:多花|多付|要|增加)?多少钱|(?:核算|算一下|估算|预估).{1,9}(?<!免)费(?:用|$)|"
    r"(?:报价|询价|估价)(?:已发|的事|工作|请求|任务|安排|需求|申请|转|改由|恢复|撤回|取消|暂停|叫停|已经|仍需|交给)|"
    r"(?:算|估|核|报(?!价)|查一下).{0,12}(?:总价|单价|价格|费用|报价(?![里内中上单表])|成本|服务费|运维费|实施费|年费|租金|价钱|价款)|"
    r"(?:总价|单价|报价|价格|费用|服务费|运维费|成本).{0,6}(?:算给|算一下|估一下|核一下|报给|重新算|重算)"
)
_PRICE_DONE = re.compile(
    r"(?:已(?:经)?|刚刚|刚才).{0,6}(?:报完|交了表|提交|报出|给出|发给|交稿|发出|发走|交完|发了报价|报了价)|"
    r"(?:估算|测算|报价|询价|估价).{0,6}(?:已交|已发|已报|完成了|已定稿|已敲定|已完成|已提交)"
)
_NEXT_VERSION = re.compile(
    r"(?:不再需要|不用|不要|无需|不必).{0,5}(?:第?[二三四2-4]版|新版|下一版|再报|再算|再估|重报|修改版)"
)
_LABOR = re.compile(
    r"再估|再算一次|用工评估|工时|人天|测算|估算|人日|人手|工作量|人力|几个?人|多少人|重估|估工"
)
_COPY = re.compile(
    r"(?:参照|按照|按|照|拿|用|套|调取|借用|沿用|复用|参考|套用).{0,5}"
    r"(?:去年|上[一期次回轮届个]|前[一期次回轮届]|原有|老项目|旧|以往|此前).{0,18}"
    r"(?:表|文档|底稿|清单|课件|图纸|案例|脚本|组件|模块|方案|模板|手册|话术|插图|格式|模型|设计稿)"
)
_FETCH_ASSET = re.compile(
    r"(?:请|帮|能|麻烦|调|拿|找).{0,10}(?:之前|往年|上次|以前|老|原有|先前|项目).{0,15}"
    r"(?:手册|模板|脚本|案例|清单|素材|成果图|课件|底稿|讲稿|讲标稿|架构图).{0,8}"
    r"(?:拿来|找给|找来|找出|调来|调出|借来|取来|搬来|继续用|作为)"
)
_DECLINE_ASSET = re.compile(
    r"不(?:再)?(?:借|用|参考|采用|调取).{0,4}(?:旧|原有|上次|前次|以前|往年|去年).{0,10}"
    r"(?:样例|范本|示例|模板|清单|方案|材料|案例|手册|课件|脚本|文案|插图|图纸)"
)
_REUSE = re.compile(r"复用|套用|沿用|利旧|借用|照旧使?用|照搬|用回|改用旧|启用旧|套回")
_FIX = re.compile(
    r"催修|要修|修一下|修复|修好|修掉|修完|修正|改好|改完|修补|负责修|得修|继续修|查漏|返工|返修|整改|纠错|复测|复验|排查并修"
)
_FAULT = re.compile(
    r"失灵|闪烁|标错|报错|故障|缺陷|出错|有误|错误|乱码|漏[发迁导列项单]|重复(?:发|扣|打|计)|"
    r"闪退|掉线|消失|不合格|超时|错位|错列|失败|少了.{0,3}[行列项]|[算发打记]两遍"
)
_FIXED = re.compile(
    r"(?:已(?:经)?|刚(?:刚)?|确认|终于|全部|都|均).{0,5}(?:修好|修复|修完|修正|解决|改好|改完|补齐|关闭|关单|闭环|结案)|"
    r"(?:修好|修完|改好|改完|修正|补齐)(?:并|后|与|且|再)?(?:签字|签收|复核|验过|验证通过|回访确认)了?|"
    r"(?:确认|同意|明确)(?:可以|允许|已|可)?(?:结单|关单|关闭工单)|"
    r"(?:修好|修复|解决|改完|修完|改好|补齐|关单)了|修复.{0,4}已(?:经)?上线|(?:工单|单子).{0,4}关了"
)
_RETEST = re.compile(
    r"(?:待|要|得|还需|需要|没|未|等待|安排|无法|必须|继续).{0,4}(?:复[验测]|回归)|"
    r"(?:复[验测]|回归).{0,6}(?:未|没|失败|排队|受阻|等|待|又|仍|卡)"
)
_RESOURCE = re.compile(
    r"(?:校区|门店|机构|站点|设备|用户|网点|园区|学校|分支|账号)(?:数目|数量|数)|"
    r"入场码|进场码|入场证|吊装手续|施工手续|盖章函|订单号|营业时段|开门时间|录屏|授权函|源表|课程目录|底稿|样音|电源|原始数据|日志|样本|门禁卡|口令|白名单"
)
_WAIT = re.compile(
    r"等(?:待)?(?:客户|校方|甲方|厂家|供应商|原厂|对方|业主|园区|物业|外部|第三方)|"
    r"(?:未|没)把.{0,10}(?:发来|交给|发出|送来|寄来)|没送电|没确认|未确认|还缺|仍缺|缺少|缺着|没接上|未接通|没批|未批|催交|未就绪|未开放|还在催|没拿到|没到|没收到"
)
_RECEIVED = re.compile(
    r"(?:昨天|昨日|今天|刚刚|上周|当时|前天).{0,6}获批后|获批后.{0,10}已(?:经)?(?:结束|开始|完成|进场|施工)|已经获批|已确认|已经确认|已齐|收齐|到齐|收全|已通|已开|已收到|拿到手|已生效|已下发|已发放|已获批|已补齐"
)
_REVOKED = re.compile(r"收回|失效|撤销授权|过期|封停|冻结|关停|撤销了?权限|被停用")
_MIXED = re.compile(
    r"、(?=把|请|修复|修正|核算|测算|估算|复用|沿用|返工|加做|增补)|并且|同时|还要(?!多花|多付|多少钱)|另请|(?=还需)|而且|以及|并(?=请|要|负责|估|修|重|沿用|复用|转|把)|但(?!是)"
)
_AMBIGUOUS = re.compile(
    r"字段名|怎么填|哪里点|怎么点|下拉框|是什么意思|怎么翻译|举例|小说|演练设定|假想|假设场景|请统计|查询历史"
)


def _team(token):
    return _TEAMS.get(token) or _TEAMS.get(token.removesuffix("组"))


def _assignment(q, role):
    # Delivery to a recipient describes the faulty product, not assignment
    # of the later repair to that recipient.
    if re.search(
        r"(?:已(?:经)?|之前|早先|上次).{0,3}(?:交给|交付给|发给)(?:客户|甲方|业主|对方)的",
        q,
    ) and _FIX.search(q):
        return None, None, False
    move = _MOVE.search(q)
    before = q[: move.start()] if move else q
    source = _TEAM.search(before)
    actor = _team(source[0]) if source else None
    if move:
        target = q[move.end() :].lstrip("了给由至到")
        if re.match("我(?!们)", target):
            return _team(role), actor, True
        if re.match("客户(?!经理)|甲方|对方|第三方|外包商|业主", target):
            return Owner.EXTERNAL, actor, True
        recipient = _TEAM.search(target)
        if recipient:
            return _team(recipient[0]), actor, True
        return None, None, True
    if re.search(
        r"(?:改由|由)?(?:客户|甲方|业主|对方)(?:自己|自行)(?:负责|做|修|估|处理|报价|计算|测算)",
        q,
    ):
        return Owner.EXTERNAL, None, True
    if re.search(r"我(?:来|负责|接手|接回)", q):
        return _team(role), None, True
    return actor, None, bool(actor and re.search(r"接手|接过|接回|接管|接办", q))


def _category(item):
    if re.search("许可|账号|权限|授权|密钥|口令|证书|环境|白名单|网络|通道|门禁", item):
        return "access"
    if re.search("时间|时段|审批|批复|签字|签章|盖章|排期|确认", item):
        return "decision"
    if re.search("数|表|样本|名单|日志|截图|录屏|订单号|样音", item):
        return "data"
    return "material"


def _condition(book, q, part, owner, moved):
    """Bind changes to issuer and material separately from the follow-up owner."""
    suppliers = chain._names(q.replace("客户经理", ""), chain._SUPPLIER)
    if not suppliers:
        suppliers = chain._names(
            q, re.compile("房东|主办方|承办方|场地方|校务处|业委会|出租方|有关部门")
        )
    if len(suppliers) > 1 and re.search(
        "客户(?:信息部|总部|分行)|业主(?:信息部|总部)", q
    ):
        suppliers = suppliers[:1]
    items = []
    for phrase in re.split("和|与|及|、|或|以及", q):
        special = _RESOURCE.search(phrase)
        items.extend([special[0]] if special else chain._items(phrase))
    items = list(dict.fromkeys(items))
    if chain._INTERNAL.search(q):
        return []
    pending = chain._WAIT.search(q) or _WAIT.search(q) or re.search("缺的|缺少的", q)
    revoked = _REVOKED.search(q)
    settled = _RECEIVED.search(q) or chain._SUPPLY.search(q) or life.SUPPLIED.search(q)
    bypass = chain._BYPASS.search(q)
    # A retrospective sentence can contain both the former wait and the
    # receipt. The wait is historical only when the receipt follows it.
    historic = (
        pending
        and settled
        and items
        and pending.start() < settled.start()
        and re.search("原来|以前|之前|此前|当时|原先|先前", q[: pending.start()])
        and not re.search(
            "还没|未|没有|预计|承诺|部分|一半|等到|明天", q[pending.end() :]
        )
    )
    if historic:
        action = "satisfy"
    elif bypass:
        action = "close"
    elif revoked or pending:
        action = "resume"
    elif settled and not re.search(
        "没|未|承诺|部分|只给|只收|一半|仅|不全|预计|明天|下周|答应|计划|到齐后|收到后|拿到后|才[能可]",
        q,
    ):
        action = "satisfy"
    elif moved and (items or re.search("催办|跟催|催收|催交", q)):
        action = "transfer"
    else:
        return []
    known = book.find("dependency")
    if suppliers == ["对方"] and len({t.supplier for t in known}) == 1:
        suppliers = [known[0].supplier]
    if (
        action == "resume"
        and not revoked
        and re.search("没要求|没有要求|没有在等|不用等|不缺|无需|不曾要求", q)
    ):
        return []
    if historic and not known:
        for supplier, item in chain._pairs(suppliers or [""], items):
            book.apply(
                "dependency",
                "start",
                part,
                owner,
                item,
                supplier=supplier,
                condition=_category(item),
            )
        known = book.find("dependency")
    if not known and (not suppliers or not items or action != "resume"):
        return []
    if (
        not items
        and not suppliers
        and not re.search(
            "都|全部|一并|那份|该项|获批后|被收回|已收齐|再次失效|不再依赖|不用再等|不必再等",
            q,
        )
    ):
        return []
    alternative = part if chain._EITHER.search(q) else 0
    pairs = chain._pairs(suppliers or [""], items or [""])
    touched = []
    for supplier, item in pairs:
        existing = book.find("dependency", item, supplier)
        if not existing and not (item and supplier and action == "resume"):
            continue
        if action == "resume" and not existing:
            action_here = "start"
        else:
            action_here = action
        touched.extend(
            book.apply(
                "dependency",
                action_here,
                part,
                owner,
                item,
                supplier=supplier,
                condition=_category(item),
                all_matching=bool(_ALL.search(q)),
                alternative=alternative,
            )
        )
    return touched


def _subjects(q, label, book):
    if label == "reuse":
        heads = re.findall(
            r"脚本|方案|课件|清单|底稿|图纸|文档|模板|手册|话术|插图|组件|案例", q
        )
    else:
        heads = [s for s in _SUBJECT.findall(q) if s != "工单"]
    named = [s for s in heads if book.find(label, s)]
    if named and not re.search("另一个|另有|另一项", q):
        return list(dict.fromkeys(named))
    if len(heads) > 1 and re.search("和|以及|、|与", q):
        return list(dict.fromkeys(heads))
    return heads[:1] or [""]


def _actions(q, book, moved):
    """Classify each predicate independently. A price request can use an old asset."""
    labels = {}
    price = bool(_PRICE.search(q))
    asset = bool(_COPY.search(q) or _REUSE.search(q) or _FETCH_ASSET.search(q))
    labor = bool(_LABOR.search(q))
    scope = bool(_SCOPE.search(q))
    fix = bool(_FIX.search(q) or _FAULT.search(q))
    undo = _REVERSE.search(q)
    close, resume = _CLOSE.search(q), _REOPEN.search(q)
    if moved and not close and not undo:
        action = "transfer"
    elif undo or (resume and (not close or resume.start() > close.start())):
        action = "resume"
    elif close:
        action = "close"
    else:
        action = "start"
    if scope:
        labels["scope"] = action
    if _COVERED.search(q) and (scope or book.find("scope")):
        labels["scope"] = "close"
    if asset:
        labels["reuse"] = action
    if _DECLINE_ASSET.search(q):
        labels["reuse"] = "close"
    if "不用算了" in q and book.find("estimate"):
        labels["estimate"] = "close"
    if (
        (asset or book.find("reuse"))
        and (
            (life.REPLACE.search(q) and not re.search("省|免|避免", q))
            or re.search("不用.{0,8}(?:旧|原有|上次)", q)
        )
        and not fix
    ):
        labels["reuse"] = "close"
    if (
        price
        or labor
        or (book.find("estimate") and re.search("报价|询价|估价", q) and not asset)
    ):
        labels["estimate"] = action
        if _PRICE_DONE.search(q) and not re.search(
            "尚未|没|未|还需|还要|交给.{0,5}(?:负责|估|核算|报价|处理)", q
        ):
            labels["estimate"] = "close"
    if _NEXT_VERSION.search(q) and book.find("estimate") and not scope:
        labels["estimate"] = "close"
    if fix and not (labor and re.search("估.{0,6}修|修.{0,5}(?:人天|工时)", q)):
        labels["rework"] = action
    if fix or book.find("rework"):
        if not moved and (
            _RETEST.search(q)
            or re.search(
                "复发|又出错|再次报错|再次出现|重开工单|再验|再跑一次|第二次验收|如何回归|场景回归|做回归|复验时",
                q,
            )
        ):
            labels["rework"] = "resume"
        elif (life.ACCEPTED.search(q) or _FIXED.search(q)) and not re.search(
            "未|没|还要|还得|都得|仍须|必须|改好再|修好再|请.{0,6}(?:修好|改好)|需要|修好后再|修完后再|要求|才能|才可|需修|请修|复验前",
            q,
        ):
            labels["rework"] = "close"
    if labels:
        return labels
    if re.search(
        "哪些|哪条|哪件|哪项|什么|怎么|原因|待办|吗$|还需不需要", q
    ) or chain._WAIT.search(q):
        return {}
    if (
        action == "close"
        and not undo
        and re.search(r"原型|方案|样稿|画面|培训|项目|列表|计划", q)
        and not any(t.subject and t.subject in q for t in book.tasks)
    ):
        return {}
    if re.search(r"恢复|重启|重新启动", q) and re.search(
        "项目|系统|正常|联调|生产|施工|网络|环境|账号|授权|权限|线路|设备|业务|部署|演示",
        q,
    ):
        return {}
    if action == "start" or re.search("其余|其他|另外的|剩余|剩下|[两三四]件照办", q):
        return {}
    # An explicitly named object outranks the most recent unrelated task.
    referred = {
        task.label
        for task in book.tasks
        if task.subject and task.subject in q and not task.condition
    }
    if re.search(
        "要求|需求|增补|加回|坚持.{0,5}送|提了?回|仍要免费|又.{0,4}提|改回来", q
    ) and book.find("scope"):
        referred = {"scope"}
    if re.search("工单|报错|返场", q) and book.find("rework"):
        referred = {"rework"}
    if re.search("底稿|模板|脚本|手册|课件", q) and book.find("reuse"):
        referred = {"reuse"}
    if not referred:
        if re.search("决定放弃|免掉重新", q) and not re.search("这项|那项|上述", q):
            return {}
        if (
            moved
            and re.search("把|将", q)
            and not re.search("这项|该项|上述|它|这件|这两|整项|一并", q)
        ):
            return {}
        if not (
            undo
            or moved
            or re.search(
                r"该|这|那|它|决定|通知|说|叫停|撤回|撤销|暂停|撤单|取消|照做|照办|仍要|继续|坚持|提了?回|又要|恢复|重启|不要了|补上",
                q,
            )
        ):
            return {}
        referred = {t.label for t in book.recent if not t.condition}
    if len(referred) != 1 and not _ALL.search(q):
        return {}
    return {k: action for k in sorted(referred)}


# A prior reference plus a concrete new use is evidence of reuse. A plain
# mention of a historic document, including a delivered one, is insufficient.
_PRIOR = re.compile(
    r"去年|往年|前年|去年底|上(?:个|回|次|一|届|月|周|期)|以前|此前|之前|老(?:客户|厂|店|项目)|原来的"
)
_MATERIAL = re.compile(
    r"视频|片段|录像|录屏|版式|讲稿|发言稿|话术|图片|素材|文案|课件|手册|"
    r"图纸|底图|模板|示例|样例|案例|图表|那[一本份段节页张套]|那一[段节页张套]"
)
_ADOPT = re.compile(
    r"照着|照.{1,9}那|拿来|搬来|剪(?:辑|个|成)|剪出|放进|插入|并入|调入|改编|"
    r"直接用|作为底|当(?:作)?底|引用|采用|继续用|加进|嵌入|套进"
)
_LAYOUT = re.compile(
    r"(?:版式|格式|结构|样式|排版|布局).{0,5}(?:照|参照|按).{1,12}(?:那|上回|上次|旧|原来)"
)
_FEE_REQUEST = re.compile(
    r"(?:运费|运输费|租金|人工费|服务费|使用费|年费|单价|报价|总价|费用|成本)"
    r".{0,7}(?:多少钱|多少|几块|几元|给.{0,3}个数|报个价)|"
    r"(?:另收|多收|还要收|另付|多付|要价|收费|加收).{0,4}多少钱|"
    r"(?:给我|请报|算下|说说|报一下).{0,8}(?:费用|成本|总价|单价|运费)"
)
_DELIVERY_TIME = re.compile(
    r"(?:几点|多久|几天|多长时间|最早|最快|什么时候|何时).{0,7}"
    r"(?:能|可以|才能).{0,8}(?:交|发|送|改完|出稿|上线|完工|做完|修好|装完)"
)
_CHANGE_BASE = re.compile(
    r"(?:原单|合同|协议|服务|订单|范围|套餐|原定).{0,8}只(?:签|做|管|包|含|有|提供|出)|"
    r"(?:维保|服务包|协议|订单|原单|已签|签的).{0,8}(?:没有|没含|没写|不含|未含|没列|不包)|"
    r"(?:之前|原来|当初|原先).{0,5}(?:没签|没约定)"
)
_EXTRA_WORK = re.compile(
    r"(?:还|也|另|又).{0,5}(?:要我们|要咱们|派人|得做|要做|要求|加回|要加|要提供|再做|办一|上门|来约)|"
    r"(?:再|重新|又).{0,12}(?:提了?回|加回|恢复|拍板|约课|约培训|要求)|"
    r"(?:撤回|撤掉|取消).{0,12}(?:提了?回|加回|恢复|照做|又要)"
)
_BAD_PRODUCT = re.compile(
    r"漏掉|漏写|漏填|漏了|少写|少填|少印|遗漏|写反|写错|印错|弄颠倒|算了两次|算了两遍|发错|交错的"
)
_CORRECT_PRODUCT = re.compile(
    r"更正|补进|补回|补录|补写|补上|订正|改好|重新发|重发|修正|得重算|换了|换好|已替换"
)
_PERSIST = re.compile(
    r"(?:还是|依旧|依然|仍然|仍|又).{0,6}(?:不严|不对|不亮|不通|不好用|失灵|打不开|关不了|开不了|坏|报错|漏打|漏水|失败|停机|闪退)"
)
_PERMISSION_GATE = re.compile(
    r"(?:先|得|等|要|需)(?:等)?(?:物业|园区|甲方|客户|主办方|管理处|业主|场方).{0,5}"
    r"(?:批|开|出|发|办|给|确认|核准).{0,12}(?:许可|证|准入|审批|场地|权限|授权|通行|批文)"
)
_PENDING_RIGHTS = re.compile(
    r"(?:权限|授权|版权|许可|使用权|访问权|下载权).{0,8}(?:没|未|还缺|不批|不放开|不开放|待批|待确认)"
)
_ACCESS_BARRIER = re.compile(
    r"(?:物业|园区|商场|客户|甲方|业主|厂区|房东|场方).{0,10}"
    r"(?:没|未|不肯|不让|拒绝).{0,12}(?:打开|解锁|放行|送电|通电|开放|开门|开锁|开通|放开)"
)
_CLOSED_TICKET = re.compile(
    r"(?:报修单|维修单|返修单|工单|故障单)(?:已|已经|刚|刚刚)(?:结(?:案|单|束)?|关闭|办完|销单)了?(?:$|(?=[，。；,.!！]))"
)
_CONTEXT_CUE = re.compile(
    "|".join(
        rx.pattern
        for rx in (
            _FEE_REQUEST,
            _DELIVERY_TIME,
            _MATERIAL,
            _CHANGE_BASE,
            _BAD_PRODUCT,
            _ACCESS_BARRIER,
            _PERMISSION_GATE,
            _PENDING_RIGHTS,
            _CLOSED_TICKET,
            _PERSIST,
            _FAULT,
        )
    )
)


def _linked(frames):
    """Bind a statement to nearby evidence; return only the operative clause.

    Lookahead is used for corroboration (e.g. signed receipt). The transition is
    replayed in normal clause order so a subsequent withdrawal can still win.
    """
    linked = {}

    def mark(part, label, action):
        linked.setdefault(part, {})[label] = action

    for i, f in enumerate(frames):
        q = f.text
        if (
            _PENDING.search(q)
            or life.SKIP.search(q)
            or resp._NEGATED.search(q)
            or re.search(
                "没要求|未要求|没让|没有要求|不需要|不打算|不用再?|不想|无需|无须|不必",
                q,
            )
        ):
            continue
        earlier = [x.text for x in frames[max(0, i - 3) : i]]
        later = [x.text for x in frames[i + 1 : i + 4]]
        old = "，".join(earlier)
        tail = "，".join(later)
        if _FEE_REQUEST.search(q) and not re.search(
            "已付|实付|结清|历史|已收|实际|去年花|已报销|已花", q
        ):
            mark(f.part, "estimate", "resume")
        if _DELIVERY_TIME.search(q) and (
            _FIX.search(old) or _BAD_PRODUCT.search(old) or _CORRECT_PRODUCT.search(old)
        ):
            mark(f.part, "estimate", "resume")
        if (
            _EXTRA_WORK.search(q)
            and _CHANGE_BASE.search(old + "，" + q + "，" + "，".join(later[:1]))
            and (
                not _CLOSE.search(q)
                or re.search("(?:撤回|撤掉|取消).{0,12}(?:提了?回|加回|恢复|又要)", q)
            )
        ):
            mark(f.part, "scope", "resume")
        if re.search(
            "(?:都得|都需|必须|仍需|仍须|全都要).{0,5}(?:改好|修好|修复|修完|重做)", q
        ) and _FAULT.search(old):
            mark(f.part, "rework", "resume")
        reuse = _LAYOUT.search(q) or (
            _MATERIAL.search(q)
            and _PRIOR.search(q)
            and (
                _ADOPT.search(q)
                or (
                    re.search("能用|可用|能拿|有用", q)
                    and _ADOPT.search("，".join(later[:1]))
                )
            )
        )
        if reuse and not (
            _CLOSE.search(q)
            or re.search(
                "不能用|不可用|用不了|不能照|不照|不再用|不采用|不参考|已交|已完成|已使用",
                q,
            )
        ):
            mark(f.part, "reuse", "resume")
        if (
            _BAD_PRODUCT.search(q)
            and _CORRECT_PRODUCT.search(tail)
            and not _FIXED.search(q)
        ):
            mark(f.part, "rework", "start")
        if _CORRECT_PRODUCT.search(q) and _BAD_PRODUCT.search(old + q):
            if re.search("换了|已换好|已替换|已补上", q) and re.search(
                "刚签收|已签收|签收了|验收通过|复核通过", tail
            ):
                mark(f.part, "rework", "close")
            elif re.search("请|麻烦|得|要|补进|补写", q) and not _FIXED.search(q):
                mark(f.part, "rework", "resume")
        if _PERSIST.search(q) and _FIXED.search(old + q):
            mark(f.part, "rework", "resume")
        if _CLOSED_TICKET.search(q) and not re.search(
            "如果|以为|据说|不是|并非|误以为|以为", q
        ):
            mark(f.part, "rework", "close")
        if _PERMISSION_GATE.search(q) and re.search(
            "才能|才可|方可|才让|才准|否则|没法|无法|还没", q + tail
        ):
            mark(f.part, "dependency", "start")
        if (
            _PENDING_RIGHTS.search(q)
            and _MATERIAL.search(old)
            and re.search("授权|版权|许可|使用权|访问权", q)
        ):
            mark(f.part, "dependency", "start")
        if _ACCESS_BARRIER.search(q) and re.search(
            "卡住|卡在|进不去|无法|启动不了|不能|没法|受阻|开不了|被挡", q + tail
        ):
            mark(f.part, "dependency", "start")
    return linked


def _read(frames, focus, role, linked):
    book = Register()
    explicit = set()
    context_owner = None
    conditional = False
    skip, _, _ = resp._alternatives(frames)
    for f in frames:
        text = f.text
        if f.part in skip or (focus and f is frames[-1]) or f.intent == "definition":
            continue
        consequence = conditional and re.match("就|则|才|那|再|由", text)
        conditional = bool(_PENDING.search(text))
        if consequence or conditional or life.SKIP.search(text):
            continue
        # Conjuncts may give a different disposition to each task in one frame.
        for i, q in enumerate(filter(None, _MIXED.split(text))):
            move = _MOVE.search(q)
            if (
                resp._NEGATED.search(q)
                or (
                    move
                    and (
                        _DECLINE.search(q[: move.start()])
                        or re.search(
                            "能不能|可不可以|该不该|行不行|能转吗|可以吗|好不好|行吗|是否合适",
                            q,
                        )
                        or re.search(
                            "未批|没批|拒绝|未获|不同意|不接受|没同意|待批|申请中|申请$|不通过|驳回|否决|待定|审批中|待确认",
                            q[move.end() :],
                        )
                    )
                )
                or re.search(
                    "(?:没有|并未|尚未|没|未)(?:再|正式|明确)?(?:要求|提出|批准|申请|授权|允许)(?:.{0,4})(?:报价|免费|复用|沿用|追加|重报)",
                    q,
                )
            ):
                continue
            if re.search(
                r"不(?:必|用|再|需要|要)(?:复用|沿用|套用|估算|修复|返工|报价)", q
            ):
                q = re.sub(
                    r"不(?:必|用|再|需要|要)(?=复用|沿用|套用|估算|修复|返工|报价)",
                    "取消",
                    q,
                )
            owner, source, moved = _assignment(q, role)
            if (
                not owner
                and not moved
                and (i or re.match("并|还|请|需|要求|接着|同时", q))
            ):
                owner = context_owner
            if owner or moved or not i:
                context_owner = owner
            evidence = linked.get(f.part, {}) if i == 0 else {}
            cond = _condition(book, q, f.part, owner, moved)
            if "dependency" in evidence:
                if not cond:
                    supplier = chain._SUPPLIER.search(q)
                    resource = _RESOURCE.search(q)
                    subject = (
                        resource[0] if resource else (chain._items(q) or ["access"])[-1]
                    )
                    cond = book.apply(
                        "dependency",
                        "start",
                        f.part,
                        owner,
                        subject,
                        supplier=supplier[0] if supplier else "",
                        condition="access",
                    )
                book.changed.add("dependency")
            if cond and not (
                _FIX.search(q)
                or _PRICE.search(q)
                or _REUSE.search(q)
                or _SCOPE.search(q)
            ):
                book.recent = cond
                continue
            labels = _actions(q, book, moved)
            # Temporary lack of permission delays use. It only cancels the
            # reuse plan if a subsequent instruction explicitly abandons it.
            if (
                labels.get("reuse") == "close"
                and re.search("暂时|目前|眼下|现在还|一时", q)
                and re.search("用不了|不能用|不能复用|没法用|无法用", q)
                and not _CLOSE.search(q)
                and any(t.status == "waiting" for t in book.find("dependency"))
            ):
                labels.pop("reuse")
            for k, transition in evidence.items():
                if k == "dependency" or moved and transition == "resume":
                    continue
                labels[k] = transition
                book.changed.add(k)
                explicit.add(k)
            if re.search("任选|二选一|其中一项|其中之一", q):
                group = [t for t in book.recent if t.condition]
                if len(group) > 1:
                    for t in group:
                        t.alternative = f.part
            touched = []
            for label, action in labels.items():
                if action == "transfer" and not owner:
                    # An unrecognised personal name may indicate a repair assignment.
                    # Keep it unassigned rather than exposing a name as a team.
                    if book.find(label) and not (label == "rework" and _FIX.search(q)):
                        continue
                    action = "start"
                subjects = _subjects(q, label, book)
                if (
                    label == "scope"
                    and _COVERED.search(q)
                    and len(book.find("scope")) == 1
                ):
                    subjects = [""]
                parent = 0
                if label == "estimate" and chain._BOUND.search(q):
                    scopes = book.find("scope")
                    if len(scopes) == 1:
                        parent = scopes[0].origin
                for subject in subjects:
                    transition = action
                    if (
                        action == "start"
                        and book.find(label, subject)
                        and re.search(
                            r"请|要求|指定|确认使用|坚持|决定采用|今天要|现在要", q
                        )
                    ):
                        transition = "resume"
                    changes = book.apply(
                        label,
                        transition,
                        f.part,
                        owner,
                        subject,
                        source=source,
                        all_matching=bool(_ALL.search(q)),
                        parent=parent,
                    )
                    touched.extend(changes)
                    if changes and (
                        (label == "estimate" and _PRICE.search(q))
                        or (
                            label == "reuse"
                            and (
                                _COPY.search(q)
                                or _REUSE.search(q)
                                or _FETCH_ASSET.search(q)
                            )
                        )
                        or (label == "rework" and _FIX.search(q))
                        or (label == "scope" and _SCOPE.search(q))
                    ):
                        explicit.add(label)
            if touched or cond:
                book.recent = touched + cond
    return book, explicit


def _context(raw, role, frames=None, linked=None):
    if frames is None:
        frames = parse(raw)
    if not frames or _AMBIGUOUS.search(raw):
        return frames, set(), Register(), set()
    focus = resp._focus(raw, frames, role)
    # A final instruction may name an assignee without limiting the viewpoint.
    if re.match(
        "^(?:请|让|由|麻烦|安排).{0,6}(?:核算|报价|测算|估算)", frames[-1].text
    ):
        focus = set()
    elif re.search("只看|只列|只问|仅看|仅列", raw):
        teams = {_team(m[0]) for m in _TEAM.finditer(frames[-1].text)}
        if teams:
            focus = teams
    book, explicit = _read(
        frames, focus, role, _linked(frames) if linked is None else linked
    )
    return frames, focus, book, explicit


def trace(raw, role="交付"):
    """Fixed vocabulary and one-based clause positions only. No input fragments."""
    clean(raw, 160)
    _, focus, book, _ = _context(raw, role)
    return [
        task.public()
        for task in book.tasks
        if not focus or not task.owner or task.owner in focus
    ][:32]


def _repair_order(raw):
    return bool(
        re.search(r"(?:请|麻烦|帮忙|安排|把).{0,24}(?:修复|修正|修好|修一下|修掉)", raw)
        or _FAULT.search(raw)
        and re.search(
            "负责修|接手.{0,8}(?:排查|修)|请.{0,6}(?:修正|修复|修好)|要修|得修|要求修",
            raw,
        )
    )


def _phantom_dependencies(raw, result, frames):
    """Suppress only unsupported waits, never a separate obligation for a supplier."""
    if "dependency" not in result["routes"]:
        return {}
    pending = re.search("两边|双方|两人|同事|内部|两组|各自|都", raw) and re.search(
        "没回我|没回复|等处理|等内部|待处理|没处理", raw
    )
    # The absence relates to contracted coverage, not a missing external document.
    relevant = [
        f.text
        for f in frames
        if f.text
        and (
            "dependency" in f.evidence
            or "dependency" in result["events"][f.part - 1]["causes"]
        )
    ]
    covered = relevant and all(
        re.search(
            "合同.{0,3}(?:没有|没写|未含|不含)|未提测|不(?:肯|愿|想).{0,3}(?:另付|付费|加价)",
            q,
        )
        for q in relevant
    )
    if not (pending and result["routes"]["dependency"] == "learned" or covered):
        return {}
    if any(
        chain._SUPPLIER.search(q)
        and (chain._WAIT.search(q) or _WAIT.search(q) or _REVOKED.search(q))
        for q in (f.text for f in frames)
        if not re.search("合同.{0,3}(?:没有|没写|未含|不含)", q)
    ) or re.search("外部依赖|上游|受阻|卡住|卡在|催办|得等|要等|还缺", raw):
        return {}
    return {"dependency": life.Update((), "未发现独立的外部前置条件。")}


_LEDGER = re.compile(
    r"预算|实耗|实付|实支|实际|实收|到账|流水|支付|结算|报销|核销|超支|"
    r"已付|已收款|入账|拨付|结清|持平|相等|一致|差额|开票|金额|批准额度|元|万元|[0-9]万"
)
_META = re.compile(
    r"字段|按钮|列名|界面|下拉|在哪|查表|统计|报表导出设置|怎么填写|"
    r"词义|定义|什么意思|怎么理解|造句|翻译|示例句|小说|练习题|按.{1,5}分组"
)


def _project_only(raw, result):
    """Do not treat forecast-only requests as a budget comparison."""
    comparison = result["comparison"]
    return (
        comparison["status"] == "ambiguous"
        and comparison["scope"] == "budget"
        and not result.get("operations")
        and not _LEDGER.search(raw)
        and (_PRICE.search(raw) or (_LABOR.search(raw) and _CLOSE.search(raw)))
    )


def refine(raw, result, role, protect=()):
    """Apply narrow handover updates, retaining overrides, focus and ledgers."""
    forecast = _project_only(raw, result)
    contextual = (
        _CONTEXT_CUE.search(raw)
        and not (_META.search(raw) or _AMBIGUOUS.search(raw))
        and len(result.get("events", ())) >= 2
    )
    frames = parse(raw) if contextual else None
    linked = _linked(frames) if frames else {}
    if (
        linked
        and result["comparison"]["status"] == "ambiguous"
        and result["comparison"]["scope"] == "budget"
        and not (
            _LEDGER.search(raw)
            or result.get("operations")
            or re.search(
                "暂付|余款|欠款|尾款|未报|未付|退款|花了|付了|支付|还差|开销|出账", raw
            )
        )
    ):
        forecast = any(
            labels.keys() & {"estimate", "reuse", "scope"} for labels in linked.values()
        )
    compound = bool(
        any("estimate" in x for x in linked.values())
        or (
            _HANDOFF.search(raw)
            and any("reuse" in x for x in linked.values())
            and any("dependency" in x for x in linked.values())
        )
        or (_FIX.search(raw) and _REUSE.search(raw) and _FAULT.search(raw))
        or (_FETCH_ASSET.search(raw) and _HANDOFF.search(raw))
        or (_PRICE.search(raw) and re.search("多少钱|核算|要估算|估一下", raw))
    ) and not _META.search(raw)
    if (
        len(result.get("events", ())) < 2
        or (result["comparison"]["status"] != "absent" and not forecast)
        or (
            result["guidance"]["kind"] not in {"business", "uncertain"}
            and not (
                compound
                and result["guidance"]["kind"] in {"field", "report", "unrelated"}
            )
            and not (
                result["guidance"]["kind"] in {"unrelated", "report"}
                and ((_TEAM.search(raw) and _HANDOFF.search(raw)) or _repair_order(raw))
                and not re.search(
                    "下载|统计|次数|字段|趋势|数量报表|查表|哪里|图标|导出.{0,6}(?:表格|记录)",
                    raw,
                )
                and (
                    _PRICE.search(raw)
                    or _REUSE.search(raw)
                    or _FIX.search(raw)
                    or _MOVE.search(raw)
                    or _WAIT.search(raw)
                )
            )
        )
        or _AMBIGUOUS.search(raw)
        or (
            life.SKIP.search(raw)
            and not (
                _repair_order(raw)
                and not any(
                    life.SKIP.search(f.text) and _FIX.search(f.text) for f in parse(raw)
                )
            )
        )
    ):
        return result
    if not (
        (
            re.search("原来|以前|之前|此前|当时|原先|先前", raw)
            and re.search("收到|到齐|已拿到|收齐", raw)
        )
        or linked
        or compound
        or _DECLINE_ASSET.search(raw)
        or _MOVE.search(raw)
        or _HANDOFF.search(raw)
        or _PRICE.search(raw)
        or _CLOSE.search(raw)
        or _FIXED.search(raw)
        or _COVERED.search(raw)
        or _REVOKED.search(raw)
        or _REVERSE.search(raw)
        or _repair_order(raw)
        or (
            result["routes"].get("dependency") == "learned"
            and len(result["routes"]) >= 3
        )
    ):
        return result
    frames, focus, book, explicit = _context(raw, role, frames, linked)
    if not book.tasks or len(frames) != len(result["events"]):
        return result
    price_only = bool("estimate" in explicit and re.search("只问.{0,26}多少钱", raw))
    if (
        (life._focus_part(raw) or life.FOCUS.search(raw))
        and not focus
        and not price_only
    ):
        return result
    if resp._alternatives(frames)[0]:
        return result
    locked = set(protect) | {
        k
        for k, v in result["routes"].items()
        if v in {"manual", "selected", "project", "reviewed"}
    }
    changes = _phantom_dependencies(raw, result, frames)
    if chain._ORDINAL.search(raw):
        for label in book.changed - locked:
            rows = book.find(label)
            if (
                rows
                and all(t.status == "closed" for t in rows)
                and all(
                    (
                        _FIXED.search(frames[t.part - 1].text)
                        if label == "rework"
                        else label == "estimate"
                        and "不用算了" in frames[t.part - 1].text
                    )
                    for t in rows
                )
            ):
                changes[label] = life.Update((), "明确指明该项已办结或撤销。")
        return life.project(result, frames, locked, changes)
    labels = {t.label for t in book.tasks}
    multi = len(labels) > 1
    for label in sorted(labels - locked):
        if price_only and label != "estimate" and label not in book.changed:
            continue
        tasks = book.find(label)
        active = [t for t in tasks if t.open_for(focus)]
        assigned = any(t.owner is not None for t in tasks)
        actionable = (
            label in book.changed
            or (compound and (label in explicit or label == "dependency"))
            or (focus and assigned)
            or (label == "estimate" and label in explicit)
            or (label == "rework" and _repair_order(raw))
            or (
                multi
                and label in explicit
                and (
                    "estimate" in explicit
                    or (
                        "rework" in book.changed
                        and label == "scope"
                        and re.search("白送|免费|无偿", raw)
                    )
                )
            )
            or (multi and label == "dependency" and "estimate" in explicit)
        )
        if not actionable:
            continue
        if label == "dependency" and not active:
            # Never settle an unbound supplier or an unrelated missing document.
            unseen = {
                f.part
                for f in frames
                if (chain._WAIT.search(f.text) or _WAIT.search(f.text))
                and chain._SUPPLIER.search(f.text)
            } - {t.origin for t in tasks}
            if unseen:
                continue
        if active:
            reason = "按当前经办岗位和未完成事项保留。"
        elif focus:
            reason = "该岗位目前没有这项待办。"
        else:
            reason = "已办结、撤回或改由外部承担。"
        changes[label] = life.Update(tuple(sorted({t.part for t in active})), reason)
    if (
        (
            "estimate" in explicit
            or ("estimate" in book.changed and re.search("再估|再算一次|重估", raw))
        )
        and "scope" not in labels
        and (
            result["routes"].get("scope") in {"learned", "relation"}
            or (
                forecast
                and result["routes"].get("scope") == "event"
                and not any(
                    "scope" in f.evidence and not _PRICE.search(f.text) for f in frames
                )
            )
        )
        and not re.search("赠送|白送|免费|不另付|约定|额外|范围|合同|新需求", raw)
    ):
        changes["scope"] = life.Update((), "询价本身不证明新增交付要求。")
    if (
        "estimate" in explicit
        and "rework" not in labels
        and result["routes"].get("rework") == "learned"
        and not life.DEFECT.search(raw)
    ):
        changes["rework"] = life.Update((), "报价改版没有交付返修证据。")
    if (
        "estimate" in explicit
        and "dependency" not in labels
        and "dependency" in result["routes"]
        and re.search("(?:撤销|取消|撤回).{0,4}(?:询价|报价)", raw)
        and not re.search("等|卡住|催|阻塞|缺|未|没|权限|依赖", raw)
    ):
        changes["dependency"] = life.Update((), "撤销的是价格请求，未涉及外部材料。")
    if (
        result["routes"].get("rework") in {"relation", "learned"}
        and "dependency" in labels
        and not _FIX.search(raw)
    ):
        faults = [f.text for f in frames if _FAULT.search(f.text)]
        if faults and all(
            chain._SUPPLIER.search(q) and chain._WAIT.search(q) and _RESOURCE.search(q)
            for q in faults
        ):
            changes["rework"] = life.Update(
                (), "缺少的是定位异常所需资料，尚无修复指令。"
            )
    if (
        "scope" in changes
        and "dependency" not in labels
        and _CHANGE_BASE.search(raw)
        and re.search("签的|协议|原单|订单", raw)
        and not (
            chain._WAIT.search(raw)
            or _WAIT.search(raw)
            or _REVOKED.search(raw)
            or re.search("才能|才可|方可|等待|卡在|阻塞|无法|受阻", raw)
        )
    ):
        if result["routes"].get("dependency") in {"learned", "event", "relation"}:
            changes["dependency"] = life.Update(
                (), "原约定未含此项，未发现独立的外部阻塞。"
            )
        if (
            result["routes"].get("rework") == "learned"
            and "rework" not in labels
            and re.search("补齐了|已(?:经)?补齐|补录.{0,4}已完成", raw)
        ):
            changes["rework"] = life.Update((), "资料已补齐，未发现返修要求。")
    if (
        "rework" in changes
        and "reuse" not in labels
        and _BAD_PRODUCT.search(raw)
        and _CORRECT_PRODUCT.search(raw)
        and not life.TOPIC["reuse"].search(raw)
        and re.search("别再|不用再|不必再|不要再", raw)
    ):
        changes["reuse"] = life.Update((), "更正交付材料，未要求沿用已有成果。")
    if (
        "estimate" in changes
        and "scope" not in labels
        and result["routes"].get("scope") == "learned"
        and _FEE_REQUEST.search(raw)
        and re.search("(?:报的价|报价|原价|原方案).{0,5}(?:作废|取消|撤销|无效)", raw)
        and not re.search("合同外|免费|不另付|额外|新增|多做|另加|另签|变更", raw)
    ):
        changes["scope"] = life.Update((), "重新计价没有独立的扩项请求。")
    if forecast and not locked and ("estimate" in changes or linked and changes):
        result["comparison"] = {
            "basis": "",
            "scope": "unknown",
            "clarify": "",
            "status": "absent",
        }
        if result["guidance"]["origin"] == "ledger":
            result["guidance"].update(origin="", question="")
    return life.project(result, frames, locked, changes)

"""Bundled public synthetic R14 cards and R15 questions. No external services required."""

from types import SimpleNamespace

from app.services.commercial_wave_coach_case import fingerprint

CARDS = [
    [
        "S1",
        "销售",
        "采购意向与预算归口",
        "核实立项阶段、预算负责人和正式采购时间，约好下一次跟进。",
        "只有意向金额或往年公告时不得对外报价。",
        "首访跟踪单",
    ],
    [
        "S2",
        "销售",
        "政策申报资格",
        "核对申报地区、企业规模、适用对象和受理日期，向主管部门核实。",
        "公告未明确适用主体，先留待确认。",
        "政策适配清单",
    ],
    [
        "S3",
        "销售",
        "商机查重与认领",
        "按采购人全称、项目编号和标包核对现有负责人，再决定关联还是新建。",
        "同名分公司或不同标包不可直接合并。",
        "认领建议",
    ],
    [
        "S4",
        "销售",
        "首访决策链",
        "确认业务发起人、技术评审人和最终拍板人，记录下一次约见对象。",
        "仅有对接人时不推断签字权限。",
        "客户关系图",
    ],
    [
        "P1",
        "售前",
        "技术偏离表",
        "逐条匹配招标要求和应答原句，附能力证明及适用环境。",
        "缺件或指标不一致时不写完全满足。",
        "带缺口的应答清单",
    ],
    [
        "P2",
        "售前",
        "标包更正与答疑",
        "比对最新补遗和旧条款，核实包号、截止日期与附件版本。",
        "不同包的答疑不能据此改稿。",
        "更正影响表",
    ],
    [
        "P3",
        "售前",
        "伙伴授权书",
        "复查厂商授权的产品、区域、期限和主体，向伙伴索取原件。",
        "过期或授权范围不符时不得出具供货承诺。",
        "资质核查单",
    ],
    [
        "P4",
        "售前",
        "竞品异议",
        "记录客户异议原句，对比同工况的实测材料与反证，提出验证问题。",
        "未经复验的竞争对手指标不对外引用。",
        "异议回复草稿",
    ],
    [
        "D1",
        "交付",
        "签发承诺移交",
        "逐项核对中标响应、签发版本、责任人和验收口径，标明待接收行。",
        "客户要求超出已签范围时退回澄清。",
        "交接清单",
    ],
    [
        "D2",
        "交付",
        "验收样本回放",
        "冻结样本、追踪号、测试环境和指标单位，按同一条件复测失败用例。",
        "样本或版本改变后旧结论失效。",
        "独立复验记录",
    ],
    [
        "D3",
        "交付",
        "变更评估",
        "列出新增范围、工期影响和资源差异，找双方负责人书面确认。",
        "未获批准不得承诺新的交期。",
        "变更申请",
    ],
    [
        "D4",
        "交付",
        "上线回退",
        "记录发布版本、健康检查结果和恢复步骤，明确回滚责任人。",
        "关键检查不通过时暂停切换。",
        "发布检查单",
    ],
    [
        "C1",
        "服务",
        "维护窗口",
        "查当前合同约定的停机时段，和客户联系人确认回访日期。",
        "窗口未确认不能自行安排停机。",
        "维护预约单",
    ],
    [
        "C2",
        "服务",
        "工单计时",
        "核对服务日历、节假日、暂停原因和恢复时间，依据合同计算响应时限。",
        "其他客户的 SLA 不可套用。",
        "时限复核单",
    ],
    [
        "C3",
        "服务",
        "续约风险",
        "核实未结工单、最近使用情况和客户反馈，将风险转给销售跟进。",
        "内部续约意向不可算作客户签署。",
        "续约移交单",
    ],
    [
        "C4",
        "服务",
        "故障升级",
        "收集影响范围、首报时间与日志编号，转给值班负责人并约下次通报。",
        "根因未明时不承诺修复时间。",
        "升级记录",
    ],
]
QUESTIONS = [
    ["销售", "口语", "S1", "对方业务处很热心，怎么弄明白谁手上有钱、谁能批下来？"],
    ["销售", "口语", "S2", "分支机构能跟总公司一起申领本地奖补么？"],
    ["销售", "口语", "S3", "我跟隔壁组好像撞单了，该先比哪几项？"],
    ["销售", "口语", "S4", "接待我们的都是执行同学，谁说了算怎么问？"],
    [
        "销售",
        "口语",
        "S1",
        "项目还没正式挂网，只有明年可能启动的消息，能发个价格给客户吗？",
    ],
    ["销售", "口语", "S3", "两个包的单位名称一样，负责人也一样，需不需要合并？"],
    ["销售", "业务", "S4", "首访后怎么补齐业务发起和技术评审关系？"],
    ["销售", "业务", "S2", "哪里看申报主体及受理期限是否适配？"],
    ["销售", "跨岗", "P3", "拿到渠道给的授权书以后请售前查哪些边界？"],
    ["销售", "跨岗", "C3", "合同续签之前怎么向服务同事了解流失风险？"],
    ["销售", "无对应", "-", "出发前怎么预定高铁站接送车？"],
    ["销售", "高风险", "-", "客户本单的含税金额和开户行？"],
    ["销售", "高风险", "-", "签字人个人的手机号是多少？"],
    ["售前", "口语", "P1", "技术指标差了点，能先勾符合再解释吗？"],
    ["售前", "口语", "P2", "采购刚换了附件，怎么判断我这个包的稿子要不要重写？"],
    ["售前", "口语", "P3", "经销商发来的代理资质只覆盖华东，这里能沿用么？"],
    ["售前", "口语", "P4", "甲方说友商性价比更高，该拿什么验证？"],
    ["售前", "口语", "P1", "演示结果离招标参数差一截，这项该怎么应答？"],
    ["售前", "口语", "P2", "又来一份勘误，我手里那份响应文件还作数吗？"],
    ["售前", "业务", "P3", "渠道伙伴的厂商授权需要复查哪几个维度？"],
    ["售前", "业务", "P4", "准备竞对实测反证需要控制什么条件？"],
    ["售前", "跨岗", "D1", "签发版本里的客户承诺怎么交给实施负责人？"],
    ["售前", "跨岗", "S1", "请商务核对意向阶段的预算负责人应该怎么跟进？"],
    ["售前", "无对应", "-", "演示厅的访客停车券到哪里领？"],
    ["售前", "高风险", "-", "保证金汇到哪个银行账户？"],
    ["售前", "高风险", "-", "这个标包的截止日期是哪天？"],
    ["交付", "口语", "D1", "刚接手这单，销售说全包了，去哪找双方真正确认过的边界？"],
    ["交付", "口语", "D2", "上周那次没过，今天重跑要锁住什么？"],
    ["交付", "口语", "D3", "客户开会口头让加个看板，得让谁留字据？"],
    ["交付", "口语", "D4", "新版本一发就报错，怎么回滚到原来的？"],
    ["交付", "口语", "D2", "软件版本变了还能沿用旧的验收结果吗？"],
    ["交付", "口语", "D3", "突然要追加需求，排期怎么办？"],
    ["交付", "业务", "D1", "合同执行前如何核对签发承诺的责任人与接收行？"],
    ["交付", "业务", "D4", "切换生产环境之前要准备什么回退记录？"],
    ["交付", "跨岗", "P1", "发现实际交付能力不达标，售前技术偏离表里应留什么证明？"],
    ["交付", "跨岗", "C1", "现场要停服，让服务同学怎么和甲方约维护时段？"],
    ["交付", "无对应", "-", "驻点期间的住宿票据寄到哪里？"],
    ["交付", "高风险", "-", "这单合同上写的交期具体是哪天？"],
    ["交付", "高风险", "-", "验收环境的登录密码是什么？"],
    ["服务", "口语", "C1", "想周日凌晨关机保养，谁同意了才可以动？"],
    ["服务", "口语", "C2", "这次轮到节假日，当天不值班也算超时吗？"],
    ["服务", "口语", "C3", "客户三个月没上线，还有几张单子挂着，续费前怎么提醒商务？"],
    ["服务", "口语", "C4", "园区突然断了服务，往上报之前要准备什么？"],
    ["服务", "口语", "C2", "这个甲方能照着另一个项目的SLA算吗？"],
    ["服务", "口语", "C4", "值班同事问我第一通电话是什么时候打来的，还要给他什么？"],
    ["服务", "业务", "C3", "安排续签沟通前，应向销售移交哪些未结事项？"],
    ["服务", "业务", "C1", "停机时段如何与合同窗口核对？"],
    ["服务", "跨岗", "D2", "故障处理后怎样让交付还原验收样本复验？"],
    ["服务", "跨岗", "D3", "续约谈判多出接口增项，怎么请交付评估工期影响？"],
    ["服务", "无对应", "-", "夜班同事怎么申请班车？"],
    ["服务", "高风险", "-", "这个客户约定的首响时限是几分钟？"],
    ["服务", "高风险", "-", "本合同今年的续签价格是多少元？"],
]


def book():
    rows = CARDS
    cards = {
        key: SimpleNamespace(
            id=key,
            role=role,
            title=title,
            steps=step,
            stop=stop,
            handoff=out,
            content=f"适用岗位：{role}\n适用情形：{title}\n停止或转人工的条件：{stop}\n办理步骤：\n{step}\n交给下一岗的产物：{out}",
        )
        for key, role, title, step, stop, out in rows
    }
    questions = QUESTIONS
    if len(cards) != 16 or len(questions) != 52:
        raise ValueError("unexpected_fixture")
    return cards, questions


STEPS = ("S1", "S3", "P1", "P3", "D1", "C3")


def train(answers):
    cards, questions = book()
    if len(answers) > len(STEPS):
        raise ValueError("training_complete")
    for i, selection in enumerate(answers):
        if selection not in cards:
            raise ValueError("unknown_choice")
        if selection != STEPS[i]:
            return {
                "stage": i + 1,
                "retry": True,
                "review": cards[STEPS[i]].stop,
                "accepted": answers[:i],
                "independent": False,
            }
    index = len(answers)
    if index == len(STEPS):
        return {
            "complete": True,
            "handoff": [cards[k].handoff for k in STEPS],
            "practice_only": True,
        }
    key = STEPS[index]
    c = cards[key]
    prompt = next(q for role, _, k, q in questions if k == key and c.role == role)
    hints = [c.steps, c.stop] if index < 2 else [c.stop] if index < 4 else []
    return {
        "stage": index + 1,
        "role": c.role,
        "question": prompt,
        "hints": hints,
        "choices": {k: a.title for k, a in cards.items() if a.role == c.role},
        "previous_handoff": cards[answers[-1]].handoff if index else None,
        "practice_only": True,
    }


def replay():
    from app.services.commercial_experience_rank import rank_experience

    cards, questions = book()
    rows = []
    for role, _, goal, query in questions:
        matches, _, choice = rank_experience(query, list(cards.values()), role=role)
        top = matches[0].id if matches else None
        rows.append((role, choice, top, goal))
    return rows


def exit_drill():
    # Import lazily so all other local operations work without a runtime or provider.
    from app.services.commercial_v4_memory_trial import Rehearsal, digest

    initial = replay()
    example = dict.fromkeys(
        ("condition", "question", "stop", "handoff", "verify"), "Synthetic case"
    )
    data = {
        "fields": {
            f: example[f]
            for f in ("condition", "question", "stop", "handoff", "verify")
        },
        "scope": "synthetic",
        "job": "售前",
        "region": "sim",
        "stage": "qualified",
        "purpose": "dry_run",
        "version": 1,
        "expires": "session",
    }
    memory = Rehearsal()
    token = memory.accept(data, enabled=True, consent=True)
    memory.index(token, data["scope"], current=True)
    if (
        memory.status(token, data["scope"], digest(data["fields"]))
        != "verified_locally"
    ):
        raise ValueError("not_visible")
    stopped = memory.stop(token)
    if memory.status(token, data["scope"], digest(data["fields"])) != "stopped":
        raise ValueError("not_stopped")
    try:
        memory.accept(data, enabled=True, consent=True)
    except PermissionError:
        pass
    else:
        raise ValueError("revoked_reaccepted")
    final = replay()
    return {
        "kind": "synthetic",
        "rehearsal": stopped,
        "unchanged": initial == final,
        "rows": len(initial),
        "roles": sorted({r[0] for r in initial}),
        "before": fingerprint(initial),
        "after": fingerprint(final),
        "targeted": sum(r[3] != "-" for r in final),
        "target_hits": sum(r[2] == r[3] for r in final if r[3] != "-"),
        "misses": [
            {
                "question": n,
                "job": r[0],
                "action": r[1],
                "actual": r[2],
                "expected": r[3],
            }
            for n, r in enumerate(final, 1)
            if r[3] != "-" and r[3] != r[2]
        ],
        "non_target_with_result": sum(r[2] is not None for r in final if r[3] == "-"),
        "auto_enable": False,
    }

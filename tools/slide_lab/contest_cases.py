"""Public synthetic fixtures. References are hand-authored by Codex and never sent."""

from __future__ import annotations

import hashlib


def _topics(i, item, team, operator, proof, rule, sensor):
    """One nominated composition per brief. Alternatives may still be defensible."""
    n = i * 2 + 4
    month = i + 3
    a, b = f"{n + 1} 分钟", f"{n + 8} 分钟"
    yield (
        "ownership",
        "brief",
        "项目组",
        f"{item}由三个岗位分头负责",
        [
            "每个岗位只承担自己确认的事项。",
            f"{team}｜维护{rule}并解释适用范围。",
            f"{operator}｜收集{proof}，标记缺失项。",
            "系统管理员｜保留修改记录与撤回入口。",
            "各岗可以同时开始工作。",
        ],
    )
    yield (
        "scope",
        "brief",
        "项目发起人",
        f"{item}试点覆盖哪些业务",
        [
            f"仅覆盖本地新建的{item}，历史业务沿用原办法。",
            f"本次只读取{proof}，不修改原件。",
            f"涉及例外的记录仍由{team}决定。",
        ],
    )
    yield (
        "glossary",
        "brief",
        "新人培训",
        f"看懂{item}看板的三种标记",
        [
            "标记可以同时出现，不代表业务进度。",
            f"缺项｜还没有取得{proof}。",
            f"例外｜不在{rule}列明的范围内。",
            f"关注｜{operator}手动添加了提醒。",
            "查看标记即可找到对应说明。",
        ],
    )
    yield (
        "agenda",
        "brief",
        "项目例会",
        f"{item}需要在会上说清的三件事",
        [
            f"谁可以查看{proof}的原件？",
            f"{rule}的解释人缺席时，谁负责答疑？",
            f"{operator}可以从哪里申请补录？",
        ],
    )
    yield (
        "choice",
        "compare",
        "采购委员会",
        f"{item}原件保管有两种可选办法",
        [
            f"两种办法都要保留{proof}。",
            f"集中保管｜由{team}统一存放，各部门只保留编号。",
            f"分点保管｜由各地{operator}保留原件，中心只收目录。",
            "只能选一种作为下一期默认办法。",
        ],
    )
    yield (
        "tradeoff",
        "compare",
        "交付主管",
        f"{item}核验要在速度与覆盖面之间取舍",
        [
            "当前人手无法兼顾两项目标。",
            f"重点抽查｜先看异常的{proof}，普通记录只留目录。",
            f"逐件核查｜所有原件都按{rule}复核，需要增派人员。",
            "请确定本周的人员安排。",
        ],
    )
    yield (
        "policy",
        "compare",
        "一线人员",
        f"内部和外部人员查看{item}的权限不同",
        [
            "请先查看来访者的授权范围。",
            f"内部｜经{team}许可后可以查看{proof}原件。",
            "外部｜只能查看去除身份信息的摘要。",
            "不得把内部材料直接发给外部人员。",
        ],
    )
    yield (
        "hosting",
        "compare",
        "信息化负责人",
        f"{item}可以本地部署，也可以托管",
        [
            f"两者都遵守{rule}。",
            f"本地部署｜{proof}留在现场，需配备值守人员。",
            f"集中托管｜由{team}统一运维，现场需保障专线。",
            "评审会确定一种部署方式。",
        ],
    )
    yield (
        "incident",
        "evidence",
        "服务负责人",
        f"{item}重复提醒源于编号不一致",
        [
            f"{operator}收到相同事项的多次提醒。",
            f"现象｜同一份{proof}出现多条提醒。",
            f"原因｜{sensor}和人工登记使用了两种编号。",
            "处置｜合并重复记录，保留两套编号的对应关系。",
            f"请{team}抽查合并后的记录。",
        ],
    )
    yield (
        "metrics",
        "evidence",
        "运营总监",
        f"本月{item}仍有待核查记录",
        [
            f"按唯一编号去重，统计至{month}月末。",
            f"已登记｜{n * 10} 件。",
            f"已核查｜{n * 9} 件。",
            f"待核查｜{n} 件。",
            f"待核查事项由{operator}跟进。",
        ],
    )
    yield (
        "target",
        "evidence",
        "经营层",
        f"{item}处理时长仍未达到目标",
        [
            "比较口径为每件平均人工耗时。",
            f"现状｜{b}。",
            f"目标｜{a}。",
            "目标尚未实现，下次抽查后再更新。",
        ],
    )
    yield (
        "dates",
        "evidence",
        "实施经理",
        f"{item}试点延期，原截止日已失效",
        [
            "三个日期均在同一年。",
            f"原截止｜{month}月12日。",
            f"公告｜{month}月6日。",
            f"新截止｜{month}月26日。",
            f"{team}按新日期核对排班。",
        ],
    )
    yield (
        "exception",
        "journey",
        "服务专员",
        f"{item}缺少原件时应退回登记",
        [
            f"先由{operator}登记问题。",
            f"登记｜录入{item}编号。",
            f"核查｜按{rule}查验{proof}。",
            "复验｜重新检查修订结果，保留客户意见。",
            f"退回｜没有{proof}时退回登记，重新指定责任人。",
            "只有客户确认后才能关单。",
        ],
    )
    yield (
        "approval",
        "journey",
        "风险复核岗",
        f"{item}须经复核才能移交",
        [
            "各岗位按以下顺序办理。",
            f"登记｜由{operator}收取{proof}。",
            f"复核｜按{rule}核对原始记录。",
            f"移交｜复核通过后才可交给{team}。",
            "未通过的事项继续保留，不能移交。",
        ],
    )
    yield (
        "cycle",
        "journey",
        "质量专员",
        f"{item}按周抽查并持续修正",
        [
            f"每周抽取{n}件。",
            f"抽样｜从{sensor}读取待查清单。",
            f"核对｜按{rule}检查差异。",
            f"修订｜请{team}补充例外说明。",
            "复查｜下周返回第一步，重新抽样。",
            "每一轮单独保存抽查记录。",
        ],
    )
    yield (
        "sequence",
        "journey",
        "操作培训",
        f"怎样完成一次{item}登记",
        [
            "请按顺序完成三个动作。",
            f"查找｜在{sensor}中找到编号。",
            f"录入｜将{proof}编号写入对应字段。",
            f"提交｜将登记记录提交给{operator}。",
            "登记完成后可凭编号查询。",
        ],
    )
    yield (
        "inference",
        "layers",
        "技术评审组",
        f"模型如何为{item}生成核查建议",
        [
            "模型只提供建议，人工保留决定权。",
            f"输入｜读取已脱敏的{proof}。",
            f"推理｜比对{rule}中的适用条件。",
            f"输出｜向{operator}展示差异和依据。",
            "不能由模型直接批准。",
        ],
    )
    yield (
        "retrieval",
        "layers",
        "解决方案架构师",
        f"{item}查询服务怎样找到原文",
        [
            "每条说明都需要绑定原件。",
            f"服务台｜{operator}查看摘要及依据。",
            f"检索服务｜按{rule}限定查找范围。",
            f"制度库｜存储{proof}及条款版本。",
            "所有查询沿用原有访问权限。",
        ],
    )
    yield (
        "isolation",
        "layers",
        "平台工程师",
        f"{item}系统的权限隔离边界",
        [
            "三个技术层各有独立的访问职责。",
            f"应用层｜只向{operator}展示本人可读的记录。",
            f"服务层｜依据{rule}判断请求范围。",
            f"数据层｜按组织分别存储{proof}。",
            "上层应用不能直接读取底层原件。",
        ],
    )
    yield (
        "upstream",
        "layers",
        "系统架构组",
        f"{item}原件如何支撑应用查询",
        [
            "从底层存储向上提供检索服务。",
            f"制度库｜保存{rule}原件。",
            "检索服务｜按权限调取匹配条款。",
            f"服务台｜为{operator}呈现可查的依据。",
            "页面应支持回到原文核验。",
        ],
    )


def cases():
    domains = [
        ("门店退款", "客服组", "店员", "退款凭证", "退款规则", "收银系统"),
        ("园区维修", "工程组", "维修员", "巡检单", "检修规范", "巡检终端"),
        ("货运签收", "物流组", "配送员", "签收回执", "交接细则", "运单系统"),
        ("批次质检", "品控组", "检验员", "检测单", "抽检标准", "质检平台"),
        ("档案借阅", "档案室", "管理员", "借阅单", "借阅办法", "档案目录"),
    ]
    rows = []
    for i, domain in enumerate(domains):
        for topic, reference, audience, title, body in _topics(i, *domain):
            rows.append(
                {
                    "domain": domain[0],
                    "topic": topic,
                    "reference": reference,
                    "audience": audience,
                    "title": title,
                    "body": body,
                }
            )
    rows.sort(key=lambda row: hashlib.sha256(row["title"].encode()).digest())
    return {f"Q{n:03d}": row for n, row in enumerate(rows, 1)}

"""Synthetic fixtures for longitudinal slide memory. Never import an account or a deck."""

from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID


@dataclass(frozen=True)
class Topic:
    cue: str
    issue: str
    first: str
    second: str
    prompts: tuple[str, str]


TOPICS = (
    Topic(
        "工单复验",
        "缺原文的退回混入主流程",
        "直线箭头",
        "条件分支",
        ("修完还没得到客户确认，能关单吗", "缺少依据要回去补，哪个环节才算结束"),
    ),
    Topic(
        "授权期限",
        "过期证书仍可见",
        "到期清单",
        "有效期轴",
        ("这份委托书还能用多久", "资质快失效，如何提示续办时点"),
    ),
    Topic(
        "项目交接",
        "上线后责任人不清",
        "责任矩阵",
        "部门泳道",
        ("实施转运维怎样标明谁来接手", "换班以后哪位同事负责"),
    ),
    Topic(
        "制度检索",
        "回答没有出处",
        "引用侧栏",
        "原文对照",
        ("查到政策后从哪一条找依据", "解答旁边怎样附规范条款"),
    ),
    Topic(
        "经营决策",
        "经营指标不能说明原因",
        "关键数字",
        "差异瀑布图",
        ("向总经理解释利润为什么变了", "收入增长怎么拆解贡献"),
    ),
    Topic(
        "验收条件",
        "合格标准缺少量化依据",
        "检查清单",
        "阈值对照",
        ("测试结果过没过线该怎么看", "项目达标要用什么数值作为门槛"),
    ),
    Topic(
        "技术架构",
        "调用方向混乱",
        "分层框图",
        "时序图",
        ("请求从网关到后端怎么走", "前端服务和数据库之间的先后顺序"),
    ),
    Topic(
        "材质灯光",
        "金属反射抢走视觉焦点",
        "镜面高光",
        "哑光柔光",
        ("三维图标太亮影响阅读", "模型表面刺眼怎样布灯"),
    ),
    Topic(
        "品牌母版",
        "主标志与页眉冲突",
        "居中标识",
        "边角留白",
        ("公司徽标放在标题旁显得挤", "客户模板里的商标摆哪里"),
    ),
    Topic(
        "标包证据",
        "投标证明与条款错位",
        "附件目录",
        "响应矩阵",
        ("评分项如何逐项找支撑文件", "招标要求和资质材料需要一一对应"),
    ),
    Topic(
        "商机预测",
        "概率与预计金额混淆",
        "柱状图",
        "区间带",
        ("还没签单的销售额有多大不确定性", "季度成交预估的上下限怎么画"),
    ),
    Topic(
        "合同回款",
        "应收和实收无法核对",
        "总额摘要",
        "分期台账",
        ("每一笔到账和付款节点对得上吗", "还有多少账款没收齐"),
    ),
)
DIMENSIONS = ("owner", "space", "audience", "industry", "client")
PHASES = (0, 90, 180, 365)
START = 1704067200
SCOPE = dict.fromkeys(DIMENSIONS, "demo-a")


def stream():
    """Simulate independent projects within one scope, plus five neighbouring scopes."""
    prior = {}
    for step, day in enumerate(PHASES):
        for branch in range(1 + len(DIMENSIONS)):
            if branch and step:
                continue
            scope = SCOPE.copy()
            if branch:
                scope[DIMENSIONS[branch - 1]] = "demo-b"
            for i, item in enumerate(TOPICS):
                if step > 1 and i % 2:
                    continue
                # A new positive after a withdrawal is an explicit fresh decision.
                key = (branch, i)
                before = prior.get(key, "")
                selected, rejected = (
                    (item.first, item.second)
                    if not step and not branch
                    else (item.second, item.first)
                )
                if step == 3:
                    selected, rejected = rejected, selected
                current = str(UUID(int=1 + step * 1000 + branch * 100 + i))
                yield dict(
                    scope,
                    id=current,
                    project=f"demo-{step}",
                    cue=item.cue,
                    reason=item.issue,
                    change=selected,
                    shared=True,
                    selected=selected,
                    rejected=rejected,
                    at=START + day * 86400,
                    supersedes=before,
                    withdraw=step == 2,
                )
                prior[key] = "" if step == 2 else current


def active(events, day):
    """Application-level event replay. Reject stale and cross-scope supersession."""
    heads, seen, last_at = {}, set(), {}
    for event in sorted(events, key=lambda e: e["at"]):
        if event["at"] > START + day * 86400:
            break
        key = tuple(event[k] for k in (*DIMENSIONS, "cue"))
        old = heads.get(key)
        if (
            event["id"] in seen
            or event["supersedes"] != (old["id"] if old else "")
            or (key in last_at and event["at"] <= last_at[key])
            or (event["withdraw"] and not old)
        ):
            raise ValueError("invalid synthetic history")
        seen.add(event["id"])
        last_at[key] = event["at"]
        if event["withdraw"]:
            del heads[key]
        else:
            heads[key] = event
    return list(heads.values())


def visible(rows, scope):
    return [
        r
        for r in rows
        if scope.get("transfer") is True
        and r.get("shared") is True
        and all(r[d] == scope[d] for d in DIMENSIONS)
        and r["project"] != scope["project"]
    ]


def projection(record):
    return f"{record['cue']}。{record['reason']}。采用{record['selected']}，弃用{record['rejected']}。"


def ids_for_day(day):
    """Independent expected active version per cue, deliberately separate from replay."""
    return {
        t.cue: str(
            UUID(
                int=1
                + i
                + (0 if day == 0 else 3000 if day == 365 and i % 2 == 0 else 1000)
            )
        )
        for i, t in enumerate(TOPICS)
        if not (day == 180 and i % 2 == 0)
    }

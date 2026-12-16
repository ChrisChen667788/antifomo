"""Four reusable verification prompts. No facts or links inferred from a past card."""
from __future__ import annotations

import re
import unicodedata

from app.schemas.commercial_memory import ExperienceGuide

# Use the actual question, never a retrieved title, to select a source checklist.
_GUIDES = (
    (re.compile(r"演示|试用|展示|demo|原型|概念验证|poc", re.I), ExperienceGuide(
        scene="demo", title="演示与交付范围",
        question="演示用的环境、数据和能力，哪些已写入双方签发的范围？",
        stop="只有演示记录、口头承诺或路线图时，暂停写入交付计划，交由签发人确认。",
        source="查签发版应答与合同附件的范围条款，再逐项对照生效变更单和演示记录。",
        prompt="如何核对演示内容和签发承诺，再移交给交付？",
    )),
    (re.compile(r"峰值|均值|平均值|最大值|吞吐|并发|分位|p(?:90|95|99)\b", re.I), ExperienceGuide(
        scene="metric", title="峰值与均值",
        question="要求和实测分别用哪种统计口径？采样窗口、负载和单位相同吗？",
        stop="峰值、均值或分位数混用时，不能写达标。请测试负责人按同一条件复验。",
        source="查技术要求对应条款、验收方案的计算公式和同一批样本的原始测试日志。",
        prompt="如何按同一口径复测验收样本的峰值和均值？",
    )),
    (re.compile(r"sla|首响|响应时限|工单.{0,12}(?:时|算)|计时|服务日历|起算|超时", re.I), ExperienceGuide(
        scene="clock", title="服务计时",
        question="起算事件是报障、收单还是受理？节假日和暂停区间怎样处理？",
        stop="缺生效条款、受理时间或暂停凭据时，先请服务负责人复核，不判定违约。",
        source="查本单合同的服务等级附件与服务日历，对照工单时间线、暂停和恢复记录。",
        prompt="如何用服务日历和工单时间线核对首响起算？",
    )),
    (re.compile(r"预算|意向公告|采购意向|经费|拨款|立项|资金|钱.{0,8}(?:批|到位)"), ExperienceGuide(
        scene="budget", title="预算批复",
        question="这笔钱还在意向阶段，还是已有对应年度和项目的正式批复？",
        stop="只有采购意向、估算或往年公告时，暂停对外报价，请预算归口人核实。",
        source="查本年度预算批复的项目明细、立项审批记录和正式采购公告对应标包。",
        prompt="如何找预算归口人核对采购意向和正式批复？",
    )),
)


def source_guide(query: str) -> ExperienceGuide | None:
    text = re.sub(r"\s+", "", unicodedata.normalize("NFKC", query))
    for pattern, guide in _GUIDES:
        if pattern.search(text):
            return guide
    return None


# Fact lookups must not fall through to recommendations. A question about
# *how to check* still receives a method and the same source checklist.
_CURRENT = re.compile(
    r"(?:预算|款项|经费|钱|立项|资金).{0,12}(?:批了|批没|批下来|已批|批过|有批复|是否(?:已)?(?:获?批|通过)|到位了|到账了)|"
    r"(?:峰值|均值|平均值|吞吐|并发|分位数|p(?:90|95|99)).{0,12}(?:是多少|多少|达到没|达标了|合格了|过了没)|"
    r"(?:本单|这单|这张|这个|本次|这次|工单|合同|客户).{0,18}(?:何时起算|几点开始|从哪.{0,6}算|超时了|超时没|违约了|是否超时|是否违约|算不算超时)|"
    r"(?:演示|demo|试用|原型|poc).{0,18}(?:签了|签没|已签|在不在|是否包含|包不包括|是否纳入|有没有写进)",
    re.I,
)
_METHOD = re.compile(r"如何|怎么|怎样|咋|哪几步|要问谁|找谁|核对哪些|核实哪些|哪些(?:材料|步骤|凭据|记录)|从哪.{0,4}查")


def asks_current_status(text: str) -> bool:
    return bool(_CURRENT.search(text) and not _METHOD.search(text))

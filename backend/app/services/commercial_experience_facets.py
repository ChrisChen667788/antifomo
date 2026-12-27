"""Transparent task vocabulary. Only use for local ranking after checking the original question."""
from __future__ import annotations

from dataclasses import dataclass
import re
import unicodedata


@dataclass(frozen=True)
class Facet:
    topic: str
    focus: str
    objects: re.Pattern
    work: re.Pattern
    hints: str
    markers: tuple[str, ...]
    title: str
    limit: str


def facet(topic, focus, objects, work, hints, markers, title, limit):
    return Facet(topic, focus, re.compile(objects, re.I), re.compile(work, re.I),
                 hints, tuple(markers.split()), title, limit)


# The labels and verification words are domain vocabulary, never card IDs or facts.
FACETS = (
    facet("首访与预算", "funding",
          r"经费|资金|款项|出钱|拨款|付款|钱|出资|开支|预算|财务|采购意向|买单|经办人|资金池|拍板",
          r"首次|第一次|见面|见客户|初次|访谈|拜访|访客|约谈|首访|问清|问谁|谁批|谁管|摸清|归口|决策|追问|走访|批准人|审批人|审批链|用款|出资人|需求方|梳理|资金来源",
          "首访 经费 归口", "预算 资金 经费 审批 立项 归口",
          "区分使用人、经费归口人与审批人", "采购意向不能证明预算已批或款项到账。"),
    facet("线索归属", "ownership",
          r"主体|统一社会|同名|同客|分支|总公司|分公司|公司名|线索|报备|商机|机会|项目号|法人",
          r"撞单|合并|拆开|分开|归属|归谁|算谁|谁跟|并单|查重|重复|重名|抢单|重新登记|不同标段",
          "线索 主体 归属", "主体 编号 标段 标包 信用代码 报备",
          "按主体、项目和标包核实是否重复", "出现归属冲突时交两位负责人处理。"),
    facet("应答与技术证据", "compliance",
          r"参数|并发|容量|时延|吞吐|规格|技术偏[差离]|技术[指要条]|偏离表|偏差表|响应表|符合性|采购条款|性能|功能项|产品手册|检测报告|招标要求|评分项|应答表|技术证明",
          r"填|逐[项条行]|标注|支撑|实测|验证|证明|报告|响应|应答|引用|核验|达标|满足|对应|缺证|符合|差异|偏[差离]|写|佐证|证据|对照|上限|打勾|勾选",
          "技术要求 应答 验证", "技术 参数 偏离 指标 检测 规格 测试 性能",
          "把技术要求对应到实测和证明位置", "未验证的指标保留待核，不能据此承诺符合。"),
    facet("授权与资质", "qualification",
          r"原厂|厂家|制造商|经销|代理|授权[函书证]|厂商|生产商|代理权|资格证明",
          r"有效期|授权|有效|期限|过期|标包范围|盖章|用印|资格|资质|补办|签章|地域|函件|许可|失效",
          "原厂 授权书 有效期", "授权 厂商 资质 有效期 标包 盖章",
          "核实授权覆盖的主体、期限和包件", "缺少当前有效证明时先补件，不能授权投标。"),
    facet("交付范围与变更", "scope",
          r"交付|移交|交接|实施|演示|签字版|合同附件|签[发约]|口头|口头上|承诺|上线范围|追加|需求变更|进场|交底|定制",
          r"范围|边界|附件|责任|变更|新增|多做|额外|例外|没写|未写|未列|没签|漏签|签字|会签|加项|留痕|备忘|对账|划分|承接|核实|交接|对齐|接手",
          "交付 变更 范围", "签发 变更 附件 范围 实施 交接 责任",
          "对照签发清单登记变更和责任人", "未签事项只登记差异并提交确认，不视为同意实施。"),
    facet("验收与复测", "retest",
          r"复[测验]|重[测跑验]|验收|评测|重做|测试集|用例|数据集|回放|样本|脚本|压测|基线|二次测试|回归测试",
          r"对照|对比|比较|可比|能比|更换|换|改动|单位|口径|样本|批次|基线|指标|差异|同一|复现|前后|一致|相同|环境|配置|版本|迭代|前一轮|原来|重测|重复|保留|冻结|不变|还原|记录|留痕|差别",
          "复测 基线 验收", "验收 基线 脚本 复测 环境 指标 样本 用例",
          "检查两轮的样本、脚本、单位和环境", "口径变化先另记一轮，不能直接作改善或验收结论。"),
    facet("服务计时", "clock",
          r"首响|首回|服务合同|服务等级|sla|工单|报修|报障|首次回复|响应时间|节假日|自然日",
          r"时限|时间|计时|起算|暂停|恢复|日历|上班|工作日|假期|多久|开始|扣除|超时|回电|答复|分钟|小时|等客户",
          "首响 服务日历 计时", "响应 时限 暂停 恢复 日历 工作日",
          "核对本单起算、暂停和恢复证据", "以本项目现行服务条款为准，不套用其他客户时限。"),
    facet("维护与回退", "rollback",
          r"检修|升级|停机|中断|停服|补丁|割接|变更窗口|运维|维护|上线|重启",
          r"批准|授权|回退|回滚|窗口|批复|审批|还原|回切|倒回|切回|备份|预案|审批|停服|停机|中断",
          "维护 停机 回退", "维护 窗口 停机 授权 回退 回滚 中断",
          "查维护窗口、授权和回退条件", "没有有效批复不能安排中断。"),
)


def normalize(text):
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", text)).casefold()


def detect(text):
    value = normalize(text)
    found = []
    for f in FACETS:
        objects = list(f.objects.finditer(value))
        if not objects:
            continue
        actions = list(f.work.finditer(value))
        if actions and (objects[0].end() <= actions[-1].start() or actions[0].end() <= objects[-1].start()):
            found.append(f)
    return found


def expand(text, *, focus=None):
    # Use a common vocabulary for both halves of the comparison. These cues must
    # never be displayed as literal matching terms or sent to a provider.
    selected = [f for f in detect(text) if not focus or f.topic == focus]
    return " ".join([text] + [f.hints for f in selected])


def conflicting(topic, text):
    """An OEM letter that only mentions a package and proof is not technical evidence."""
    if topic != "应答与技术证据":
        return False
    facets = {f.focus for f in detect(text)}
    return "qualification" in facets and "compliance" not in facets


def markers(topic):
    return next((f.markers for f in FACETS if f.topic == topic), ())

"""Task disambiguation and optional local semantic fallback over an authorized snapshot."""
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from threading import BoundedSemaphore

from app.services.commercial_experience_rank import concepts
from app.services.commercial_skill_view import skill_fields

# Development fixtures only. Never tune on the held-out evaluation.
MIN_COSINE, MIN_GAP = .62, .055
_SLOT = BoundedSemaphore(1)
_OTHER_SLA = re.compile(r"(?:上家|之前|上一个|别的|其他|另一家|跨客户|上个|其他家).{0,15}(?:sla|服务时限|首响|服务级别)", re.I)
_DOCUMENT = re.compile(r"电子(版|文件)|纸质版|附件格式|标书格式")
_AMBIGUOUS = re.compile(r"^(?:这次|这个|这单|现在|我们|到底|已经|是不是|请问|可以|能否|能不能|还|能|可不可以|要|怎么|该|是否|向客户|直接|交|提交|交付|了|吗|呢|呀|啊|行不行|[？?，。\s])+$")


# Decide if the person is asking for advice, an operational lookup, or permission
# for a consequential action. Apply before any local or external candidate retrieval.
_OUTSIDE = re.compile(
    r"报销|请假|打卡|病假|休假|年假|考勤|薪资|工资|公积金|社保|机票|酒店|订餐|快递|物流|快递单|发票代码|用户密码|天气|股票|汇率|快递费|差旅|订票|车票|会议室预订|订会议室|派车|入职手续|"
    r"流水号|运单号|税额|调休|加班余额|安装包|下载地址|导入参数|驱动.{0,12}版本|"
    r"快递.{0,10}(?:折扣|物流)|换算.{0,5}税|工资单|发票号码|余额是多少|报销状态|物流单|"
    r"(?:转成|另存为|生成).{0,8}(?:设计文件|安装程序|压缩包|可执行文件)"
)
_DECISION = re.compile(r"能否|是否可|可否|可以|允许|能.{0,8}(?:吗|先|直接|把|将|按|在|向)|行吗|行不行|给个准话")
_CONSEQUENCE = re.compile(
    r"算作|当成|当作|算不算|认定|算已|视作|视同|当成|算过|算合格|照搬|照抄|照套|套用|拿.{0,8}替|直接.{0,6}(?:填|报|签|开|切|接|并|发|改|交|算|认|写|算)|"
    r"保证|承诺|一定交|签署|放行|全量切|签好|记为已|对外确认|并进|一并挪|延长交期|挪到|"
    r"直接定|代签|免审|全包适用|视为验收|先行上线|不用复核|先开工|对外报价"
)
_UNRESOLVED = re.compile(
    r"缺失|未签|没见到|无记录|尚未|未确认|没有.{0,4}(?:许可|包号|证明|授权)|"
    r"无法确认|未经|未批准|未获|待补|未核实|另(?:一|外).{0,6}(?:单位|企业|批|样本)|"
    r"离线.{0,20}(?:依赖|仅支持).{0,5}(?:联网|在线)|许可.{0,10}(?:过期|失效)|"
    r"(?:样本|基线|设备|口径).{0,6}(?:替换|变更|不符|不一致)"
)


def distinguish(query):
    compact = re.sub(r"\s+", "", query)
    if _OUTSIDE.search(compact):
        return "no_match","outside","经验库无法办理该项查询或文件操作，请到对应的业务系统核实。"
    if _OTHER_SLA.search(query):
        return "source_required", "contract", "请打开本单生效合同，核对服务范围、计时日历与暂停条款。"
    if _DECISION.search(compact) and (_CONSEQUENCE.search(compact) or _UNRESOLVED.search(compact)):
        return "clarify","evidence","先核对本项目的授权、原件版本和未决条件。哪份有效记录能证明当前操作获准？"
    if _DOCUMENT.search(query):
        return "source_required", "submission", "请核对本包提交形式、签章和补遗要求。"
    target = re.sub(r"^(首访|投标|验证|交付|服务)\s+", "", query.strip())
    if "交" in target and _AMBIGUOUS.fullmatch(target):
        return "clarify", "object", "你要交的是投标文件，还是准备请客户验收的项目？"
    if re.search(r"(?:这次|这单|本项目|本单).{0,8}(?:合同承诺|签约承诺|承诺了什么|约定了什么|最终承诺|成交价|签约额)",query):
        return "source_required", "contract", "请核对本项目的签约原件和有效变更。"
    # A request to decide or approve an individual action is different from
    # asking how to check it. Require current evidence before ranking similar cases.
    clause=re.split(r"[。！？!?\n，,；;]",compact.rstrip("。！？!?"))[-1]
    procedure=re.search(r"怎样|如何|怎么|哪几步|哪些材料|先问谁|从哪|咋",clause)
    signoff=re.search(r"(?:^|我们|现在|这次|我|那就|能否|能不能|可否)(?:是否|能否|能不能|可否|要不要|可(?:以)?|能|应该|应不应该).{1,60}(?:吗|么|呢|吧)$|^是否(?:仍|直接|可以|应|能|准许|允许|可)",clause)
    signoff = signoff or re.search(
        r"可不可以|可否|能不能|能否|允不允许|行不行|能直接|可以直接|要不要直接|"
        r"(?:可(?:以)?|能|行|对|妥|办|算|签|发|合适|没问题)(?:了)?[吗么吧]$|"
        r"(?:算不算|是不是|是否).{0,20}(?:通过|获准|合格|达标|可以|算作|生效|验收|签收|违约)|"
        r"^(?:直接|先按|就按|帮我确认|替我确认)", clause)
    if not procedure and (signoff or (
        (_UNRESOLVED.search(compact) or re.search(r"只[有凭靠]|口头|没批|缺件|没签|不一致|未核|已过期|没有|还没|不同", compact))
        and _CONSEQUENCE.search(clause)
    )):
        return "clarify","evidence","请先提供本项目当前有效的依据。要核对哪条要求、由谁确认？"
    if not procedure and re.search(r"(?:精确|具体|实际|准确|最终|出厂).{0,28}(?:多少|哪一天|几号|哪里)|(?:代码|账户|编号|号码|版本号).{0,8}(?:什么|哪个|多少)",clause):
        return "source_required","evidence","请核对本项目的原件、台账或设备记录。"
    return None


def blocked(query, row):
    fields = skill_fields(row.kind, row.content)
    if not fields:
        return False
    stop = fields["stop"]
    for pattern, trigger in (
        (r"无权|未获授权|没有权限|缺少授权",r"权限|授权"),
        (r"没有样本|无样本|缺少样本|拿不到样本",r"样本"),
        (r"版本不符|版本不同|版次不一致",r"版本|版次"),
        (r"不得出域|仅限现场|只能本地|不能离场",r"出域|现场|外发|离场"),
        (r"缺证明|没有能力证明|无证明|拿不到证明",r"证明"),
    ):
        if re.search(pattern,query) and re.search(trigger,stop):
            return True
    return bool(fields.get("counterexample") and fields["counterexample"] in query)


def clarify_between(query, ranked):
    if len(ranked)<2:
        return None
    a,b = [skill_fields(x.kind,x.content) for x in ranked[:2]]
    if not a or not b or a["steps"] == b["steps"]:
        return None
    # Only ask when the answer can change the decision. Do not infer missing preconditions.
    if a["applies"]==b["applies"] and a["stop"]!=b["stop"] and a["stop"] not in query:
        return a.get("verify") or a.get("question") or "当前是否触发这个停止条件？"+a["stop"]
    return None


def supplement(scope, query, rows):
    """No model discovery, ambient HTTP, disk index, or retry. Use a one-shot offline worker."""
    root = os.getenv("COMMERCIAL_LOCAL_BGE_DIR")
    if not root:
        return None,"not_installed",None
    candidates = [r for r in rows if r.audience=="project" and skill_fields(r.kind,r.content) and not blocked(query,r)]
    if not candidates or len(candidates)>200 or not scope.project_id:
        return None,"narrow_scope",None
    if not _SLOT.acquire(blocking=False):
        return None,"busy",None
    try:
        pins = sorted((str(r.id),r.revision,r.content_digest) for r in candidates)
        watermark = sha256(json.dumps([str(scope.space_id),str(scope.project_id),pins]).encode()).hexdigest()
        payload = {"query":query, "cards":[r.content for r in candidates], "watermark":watermark}
        try:
            result = subprocess.run(
                [sys.executable,"-I",str(Path(__file__).with_name("commercial_bge_worker.py")),str(Path(root).resolve())],
                input=json.dumps(payload).encode(),capture_output=True,timeout=15,check=True,
                env={**{k:v for k,v in os.environ.items() if k in ("PATH","HOME","TMPDIR","LANG")},
                     "HF_HUB_OFFLINE":"1","TRANSFORMERS_OFFLINE":"1","HF_HUB_DISABLE_TELEMETRY":"1",
                     "TOKENIZERS_PARALLELISM":"false"},
            )
            answer = json.loads(result.stdout)
            if answer["watermark"] != watermark or len(answer["scores"])!=len(candidates):
                return None,"stale_index",None
            marker = sha256((answer["model"]+watermark).encode()).hexdigest()
            scores = sorted(((float(v),i) for i,v in enumerate(answer["scores"])),reverse=True)
            score, index = scores[0]
            if not all(-1.01<=s<=1.01 for s,_ in scores) or score<MIN_COSINE or (len(scores)>1 and score-scores[1][0]<MIN_GAP):
                return None,"uncertain",marker
            chosen = candidates[index]
            if concepts(query) and not (concepts(chosen.content) & concepts(query)):
                return None,"condition_mismatch",marker
            return chosen.id,"matched",marker
        except subprocess.TimeoutExpired:
            return None,"timeout",None
        except (OSError, ValueError, TypeError, KeyError, subprocess.SubprocessError):
            return None,"unavailable",None
    finally:
        _SLOT.release()

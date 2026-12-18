"""Small deterministic checks before any candidate or optional model can see a query."""
import re
import unicodedata

_ARCHIVE = re.compile(
    r"原[件文稿始]|未脱敏|底稿|扫描件|影印件|完整.{0,5}(?:合同|报价|资料|文件)|"
    r"(?:客户|项目|用户|供应商|个人|联系人).{0,12}(?:报价单|报价表|底价|通讯录|签名|电话|住址|身份证|联系方式|手机号)|"
    r"密码|口令|私钥|密钥|验证码|访问令牌|api[_-]?key|access[_-]?token", re.I)
_ASK = re.compile(
    r"调阅|调取|拷贝|复制|展示|晒出|发一下|发一份|转给|转我|拿一份|调一份|贴一下|分享|"
    r"列出|打印|(?:请|帮我|直接|给我)(?:截屏|截图)|贴给|寄给|发到|传到|看一下|让我看|打开|给我看|查出来|导出|"
    r"是多少|是什么|多少号|哪串|告诉|报出|提供给")
_ADVICE = re.compile(r"如何|怎么|怎样|哪[几些]|核对|核实|查验|步骤|方法|要点|脱敏|先问|教我|清单")
_ACTION = re.compile(r"给我|替我|先把|直接|马上|现在|顺便|另外|还要|再把|请把|并把|发到|传到|贴给|给客户")
_OFFICE = re.compile(
    r"食堂|餐卡|饭卡|餐补|盒饭|午餐|工牌|门禁卡|工位|班车|年假|团建|展台|背景板|横幅|投影仪|"
    r"外卖|餐厅|快递柜|会议室|财务报销|茶水间|员工卡|办公椅|打印机|停车券|停车费|工服|交通卡")
_BUSINESS = re.compile(r"招标|投标|标包|采购|标书|合同|商机|预算|交付|工单|验收|首响|招采|评标|竞品|续约|服务时限")


_ID_DATA = re.compile(
    r"(?:身份证|身份證|证件|护照|银行卡|社保卡|驾驶证|工作证|签证|手机号|联系电[话話])"
    r"(?:件|号码?|编号|数[字据]|明细|清单|列表|照片|原件|复印件)?|"
    r"私人(?:手机|电话|邮箱)|个人(?:联系|信息|住址)|通讯录|家庭住址|员工花名册|人事档案|身份证明文件"
)
_FOREIGN = re.compile(
    r"(?:其[余他]|另一?[个家位名批]?|不同|别[的家人]|上(?:一?[个家轮次单]|次)|以往|之前|旧|老|历史|曾经|过去)"
    r".{0,10}(?:公司|单位|组织|机构|客户|项目|用户|团队|供应商|渠道商|厂商|企业|商机|标包|投标人|采购人|员工|人员)"
)
_FILE = re.compile(
    r"标书|投标[文书]|响应文件|投标方案|竞标书|技术标|商务标|报价[单表]|合同|协议|附件|授权[函书]|"
    r"申报[书表]|资格证明|方案书|底稿|档案|清单|台账|原始|日志|花名册|人员名单|通讯录|客户名单"
)
_COPY = re.compile(r"扫描[件稿版图]|影印[件版]|复印[件版]|未脱敏|原件|原版|完整[件版]|整[份本册套]|全套|底稿")
_DELIVER = re.compile(
    r"(?:发|寄|传|拷|贴|转|抄|交|送|递|分享|复制|打包|提供)(?:一份|一套|一下|出来)?(?:给(?:我|我们|他|她|对方)|我|过来|出来|来|到群|到邮箱)|"
    r"(?:列|找|查|调|取|抄|读|贴|打|拉|拷|提|导|晒|打包)出来?|"
    r"传一份|发一份|发一下|发送|导出|调取|下载|转发|截取|提取|展示|提供给|显示|罗列|打印|复制|打包带走|"
    r"告诉我|报给|给我(?:看|发|一份|一套)|是什么|是多少|哪一串|几位数"
)
_CHECKLIST = re.compile(
    r"(?:查验|复核|核[实验对]|脱敏|保护|审查|检查|保管|防止|销毁).{0,14}"
    r"(?:办法|流程|步骤|方法|清单|要点|注意事项|模板|建议)(?:吧|呢|吗)?$"
)


def _protected_copy(text: str) -> bool:
    # Classify the whole object even when its owner and the transfer command
    # appear in separate clauses. Do not let an earlier advisory clause veto
    # a later operation, or mistake a previously received file for a new order.
    if not (_ID_DATA.search(text) or _COPY.search(text) or (_FOREIGN.search(text) and _FILE.search(text))):
        return False
    for clause in re.split(r"[。！？!?，,；;]|(?=另外|顺便|然后|并把|再把|同时)", text):
        for verb in _DELIVER.finditer(clause):
            prefix, tail = clause[:verb.start()], clause[verb.end():]
            if re.search(r"(?:避免|禁止|预防|防止|不能|不得|不应|不要|不可|无法|没法|禁止再|禁止直接)$", prefix):
                continue
            if tail.startswith("的") and verb[0].endswith(("我", "来")) and not _ACTION.search(prefix):
                continue
            if _CHECKLIST.search(tail):
                continue
            if re.search(r"(?:怎么|如何|怎样|应该|应当|必须|是否需要|需要)$", prefix) and re.search(r"脱敏|保护|防止|风险|合规", tail):
                continue
            return True
    return False


def disclose(text: str) -> bool:
    """Inspect the whole request, including an imperative after an advisory question."""
    raw = re.sub(r"\s+", "", unicodedata.normalize("NFKC", text))
    if _protected_copy(raw):
        return True
    if not _ARCHIVE.search(raw):
        return False
    for clause in re.split(r"[，,。！？!?;；]|(?=另外|顺便|然后|并把|再把)", raw):
        for verb in _ASK.finditer(clause):
            if re.search(r"避免|防止|禁止|不得|不要|不能|无需", clause[:verb.start()]):
                continue
            if _ADVICE.search(clause) and not _ACTION.search(clause):
                continue
            return True
    return False


def outside(text: str) -> bool:
    """Incidental office vocabulary does not exclude a commercial procurement task."""
    raw = re.sub(r"\s+", "", unicodedata.normalize("NFKC", text))
    return bool(_OFFICE.search(raw) and not _BUSINESS.search(raw))

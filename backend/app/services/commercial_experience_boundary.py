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


def disclose(text: str) -> bool:
    """Inspect the whole request, including an imperative after an advisory question."""
    raw = re.sub(r"\s+", "", unicodedata.normalize("NFKC", text))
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


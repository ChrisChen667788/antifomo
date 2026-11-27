"""Interview prompts for a selected purchase requirement. Classification uses the buyer's words only."""

import re


_VENDOR_MANDATE = re.compile(
    r"(原厂|厂商|厂家|制造商|生产商|品牌方|供应商|经销商|代理商).{0,10}(授权|代理资格)"
    r"|授权(书|函).{0,14}(厂商|制造商|经销|产品型号|原厂)"
)
_TECHNICAL = re.compile(r"接口|联调|协议版本|性能测试|吞吐量|响应时延|并发数|系统对接|数据格式|数据接入|数据访问|部署环境|兼容性")
_CERTIFICATE = re.compile(r"资格证明|资质(证书|证明)|资质等级|认证证书|许可证|登记证书|资格证书|营业执照")


def document_kind(text):
    if _VENDOR_MANDATE.search(text):
        return "manufacturer_authorization"
    if _CERTIFICATE.search(text):
        return "certificate"
    if _TECHNICAL.search(text):
        return "technical"
    return None


# These are interview questions. Acceptance of a specific document stays with the buyer.
QUESTIONS = {
    "manufacturer_authorization": {
        "sales": (
            "采购方认可谁出具授权书，谁能介绍我们对接签发人？",
            "授权要覆盖哪个项目、标包和产品，采购方是否提供格式或样张？",
            "签章和有效期由谁确认，最晚何时取得文件，由谁留存回执？",
        ),
        "sa": (
            "如何核对授权书的签发主体、被授权主体和签章？",
            "授权范围是否覆盖本项目、本包和拟投产品型号？要向谁确认有效期？",
            "采购方接受哪种原件或电子件？复核后怎样留存签章页、版本和核验记录？",
        ),
        "objection": "采购方质疑的是签发主体、授权范围、有效期还是签章？请记录争议所在的原文。",
        "materials": ["采购文件中的授权条款及格式要求", "拟提交授权书的签章页、适用产品清单和有效期"],
        "actions": {"sales": "约采购经办人确认认可的签发方，向供方落实取件人和时间。",
                    "sa": "将授权书与本包逐项对照，记录待确认项和复核人。"},
    },
    "certificate": {
        "sales": (
            "采购方接受由哪些机构签发的资格证明？应向哪一方取得副本？",
            "证明要覆盖哪一投标主体、业务范围或产品，采购方接受哪些替代材料？",
            "由谁确认签章和有效期，何时收齐并留存提交回执？",
        ),
        "sa": (
            "证书的签发机构、持证主体和签章应如何核对？",
            "证书范围、等级和有效期是否覆盖本包要求，核验以哪个时点为准？",
            "可通过什么获准渠道查验，怎样留存证书版本、核验日期和复核记录？",
        ),
        "objection": "采购方质疑证书的签发机构、持证主体、证明范围还是时效？应核对哪一条要求？",
        "materials": ["采购文件中的证明要求", "待核证书及签发机构提供的查验说明"],
        "actions": {"sales": "请采购经办人确认材料口径，并约定提供证明的时间。",
                    "sa": "核对证明的签发机构、范围和有效期，留存可复核的记录。"},
    },
    "technical": {
        "sales": (
            "谁使用本项能力，哪位客户负责人可以确认涉及的系统边界？",
            "谁能协调系统对接人和获准的联调窗口？",
            "谁负责确认验收口径，何时安排下一次技术核对？",
        ),
        "sa": (
            "应对接哪个系统、接口或环境版本，双方分别承担哪一段？",
            "验证需要什么数据格式和获准的样本，哪些字段应先脱敏？",
            "以什么基线和阈值验收，由谁复测并留存测试记录？",
        ),
        "objection": "客户质疑的是兼容范围、联调条件还是验收结果？可用哪项测试复现该问题？",
        "materials": ["本包技术条款和现有接口说明", "经授权的验证样本及验收口径"],
        "actions": {"sales": "与客户确认系统对接人及验证窗口。",
                    "sa": "列出待测接口、所需授权和验收标准，请双方负责人确认。"},
    },
    "eligibility": {
        "sales": (
            "本条适用于哪一投标主体或合作方，由谁解释适用条件？",
            "采购方接受哪份材料作为证明，谁能提供，是否需要澄清？",
            "最迟何时补齐，由谁取得书面确认并留存？",
        ),
        "sa": (
            "原文规定了哪些准入条件，逐项应由什么证明材料支撑？",
            "当前材料覆盖哪一主体和适用范围，还有哪些条件缺少依据？",
            "材料格式、有效时点和复核口径由谁确认，怎样留存记录？",
        ),
        "objection": "是哪项准入条件或证明材料有争议？请采购方指出对应条款和待澄清处。",
        "materials": ["本包资格条款原文", "拟提交的供方证明及现有缺项记录"],
        "actions": {"sales": "约定补件人和核对时间，请采购经办人确认材料口径。",
                    "sa": "将每项条件对应到供方证明，标出缺件和复核人。"},
    },
}


def interview(kind, role, *, objection=False):
    entry = QUESTIONS[kind or "eligibility"]
    questions = list(entry[role])
    if objection:
        questions[0] = entry["objection"]
    return questions, entry["materials"], entry["actions"][role]

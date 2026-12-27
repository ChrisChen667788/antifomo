"""Locate procurement scope in the existing authorized source spans, without rewriting the original."""
from __future__ import annotations

import re
from typing import NamedTuple

from app.services.commercial_r10_packages import LOT, key

NUMBER = r"(?:[一二三四五六七八九十\d.．、（）() ]+)?"
SCOPE = re.compile(
    "^" + NUMBER +
    r"(?:采购标的|标的名称|标项名称|采购内容|采购范围|采购需要|采购需求|采购品目|项目内容|服务内容|"
    r"建设内容|实施要求|实施范围|技术要求|简要技术需求|简要规格描述或项目基本概况介绍、用途|交付要求|产品名称|需求说明)"
    r"\s*(?:[（(][^）)]{1,80}[）)])?\s*(?:[：:]\s*|$)(.*)$"
)
STOP = re.compile(
    "^" + NUMBER + r"(?:申请人|供应商|投标人|获取|提交投标|响应文件|合同履|公告期限|"
    r"投标截止|资格|评审|采购人|代理机构|本项目是否|联系方式|开标|公告发布|特别提示|注[：:]|凡对本次)"
)
PACKAGE = re.compile(r"^(?:采购包|合同包|标包|分包|包件)\s*([A-Za-z0-9]+)(?=[(（:：\s]|$)|^([0-9]{1,3})包[：:]")
HEADER = re.compile(r"^(?:标包|包号|标段号|包件号|包组号)\s+(?:标段名称|标的名称|包件名称|采购标的|品目名称)")
ROW = re.compile(r"^([0-9]{1,3})\s+(\D.+)$")
COLUMNS = re.compile(r"^(?:品目号|序号|包号|标包|标段编号|合同包号)\s+.*(?:品目|名称|采购标的|规格|数量)")
PLACEHOLDER = re.compile(r"^(?:详见|见附件|查看|参见|具体见|见采购|见招标|[（(]|备注|合同包预算|本采购包|本项目)")


class Section(NamedTuple):
    span: dict
    text: str
    offset: int
    lot: str | None
    subject_start: int | None
    table: bool


def sections(spans, revision):
    """A heading opens a bounded continuation; a general condition ends it.
    Numeric prefixes count as lot numbers only under an explicit lot-number column.
    """
    lot = None
    budget = 0
    table = False
    for span in spans:
        if not revision or span.get("revision_id") != revision:
            continue
        cursor = 0
        for line in span["text"].splitlines(keepends=True):
            text = line.strip()
            offset = cursor + len(line) - len(line.lstrip())
            cursor += len(line)
            if not text:
                continue
            heading = LOT.match(text) or PACKAGE.match(text)
            if heading:
                lot = next(v for v in heading.groups() if v)
                rest = text[heading.end():].lstrip(" ：:")
                offset += len(text) - len(rest)
                text = rest
                table = False
            if STOP.search(text):
                table, budget = False, 0
            if HEADER.match(text):
                table, budget = True, 64
            elif table and (cell := ROW.match(text)):
                lot = cell[1]
            scope = SCOPE.match(text)
            if scope:
                budget = 64
                start = scope.start(1)
            else:
                start = 0
            subject = text[start:]
            supplied = bool(
                budget and subject and not COLUMNS.match(text) and not HEADER.match(text)
                and not PLACEHOLDER.match(subject)
            )
            yield Section(span, text, offset, lot, start if supplied else None, table)
            budget = max(0, budget - 1)


def lot_lines(spans, revision, package):
    shared, own, headings = [], [], set()
    for item in sections(spans, revision):
        if item.lot is None:
            shared.append(item)
        else:
            headings.add(key(item.lot))
            if key(item.lot) == key(package):
                own.append(item)
    if headings and key(package) not in headings:
        return [], [], True
    return (own if headings else shared), shared + own, False


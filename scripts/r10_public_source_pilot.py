"""One bounded, opt-in pass over public procurement columns and two public search forms."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import ssl
import sys
import tempfile
import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib import error, request
from urllib.parse import urlencode, urljoin, urlsplit
from zoneinfo import ZoneInfo

import certifi

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from app.services.commercial_source_parsers import (
    GGZY_RECORD,
    PORTAL_USER_AGENT,
    Node,
    Tree,
    decode_portal_html,
    portal_robots_policy,
)
from app.services.public_url_guard import (
    PublicOnlyHTTPSHandler,
    validate_public_http_url,
)

DEFAULT_TERMS = ("知识库", "知识图谱", "知识检索")
MAX_REQUESTS = 48
MAX_BYTES = 1024 * 1024
MAX_SECONDS = 180
SHANGHAI = ZoneInfo("Asia/Shanghai")


@dataclass(frozen=True)
class Column:
    name: str
    entry: str
    path: str
    body_selector: str
    scope: str
    check_all_bodies: bool = False


CCGP_PATH = r"/cggg/(?:zygg|dfgg)/gkzb/\d{6}/t\d{8}_\d+\.htm"
COLUMNS = (
    Column(
        "中国政府采购网·中央公开招标",
        "https://www.ccgp.gov.cn/cggg/zygg/gkzb/",
        CCGP_PATH,
        ".vF_detail_content",
        "national_list",
    ),
    Column(
        "中国政府采购网·地方公开招标",
        "https://www.ccgp.gov.cn/cggg/dfgg/gkzb/",
        CCGP_PATH,
        ".vF_detail_content",
        "national_list",
    ),
    Column(
        "西藏自治区自然资源厅·公示公告",
        "https://zrzyt.xizang.gov.cn/gk/gsgg/",
        r"/gk/gsgg/\d{6}/t\d{8}_\d+\.html",
        ".TRS_UEDITOR",
        "research_selected_list",
    ),
    Column(
        "河北工业大学招标采购管理中心·采购公告",
        "https://zbcg.hebut.edu.cn/cggg/",
        r"/cggg/[a-f0-9]{32}\.htm",
        ".art",
        "research_selected_list",
    ),
    Column(
        "深圳市医疗保障局·政府采购",
        "https://hsa.sz.gov.cn/xwzx/zfcg/",
        r"/xwzx/zfcg/content/post_\d+\.html",
        ".table-responsive",
        "research_selected_body_scan",
        True,
    ),
)
SEARCH = "https://search.ccgp.gov.cn/bxsearch"
TRADING = "https://www.ggzy.gov.cn/information/pubTradingInfo/getTradList"
HOSTS = {urlsplit(x.entry).hostname for x in COLUMNS} | {
    urlsplit(u).hostname for u in (SEARCH, TRADING)
}
PHONE_OR_EMAIL = re.compile(
    r"(?:[\w.+-]+@[\w.-]+\.[a-z]{2,}|(?<!\d)(?:1[3-9]\d{9}|0\d{2,3}[-－ ]?\d{7,8})(?!\d))",
    re.IGNORECASE,
)
CHALLENGE = re.compile(
    r"<title[^>]*>\s*[^<]{0,40}(?:频繁访问|访问受限|安全验证|验证码|访问验证|人机验证|Access Denied)|<(?:form|input)\b[^>]{0,220}(?:name|id)=[\"'](?:captcha|verifycode)",
    re.IGNORECASE,
)


def utc():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def compact(value):
    return " ".join(value.split())


class NoRedirect(request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class PublicReader:
    def __init__(self):
        ctx = ssl.create_default_context(cafile=certifi.where())
        # This verified P-256 handshake also works with the municipal e-government TLS gateways.
        ctx.set_ecdh_curve("prime256v1")
        self.opener = request.build_opener(
            request.ProxyHandler({}), NoRedirect(), PublicOnlyHTTPSHandler(context=ctx)
        )
        self.cutoff = time.monotonic() + MAX_SECONDS
        self.requests = []
        self.robots = {}
        self.last_request = {}
        self.stopped = set()

    def read_http(self, url, site, stage, fields=None, delay=0.4):
        host = urlsplit(url).hostname
        if time.monotonic() >= self.cutoff:
            raise ValueError("pilot_time_budget")
        if len(self.requests) >= MAX_REQUESTS:
            raise ValueError("total_request_budget")
        validate_public_http_url(url)
        pause = delay - (time.monotonic() - self.last_request.get(host, 0))
        if pause > 0:
            time.sleep(pause)
        row = {
            "at_utc": utc(),
            "source": site,
            "stage": stage,
            "url": url,
            "method": "POST" if fields else "GET",
            "http_status": None,
        }
        if fields:
            row["public_form"] = fields
        self.requests.append(row)
        self.last_request[host] = time.monotonic()
        req = request.Request(
            url,
            data=urlencode(fields).encode() if fields else None,
            headers={"User-Agent": PORTAL_USER_AGENT, "Accept-Encoding": "identity"},
        )
        try:
            with self.opener.open(req, timeout=8) as res:
                row["http_status"] = res.status
                chunks = bytearray()
                transfer_cutoff = min(self.cutoff, time.monotonic() + 15)
                while len(chunks) <= MAX_BYTES:
                    if time.monotonic() >= transfer_cutoff:
                        raise ValueError("response_time_budget")
                    chunk = res.read1(min(64 * 1024, MAX_BYTES + 1 - len(chunks)))
                    if not chunk:
                        break
                    chunks.extend(chunk)
                if len(chunks) > MAX_BYTES:
                    raise ValueError("body_byte_budget")
                raw = bytes(chunks)
                row.update(
                    bytes=len(raw), sha256=hashlib.sha256(raw).hexdigest(), status="ok"
                )
                return (
                    res.status,
                    raw,
                    res.headers.get_content_type(),
                    res.headers.get_content_charset(),
                )
        except error.HTTPError as exc:
            row.update(http_status=exc.code, status=f"http_{exc.code}")
            exc.close()
            return exc.code, b"", "", ""
        except (OSError, ValueError) as exc:
            row["status"] = (
                str(exc)
                if type(exc) is ValueError
                else "transport_" + type(getattr(exc, "reason", exc)).__name__
            )
            raise ValueError(row["status"]) from None

    def fetch(self, url, site, stage, fields=None):
        parts = urlsplit(url)
        host = parts.hostname
        if (
            parts.scheme != "https"
            or host not in HOSTS
            or parts.port not in (443, None)
            or parts.username
            or parts.password
        ):
            raise ValueError("unapproved_origin")
        if host in self.stopped:
            raise ValueError("origin_stopped")
        if host not in self.robots:
            try:
                status, raw, _, _ = self.read_http(
                    "https://" + host + "/robots.txt", site, "robots"
                )
                self.robots[host] = portal_robots_policy(status, raw)
            except ValueError:
                self.stopped.add(host)
                raise
        policy = self.robots[host]
        delay = 0.4
        if policy:
            if not policy.can_fetch(PORTAL_USER_AGENT, url):
                raise ValueError("robots_disallow")
            rate = policy.request_rate(PORTAL_USER_AGENT)
            delay = max(
                delay,
                policy.crawl_delay(PORTAL_USER_AGENT) or 0,
                rate.seconds / rate.requests if rate and rate.requests else 0,
            )
            if delay > 10:
                raise ValueError("robots_rate_exceeds_pilot_window")
        status, raw, mime, charset = self.read_http(url, site, stage, fields, delay)
        if status != 200:
            if status in (401, 403, 429):
                self.stopped.add(host)
            raise ValueError(f"http_{status}")
        if fields and mime in ("application/json", "text/json", "text/plain"):
            if not raw.lstrip().startswith(b"{"):
                self.stopped.add(host)
                raise ValueError("unexpected_query_response")
            return raw.decode(charset or "utf-8")
        body = decode_portal_html(raw, mime, charset)
        if CHALLENGE.search(body):
            self.requests[-1]["status"] = "access_limited"
            self.stopped.add(host)
            raise ValueError("access_limited")
        return body


def tree(html):
    result = Tree()
    result.feed(html)
    result.close()
    return result.root


def rows_from_list(column, html):
    records = {}
    for parent in tree(html).walk():
        for link in parent.children:
            if not isinstance(link, Node) or link.tag != "a":
                continue
            url = urljoin(column.entry, link.attrs.get("href") or "")
            parts = urlsplit(url)
            if (
                parts.scheme != "https"
                or parts.netloc != urlsplit(column.entry).netloc
                or parts.query
                or parts.fragment
                or not re.fullmatch(column.path, parts.path)
            ):
                continue
            title = compact(link.attrs.get("title") or link.text())
            date = re.search(r"\b20\d{2}-\d{2}-\d{2}\b", parent.text())
            if title:
                records.setdefault(
                    url,
                    {
                        "title": title,
                        "url": url,
                        "published_at": date[0] if date else None,
                    },
                )
    return list(records.values())


def primary_body(html, selector):
    sections = [n for n in tree(html).walk() if n.matches({selector})]
    return sections[0].text() if len(sections) == 1 else ""


def detail_title(html, listed):
    target = "".join(listed.split()).casefold()
    for node in tree(html).walk():
        if node.tag == "meta" and node.attrs.get("name", "").lower() in (
            "articletitle",
            "pagetitle",
            "title",
        ):
            value = node.attrs.get("content", "")
        elif node.tag in ("h1", "h2", "h3", "title"):
            value = node.text()
        else:
            continue
        value = compact(value)
        if "".join(value.split()).casefold() == target:
            return value
    return None


def scope_excerpt(body):
    lines = [compact(l) for l in body.splitlines() if compact(l)]
    fragments = []
    for i, line in enumerate(lines):
        label = re.match(
            r"^(?:[一二三四五六七八九十]+[、.．])?(?:采购内容|采购需求|拟采购时间)[：:]?(.*)$",
            line,
        )
        if label:
            value = label[1].strip()
            if not value and i + 1 < len(lines):
                value = lines[i + 1]
            if (
                value
                and value != "概况"
                and not re.search("联系|电话|邮箱", value)
                and not PHONE_OR_EMAIL.search(value)
            ):
                fragments.append(
                    (line + (" " + value if value not in line else ""))[:100]
                )
    return fragments[:2]


def matched(text, terms):
    return [term for term in terms if term.casefold() in text.casefold()]


def excerpt(body, terms):
    """Choose one short business quotation, excluding contact lines and identifiers."""
    for line in re.split(r"[。；;\n]", body):
        line = compact(line)
        names = matched(line, terms)
        if (
            names
            and not re.search(r"联系人|联系电话|电子邮箱|联系方式|电话[：:]|传真", line)
            and not PHONE_OR_EMAIL.search(line)
        ):
            center = min(line.casefold().find(n.casefold()) for n in names)
            return line[max(0, center - 25) : center + 80]
    return ""


def submission_deadline(body, title):
    if re.search("意向|结果|中标|合同公告", title):
        return None, None
    # Require an explicit submission/closing label. Dates for delivery, display or purchase plans do not qualify.
    text = compact(body)
    hit = re.search(
        r"(?:提交投标文件截止时间|响应文件提交截止时间|报价截止时间|递交截止时间)[：:、\s]*(?:开标时间和地点)?[：:\s]*(20\d{2})年(\d{1,2})月(\d{1,2})日\s*(\d{1,2})[时点:：](\d{1,2})分?",
        text,
    )
    if hit:
        try:
            return datetime(*map(int, hit.groups()), tzinfo=SHANGHAI).isoformat(
                timespec="minutes"
            ), hit[0]
        except ValueError:
            pass
    # A submission window may publish daily receiving hours with its last date.
    window = re.search(
        r"提交响应文件时间[：: ]*(20\d{2})年(\d{1,2})月\d{1,2}日至(\d{1,2})月(\d{1,2})日[（(]北京时间(\d{1,2}:\d{2}-\d{1,2}:\d{2}[，,]\s*)?\d{1,2}:\d{2}-(\d{1,2}):(\d{2})[）)]",
        text,
    )
    if window:
        year, first_month, month, day, _, hour, minute = window.groups()
        if int(month) >= int(first_month):
            try:
                return datetime(
                    *map(int, (year, month, day, hour, minute)), tzinfo=SHANGHAI
                ).isoformat(timespec="minutes"), window[0]
            except ValueError:
                pass
    return None, None


def hit_record(row, body, terms, source, entry, scope, source_title=None):
    quotation = excerpt(body, terms)
    title_terms = matched(row["title"], terms)
    if not title_terms and not quotation:
        return None
    deadline, raw_deadline = submission_deadline(body, row["title"])
    verified = bool(source_title and quotation)
    if not title_terms and not verified:
        return None
    evidence = list(
        dict.fromkeys(x for x in [quotation, *scope_excerpt(body), raw_deadline] if x)
    )
    return {
        **row,
        "source": source,
        "entry_url": entry,
        "scope": scope,
        "source_title": source_title,
        "matched_terms": matched(row["title"] + "\n" + quotation, terms),
        "matched_in": "title_and_body"
        if title_terms and quotation
        else "body"
        if quotation
        else "title",
        "verified_detail": verified,
        "snippet": quotation or row["title"],
        "source_text": "\n".join(evidence) if verified else None,
        "deadline": deadline,
        "deadline_text": raw_deadline,
    }


def column_query(reader, column, terms, hits):
    log = {
        "source": column.name,
        "scope": column.scope,
        "entry_url": column.entry,
        "terms": terms,
        "list_rows": 0,
        "details_attempted": 0,
        "details_read": 0,
        "matches": 0,
        "failures": [],
    }
    try:
        rows = rows_from_list(column, reader.fetch(column.entry, column.name, "list"))
        log["list_rows"] = len(rows)
        if not rows:
            raise ValueError("list_layout_unrecognized_or_empty")
        selected = (
            rows[:20]
            if column.check_all_bodies
            else [row for row in rows if matched(row["title"], terms)][:4]
        )
        for row in selected:
            log["details_attempted"] += 1
            body = ""
            source_title = None
            try:
                html = reader.fetch(row["url"], column.name, "detail")
                source_title = detail_title(html, row["title"])
                if not source_title:
                    raise ValueError("detail_title_unconfirmed")
                body = primary_body(html, column.body_selector)
                if not body.strip():
                    raise ValueError("detail_layout_unrecognized")
                log["details_read"] += 1
            except ValueError as exc:
                log["failures"].append({"url": row["url"], "status": str(exc)})
            hit = hit_record(
                row, body, terms, column.name, column.entry, column.scope, source_title
            )
            if hit:
                hits.append(hit)
                log["matches"] += 1
        log["status"] = "partial" if log["failures"] else "ok"
    except ValueError as exc:
        log["status"] = str(exc)
    return log


def onsite_query(reader, source, term, today, hits):
    is_trading = source == "全国公共资源交易平台"
    fields = None
    if is_trading:
        url = TRADING
        fields = {
            "FINDTXT": term,
            "DEAL_CLASSIFY": "02",
            "DEAL_TIME": "05",
            "SOURCE_TYPE": "1",
            "PAGENUMBER": "1",
        }
    else:
        url = (
            SEARCH
            + "?"
            + urlencode(
                {
                    "searchtype": 1,
                    "page_index": 1,
                    "timeType": 4,
                    "bidSort": 0,
                    "pinMu": 0,
                    "bidType": 0,
                    "dbselect": "bidx",
                    "kw": term,
                    "start_time": (today - timedelta(days=90)).strftime("%Y:%m:%d"),
                    "end_time": today.strftime("%Y:%m:%d"),
                }
            )
        )
    log = {
        "scope": "national_site_search",
        "term": term,
        "source": source,
        "entry_url": url,
        "list_rows": None,
        "matches": 0,
    }
    try:
        body = reader.fetch(url, source, "site_search", fields)
        if is_trading:
            payload = json.loads(body)
            code = str(payload.get("code", ""))
            if code != "200":
                if code in {"800", "829"}:
                    reader.stopped.add(urlsplit(url).hostname)
                raise ValueError(
                    "site_response_code_" + re.sub(r"[^0-9]", "", code)[:5]
                )
            rows = (payload.get("data") or {}).get("records")
            if not isinstance(rows, list):
                raise ValueError("query_layout_unrecognized")
            log["list_rows"] = len(rows)
            log["title_term_rows"] = 0
            log["unrecognized_target_rows"] = 0
            for row in rows[:20]:
                title = compact(tree(str(row.get("title") or "")).text())
                if matched(title, [term]):
                    log["title_term_rows"] += 1
                link = urlsplit(urljoin(url, str(row.get("url") or "")))
                if (
                    link.netloc != urlsplit(url).netloc
                    or link.scheme not in ("https", "http")
                    or not GGZY_RECORD.fullmatch(link.path)
                ):
                    log["unrecognized_target_rows"] += 1
                    continue
                published = str(row.get("publishTime") or "")
                date = re.match(r"20\d{2}-\d{2}-\d{2}", published)
                hit = hit_record(
                    {
                        "title": title,
                        "url": "https://" + link.netloc + link.path,
                        "published_at": date[0] if date else None,
                    },
                    "",
                    [term],
                    source,
                    url,
                    log["scope"],
                )
                if hit:
                    hits.append(hit)
                    log["matches"] += 1
        else:
            # The search site and the announcement site use different official hosts.
            root = tree(body)
            panels = [n for n in root.walk() if n.matches({".vT-srch-result-list-bid"})]
            if len(panels) != 1:
                raise ValueError("query_layout_unrecognized")
            rows = [n for n in panels[0].walk() if n.tag == "li"]
            log["list_rows"] = len(rows)
            for row in rows[:20]:
                for link in row.walk():
                    if link.tag != "a":
                        continue
                    parsed = urlsplit(link.attrs.get("href") or "")
                    if (
                        parsed.scheme not in ("http", "https")
                        or parsed.netloc != "www.ccgp.gov.cn"
                        or not re.fullmatch(
                            r"/cggg/[\w/]+/t\d{8}_\d+\.htm", parsed.path
                        )
                    ):
                        continue
                    hit = hit_record(
                        {
                            "title": compact(link.text()),
                            "url": "https://www.ccgp.gov.cn" + parsed.path,
                            "published_at": None,
                        },
                        "",
                        [term],
                        source,
                        url,
                        log["scope"],
                    )
                    if hit:
                        hits.append(hit)
                        log["matches"] += 1
                    break
        log["status"] = (
            "partial_unrecognized_targets"
            if log.get("unrecognized_target_rows")
            else "ok"
        )
    except (ValueError, TypeError, AttributeError) as exc:
        log["status"] = (
            str(exc) if type(exc) is ValueError else "query_layout_unrecognized"
        )
    return log


def sample(terms, reader=None):
    reader = reader or PublicReader()
    started = utc()
    hits = []
    queries = [column_query(reader, column, terms, hits) for column in COLUMNS]
    for source in ("中国政府采购网·站内检索", "全国公共资源交易平台"):
        # One public form query per host in this pilot. Multiple title/body terms apply to the lists.
        queries.append(
            onsite_query(reader, source, terms[0], datetime.now(SHANGHAI).date(), hits)
        )
    unique = {}
    for hit in hits:
        if hit["url"] not in unique or hit["verified_detail"]:
            unique[hit["url"]] = hit
    return {
        "schema": "r10.public-source-sample.v1",
        "started_at_utc": started,
        "finished_at_utc": utc(),
        "terms": terms,
        "limits": {
            "request_budget_including_robots": MAX_REQUESTS,
            "bytes_per_response": MAX_BYTES,
            "wall_time_budget_seconds": MAX_SECONDS,
            "recent_list_pages_per_column": 1,
            "shenzhen_body_budget": 20,
            "other_column_detail_budget_each": 4,
            "onsite_form_queries_per_origin": 1,
        },
        "method": "两个全国招标栏目逐标题筛选，当日全国站内检索各请求一次。西藏与河北栏目经公开研究选定；深圳栏目经人工对照后选定，按列表原顺序检索近期公告正文。程序输入仅含栏目和关键词，无详情种子。各栏目为便利样本，名单分母与各站点检索结果分别记录；未知截止时间留空，附件与后续变更未核查。主题命中须另行核实采购范围、项目阶段与时效。",
        "evidence": "source_title 为详情页可见标题或发布元数据与列表标题逐字折叠空白核对。source_text 为分行排列的有限原文摘录，可含标的、时间和收件时段。deadline 为明确提交截止时间（含明确的最后收件时段）。",
        "queries": queries,
        "requests": reader.requests,
        "hits": list(unique.values()),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--term",
        action="append",
        help="repeat for OR matching; first term is used in site search",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=ROOT / "docs/r10/acceptance/public-source-sample.json",
    )
    args = parser.parse_args()
    terms = list(
        dict.fromkeys(t.strip() for t in (args.term or DEFAULT_TERMS) if t.strip())
    )
    if not terms or len(terms) > 12 or max(map(len, terms)) > 60:
        parser.error("use 1–12 non-empty terms of up to 60 characters")
    receipt = sample(terms)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        "w", encoding="utf-8", dir=args.output.parent, delete=False
    ) as f:
        json.dump(receipt, f, ensure_ascii=False, indent=2)
        f.write("\n")
    os.replace(f.name, args.output)
    print(
        f"{args.output}: {len(receipt['requests'])} HTTP requests, {len(receipt['hits'])} unique topic matches"
    )


if __name__ == "__main__":
    main()

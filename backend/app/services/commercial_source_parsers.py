"""Pure, bounded static-page adapters; never performs HTTP or executes scripts.

These templates are deliberately narrow. A recognised site URL is not proof that
its current layout or access policy is supported. Unknown/dynamic layouts fail
closed and must be reviewed before changing a template.
"""
from dataclasses import dataclass, field
from html.parser import HTMLParser
import re
from urllib.parse import urljoin, urlsplit
from urllib.robotparser import RobotFileParser


SITE_PROFILES = {
    'ccgp': {
        'hosts': {'www.ccgp.gov.cn', 'ccgp.gov.cn'}, 'kind': 'procurement',
        'body': {'.vF_detail_content'},
        'list': {'.vF_detail_main_list', '.vF_detail_main_content', '.c_list_bid'},
        'detail_path': r'/cggg/[^?#]+/t\d{8}_\d+\.htm$',
    },
    'ggzy': {
        'hosts': {'www.ggzy.gov.cn', 'ggzy.gov.cn'}, 'kind': 'procurement',
        'body': {'.detail_content', '.detail-content', '#content'},
        'list': {'.deal-list', '.dealList', '.list-content'},
        'detail_path': r'/information/deal/html/[^?#]+\.html$',
    },
    'gov_policy': {
        'hosts': {'www.gov.cn', 'gov.cn'}, 'kind': 'policy',
        'body': {'#UCAP-CONTENT', '.pages_content'},
        'list': {'.list', '.news_box', '.zc_list', '.policy_list'},
        'detail_path': r'/zhengce/[^?#]*content_\d+\.htm$',
    },
}
# These columns identify notice links by a narrowly scoped, origin-specific path.
# Page chrome often includes news and navigation that share the same generic list class.
SITE_PROFILES.update({
    "hebut": {"hosts": {"zbcg.hebut.edu.cn"}, "kind": "procurement", "body": {".art"}, "list": set(),
              "detail_path": r"^/cggg/[a-f0-9]{32}\.htm$", "path_list": True},
    "tibet_nr": {"hosts": {"zrzyt.xizang.gov.cn"}, "kind": "procurement", "body": {".TRS_UEDITOR"}, "list": set(),
                 "detail_path": r"^/gk/gsgg/\d{6}/t\d{8}_\d+\.html$", "path_list": True},
    "shenzhen_hsa": {"hosts": {"hsa.sz.gov.cn"}, "kind": "procurement", "body": {".table-responsive"}, "list": set(),
                     "detail_path": r"^/xwzx/zfcg/content/post_\d+\.html$", "path_list": True},
})
def static_parser_version(parser):
    return f"commercial-{parser}-static-v{2 if parser in ('shenzhen_hsa', 'ccgp') else 1}"


PAGERS = {'.pagination', '.pager', '.page', '.pages', '.pageNav', '.pagenav', '.vF_detail_page'}
VOID = {'area', 'base', 'br', 'col', 'embed', 'hr', 'img', 'input', 'link', 'meta', 'param', 'source', 'track', 'wbr'}
IGNORED = {'script', 'style', 'nav', 'header', 'footer', 'noscript', 'template'}
BLOCK = {'p', 'div', 'li', 'br', 'h1', 'h2', 'h3', 'h4', 'tr', 'section'}


@dataclass
class Node:
    tag: str
    attrs: dict = field(default_factory=dict)
    children: list = field(default_factory=list)

    def matches(self, selectors):
        return ('#' + self.attrs.get('id', '')) in selectors or any('.' + name in selectors for name in self.attrs.get('class', '').split())

    def walk(self):
        yield self
        for child in self.children:
            if isinstance(child, Node):
                yield from child.walk()

    def text(self, *, omit_links=False):
        if self.tag in IGNORED or self.attrs.get('aria-hidden') == 'true' or 'hidden' in self.attrs:
            return ''
        if omit_links and self.tag == 'a':
            return ''
        value = ''.join(child if isinstance(child, str) else child.text(omit_links=omit_links) for child in self.children)
        # Table labels remain separated from values; do not invent a field/quote.
        if self.tag in {'td', 'th'}:
            return value.strip() + '\t'
        return '\n' + value + '\n' if self.tag in BLOCK else value


class Tree(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.root = Node('root')
        self.stack = [self.root]
        self.count = 0

    def handle_starttag(self, tag, attrs):
        self.count += 1
        if self.count > 20000 or len(self.stack) > 100:
            raise ValueError('site_markup_complexity_exceeded')
        node = Node(tag, dict(attrs))
        self.stack[-1].children.append(node)
        if tag not in VOID:
            self.stack.append(node)

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag not in VOID:
            self.handle_endtag(tag)

    def handle_endtag(self, tag):
        for i in range(len(self.stack) - 1, 0, -1):
            if self.stack[i].tag == tag:
                self.stack = self.stack[:i]
                break

    def handle_data(self, value):
        self.stack[-1].children.append(value)


def _normal(value):
    return '\n'.join(re.sub(r'[ \t\r\f\v]+', ' ', line).strip() for line in value.splitlines() if line.strip())


def _url(href, base, profile):
    url = urljoin(base, href)
    parts = urlsplit(url)
    if parts.scheme not in {'http', 'https'} or parts.hostname not in profile['hosts'] or parts.username or parts.password:
        raise ValueError('site_link_outside_template')
    return url


def _ccgp_page(nodes, url, static_next):
    """Read only the four literal parameters of the official tender directory."""
    parts = urlsplit(url)
    path = re.fullmatch(r"/cggg/(?:zygg|dfgg)/gkzb/(?:index(?:_([1-9]\d{0,3}))?\.htm)?", parts.path)
    if not path or parts.query or parts.fragment:
        return static_next
    calls = [
        child.strip() for node in nodes if node.tag == "script" and not node.attrs.get("src")
        for child in node.children if isinstance(child, str) and re.match(r"\s*Pager\s*\(", child)
    ]
    if not calls:
        return static_next
    if len(calls) != 1:
        raise ValueError("site_pagination_ambiguous")
    matched = re.fullmatch(
        r"""Pager\s*\(\s*\{\s*size\s*:\s*([1-9]\d{0,3})\s*,\s*current\s*:\s*(0|[1-9]\d{0,3})"""
        r"""\s*,\s*prefix\s*:\s*(['"])index\3\s*,\s*suffix\s*:\s*(['"])htm\4\s*\}\s*\)\s*;?""",
        calls[0],
    )
    if not matched:
        raise ValueError("site_javascript_pagination_unsupported")
    count, current = int(matched[1]), int(matched[2])
    if current >= count or current != int(path[1] or 0):
        raise ValueError("site_pagination_ambiguous")
    # Do not execute JavaScript, evaluate URLs from parameters, or prefetch other columns.
    following = urljoin(url, f"index_{current + 1}.htm") if current + 1 < count else None
    if static_next and static_next != following:
        raise ValueError("site_pagination_ambiguous")
    return following


def _next_page(root, url, profile):
    candidates = []
    for node in root.walk():
        in_pager = node.matches(PAGERS)
        for link in (node.walk() if in_pager else [node]):
            if link.tag != 'a':
                continue
            label = re.sub(r'\s+', '', link.text()).lower()
            is_next = 'next' in link.attrs.get('rel', '').split() or (in_pager and label in {'下一页', '下页', 'next', '>', '»'})
            if not is_next or link.attrs.get('aria-disabled') == 'true' or 'disabled' in link.attrs.get('class', '').split():
                continue
            href = link.attrs.get('href') or ''
            if not href or href.startswith(('#', 'javascript:')):
                raise ValueError('site_javascript_pagination_unsupported')
            candidates.append(_url(href, url, profile))
    candidates = list(dict.fromkeys(candidates))
    if len(candidates) > 1:
        raise ValueError('site_pagination_ambiguous')
    return candidates[0] if candidates else None


PORTAL_USER_AGENT = "AntiFOMO-Intelligence/1.0"
ROBOTS_MAX_BYTES = 512 * 1024
GGZY_RECORD = re.compile(
    r"/information/deal/html/([ab])/(\d{6})/(\d{4})/(\d{8})/([0-9a-f]{32,40})\.html"
)


def portal_tls_context():
    import certifi
    import ssl

    context = ssl.create_default_context(cafile=certifi.where())
    context.set_ecdh_curve("prime256v1")
    return context


def portal_robots_policy(status, raw):
    if status in (404, 410):
        return None
    if (
        status != 200
        or len(raw) > ROBOTS_MAX_BYTES
        or re.match(rb"\s*(?:<!doctype\s+html|<html\b)", raw[:256], re.I)
    ):
        raise ValueError("robots_unavailable")
    policy = RobotFileParser()
    policy.parse(raw.decode("utf-8-sig", errors="replace").splitlines())
    return policy


def decode_portal_html(raw, mime, charset):
    if mime not in {"text/html", "application/xhtml+xml", "text/plain"}:
        raise ValueError("not_html")
    if mime == "text/plain" and not re.match(
        rb"\s*(?:<!doctype\s+html|<html\b)", raw[:256], re.I
    ):
        raise ValueError("not_html")
    meta = re.search(rb"""<meta[^>]+charset=["' ]*([\w-]+)""", raw[:8192], re.I)
    try:
        return raw.decode(
            meta[1].decode("ascii") if meta else charset or "utf-8", errors="replace"
        )
    except LookupError:
        raise ValueError("unsupported_charset") from None


def _ggzy_wrapper_target(nodes, url, record):
    """Read the literal reference in the selected tab, without evaluating any JavaScript."""
    section = record[3]
    panes = [
        n
        for n in nodes
        if n.tag == "div"
        and n.matches({".fully_toggle_cont"})
        and n.attrs.get("id") == "div_" + section
    ]
    if len(panes) != 1:
        return None
    pane = panes[0]
    outlets = [
        n
        for n in pane.walk()
        if n.matches({".detailShow"}) and n.attrs.get("id") == "show" + section
    ]
    links = [
        link
        for listing in pane.children
        if isinstance(listing, Node)
        and listing.tag == "ul"
        and listing.matches({".fully_list"})
        for li in listing.children
        if isinstance(li, Node) and li.tag == "li" and li.matches({".li_hover"})
        for link in li.children
        if isinstance(link, Node) and link.tag == "a"
    ]
    if len(outlets) != 1 or outlets[0].text().strip() or len(links) != 1:
        raise ValueError("site_detail_target_unverified")
    href = links[0].attrs.get("onclick", "")
    call = re.fullmatch(
        r"""\s*showDetail\(\s*this\s*,\s*'([0-9]{4})'\s*,\s*'([^']+)'\s*\)\s*;?\s*""",
        href,
    )
    if not call or links[0].attrs.get("href") != "javascript:;" or call[1] != section:
        raise ValueError("site_detail_target_unverified")
    target = call[2]
    linked_record = GGZY_RECORD.fullmatch(target)
    declarations = [
        m[1]
        for n in nodes
        if n.tag == "script"
        for t in n.children
        if isinstance(t, str)
        for m in re.finditer(r"""\bvar\s+firstLastUrl\s*=\s*'([^']+)'\s*;""", t)
    ]
    if (
        not linked_record
        or linked_record[1] != "b"
        or linked_record.groups()[1:] != record.groups()[1:]
        or declarations != [target]
    ):
        raise ValueError("site_detail_target_unverified")
    return _url(target, url, SITE_PROFILES["ggzy"])


def _gov_policy_home(nodes, url, profile):
    """Use the official latest-policy section, excluding interpretations, infographics and news."""
    sections = []
    for holder in nodes:
        children = [child for child in holder.children if isinstance(child, Node)]
        for heading, section in zip(children, children[1:]):
            if not heading.matches({".title"}) or not section.matches({".item03"}):
                continue
            if any(a.tag == "a" and _normal(a.text()) == "最新政策"
                   and urljoin(url, a.attrs.get("href", "")) == urljoin(url, "./zuixin/")
                   for a in heading.walk()):
                sections.append(section)
    if not sections:
        if (any(node.matches({".zc_list", ".policy_list"}) for node in nodes)
                and not any(node.matches({".wrapper", ".item03"}) for node in nodes)):
            return None  # Preserve the separately scoped older explicit policy-list template.
        raise ValueError("site_layout_changed")
    if len(sections) != 1:
        raise ValueError("site_layout_changed")
    links = []
    for box in sections[0].children:
        if not isinstance(box, Node) or not box.matches({".list"}):
            continue
        for entry in box.walk():
            if entry.tag != "li":
                continue
            for link in entry.children:
                if not isinstance(link, Node) or link.tag != "a" or not _normal(link.text()):
                    continue
                target = urljoin(url, link.attrs.get("href", ""))
                parts = urlsplit(target)
                if (re.fullmatch(r"/zhengce/(?:content/)?[0-9]{6}/content_[0-9]+\.htm", parts.path)
                        and not parts.query and not parts.fragment):
                    origin = urlsplit(url)
                    if (parts.scheme, parts.netloc) != (origin.scheme, origin.netloc):
                        continue
                    links.append(_url(target, url, profile))
    if not links:
        raise ValueError("site_listing_empty_or_navigation")
    return {"document": None, "links": list(dict.fromkeys(links)), "next": None}


def parse_site_page(body, url, parser_key, *, expected="entry"):
    """Return either a document or an explicit list; never capture navigation."""
    profile = SITE_PROFILES[parser_key]
    _url(url, url, profile)
    tree = Tree()
    tree.feed(body)
    nodes = list(tree.root.walk())
    dynamic = any(node.tag == "iframe" for node in nodes) or bool(
        re.search(r"\{\{\s*(?:item|page|showMore|advanced)", body)
    )
    if parser_key == "gov_policy" and expected != "detail":
        path = urlsplit(url).path.rstrip("/")
        if path == "/zhengce":
            homepage = _gov_policy_home(nodes, url, profile)
            if homepage:
                return homepage
        if path == "/zhengce/zhengcewenjianku" and any(
            n.tag == "script" and any(isinstance(v, str) and "sousuo.www.gov.cn/zcwjk/" in v for v in n.children)
            for n in nodes
        ):
            raise ValueError("site_dynamic_content_unsupported")
        if path == "/zhengce/zuixin" and any(n.attrs.get("id") == "list-1-ajax-id"
                                               and not any(c.tag == "a" for c in n.walk()) for n in nodes):
            raise ValueError("site_dynamic_content_unsupported")
    next_url = _next_page(tree.root, url, profile)
    candidates = [node for node in nodes if node.matches(profile["body"])]
    record = GGZY_RECORD.fullmatch(urlsplit(url).path) if parser_key == "ggzy" else None
    article_title = None
    challenge_form = record and any(
        n.tag == "form"
        or any(
            "captcha" in (n.attrs.get(k) or "").lower() for k in ("id", "class", "name")
        )
        for n in nodes
    )
    if (
        record
        and record[1] == "a"
        and expected != "listing"
        and any(n.matches({".fully_toggle_cont"}) for n in nodes)
    ):
        if dynamic or next_url or challenge_form:
            raise ValueError("site_dynamic_content_unsupported")
        target = _ggzy_wrapper_target(nodes, url, record)
        if not target:
            raise ValueError("site_detail_target_unverified")
        return {"document": None, "detail_target": target, "links": [], "next": None}
    if record and record[1] == "b":
        shells = [n for n in nodes if n.tag == "div" and n.matches({".detail"})]
        headings = [
            n
            for sh in shells
            for n in sh.children
            if isinstance(n, Node) and n.tag == "h4" and n.matches({".h4_o"})
        ]
        candidates = [
            n
            for sh in shells
            for holder in sh.children
            if isinstance(holder, Node) and holder.attrs.get("id") == "mycontent"
            for n in holder.children
            if isinstance(n, Node) and n.tag == "div" and n.matches({".detail_content"})
        ]
        if (
            len(shells) != 1
            or len(headings) != 1
            or len(candidates) != 1
            or dynamic
            or challenge_form
        ):
            raise ValueError(
                "site_dynamic_content_unsupported"
                if dynamic or challenge_form
                else "site_body_selector_missing"
            )
        article_title = _normal(headings[0].text())
        if not article_title:
            raise ValueError("site_body_selector_missing")
    if profile.get("path_list"):
        if not re.fullmatch(profile["detail_path"], urlsplit(url).path):
            candidates = []
        elif len(candidates) != 1:
            raise ValueError("site_body_selector_missing")
    if candidates and expected != 'listing':
        # Prefer the narrowest matching container, avoiding duplicated nested text.
        container = candidates[-1]
        text = _normal(container.text())
        substantive = re.sub(r'\s+', '', container.text(omit_links=True))
        if len(substantive) < 40:
            raise ValueError('site_dynamic_content_unsupported' if dynamic else 'site_body_missing_or_navigation')
        if next_url:
            raise ValueError('site_detail_pagination_unsupported')
        title = article_title or next((_normal(node.text()) for node in nodes if node.tag == 'title'), '') or text[:80]
        attachment_sections = [container]
        if parser_key == "shenzhen_hsa":
            # This portal renders related files next to the article. Only the adjacent
            # labelled section belongs to this notice; sidebars also contain downloads.
            for parent in nodes:
                children = [child for child in parent.children if isinstance(child, Node)]
                for article, sibling in zip(children, children[1:]):
                    if article is container and sibling.matches({".article_pdf"}) and any(
                        isinstance(h, Node) and h.tag == "h3" and h.text().strip() == "相关附件"
                        for h in sibling.children
                    ):
                        attachment_sections.append(sibling)
        links = {}
        for section in attachment_sections:
            for node in section.walk():
                href = node.attrs.get("href", "") if node.tag == "a" else ""
                if re.search(r"\.(?:pdf|docx?|xlsx?|csv|txt|zip)(?:\?|$)", href, re.I):
                    joined = urljoin(url, href)
                    if urlsplit(joined).scheme in {"http", "https"}:
                        links[joined] = {"url": joined, "state": "not_fetched", "sha256": None, "revision_id": None}
        attachments = list(links.values())
        version = "commercial-ggzy-article-v2" if article_title else static_parser_version(parser_key)
        return {'document': {'title': title, 'body': text, 'raw': body, 'url': url, 'attachments': attachments,
                             'parser_version': version}, 'links': [], 'next': None}
    if expected == 'detail':
        raise ValueError('site_dynamic_content_unsupported' if dynamic else 'site_body_selector_missing')
    lists = [node for node in nodes if node.matches(profile['list'])]
    if profile.get("path_list"):
        lists = [tree.root]
    if parser_key == 'ggzy':
        # Same transaction/award section boundary used by the legacy pure regex;
        # no legacy network transport, search fallback or insecure TLS is reused.
        for parent in nodes:
            children = [node for node in parent.children if isinstance(node, Node)]
            for previous, node in zip(children, children[1:]):
                if previous.tag == 'h4' and any(label in previous.text() for label in ('交易公告', '成交公示')) and node.tag == 'ul':
                    lists.append(node)
    links = []
    for block in lists:
        for node in block.walk():
            if node.tag != 'a' or len(_normal(node.text())) < 8:
                continue
            href = node.attrs.get('href', '')
            target = urljoin(url, href)
            if re.search(profile['detail_path'], urlsplit(target).path):
                links.append(_url(href, url, profile))
    links = list(dict.fromkeys(links))
    if not links:
        raise ValueError('site_dynamic_content_unsupported' if dynamic else 'site_listing_empty_or_navigation' if lists else 'site_layout_changed')
    if parser_key == 'ccgp':
        next_url = _ccgp_page(nodes, url, next_url)
    return {'document': None, 'links': links, 'next': next_url}

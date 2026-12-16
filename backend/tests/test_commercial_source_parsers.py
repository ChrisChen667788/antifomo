"""Explicitly synthetic site-layout contracts, not captured official notices."""
from uuid import UUID
import pytest
from fastapi import HTTPException
from app.schemas.commercial_intelligence import SourceCreate, FetchRequest
from app.services import commercial_intelligence as service
from app.services.commercial_source_parsers import parse_site_page
from test_commercial_intelligence import ctx  # noqa: F401

PROFILES = [
    ('ccgp', 'https://www.ccgp.gov.cn/cggg/', 'procurement', 'vF_detail_main_list', 'vF_detail_content', '/cggg/zygg/gkzb/202610/t20261030_123456.htm'),
    ('ggzy', 'https://www.ggzy.gov.cn/', 'procurement', 'deal-list', 'detail_content', '/information/deal/html/a/123.html'),
    ('gov_policy', 'https://www.gov.cn/zhengce/', 'policy', 'zc_list', 'pages_content', '/zhengce/content_123456.htm'),
]


def fixture(profile):
    key, entry, kind, list_class, body_class, detail = profile
    detail_url = service.parse.urljoin(entry, detail)
    listing = f'<html><div class="{list_class}"><a href="{detail}">合成采购或政策正式标题</a></div><div class="pagination"><a href="?page=2">下一页</a></div></html>'
    listing2 = f'<div class="{list_class}"><a href="{detail}?revision=2">合成第二页采购政策标题</a></div>'
    body = f'<title>明确合成的静态适配案例</title><div class="{body_class}"><p>采购人：合成客户</p><p>项目编号：SYN-001</p><p>项目内容：企业知识服务与数字化平台建设。本样本为开发者构造的静态DOM，不代表真实官网抓取成功或真实招标。</p><p><a href="/synthetic.pdf">附件原文</a></p></div>'
    return key, entry, kind, detail_url, listing, listing2, body


@pytest.mark.parametrize('profile', PROFILES, ids=lambda p: p[0])
def test_site_detail_and_exact_pagination(profile):
    key, entry, _, detail, listing, listing2, body = fixture(profile)
    parsed = parse_site_page(body, detail, key, expected='detail')
    assert '合成客户' in parsed['document']['body']
    assert parsed['document']['attachments'][0]['state'] == 'not_fetched'
    page = parse_site_page(listing, entry, key)
    assert page['links'] == [detail] and page['next'].endswith('?page=2')
    assert parse_site_page(listing2, entry + '?page=2', key, expected='listing')['next'] is None


@pytest.mark.parametrize('profile', PROFILES, ids=lambda p: p[0])
@pytest.mark.parametrize('failure', ['empty_navigation', 'changed_layout', 'dynamic', 'off_domain_pagination'])
def test_site_rejects_uncertain_layout(profile, failure):
    key, entry, _, _, listing, _, _ = fixture(profile)
    content = {
        'empty_navigation': f'<div class="{profile[3]}"><a href="/">首页</a></div>',
        'changed_layout': '<div class="new-unknown-selector">这是一个改版之后的未知页面，不能视为已采集正文。</div>',
        'dynamic': '<div>{{ item.title }}</div><iframe src="/challenge"></iframe>',
        'off_domain_pagination': listing.replace('?page=2', 'https://attacker.example/page'),
    }[failure]
    with pytest.raises(ValueError): parse_site_page(content, entry, key)


@pytest.mark.parametrize('profile', PROFILES, ids=lambda p: p[0])
@pytest.mark.parametrize('http_status', [200, 403])
def test_site_pipeline_uses_bounded_existing_transport(ctx, profile, http_status):
    key, entry, kind, detail, listing, listing2, body = fixture(profile)
    domain = service.parse.urlsplit(entry).hostname
    with ctx['factory']() as db:
        src = service.create_source(db, ctx['owner'], SourceCreate(space_id=ctx['space'], idempotency_key=key, name='合成模板', kind=kind, entry_url=entry, parser_key=key, approved_domains=[domain], authorization_ref='offline synthetic fixture', status='active', max_pages=2, max_items=2))
        run = service.queue_fetch(db, ctx['owner'], UUID(src['id']), FetchRequest(idempotency_key='run'))
    visited = []
    def transport(url, config, remaining):
        visited.append(url)
        if http_status == 403: return {'error': 'source_http_403', 'status': 403}
        text = listing if url == entry else listing2 if url == entry + '?page=2' else body
        return {'url': url, 'body': text, 'bytes': len(text.encode()), 'status': 200}
    if http_status == 403:
        with pytest.raises(service.runtime.RuntimeFailure, match='source_http_403'):
            service.execute_source_run(ctx['factory'], run_id=UUID(run['id']), worker_id='fixture', transport=transport)
    else:
        service.execute_source_run(ctx['factory'], run_id=UUID(run['id']), worker_id='fixture', transport=transport)
    with ctx['factory']() as db:
        signals = service.list_signals(db, ctx['owner'], ctx['space'])
        health = service.source_health(db, ctx['owner'], UUID(src['id']))
    if http_status == 403:
        assert not signals and health['error_code'] == 'source_http_403'
    else:
        assert signals and len(visited) == 4
        assert all('合成' in s['title'] for s in signals)
        revision = 2 if key in ("ccgp", "shenzhen_hsa") else 1
        assert all(s['parser_version'] == f'commercial-{key}-static-v{revision}+{service.PARSER_VERSION}' for s in signals)


def test_site_template_cannot_be_assigned_to_an_arbitrary_host(ctx):
    with ctx['factory']() as db, pytest.raises(HTTPException) as exc:
        service.create_source(db, ctx['owner'], SourceCreate(space_id=ctx['space'], idempotency_key='mismatch', name='Invalid', entry_url='https://fixture.example', parser_key='ccgp', kind='procurement', approved_domains=['fixture.example'], authorization_ref='synthetic'))
    assert exc.value.status_code == 422


def ggzy_static_fixture():
    from pathlib import Path

    folder = Path(__file__).parent / "fixtures/commercial_procurement"
    shell = (
        "https://www.ggzy.gov.cn/information/deal/html/a/620000/0201/20261014/"
        + "a" * 32
        + ".html"
    )
    return (
        shell,
        shell.replace("/html/a/", "/html/b/"),
        (folder / "ggzy-record-shell.html").read_text(),
        (folder / "ggzy-record-article.html").read_text(),
    )


def test_ggzy_single_static_continuation_and_article_evidence():
    shell_url, article_url, shell, body = ggzy_static_fixture()
    wrapper = parse_site_page(shell, shell_url, "ggzy", expected="detail")
    assert wrapper["document"] is None and wrapper["detail_target"] == article_url
    doc = parse_site_page(body, article_url, "ggzy", expected="detail")["document"]
    assert doc["title"] == "合成城市数据项目公告" and doc["url"] == article_url
    assert "TEST-DIGITAL-001" in doc["body"] and "合成采购单位" in doc["body"]
    assert "原文链接地址" not in doc["body"] and "EXAMPLE-SHELL" not in doc["body"]


@pytest.mark.parametrize(
    "change",
    [
        lambda h: h.replace("showDetail(this,", "runSomething(this,"),
        lambda h: h.replace("firstLastUrl", "missingUrl"),
        lambda h: h.replace("a" * 32, "b" * 32),
        lambda h: h.replace(
            "/information/deal/html/b/",
            "https://elsewhere.example/information/deal/html/b/",
        ),
        lambda h: h.replace("div_0201", "div_0202"),
        lambda h: h.replace("li_hover", "unknown"),
        lambda h: h.replace("</body>", '<iframe src="/challenge"></iframe></body>'),
        lambda h: h.replace("</body>", '<form id="captcha">验证码</form></body>'),
    ],
)
def test_ggzy_shell_never_infers_or_executes_an_unknown_target(change):
    url, _, shell, _ = ggzy_static_fixture()
    with pytest.raises(ValueError):
        parse_site_page(change(shell), url, "ggzy", expected="detail")


def test_ggzy_registered_fetch_counts_both_resources_and_rechecks_child_robots(
    ctx, monkeypatch
):
    from email.message import Message
    from io import BytesIO

    shell_url, article_url, shell, article = ggzy_static_fixture()
    config = dict(
        space_id=ctx["space"],
        kind="procurement",
        entry_url=shell_url,
        parser_key="ggzy",
        approved_domains=["www.ggzy.gov.cn"],
        authorization_ref="offline fixture",
        status="active",
        max_pages=1,
        max_items=1,
    )
    robots_url = "https://www.ggzy.gov.cn/robots.txt"
    visited = []
    policy = "User-agent: *\nDisallow: /information/deal/html/b/"

    class Response(BytesIO):
        status = 200

        def __init__(self, url, raw):
            super().__init__(raw.encode())
            self.url = url
            self.headers = Message()
            self.headers["Content-Type"] = "text/plain;charset=UTF-8"

        def geturl(self):
            return self.url

    class Opener:
        def open(self, req, timeout):
            assert req.get_header("User-agent") == "AntiFOMO-Intelligence/1.0"
            visited.append(req.full_url)
            return Response(
                req.full_url,
                {robots_url: policy, shell_url: shell, article_url: article}[
                    req.full_url
                ],
            )

    monkeypatch.setattr(service.request, "build_opener", lambda *a: Opener())
    monkeypatch.setattr(service, "validate_public_http_url", lambda url: None)
    for allowed in (False, True):
        if allowed:
            policy = "User-agent: *\nAllow: /"
        visited.clear()
        with ctx["factory"]() as db:
            source = service.create_source(
                db,
                ctx["owner"],
                SourceCreate(
                    **config,
                    name="合成" + str(allowed),
                    idempotency_key="src" + str(allowed),
                ),
            )
            run = service.queue_fetch(
                db,
                ctx["owner"],
                UUID(source["id"]),
                FetchRequest(idempotency_key="probe"),
            )
        if not allowed:
            with pytest.raises(service.runtime.RuntimeFailure, match="robots_disallow"):
                service.execute_source_run(
                    ctx["factory"], run_id=UUID(run["id"]), worker_id="offline"
                )
            assert visited == [robots_url, shell_url]
            continue
        service.execute_source_run(
            ctx["factory"], run_id=UUID(run["id"]), worker_id="offline"
        )
        assert visited == [robots_url, shell_url, article_url]
        with ctx["factory"]() as db:
            signals = service.list_signals(db, ctx["owner"], ctx["space"])
        assert (
            len(signals) == 1
            and signals[0]["url"] == article_url
            and signals[0]["title"] == "合成城市数据项目公告"
        )
        assert signals[0]["facts"]["project_number"]["value"] == "TEST-DIGITAL-001"


def test_ggzy_listing_and_shell_must_both_fit_page_budget(ctx):
    shell_url, article_url, shell, _ = ggzy_static_fixture()
    entry = "https://www.ggzy.gov.cn/index.html"
    listing = f'<ul class="deal-list"><li><a href="{shell_url}">合成城市数据项目完整采购公告</a></li></ul>'
    with ctx["factory"]() as db:
        src = service.create_source(
            db,
            ctx["owner"],
            SourceCreate(
                name="合成目录",
                kind="procurement",
                entry_url=entry,
                parser_key="ggzy",
                space_id=ctx["space"],
                idempotency_key="bounded",
                approved_domains=["www.ggzy.gov.cn"],
                authorization_ref="synthetic",
                status="active",
                max_pages=1,
                max_items=1,
            ),
        )
        run = service.queue_fetch(
            db, ctx["owner"], UUID(src["id"]), FetchRequest(idempotency_key="bounded")
        )
    visited = []

    def transport(url, config, remaining):
        visited.append(url)
        body = {entry: listing, shell_url: shell}[url]
        return {"url": url, "body": body, "bytes": len(body.encode()), "status": 200}

    with pytest.raises(
        service.runtime.RuntimeFailure, match="source_page_budget_exceeded"
    ):
        service.execute_source_run(
            ctx["factory"],
            run_id=UUID(run["id"]),
            worker_id="offline",
            transport=transport,
        )
    assert visited == [entry, shell_url] and article_url not in visited


def test_public_probe_checks_linked_robots_and_total_bytes(monkeypatch):
    from pathlib import Path
    import httpx

    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2] / "scripts"))
    import r5_public_page_check as probe

    shell_url, article_url, shell, article = ggzy_static_fixture()
    policy = "User-agent: *\nDisallow: /information/deal/html/b/"
    requested = []

    def handle(req):
        url = str(req.url)
        requested.append(url)
        body = {
            "https://www.ggzy.gov.cn/robots.txt": policy,
            shell_url: shell,
            article_url: article,
        }[url]
        return httpx.Response(
            200,
            content=body.encode(),
            headers={"Content-Type": "text/plain;charset=UTF-8"},
        )

    with httpx.Client(transport=httpx.MockTransport(handle)) as client:
        blocked = probe.check(client, "ggzy", shell_url)
        assert blocked["outcome"] == "robots_disallow" and article_url not in requested
        policy = "User-agent: *\nAllow: /"
        monkeypatch.setattr(probe, "MAX_BYTES", len(shell.encode()) + 10)
        over = probe.check(client, "ggzy", shell_url)
        assert over["outcome"] == "page_over_limit" and not over["parsed"]


def test_ggzy_static_article_rejects_challenge():
    _, url, _, article = ggzy_static_fixture()
    with pytest.raises(ValueError, match="site_dynamic_content_unsupported"):
        parse_site_page(
            article.replace("</body>", '<form id="captcha">验证码</form></body>'),
            url,
            "ggzy",
            expected="detail",
        )

"""Exercise local review requests over ephemeral HTTP without touching any external service."""

import json
import sys
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from http.client import HTTPConnection
from threading import Barrier, Event, Thread
from types import SimpleNamespace

import pytest
import review_hub as hub

KEYS = (
    "handoff",
    "contacts",
    "silence",
    "forecast",
    "quote",
    "commerce",
    "partner",
    "retention",
    "kickoff",
    "service",
    "capacity",
    "procurement",
    "qualification",
    "funnel",
    "clauses",
    "amendment",
    "seals",
    "pipeline",
    "settlement",
    "benefit",
    "historical",
    "ops",
    "guarded",
    "locale",
    "reading",
    "retrieval",
    "context",
    "mentor",
    "training",
    "cohorts",
)
MARKER = "private-fixture-marker"


@contextmanager
def running(tasks):
    with hub.server(tasks, port=0) as service:
        assert service.server_address == ("127.0.0.1", service.server_port)
        thread = Thread(
            target=service.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True
        )
        thread.start()
        try:
            yield service.server_port
        finally:
            service.shutdown()
            thread.join(timeout=5)
            assert not thread.is_alive()
    assert service.socket.fileno() == -1


@pytest.fixture(scope="module")
def live():
    with running(hub.catalogue()) as port:
        yield port


def request(port, path="/review", body=None, *, replace=None, extra=()):
    # Deliberately avoid any proxy-aware clients or arbitrary request URLs.
    conn = HTTPConnection("127.0.0.1", port, timeout=8)
    host = f"127.0.0.1:{port}"
    headers = {"Host": host}
    if body is not None:
        headers.update(
            {
                "Origin": "http://" + host,
                "Content-Type": "application/json",
                "Content-Length": str(len(body)),
            }
        )
    headers.update(replace or {})
    try:
        conn.putrequest("GET" if body is None else "POST", path, skip_host=True)
        for header, value in (*headers.items(), *extra):
            if value is not None:
                conn.putheader(header, value)
        conn.endheaders(body)
        response = conn.getresponse()
        raw = response.read()
        assert int(response.getheader("Content-Length")) == len(raw)
        assert response.getheader("Cache-Control") == "no-store"
        assert response.getheader("X-Content-Type-Options") == "nosniff"
        assert response.getheader("Referrer-Policy") == "no-referrer"
        assert not response.getheader("Set-Cookie")
        assert not response.getheader("Access-Control-Allow-Origin")
        if response.status != 200:
            assert raw == b"{}"
        return response.status, response.headers, raw
    finally:
        conn.close()


@pytest.mark.parametrize(
    "page,kind",
    [
        ("/", "text/html"),
        ("/hub.js", "text/javascript"),
        ("/hub.css", "text/css"),
        ("/desk", "text/html"),
        ("/roadmap", "text/html"),
        ("/catalog", "application/json"),
    ],
)
def test_public_pages_only(live, page, kind):
    status, headers, raw = request(live, page)
    assert status == 200 and raw and headers.get_content_type() == kind
    policy = headers["Content-Security-Policy"]
    assert "default-src 'none'" in policy and "frame-ancestors 'none'" in policy
    if page not in ("/desk", "/roadmap"):
        assert "connect-src 'self'" in policy and "unsafe-inline" not in policy
    else:
        assert "connect-src" not in policy or "connect-src 'none'" in policy


def test_catalog_has_only_public_fields(live):
    catalog = json.loads(request(live, "/catalog")[2])
    assert len(catalog) == len(KEYS)
    assert {job["key"] for job in catalog} == set(KEYS)
    assert {job["group"] for job in catalog} == {
        "销售跟进",
        "售前与商务",
        "交付与服务",
        "财务与经营",
        "商机雷达",
        "投标复核",
        "证据与检索",
        "岗位成长",
        "运营与地区",
    }
    assert all(
        set(job)
        == {"key", "group", "title", "summary", "sample", "options", "exercise"}
        for job in catalog
    )


@pytest.mark.parametrize("key", KEYS)
def test_every_sample_through_http_and_direct_dispatch(live, key):
    catalog = request(live, "/catalog")[2]
    sample = next(x["sample"] for x in json.loads(catalog) if x["key"] == key)
    body = hub.encode({"key": key, "data": sample})
    status, headers, out = request(live, body=body)
    assert status == 200 and headers.get_content_type() == "application/json"
    parsed = json.loads(out)
    assert parsed == json.loads(hub.execute(hub.catalogue(), body))
    assert set(parsed) == {"headline", "columns", "rows", "notes"}
    assert parsed["headline"] and parsed["rows"]
    assert all(len(row) == len(parsed["columns"]) for row in parsed["rows"])
    assert request(live, "/catalog")[2] == catalog
    sample["unexpected"] = MARKER
    assert request(live, body=hub.encode({"key": key, "data": sample}))[0] == 422


@pytest.mark.parametrize(
    "body",
    [
        b"{}",
        b"[]",
        b"not-json",
        b"\xff",
        b'{"key":"contacts","key":"handoff","data":{}}',
        b'{"key":"handoff","data":{"x":1,"x":1}}',
        b'{"key":"handoff","data":{"x":NaN}}',
        b'{"key":"handoff","data":{"x":1e500}}',
        b'{"key":"unknown","data":{}}',
        b'{"key":"handoff","data":[]}',
        b'{"key":"handoff","data":{},"file":"private-fixture-marker"}',
    ],
)
def test_invalid_request_is_opaque(live, body):
    assert request(live, body=body)[0] == 422


@pytest.mark.parametrize(
    "bad",
    [
        {"constructor": "bad"},
        {"prototype": "bad"},
        {"x": [{"__proto__": 0}]},
        {"x": 2**53},
        {"x": [0] * 20001},
        {"x": float("inf")},
    ],
)
def test_resource_limits_precede_handler(bad):
    with pytest.raises(ValueError):
        hub.bounded(bad)


def test_depth_limit():
    nested = {}
    for _ in range(31):
        nested = {"value": nested}
    with pytest.raises(ValueError):
        hub.bounded(nested)


@pytest.mark.parametrize(
    "headers,status",
    [
        ({"Origin": None}, 403),
        ({"Origin": "null"}, 403),
        ({"Origin": "http://127.0.0.1:1"}, 403),
        ({"Host": "127.0.0.1:1"}, 403),
        ({"Content-Type": None}, 415),
        ({"Content-Type": "text/plain"}, 415),
        ({"Transfer-Encoding": "chunked"}, 415),
        ({"Content-Length": None}, 413),
        ({"Content-Length": "0"}, 413),
        ({"Content-Length": "-1"}, 413),
        ({"Content-Length": str(hub.MAX_BYTES + 1)}, 413),
    ],
)
def test_http_contract(live, headers, status):
    assert request(live, body=b"{}", replace=headers)[0] == status


@pytest.mark.parametrize(
    "header,value,status",
    [
        ("Origin", "null", 403),
        ("Host", "127.0.0.1:1", 403),
        ("Content-Length", "2", 413),
        ("Content-Type", "text/plain", 415),
    ],
)
def test_ambiguous_headers_rejected(live, header, value, status):
    body = hub.encode(
        {"key": "contacts", "data": hub.catalogue()["contacts"]["sample"]}
    )
    assert request(live, body=body, extra=[(header, value)])[0] == status


def test_only_explicit_methods_and_paths(live):
    assert request(live, "/catalog", replace={"Origin": "null"})[0] == 403
    assert request(live, "/review")[0] == 404
    assert request(live, "/catalog", b"{}")[0] == 403
    assert request(live, "/unregistered")[0] == 404


def job(fn):
    return {
        "test": {
            "title": "test",
            "group": "group",
            "summary": "summary",
            "sample": {},
            "execute": fn,
            "internal": MARKER,
        }
    }


DATA = hub.encode({"key": "test", "data": {}})
OK = {"headline": "done", "columns": ["ok"], "rows": [["complete"]], "notes": []}


def test_failure_not_reported_or_logged_and_slot_released(capsys):
    calls = []

    def review(data):
        calls.append(data)
        if len(calls) <= 4:
            raise ValueError(MARKER)
        return {**OK, "private": MARKER}

    with running(job(review)) as port:
        assert MARKER.encode() not in request(port, "/catalog")[2]
        for _ in range(4):
            assert request(port, body=DATA)[0] == 422
        status, _, raw = request(port, body=DATA)
        assert status == 200 and json.loads(raw) == OK
    captured = capsys.readouterr()
    assert MARKER not in captured.err + captured.out


@pytest.mark.parametrize(
    "patch",
    [
        {"columns": []},
        {"columns": [1]},
        {"notes": [{}]},
        {"rows": [["a", "b"]]},
        {"rows": [[{}]]},
        {"rows": [[None]] * 2001},
        {"rows": [[float("nan")]]},
        {"headline": "a" * (2 * 1024 * 1024 + 1)},
    ],
    ids=[
        "no-column",
        "bad-label",
        "bad-note",
        "row-width",
        "nested",
        "too-many",
        "not-finite",
        "too-large",
    ],
)
def test_invalid_output_not_returned(patch):
    with pytest.raises(ValueError):
        hub.execute(job(lambda _: {**OK, **patch}), DATA)


def test_busy_refuses_fourth_and_recovers_after_completion():
    barrier = Barrier(4)
    release = Event()

    def slow(_):
        if not release.is_set():
            barrier.wait(timeout=12)
            assert release.wait(timeout=12)
        return OK

    with running(job(slow)) as port, ThreadPoolExecutor(max_workers=3) as pool:
        pending = [pool.submit(request, port, body=DATA) for _ in range(3)]
        try:
            barrier.wait(timeout=12)
            assert request(port, body=DATA)[0] == 503
        finally:
            release.set()
        assert all(future.result(timeout=8)[0] == 200 for future in pending)
        assert request(port, body=DATA)[0] == 200


def test_entrypoint_closes_on_interrupt(monkeypatch, capsys):
    opened = []
    real = hub.server
    env = {}

    def create(tasks, port):
        assert port == 0 and env["DATABASE_URL"] == "sqlite://"
        server = real(tasks, port)

        def interrupt():
            raise KeyboardInterrupt

        server.serve_forever = interrupt
        opened.append(server)
        return server

    monkeypatch.setattr(sys, "argv", ["review_hub"])
    monkeypatch.setattr(hub, "os", SimpleNamespace(environ=env))
    monkeypatch.setattr(hub, "server", create)
    hub.main()
    assert opened[0].socket.fileno() == -1
    assert (
        capsys.readouterr().out.strip() == f"http://127.0.0.1:{opened[0].server_port}/"
    )


@pytest.mark.parametrize("port", ["-1", "80", "65536"])
def test_port_validation_before_binding(monkeypatch, port):
    monkeypatch.setattr(sys, "argv", ["review_hub", "--port", port])
    monkeypatch.setattr(hub, "server", lambda *_: pytest.fail("unexpected bind"))
    with pytest.raises(SystemExit):
        hub.main()


def test_independent_edits_not_shared_between_requests(live):
    def send(hours):
        sample = hub.catalogue()["contacts"]["sample"]
        sample["回看小时"] = hours
        body = hub.encode({"key": "contacts", "data": sample})
        status, _, result = request(
            live, body=body, replace={"Content-Type": "application/json; charset=utf-8"}
        )
        assert status == 200
        return json.loads(result)

    with ThreadPoolExecutor(max_workers=2) as pool:
        short, long = pool.map(send, [1, 48])
    assert short["rows"] != long["rows"]
    assert long == send(48) and short == send(1)


def test_json_boundary_and_nonfinite_result():
    review = job(lambda _: OK)
    max_size = DATA.ljust(hub.MAX_BYTES, b" ")
    assert json.loads(hub.execute(review, max_size)) == OK
    with pytest.raises(ValueError):
        hub.execute(review, max_size + b" ")
    with pytest.raises(ValueError):
        hub.execute(review, b"")


def test_roadmap_links_only_valid_scenarios(live):
    import re

    from progress_board import DOC, parse, render

    status, _, page = request(live, "/roadmap")
    assert status == 200
    links = re.findall('href="/#task-([a-z]+)"', page.decode())
    assert set(links) == set(KEYS)
    assert page.count(b'href="/desk"') == 10
    assert page.count(b"<article ") == 200
    portable = render(parse((DOC / "README.md").read_text()))
    assert 'href="/' not in portable

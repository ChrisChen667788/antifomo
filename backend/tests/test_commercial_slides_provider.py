"""All destinations, TLS sockets, credentials and responses here are synthetic."""

import json
from unittest.mock import Mock

import pytest

from app.services import commercial_slides_provider as provider

REGISTRY = "COMMERCIAL_SLIDES_PROVIDERS"
ENV = "AF_SLIDES_KEY_DEMO"
CREDENTIAL = "testing-only-example"
PROFILE = {
    "id": "demo",
    "label": "演练",
    "model": "MiniMax-M4",
    "base_url": "https://ai.example.org:8443/api/v1/",
}


@pytest.fixture(autouse=True)
def clean(monkeypatch):
    monkeypatch.delenv(ENV, raising=False)
    monkeypatch.delenv(REGISTRY, raising=False)
    monkeypatch.setattr(
        provider.socket, "getaddrinfo", lambda *a, **kw: pytest.fail("unexpected DNS")
    )


def configure(monkeypatch, **values):
    monkeypatch.setenv(REGISTRY, json.dumps([{**PROFILE, **values}]))


def test_profiles_are_metadata_only_and_credential_modes_do_not_mix(monkeypatch):
    assert provider.providers() == []
    configure(monkeypatch, key_env=ENV)
    assert provider.providers() == [
        {"id": "demo", "label": "演练", "model": "MiniMax-M4", "requires_key": False}
    ]
    with pytest.raises(provider.ProviderError, match="^key$"):
        provider.resolve("demo")
    monkeypatch.setenv(ENV, CREDENTIAL)
    p = provider.resolve("demo")
    assert p.path == "/api/v1/chat/completions" and p.port == 8443
    assert CREDENTIAL not in repr(p) and ENV not in repr(p)
    with pytest.raises(provider.ProviderError, match="^key$"):
        provider.resolve("demo", "caller-key")
    configure(monkeypatch)
    assert provider.providers()[0]["requires_key"] is True
    for bad in (None, "", "bad\nAuthorization: other", "a" * 8193):
        with pytest.raises(provider.ProviderError, match="^key$"):
            provider.resolve("demo", bad)
    with pytest.raises(provider.ProviderError, match="^provider$"):
        provider.resolve("arbitrary", CREDENTIAL)


@pytest.mark.parametrize(
    "bad",
    [
        "http://ai.example.org/v1",
        "https://test@ai.example.org",
        "https://ai.example.org/v1?token=test",
        "https://ai.example.org/v1#",
        "https://ai.example.org/../v1",
        "https://localhost:11434/v1",
        "https://ai.example.org:65536/v1",
        "https://127.0.0.1",
        "https://[::ffff:127.0.0.1]",
        "https://198.18.0.1",
        "https://169.254.169.254",
        "https://10.1.1.1",
    ],
)
def test_invalid_destinations(monkeypatch, bad):
    configure(monkeypatch, base_url=bad)
    with pytest.raises(provider.ProviderError, match="^config$"):
        provider.providers()


@pytest.mark.parametrize(
    "data",
    [
        "{",
        "[null]",
        json.dumps([PROFILE, {**PROFILE, "id": "Demo"}]),
        json.dumps([{**PROFILE, "key_env": "UNRELATED_SECRET"}]),
        json.dumps([{**PROFILE, "key": CREDENTIAL}]),
        '[{"id":"demo","id":"other"}]',
    ],
)
def test_invalid_registry_does_not_expose_values(monkeypatch, data):
    monkeypatch.setenv(REGISTRY, data)
    with pytest.raises(provider.ProviderError, match="^config$") as e:
        provider.providers()
    assert CREDENTIAL not in repr(e.value)


def test_dns_answers_validated_before_connect_and_pinned_to_tls(monkeypatch):
    name = "ai.example.org"
    answers = [(2, 1, 6, "", ("8.8.8.8", 443)), (2, 1, 6, "", ("192.168.0.2", 443))]
    monkeypatch.setattr(provider.socket, "getaddrinfo", lambda *a, **kw: answers)
    sock = Mock()
    monkeypatch.setattr(provider.socket, "socket", sock)
    conn = provider._PinnedHTTPS(name, 443, timeout=5)
    conn._context = Mock()
    with pytest.raises(provider.ProviderError, match="^unavailable$"):
        conn.connect()
    sock.assert_not_called()
    answers.pop()
    conn.connect()
    sock.return_value.connect.assert_called_once_with(("8.8.8.8", 443))
    conn._context.wrap_socket.assert_called_once_with(
        sock.return_value, server_hostname=name
    )
    conn.close()


def response(content="visible", stop="stop", **extra):
    return json.dumps(
        {"choices": [{"finish_reason": stop, "message": {"content": content, **extra}}]}
    ).encode()


@pytest.fixture
def transport(monkeypatch):
    configure(monkeypatch)
    connection = Mock()
    connection.return_value.getresponse.return_value.status = 200
    monkeypatch.setattr(provider, "_PinnedHTTPS", connection)
    return connection


def test_transport_redacts_reasoning_and_uses_only_bearer(monkeypatch, transport):
    p = provider.resolve("demo", CREDENTIAL)
    conn = transport.return_value
    conn.getresponse.return_value.read.return_value = response(
        "<think>hidden</think>\n可见内容", reasoning_content="other"
    )
    assert provider.chat(p, "rules", "draft") == "可见内容"
    assert transport.call_args.args == ("ai.example.org", 8443)
    assert transport.call_args.kwargs["context"].check_hostname
    method, path, body, headers = conn.request.call_args.args
    assert (method, path) == ("POST", "/api/v1/chat/completions")
    assert headers["Authorization"] == "Bearer " + CREDENTIAL
    assert CREDENTIAL.encode() not in body
    data = json.loads(body)
    assert data["max_completion_tokens"] == 1600 and data["reasoning_effort"] == "low"
    assert not data["stream"] and "tools" not in data
    configure(monkeypatch, model="custom/model:latest")
    assert (
        provider.chat(
            provider.resolve("demo", CREDENTIAL), "rules", "draft", max_tokens=800
        )
        == "可见内容"
    )
    other = json.loads(conn.request.call_args.args[2])
    assert "reasoning_effort" not in other and other["max_tokens"] == 800


@pytest.mark.parametrize(
    "status,code",
    [
        (302, "unavailable"),
        (401, "auth"),
        (403, "auth"),
        (429, "busy"),
        (503, "busy"),
        (500, "unavailable"),
    ],
)
def test_no_redirect_retry_or_error_body(transport, status, code):
    conn = transport.return_value
    reply = conn.getresponse.return_value
    reply.status = status
    with pytest.raises(provider.ProviderError, match=f"^{code}$"):
        provider.chat(provider.resolve("demo", CREDENTIAL), "", "")
    reply.read.assert_not_called()
    conn.request.assert_called_once()
    conn.close.assert_called_once()


@pytest.mark.parametrize(
    "raw",
    [
        b"invalid",
        b"x" * (provider._MAX_REPLY + 1),
        response("partial", stop="length"),
        response("partial", tool_calls=[{"name": "bad"}]),
        response("partial", function_call={"name": "bad"}),
        response("<think>reasoning only</think>"),
        response("<think>unfinished"),
        response(CREDENTIAL),
        response(r'{"data":"\u0074esting-only-example"}'),
        response(None),
    ],
    ids=[
        "malformed",
        "oversize",
        "incomplete",
        "tools",
        "function",
        "empty",
        "unclosed",
        "echo",
        "escaped",
        "none",
    ],
)
def test_never_echo_invalid_replies(transport, raw):
    transport.return_value.getresponse.return_value.read.return_value = raw
    with pytest.raises(provider.ProviderError, match="^(invalid|incomplete)$") as err:
        provider.chat(provider.resolve("demo", CREDENTIAL), "", "")
    assert CREDENTIAL not in repr(err.value)


def test_timeouts_expose_no_request(transport):
    transport.return_value.request.side_effect = TimeoutError(CREDENTIAL)
    with pytest.raises(provider.ProviderError, match="^timeout$"):
        provider.chat(provider.resolve("demo", CREDENTIAL), "", "")
    transport.return_value.close.assert_called_once()


def test_probe_requires_fresh_structured_result(transport):
    p = provider.resolve("demo", CREDENTIAL)
    conn = transport.return_value
    reply = conn.getresponse.return_value
    reply.read.return_value = response('{"challenge":"static"}')
    with pytest.raises(provider.ProviderError, match="^probe$"):
        provider.probe(p)

    def echo(_limit):
        body = json.loads(conn.request.call_args.args[2])
        return response(json.dumps({"challenge": body["messages"][1]["content"]}))

    reply.read.side_effect = echo
    assert provider.probe(p) is None


@pytest.mark.parametrize(
    "roots,explicit,fallback",
    [
        (0, None, True),
        (1, None, False),
        (0, "SSL_CERT_FILE", False),
        (0, "SSL_CERT_DIR", False),
    ],
)
def test_missing_ca_store_only_falls_back_when_not_overridden(
    monkeypatch, roots, explicit, fallback
):
    monkeypatch.delenv("SSL_CERT_FILE", raising=False)
    monkeypatch.delenv("SSL_CERT_DIR", raising=False)
    if explicit:
        monkeypatch.setenv(explicit, "operator-supplied-trust")
    context = Mock()
    context.cert_store_stats.return_value = {"x509_ca": roots}
    make = Mock(return_value=context)
    monkeypatch.setattr(provider.ssl, "SSLContext", make)
    monkeypatch.setattr(provider.certifi, "where", lambda: "bundled-ca")
    assert provider._tls_context() is context
    make.assert_called_once_with(provider.ssl.PROTOCOL_TLS_CLIENT)
    context.load_default_certs.assert_called_once_with()
    if fallback:
        context.load_verify_locations.assert_called_once_with(cafile="bundled-ca")
    else:
        context.load_verify_locations.assert_not_called()


@pytest.mark.parametrize("credential", [CREDENTIAL, 'example-quote"synthetic'])
def test_rejects_credentials_pasted_into_slide_material(monkeypatch, credential):
    configure(monkeypatch)
    profile = provider.resolve("demo", credential)
    for content in (credential, json.dumps({"title": credential})):
        with pytest.raises(provider.ProviderError, match="^sensitive$"):
            provider.chat(profile, "write a title", content)

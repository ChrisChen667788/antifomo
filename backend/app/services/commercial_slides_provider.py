"""Opt-in HTTPS completions for slide content, isolated from other LLM settings.

The server operator owns the destination registry. Clients select an ID and
supply a one-request credential only for profiles explicitly configured for it.
"""

from __future__ import annotations

import ipaddress
import json
import os
import re
import secrets
import socket
import ssl
from dataclasses import dataclass, field
from http.client import HTTPException, HTTPSConnection
from urllib.parse import urlsplit

import certifi

_MAX_REPLY = 1024 * 1024
_TIMEOUT = 90
_REGISTRY = "COMMERCIAL_SLIDES_PROVIDERS"


class ProviderError(Exception):
    """Fixed codes only. Never propagate service responses or exception text."""


@dataclass(frozen=True, slots=True)
class _Profile:
    id: str
    label: str
    model: str
    host: str = field(repr=False)
    port: int = field(repr=False)
    path: str = field(repr=False)
    key_env: str | None = field(repr=False)

    @property
    def requires_key(self) -> bool:
        return self.key_env is None


@dataclass(frozen=True, slots=True)
class Provider(_Profile):
    _key: str = field(repr=False, compare=False)


def _unique(pairs):
    data = dict(pairs)
    if len(data) != len(pairs):
        raise ValueError
    return data


def _public(address: str) -> bool:
    ip = ipaddress.ip_address(address)
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    return ip.is_global and not ip.is_multicast and not ip.is_reserved


def _endpoint(url: str) -> tuple[str, int, str]:
    if not re.fullmatch(r"https://[a-zA-Z0-9.\[\]:-]+(?:/[a-zA-Z0-9_.~-]+)*/?", url):
        raise ValueError
    uri = urlsplit(url)
    host = uri.hostname
    if not host or uri.netloc.endswith(":") or uri.port == 0:
        raise ValueError
    try:
        ipaddress.ip_address(host)
    except ValueError:
        if (
            len(host) > 253
            or "." not in host
            or host.endswith((".local", ".localhost", ".internal"))
            or host.rsplit(".", 1)[-1].isdigit()
            or any(
                not re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", part)
                for part in host.split(".")
            )
        ):
            raise ValueError from None
    else:
        if not _public(host):
            raise ValueError
    if any(part in {".", ".."} for part in uri.path.split("/")):
        raise ValueError
    return host, uri.port or 443, uri.path.rstrip("/") + "/chat/completions"


def _registry() -> dict[str, _Profile]:
    value = os.environ.get(_REGISTRY, "").strip()
    if not value:
        return {}
    try:
        rows = json.loads(value, object_pairs_hook=_unique)
        if not isinstance(rows, list) or len(rows) > 64:
            raise ValueError
        entries = {}
        for row in rows:
            if (
                not isinstance(row, dict)
                or row.keys() - {"id", "label", "model", "base_url", "key_env"}
                or not all(isinstance(v, str) for v in row.values())
            ):
                raise ValueError
            name, label, model = row["id"], row["label"], row["model"]
            env = row.get("key_env")
            if (
                not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,63}", name)
                or name.lower() in entries
                or not label.strip()
                or len(label) > 100
                or not label.isprintable()
                or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_:+@./-]{0,159}", model)
                or (
                    env is not None
                    and not re.fullmatch(r"AF_SLIDES_KEY_[A-Z0-9_]{1,80}", env)
                )
            ):
                raise ValueError
            host, port, path = _endpoint(row["base_url"])
            entries[name.lower()] = _Profile(name, label, model, host, port, path, env)
        return entries
    except (ValueError, KeyError, RecursionError):
        raise ProviderError("config") from None


def providers() -> list[dict]:
    return [
        {"id": p.id, "label": p.label, "model": p.model, "requires_key": p.requires_key}
        for p in _registry().values()
    ]


def resolve(provider_id: str, user_key: str | None = None) -> Provider:
    p = _registry().get(provider_id.lower()) if isinstance(provider_id, str) else None
    if p is None or p.id != provider_id:
        raise ProviderError("provider")
    if p.key_env and user_key:
        raise ProviderError("key")
    key = os.environ.get(p.key_env) if p.key_env else user_key
    if not isinstance(key, str) or not re.fullmatch(r"[!-~]{1,8192}", key):
        raise ProviderError("key")
    return Provider(p.id, p.label, p.model, p.host, p.port, p.path, p.key_env, key)


class _PinnedHTTPS(HTTPSConnection):
    """Validate all DNS answers, then connect to a validated numeric address.

    No second hostname lookup or ambient proxy. Use the configured hostname
    for certificate validation, TLS SNI and the HTTP Host header.
    """

    def connect(self):
        infos = socket.getaddrinfo(
            self.host, self.port, type=socket.SOCK_STREAM, proto=socket.IPPROTO_TCP
        )
        if not infos or not all(_public(addr[0]) for *_, addr in infos):
            raise ProviderError("unavailable")
        for family, socktype, proto, _, address in infos[:4]:
            raw = socket.socket(family, socktype, proto)
            try:
                raw.settimeout(self.timeout)
                try:
                    raw.connect(address)
                except TimeoutError:
                    raise
                except OSError:
                    continue
                self.sock = self._context.wrap_socket(raw, server_hostname=self.host)
                return
            finally:
                # On success wrap_socket has taken ownership of the descriptor.
                raw.close()
        raise ProviderError("unavailable")


def _tls_context() -> ssl.SSLContext:
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.load_default_certs()
    # Some Python distributions ship without a system CA bundle. Preserve
    # explicit trust settings, including lazily loaded certificate directories.
    if (
        "SSL_CERT_FILE" not in os.environ
        and "SSL_CERT_DIR" not in os.environ
        and context.cert_store_stats()["x509_ca"] == 0
    ):
        context.load_verify_locations(cafile=certifi.where())
    return context


def _send(p: Provider, payload: dict) -> bytes:
    context = _tls_context()
    conn = _PinnedHTTPS(p.host, p.port, timeout=_TIMEOUT, context=context)
    try:
        conn.request(
            "POST",
            p.path,
            json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            {
                "Authorization": "Bearer " + p._key,
                "Content-Type": "application/json",
                "Accept": "application/json",
            },
        )
        response = conn.getresponse()
        if response.status in {401, 403}:
            raise ProviderError("auth")
        if response.status in {429, 503}:
            raise ProviderError("busy")
        if response.status != 200:
            raise ProviderError("unavailable")
        raw = response.read(_MAX_REPLY + 1)
        if len(raw) > _MAX_REPLY or p._key.encode() in raw:
            raise ProviderError("invalid")
        return raw
    finally:
        conn.close()


def _answer(raw: bytes, p: Provider) -> str:
    data = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique)
    if not isinstance(data, dict) or data.get("error"):
        raise ProviderError("invalid")
    choices = data.get("choices")
    if (
        not isinstance(choices, list)
        or len(choices) != 1
        or not isinstance(choices[0], dict)
    ):
        raise ProviderError("invalid")
    choice = choices[0]
    if choice.get("finish_reason") != "stop":
        raise ProviderError("incomplete")
    message = choice.get("message")
    if (
        not isinstance(message, dict)
        or message.get("role", "assistant") != "assistant"
        or any(message.get(k) for k in ("refusal", "tool_calls", "function_call"))
        or not isinstance(message.get("content"), str)
    ):
        raise ProviderError("invalid")
    text = message["content"].strip()
    if text.lower().startswith("<think>"):
        end = text.lower().find("</think>")
        if end == -1:
            raise ProviderError("incomplete")
        text = text[end + len("</think>") :].strip()
    if not text or re.search(r"</?think\b", text, re.IGNORECASE) or p._key in text:
        raise ProviderError("invalid")
    # The planner parses JSON again, including escaped characters in strings.
    unescaped = re.sub(r"\\u([a-fA-F0-9]{4})", lambda m: chr(int(m[1], 16)), text)
    if p._key in unescaped.replace(r"\/", "/"):
        raise ProviderError("invalid")
    return text


def chat(
    provider: Provider, system: str, content: str, *, max_tokens: int = 1600
) -> str:
    """One text completion. Never request a tool or return model reasoning."""
    if type(max_tokens) is not int or not 1 <= max_tokens <= 65536:
        raise ProviderError("invalid")
    # A pasted credential may also occur JSON-escaped inside the writing brief.
    if not provider._key:
        raise ProviderError("key")
    for secret in (provider._key, json.dumps(provider._key)[1:-1]):
        if secret in content or secret in system:
            raise ProviderError("sensitive")
    payload = {
        "model": provider.model,
        "stream": False,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": content},
        ],
    }
    if provider.model.lower().startswith(("minimax-m4", "minimax-m3.1")):
        payload.update(reasoning_effort="low", max_completion_tokens=max_tokens)
    else:
        payload["max_tokens"] = max_tokens
    try:
        return _answer(_send(provider, payload), provider)
    except TimeoutError:
        raise ProviderError("timeout") from None
    except (OSError, HTTPException):
        raise ProviderError("unavailable") from None
    except (ValueError, TypeError, RecursionError):
        raise ProviderError("invalid") from None


def probe(provider: Provider) -> None:
    """Verify that the selected model can produce a fresh, visible JSON result."""
    challenge = secrets.token_hex(8)
    reply = chat(
        provider,
        'Respond with only one JSON object {"challenge":"..."} using the exact user input as the value.',
        challenge,
        max_tokens=2048,
    )
    fenced = re.fullmatch(
        r"```(?:json)?\s*(\{.*\})\s*```", reply, re.DOTALL | re.IGNORECASE
    )
    try:
        decoded = json.loads(fenced[1] if fenced else reply, object_pairs_hook=_unique)
    except (ValueError, RecursionError):
        raise ProviderError("probe") from None
    if decoded != {"challenge": challenge}:
        raise ProviderError("probe")

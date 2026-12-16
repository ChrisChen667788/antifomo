"""Explicit server-owned memory bindings and a single-request HTTP transport.

No environment/CLI credential discovery, redirects, proxies or write retries.
"""
from __future__ import annotations

import ipaddress
import hashlib
import json
import re
import urllib.error
import urllib.request
from typing import Literal
from urllib.parse import urlsplit
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, SecretStr, model_validator

from app.schemas.commercial_memory import MemorySourceRef
from app.services.commercial_memory import MemmyProvider, MemOSCoreProvider


class MemoryBindingSettings(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    provider: Literal["memmy", "memos"]
    binding_key: str = Field(min_length=1, max_length=100, pattern=r"^[A-Za-z0-9:._-]+$")
    space_id: UUID
    project_id: UUID | None = None
    owner_user_id: UUID | None = None
    enabled: bool = False
    base_url: str = ""
    token: SecretStr | None = None
    allow_anonymous_loopback: bool = False
    cube_id: str | None = None
    remote_user_id: str | None = None
    timeout_seconds: float = Field(default=10, ge=0.1, le=60)
    max_response_bytes: int = Field(default=1_048_576, ge=256, le=4_194_304)
    # Unset preserves the previously deployed Product wire contract.
    memos_add_mode: Literal["fast", "fine"] | None = None
    memos_search_mode: Literal["fast", "fine", "mixture"] | None = None
    query_export_enabled: bool = False
    record_export_enabled: bool = False
    processing_authorized: bool = False
    # Administrator grants are pinned to exact source revisions, never supplied by API callers.
    approved_source_refs: tuple[MemorySourceRef, ...] = ()

    @property
    def effective_binding_key(self) -> str:
        identity = {"provider": self.provider, "origin": self.base_url.rstrip("/"),
                    "space": str(self.space_id), "project": str(self.project_id), "owner": str(self.owner_user_id),
                    "cube": self.cube_id, "subject": self.remote_user_id}
        fingerprint = hashlib.sha256(json.dumps(identity, sort_keys=True, separators=(",", ":")).encode()).hexdigest()[:16]
        return self.binding_key + ":" + fingerprint

    @model_validator(mode="after")
    def validate_binding(self):
        if self.provider != "memos" and (self.memos_add_mode or self.memos_search_mode):
            raise ValueError("Product options require a MemOS binding.")
        if self.provider == "memmy" and self.owner_user_id is None:
            raise ValueError("Memmy requires an explicit personal owner.")
        if self.provider == "memos" and self.owner_user_id is not None:
            raise ValueError("MemOS core bindings are project scoped.")
        if not self.enabled:
            return self
        parsed = urlsplit(self.base_url)
        if parsed.username or parsed.password or parsed.query or parsed.fragment or not parsed.hostname:
            raise ValueError("A fixed endpoint without credentials, query or fragment is required.")
        try:
            loopback = ipaddress.ip_address(parsed.hostname).is_loopback
        except ValueError:
            loopback = False
        if parsed.scheme not in {"https", "http"} or (parsed.scheme == "http" and not loopback):
            raise ValueError("HTTPS is required except for a literal loopback IP.")
        if self.provider == "memmy" and not loopback:
            raise ValueError("Memmy desktop Memory API must remain on loopback.")
        if ".." in parsed.path.split("/") or parsed.path not in {"", "/"}:
            raise ValueError("Use the service origin; provider API prefixes are fixed by the adapter.")
        if not self.token or not self.token.get_secret_value():
            if not (self.provider == "memmy" and loopback and self.allow_anonymous_loopback):
                raise ValueError("An explicit server token is required.")
        if self.provider == "memos" and (not self.cube_id or not self.remote_user_id):
            raise ValueError("MemOS core requires a fixed cube and service identity.")
        return self


class MemoryTransportError(RuntimeError):
    pass


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        fp.close()
        raise MemoryTransportError("provider_redirect_refused")


class MemoryHTTPTransport:
    def __init__(self, settings: MemoryBindingSettings):
        if not settings.enabled:
            raise MemoryTransportError("provider_disabled")
        self.settings = settings
        # ProxyHandler({}) prevents inherited proxy settings from receiving credentials.
        self._opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect())

    def __call__(self, method: str, path: str, payload: dict) -> dict:
        allowed = ({("POST", "/api/v1/memory/add"), ("POST", "/api/v1/memory/search")}
                   if self.settings.provider == "memmy" else
                   {("POST", "/product/add"), ("POST", "/product/search"), ("POST", "/product/delete_memory")})
        deleting_memmy = (self.settings.provider == "memmy" and method == "DELETE"
                          and re.fullmatch(r"/api/v1/memory/[A-Za-z0-9._:%-]{1,384}", path))
        if (method, path) not in allowed and not deleting_memmy:
            raise MemoryTransportError("provider_path_not_allowed")
        if path.endswith(("/add", "/search")) and not self.settings.processing_authorized:
            raise MemoryTransportError("provider_processing_not_authorized")
        body = json.dumps(payload, ensure_ascii=False, allow_nan=False).encode()
        if len(body) > 131_072:
            raise MemoryTransportError("provider_request_too_large")
        headers = {"Content-Type": "application/json", "Accept": "application/json"}
        if self.settings.token:
            token = self.settings.token.get_secret_value()
            if "\r" in token or "\n" in token:
                raise MemoryTransportError("invalid_provider_token")
            headers["Authorization"] = "Bearer " + token
        request = urllib.request.Request(self.settings.base_url.rstrip("/") + path, data=body, headers=headers, method=method)
        try:
            with self._opener.open(request, timeout=self.settings.timeout_seconds) as response:
                if response.status < 200 or response.status >= 300:
                    raise MemoryTransportError("provider_http_error")
                raw = response.read(self.settings.max_response_bytes + 1)
        except (urllib.error.URLError, OSError, TimeoutError) as exc:
            failure = MemoryTransportError("provider_http_outcome_unknown")
            failure.connector_timeout = isinstance(getattr(exc,"reason",exc),TimeoutError)
            raise failure from None
        if len(raw) > self.settings.max_response_bytes:
            raise MemoryTransportError("provider_response_too_large")
        try:
            value = json.loads(raw)
        except (ValueError, UnicodeDecodeError):
            raise MemoryTransportError("provider_invalid_json") from None
        if not isinstance(value, dict):
            raise MemoryTransportError("provider_invalid_response")
        return value


def provider_from_settings(settings: MemoryBindingSettings):
    transport = MemoryHTTPTransport(settings)
    if settings.provider == "memmy":
        return MemmyProvider(transport=transport, binding_key=settings.effective_binding_key, space_id=settings.space_id,
                            owner_user_id=settings.owner_user_id, project_id=settings.project_id,
                            processing_authorized=settings.processing_authorized)
    return MemOSCoreProvider(transport=transport, binding_key=settings.effective_binding_key, space_id=settings.space_id,
                            cube_id=settings.cube_id, remote_user_id=settings.remote_user_id, project_id=settings.project_id,
                            add_mode=settings.memos_add_mode, search_mode=settings.memos_search_mode)

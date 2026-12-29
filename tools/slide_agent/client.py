"""Python 3.11+ client for the Anti-FOMO presentation API. No cloud credentials in files."""

from __future__ import annotations

import base64
import http.client
import json
import os
import re
from urllib.parse import urlsplit
from uuid import UUID

PPTX = "application/vnd.openxmlformats-officedocument.presentationml.presentation"
FILE_MAX = 10 * 1024 * 1024
JSON_MAX = 14_100_000
COMPOSITIONS = ("auto", "evidence", "journey", "layers")


class SlideError(Exception):
    """Only fixed error identifiers cross the CLI or MCP boundary."""


def _check(condition, code):
    if not condition:
        raise SlideError(code)


def _json(data):
    try:
        value = json.loads(data, parse_constant=lambda _: None)
    except (ValueError, RecursionError):
        raise SlideError("invalid_json") from None
    _check(isinstance(value, dict), "expected_json_object")
    return value


def encode(value):
    try:
        return json.dumps(
            value, ensure_ascii=False, allow_nan=False, separators=(",", ":")
        ).encode()
    except (TypeError, RecursionError, ValueError):
        raise SlideError("invalid_json") from None


def _secret(value):
    _check(re.fullmatch(r"[!-~]{1,8192}", value), "invalid_credential")
    return value


_LAYOUTS = ("cover", "brief", "compare", "flow", "action", *COMPOSITIONS[1:])


def _metrics(raw):
    """Project a render report onto a small safe schema. Never relay server text."""
    code = "invalid_proof"
    _check(isinstance(raw, dict) and isinstance(raw.get("issues"), list), code)
    out = {"issue_count": len(raw["issues"])}
    for key in ("score", "density", "balance", "hierarchy", "collisions"):
        v = raw.get(key)
        if key in {"score", "collisions"}:
            _check(
                type(v) is int and 0 <= v <= (100 if key == "score" else 2_000_000),
                code,
            )
        else:
            _check(type(v) in (int, float) and 0 <= v <= 100, code)
        out[key] = v
    _check(
        type(raw.get("blocked")) is bool and raw.get("effectiveLayout") in _LAYOUTS,
        code,
    )
    return {
        **out,
        "blocked": raw["blocked"],
        "effective_layout": raw["effectiveLayout"],
    }


def _proof_summary(report, slides):
    code = "invalid_proof"
    ready, pages = report.get("available"), report.get("pages")
    _check(type(ready) is bool and isinstance(pages, list), code)
    _check(len(pages) == (len(slides) if ready else 0), code)
    result = {"available": ready, "pages": [], "changed": []}
    if "fontCheck" in report:
        status = report["fontCheck"]
        _check(status in ("detected", "unverified", "needs_review"), code)
        result["font_check"] = status
    for i, page in enumerate(pages):
        _check(
            isinstance(page, dict)
            and type(page.get("index")) is int
            and page["index"] == i,
            code,
        )
        layout, proposed = page.get("layout"), page.get("proposed")
        _check(
            layout == slides[i].get("layout")
            and layout in _LAYOUTS
            and proposed in _LAYOUTS,
            code,
        )
        before, after = _metrics(page.get("before")), _metrics(page.get("after"))
        if layout != proposed:
            _check(
                slides[i].get("locked") is False
                and not slides[i].get("image")
                and not slides[i].get("chart")
                and layout != "cover"
                and not after["blocked"]
                and after["score"] > before["score"]
                and after["collisions"] == 0
                and proposed == after["effective_layout"],
                code,
            )
            result["changed"].append(i)
        result["pages"].append(
            {
                "index": i,
                "layout": layout,
                "proposed": proposed,
                "before": before,
                "after": after,
            }
        )
    return result


class SlideClient:
    """Reads AF_SLIDES_* connection settings exactly once. No persisted tokens."""

    def __init__(self):
        env = os.environ
        try:
            url = urlsplit(env.get("AF_SLIDES_BASE_URL", ""))
            host, port = url.hostname, url.port
            self.opportunity = str(UUID(env.get("AF_SLIDES_OPPORTUNITY", "")))
        except ValueError:
            raise SlideError("invalid_connection_settings") from None
        _check(
            host
            and url.username is None
            and not url.query
            and not url.fragment
            and url.path in ("", "/")
            and port != 0
            and (re.fullmatch(r"[a-zA-Z0-9.\-]+", host) or host == "::1")
            and (
                url.scheme == "https"
                or (url.scheme == "http" and host in {"127.0.0.1", "::1", "localhost"})
            ),
            "require_https_or_loopback_origin",
        )
        self._connection = (
            http.client.HTTPSConnection
            if url.scheme == "https"
            else http.client.HTTPConnection
        )
        self._host, self._port = host, port
        self._token = _secret(env.get("AF_SLIDES_TOKEN", ""))
        key = env.get("AF_SLIDES_API_KEY", "")
        self._key = _secret(key) if key else None
        self._provider = env.get("AF_SLIDES_KEY_PROVIDER", "")
        _check(not self._key or self._provider, "pin_key_provider")
        self._base = (
            f"/api/commercial/opportunities/{self.opportunity}/review-lab/slides"
        )

    def _guard(self, data):
        for value in (self._token, self._key):
            if value and value.encode() in data:
                raise SlideError("credential_in_payload")

    def _request(self, route="", body=None, *, provider=None):
        headers = {
            "Authorization": f"Bearer {self._token}",
            "Content-Type": "application/json",
        }
        if provider and self._key:
            _check(provider == self._provider, "provider_key_mismatch")
            options = self.status().get("providers", [])
            _check(
                any(
                    isinstance(p, dict)
                    and p.get("id") == provider
                    and p.get("requires_key") is True
                    for p in options
                ),
                "provider_not_configured_for_user_key",
            )
            headers["X-Slides-Api-Key"] = self._key
        data = None if body is None else encode(body)
        if data:
            _check(len(data) <= JSON_MAX, "request_too_large")
            self._guard(data)
        # Direct, one request. Never follow a Location header or proxy the credentials.
        conn = self._connection(self._host, self._port, timeout=150)
        conn.set_debuglevel(0)
        try:
            conn.request(
                "GET" if data is None else "POST", self._base + route, data, headers
            )
            response = conn.getresponse()
            if response.status != 200:
                raise SlideError(f"studio_http_{response.status}")
            binary = route == "/export"
            expected = PPTX if binary else "application/json"
            _check(
                response.headers.get_content_type() == expected, "unexpected_media_type"
            )
            limit = FILE_MAX if binary else JSON_MAX
            raw = response.read(limit + 1)
            _check(len(raw) <= limit, "response_too_large")
        except (OSError, http.client.HTTPException, ValueError, OverflowError):
            raise SlideError("studio_unavailable") from None
        finally:
            conn.close()
        if binary:
            _check(raw.startswith(b"PK\x03\x04"), "invalid_pptx")
            self._guard(raw)
            return raw
        result = _json(raw)
        self._guard(encode(result))
        return result

    def status(self):
        return self._request()

    def _revision(self, value=None):
        if value is None:
            value = self.status().get("revision")
        _check(type(value) is int and value >= 0, "invalid_revision")
        return value

    def _source(self, source):
        _check(isinstance(source, dict), "invalid_deck")
        if "deck" not in source:
            return {"deck": source, "revision": self._revision()}
        _check(source.get("opportunity") == self.opportunity, "wrong_opportunity")
        _check(source.get("revision") is not None, "missing_revision")
        return {"deck": source["deck"], "revision": self._revision(source["revision"])}

    def _bind(self, result, version):
        _check(isinstance(result.get("deck"), dict), "invalid_studio_result")
        return {**result, "revision": version, "opportunity": self.opportunity}

    def probe(self, provider_id):
        _check(isinstance(provider_id, str) and provider_id, "missing_provider")
        return self._request(
            "/probe",
            {"revision": self._revision(), "provider_id": provider_id},
            provider=provider_id,
        )

    def plan(self, request, *, source=None, provider_id=None, allow_external=False):
        """Create or edit a deck. A composition selects one new decision slide.

        Use request["composition"] = "auto", "evidence", "journey" or "layers".
        A composition defaults to one page and never enables external AI on its
        own. Remote inference requires separate provider and consent arguments.
        """
        _check(
            isinstance(request, dict)
            and set(request)
            <= {
                "mode",
                "lang",
                "theme",
                "count",
                "composition",
                "use_ai",
                "material",
                "prompt",
                "index",
                "revision",
                "deck",
            },
            "invalid_plan_fields",
        )
        body = {
            "mode": "create",
            "lang": "zh",
            "theme": "azure",
            "count": 1 if "composition" in request else 0,
            "use_ai": False,
            "material": "",
            **request,
        }
        if "composition" in request:
            _check(
                body["composition"] in COMPOSITIONS
                and body["mode"] == "create"
                and type(body["count"]) is int
                and body["count"] == 1
                and body.get("deck") is None
                and body.get("index") is None
                and source is None,
                "invalid_single_slide_request",
            )
        if source is not None:
            _check(
                "deck" not in request and "revision" not in request,
                "conflicting_sources",
            )
            body.update(self._source(source))
            if "theme" not in request and isinstance(body["deck"], dict):
                body["theme"] = body["deck"].get("theme", "azure")
        if provider_id is not None:
            _check(
                isinstance(provider_id, str) and provider_id and allow_external is True,
                "external_consent_required",
            )
            _check(body["mode"] != "beautify", "restyle_uses_local_rules")
            body.update(use_ai=True, provider_id=provider_id, external_consent=True)
        body["revision"] = self._revision(body.get("revision"))
        return self._bind(
            self._request("/plan", body, provider=provider_id), body["revision"]
        )

    def import_pptx(self, data: bytes, lang="zh"):
        _check(0 < len(data) <= FILE_MAX, "invalid_file_size")
        version = self._revision()
        deck = self._request(
            "/import",
            {
                "revision": version,
                "lang": lang,
                "content": base64.b64encode(data).decode("ascii"),
            },
        )
        return self._bind({"deck": deck}, version)

    def brand(self, source, template: bytes, *, include_logo=True, lang="zh"):
        """Extract a PPTX theme into a new validated deck at the original revision."""
        _check(
            isinstance(template, bytes) and 0 < len(template) <= FILE_MAX,
            "invalid_file_size",
        )
        _check(
            type(include_logo) is bool and lang in ("zh", "en"), "invalid_brand_options"
        )
        copy = self.validate(source)
        deck = copy["deck"]
        _check(
            all(page.get("locked") is False for page in deck["slides"]), "locked_slides"
        )
        data = self._request(
            "/brand",
            {
                "revision": copy["revision"],
                "lang": lang,
                "content": base64.b64encode(template).decode("ascii"),
            },
        )
        brand = data.get("brand")
        _check(isinstance(brand, dict) and brand, "invalid_brand")
        if not include_logo:
            brand = {**brand, "logo": None}
        return self.validate({**copy, "deck": {**deck, "brand": brand}})

    def proof(self, source, *, lang="zh"):
        """Return diagnostic numbers and proposed layouts only. Never apply a change."""
        _check(lang in ("zh", "en"), "invalid_proof_options")
        body = self._source(source)
        deck = body["deck"]
        _check(
            isinstance(deck, dict)
            and isinstance(deck.get("slides"), list)
            and 1 <= len(deck["slides"]) <= 32
            and all(isinstance(p, dict) for p in deck["slides"]),
            "invalid_deck",
        )
        slides = [{**p, "notes": ""} for p in deck["slides"]]
        clean = {
            **deck,
            "title": "Presentation review",
            "slides": slides,
            "warnings": [],
        }
        report = self._request("/proof", {**body, "lang": lang, "deck": clean})
        return _proof_summary(report, slides)

    def validate(self, source):
        body = self._source(source)
        return self._bind({"deck": self._request("/resume", body)}, body["revision"])

    def export(self, source, *, include_notes=False):
        return self._request(
            "/export", {**self._source(source), "include_notes": include_notes}
        )

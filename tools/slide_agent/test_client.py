"""Loopback fixtures only. Install requirements-mcp.txt to exercise the official client/server."""

import asyncio
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

from .client import PPTX, SlideClient, SlideError
from .workspace import read, save

TOKEN = "example-local-token-only"
KEY = "test-only-model-62bf"
DECK = {
    "title": "Pilot",
    "theme": "jade",
    "warnings": [],
    "slides": [
        {
            "layout": "flow",
            "title": "Next steps",
            "notes": "private-notes",
            "source": "sample",
            "locked": False,
            "body": ["Confirm", "Review"],
            "image": "",
        }
    ],
}
REVIEW = {
    "layout": "evidence",
    "covered": [1, 3],
    "missing": [2],
    "flags": ["check_source"],
}
OID = "a5daf4d3-29b6-45ff-a923-f76ca9286caa"
PATH = f"/api/commercial/opportunities/{OID}/review-lab/slides"


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        server = self.server
        body = json.loads(
            self.rfile.read(int(self.headers.get("Content-Length", "0"))) or b"{}"
        )
        route = self.path.removeprefix(PATH)
        key = self.headers.get("X-Slides-Api-Key")
        server.calls.append((self.path, body, key))
        value = {
            "revision": server.version,
            "model": None,
            "providers": [{"id": "test", "requires_key": True}],
        }
        if self.headers.get(
            "Authorization"
        ) != f"Bearer {TOKEN}" or not self.path.startswith(PATH):
            self.send_error(403)
            return
        if self.command == "POST" and server.version != body.get("revision"):
            self.send_error(409)
            return
        if route == "/probe":
            value = {"ready": key == KEY}
        if route == "/import":
            value = DECK
        if route == "/resume":
            value = body["deck"]
        if route == "/brand":
            value = {
                "brand": {"heading": "private-font", "logo": {"image": "private-logo"}},
                "warnings": ["private-master"],
            }
        if route == "/proof":
            value = server.proof
        if route == "/plan":
            value = {
                "deck": body.get("deck", DECK),
                "engine": "api",
                "model_pages": [1],
                "route": "Pilot",
                "message": "ok",
            }
            if "composition" in body:
                layout = body["composition"]
                if layout == "auto":
                    layout = "evidence"
                value["craft"] = {
                    **REVIEW,
                    "layout": layout,
                    "unexpected": "private-excerpt",
                }
                value["deck"] = {
                    **DECK,
                    "slides": [{**DECK["slides"][0], "layout": layout}],
                }
        if server.echo:
            value = {"error": KEY}
        binary = route == "/export"
        self.send_response(302 if server.redirect else 200)
        if server.redirect:
            self.send_header("Location", PATH + "/probe")
        self.send_header("Content-Type", PPTX if binary else "application/json")
        self.end_headers()
        self.wfile.write(b"PK\x03\x04test" if binary else json.dumps(value).encode())

    do_POST = do_GET


class SlideTools(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join()

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        metrics = {
            "score": 79,
            "density": 17.1,
            "balance": 64.5,
            "hierarchy": 1.2,
            "collisions": 0,
            "blocked": False,
            "effectiveLayout": "flow",
            "issues": ["private-diagnostic"],
            "notes": "private-notes",
        }
        self.server.proof = {
            "available": True,
            "message": "private-log",
            "changed": [0],
            "pages": [
                {
                    "index": 0,
                    "layout": "flow",
                    "proposed": "brief",
                    "action": "private-action",
                    "preview": "private-render",
                    "revised": "private-copy",
                    "before": metrics,
                    "after": dict(
                        metrics, score=90, effectiveLayout="brief", issues=[]
                    ),
                }
            ],
        }
        self.server.version = 8
        self.server.calls = []
        self.server.echo = self.server.redirect = False
        env = patch.dict(
            os.environ,
            {
                "AF_SLIDES_DIR": tmp.name,
                "AF_SLIDES_TOKEN": TOKEN,
                "AF_SLIDES_OPPORTUNITY": OID,
                "AF_SLIDES_BASE_URL": f"http://127.0.0.1:{self.server.server_port}",
                "AF_SLIDES_API_KEY": KEY,
                "AF_SLIDES_KEY_PROVIDER": "test",
                "AF_SLIDES_MCP_PROVIDER": "test",
            },
        )
        env.start()
        self.addCleanup(env.stop)
        self.client = SlideClient()

    def test_explicit_consent_and_key_scope(self):
        self.assertTrue(self.client.probe("test")["ready"])
        with self.assertRaisesRegex(SlideError, "external_consent_required"):
            self.client.plan({"prompt": "test"}, provider_id="test")
        with self.assertRaisesRegex(SlideError, "invalid_plan_fields"):
            self.client.plan(
                {"prompt": "test", "provider_id": "test", "external_consent": True}
            )
        with self.assertRaisesRegex(SlideError, "provider_key_mismatch"):
            self.client.probe("other")
        result = self.client.plan(
            {"prompt": "Pilot"}, provider_id="test", allow_external=True
        )
        self.assertEqual(result["revision"], 8)
        self.assertEqual(result["opportunity"], OID)
        self.assertTrue(self.server.calls[-1][1]["external_consent"])
        self.client.export(result)
        self.assertFalse(self.server.calls[-1][1]["include_notes"])
        for path, body, key in self.server.calls:
            self.assertNotIn(KEY, json.dumps(body))
            self.assertEqual(key, KEY if path.endswith(("/probe", "/plan")) else None)

    def test_one_slide_uses_only_the_requested_layout_and_provider(self):
        for composition in ("auto", "evidence", "journey", "layers"):
            with self.subTest(composition=composition):
                brief = {"prompt": "Review", "composition": composition}
                result = self.client.plan(brief)
                self.assertNotIn("count", brief)
                _, body, key = self.server.calls[-1]
                self.assertEqual(body["composition"], composition)
                self.assertEqual(body["count"], 1)
                self.assertFalse(body["use_ai"])
                self.assertNotIn("provider_id", body)
                self.assertIsNone(key)
                self.assertEqual(result["craft"]["missing"], [2])
                self.client.export(result)
                self.assertNotIn("craft", self.server.calls[-1][1])
        self.client.plan({"prompt": "Review"})
        self.assertEqual(self.server.calls[-1][1]["count"], 0)
        self.assertNotIn("composition", self.server.calls[-1][1])
        with self.assertRaisesRegex(SlideError, "external_consent_required"):
            self.client.plan(brief, provider_id="test")
        self.client.plan({**brief, "count": 1}, provider_id="test", allow_external=True)
        _, body, key = self.server.calls[-1]
        self.assertEqual(key, KEY)
        self.assertTrue(body["external_consent"])
        self.assertTrue(body["use_ai"])

    def test_rejects_bad_single_slide_requests_before_any_network_call(self):
        brief = {"prompt": "Review", "composition": "layers"}
        for override in [
            {"mode": "rewrite"},
            {"mode": "beautify"},
            {"mode": "revise"},
            {"index": 0},
            {"deck": DECK},
            {"composition": "cover"},
            {"composition": None},
            {"composition": []},
            {"count": True},
            {"count": 0},
            {"count": 1.0},
            {"count": 2},
        ]:
            with (
                self.subTest(override=override),
                self.assertRaisesRegex(SlideError, "invalid_single_slide_request"),
            ):
                self.client.plan(
                    {**brief, **override}, provider_id="test", allow_external=True
                )
        with self.assertRaisesRegex(SlideError, "invalid_single_slide_request"):
            self.client.plan(brief, source=DECK)
        self.assertEqual(self.server.calls, [])

    def test_revision_and_opportunity_binding(self):
        source = self.client.import_pptx(b"PK")
        self.server.version += 1
        for fn in (
            self.client.validate,
            self.client.export,
            self.client.proof,
            lambda data: self.client.brand(data, b"PK"),
            lambda data: self.client.plan(
                {"mode": "rewrite", "prompt": "x"}, source=data
            ),
        ):
            with self.assertRaisesRegex(SlideError, "409"):
                fn(source)
        with self.assertRaisesRegex(SlideError, "wrong_opportunity"):
            self.client.validate({**source, "opportunity": "another"})

    def test_brand_revalidates_without_mutating_the_source(self):
        original = self.client.validate(DECK)
        result = self.client.brand(original, b"PK")
        self.assertNotIn("brand", original["deck"])
        self.assertTrue(result["deck"]["brand"]["logo"])
        self.assertEqual(
            [p.removeprefix(PATH) for p, _, _ in self.server.calls[-3:]],
            ["/resume", "/brand", "/resume"],
        )
        self.assertTrue(all(not key for _, _, key in self.server.calls))
        self.assertIsNone(
            self.client.brand(original, b"PK", include_logo=False)["deck"]["brand"][
                "logo"
            ]
        )
        original["deck"]["slides"][0]["locked"] = True
        with self.assertRaisesRegex(SlideError, "locked_slides"):
            self.client.brand(original, b"PK")
        self.assertEqual(self.server.calls[-1][0], PATH + "/resume")

    def test_proof_typed_summary_and_no_notes(self):
        original = self.client.validate(DECK)
        report = self.client.proof(original)
        self.assertTrue(report["available"])
        self.assertEqual(report["changed"], [0])
        self.assertEqual(report["pages"][0]["before"]["issue_count"], 1)
        self.assertEqual(report["pages"][0]["after"]["score"], 90)
        self.assertNotIn("private", json.dumps(report))
        path, submitted, key = self.server.calls[-1]
        self.assertEqual(path, PATH + "/proof")
        self.assertNotIn("private-notes", json.dumps(submitted))
        self.assertIsNone(key)
        self.assertEqual(original["deck"], DECK)
        self.server.proof = {
            "available": False,
            "pages": [],
            "message": "private-error",
        }
        self.assertEqual(
            self.client.proof(original),
            {"available": False, "changed": [], "pages": []},
        )

    def test_proof_only_allows_known_font_status(self):
        for status in ("detected", "needs_review", "unverified"):
            self.server.proof["fontCheck"] = status
            self.assertEqual(self.client.proof(DECK)["font_check"], status)
        self.server.proof["fontCheck"] = "private-text"
        with self.assertRaisesRegex(SlideError, "invalid_proof"):
            self.client.proof(DECK)

    def test_proof_rejects_misleading_results(self):
        page = self.server.proof["pages"][0]
        for d, k, v in [
            (page, "index", 1),
            (page, "layout", "action"),
            (page, "proposed", "private"),
            (page["after"], "score", "private"),
            (page["after"], "score", 101),
            (page["after"], "score", 79),
            (page["after"], "collisions", 2),
            (page["after"], "blocked", True),
        ]:
            with (
                self.subTest(k=k),
                patch.dict(d, {k: v}),
                self.assertRaisesRegex(SlideError, "invalid_proof"),
            ):
                self.client.proof(DECK)
        with (
            patch.dict(DECK["slides"][0], locked=True),
            self.assertRaisesRegex(SlideError, "invalid_proof"),
        ):
            self.client.proof(DECK)

    def test_no_redirect_or_cleartext_remote(self):
        self.server.redirect = True
        with self.assertRaisesRegex(SlideError, "302"):
            self.client.status()
        self.assertEqual(len(self.server.calls), 1)
        for base in (
            "http://example.com",
            "https://admin@example.com",
            "https://example.com/key",
            "https://example.com#bad",
        ):
            with (
                patch.dict(os.environ, AF_SLIDES_BASE_URL=base),
                self.assertRaises(SlideError),
            ):
                SlideClient()

    def test_workspace(self):
        save("sample.json", self.client.validate(DECK))
        sample = self.root / "sample.json"
        self.assertEqual(sample.stat().st_mode & 0o777, 0o600)
        with self.assertRaisesRegex(SlideError, "output_exists"):
            save("sample.json", self.client.validate(DECK))
        for name in (
            ".hidden.json",
            "../sample.json",
            "nested/sample.json",
            "/tmp/sample.json",
            "input.env",
        ):
            with self.assertRaises(SlideError):
                read(name)
        (self.root / "sym.json").symlink_to(sample)
        os.link(sample, self.root / "other.json")
        for name in ("sym.json", "other.json"):
            with self.assertRaises((SlideError, OSError)):
                read(name)

    def cli(self, *args, code=0):
        r = subprocess.run(
            [sys.executable, "-B", "-m", "tools.slide_agent", *args],
            capture_output=True,
            check=False,
            text=True,
            timeout=40,
        )
        self.assertNotIn(KEY, r.stderr + r.stdout)
        self.assertNotIn(TOKEN, r.stderr + r.stdout)
        self.assertEqual(r.returncode, code, r.stderr[:160])
        return r.stderr if code else json.loads(r.stdout)

    def test_cli_single_slide_summary_and_conflicts(self):
        brief = self.root / "brief.json"
        brief.write_text('{"prompt":"Review","material":"private-material"}')
        plan = ["plan", "--input", brief.name, "--out", "decision.json"]
        result = self.cli(*plan, "--composition", "auto")
        self.assertEqual(result["craft"], REVIEW)
        self.assertEqual(self.server.calls[-1][1]["count"], 1)
        for hidden in [
            "private-excerpt",
            "private-notes",
            "private-material",
            "Next steps",
        ]:
            self.assertNotIn(hidden, json.dumps(result))
        self.assertEqual(read("decision.json")["craft"]["missing"], [2])
        brief.write_text('{"prompt":"Review","composition":"journey"}')
        request = [*plan[:-1], "second.json"]
        before = len(self.server.calls)
        self.assertIn(
            "conflicting_compositions",
            self.cli(*request, "--composition", "layers", code=2),
        )
        self.assertEqual(len(self.server.calls), before)
        self.assertEqual(self.cli(*request)["craft"]["layout"], "journey")

    def test_cli_brand_proof_scope(self):
        save("deck.json", self.client.validate(DECK))
        save("template.pptx", b"PK")
        args = [
            "brand",
            "--input",
            "deck.json",
            "--template",
            "template.pptx",
            "--out",
            "themed.json",
            "--no-logo",
        ]
        result = self.cli(*args)
        self.assertTrue(result["brand_applied"])
        self.assertFalse(result["has_logo"])
        self.assertNotIn("private", json.dumps(result))
        self.assertNotIn("brand", read("deck.json")["deck"])
        self.assertIn("output_exists", self.cli(*args, code=2))
        report = self.cli("proof", "--input", "themed.json")
        self.assertEqual(report["changed"], [0])
        self.assertNotIn("private", json.dumps(report))

    def test_cli_flow_and_sanitized_errors(self):
        (self.root / "request.json").write_text('{"prompt":"Pilot"}')
        self.assertTrue(self.cli("probe", "--provider", "test")["ready"])
        args = [
            "plan",
            "--input",
            "request.json",
            "--out",
            "plan.json",
            "--provider",
            "test",
            "--allow-external",
        ]
        output = self.cli(*args)
        self.assertEqual(output["slides"], 1)
        self.assertEqual(output["model_pages"], [1])
        n = len(self.server.calls)
        self.assertIn("output_exists", self.cli(*args, code=2))
        self.assertEqual(len(self.server.calls), n)
        self.assertEqual(
            self.cli("export", "--input", "plan.json", "--out", "file.pptx")["file"],
            "file.pptx",
        )
        self.assertEqual(
            self.cli("import", "--input", "file.pptx", "--out", "copy.json")["slides"],
            1,
        )
        self.assertEqual(self.cli("validate", "--input", "copy.json")["slides"], 1)
        self.server.echo = True
        self.assertIn("credential_in_payload", self.cli("status", code=2))
        self.assertIn("invalid_arguments", self.cli("status", "--secret", KEY, code=2))

    @unittest.skipUnless(importlib.util.find_spec("mcp"), "Install optional MCP SDK")
    def test_official_stdio_client(self):
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client

        async def run():
            env = {
                k: v
                for k, v in os.environ.items()
                if k.startswith("AF_SLIDES_")
                or k
                in ("TMPDIR", "PYTHONPATH", "PYTHONDONTWRITEBYTECODE", "XDG_CACHE_HOME")
            }
            options = StdioServerParameters(
                command=sys.executable,
                args=["-B", "-m", "tools.slide_agent", "mcp"],
                env=env,
            )
            async with (
                stdio_client(options) as (rx, tx),
                ClientSession(rx, tx) as session,
            ):
                await session.initialize()
                tools = await session.list_tools()
                self.assertEqual(len(tools.tools), 9)

                async def call(name, fail=False, **args):
                    result = await session.call_tool("slides_" + name, args)
                    text = result.content[0].text
                    for private in (
                        TOKEN,
                        KEY,
                        "private-notes",
                        "private-excerpt",
                        "private-",
                        "private-material",
                    ):
                        self.assertNotIn(private, text)
                    self.assertEqual(bool(result.isError), fail, text[:120])
                    return text

                await call("status")
                await call("probe", True, provider_id="other")
                await call("probe", provider_id="test")
                await call("validate", deck=DECK, revision=8, out="authored.json")
                chart_deck = json.loads(
                    (Path(__file__).parent / "examples" / "chart-deck.json").read_text()
                )
                await call("validate", deck=chart_deck, revision=8, out="charts.json")
                observed = await call("inspect", input_file="charts.json", index=0)
                self.assertIn("has_chart", observed)
                self.assertIn("transition", observed)
                self.assertNotIn("points", observed)
                self.assertNotIn("series", observed)
                self.assertNotIn("notes", observed)
                await call("export", input_file="charts.json", out="charts.pptx")
                self.assertEqual(self.server.calls[-1][1]["deck"], chart_deck)
                await call(
                    "plan", True, provider_id="test", prompt="Pilot", out="ai.json"
                )
                await call(
                    "plan",
                    provider_id="test",
                    allow_external=True,
                    prompt="Pilot",
                    out="ai.json",
                )
                self.assertEqual(self.server.calls[-1][1]["count"], 0)
                report = await call(
                    "plan",
                    prompt="Review",
                    composition="layers",
                    out="layer.json",
                    material="private-material",
                    provider_id="test",
                    allow_external=True,
                )
                self.assertEqual(
                    json.loads(report)["craft"], {**REVIEW, "layout": "layers"}
                )
                _, body, key = self.server.calls[-1]
                self.assertEqual(body["count"], 1)
                self.assertEqual(body["composition"], "layers")
                self.assertEqual(key, KEY)
                before = len(self.server.calls)
                await call(
                    "plan",
                    True,
                    prompt="Review",
                    composition="auto",
                    count=2,
                    out="invalid.json",
                )
                await call(
                    "plan",
                    True,
                    prompt="Review",
                    composition="auto",
                    mode="rewrite",
                    source_file="layer.json",
                    out="invalid.json",
                )
                self.assertEqual(len(self.server.calls), before)
                self.assertFalse((self.root / "invalid.json").exists())
                await call("export", input_file="authored.json", out="proof.pptx")
                self.assertFalse(self.server.calls[-1][1]["include_notes"])
                await call("import", input_file="proof.pptx", out="copy.json")
                self.assertIn(
                    "Next steps", await call("inspect", input_file="copy.json")
                )
                await call("inspect", True, input_file="../file.json")
                adopted = await call(
                    "brand",
                    input_file="authored.json",
                    template_file="proof.pptx",
                    out="adopted.json",
                )
                self.assertTrue(json.loads(adopted)["has_logo"])
                await call(
                    "brand",
                    True,
                    input_file="authored.json",
                    template_file="../proof.pptx",
                    out="bad.json",
                )
                report = await call("proof", input_file="adopted.json")
                self.assertEqual(json.loads(report)["changed"], [0])
                self.assertNotIn("private-", report)

        asyncio.run(asyncio.wait_for(run(), timeout=120))

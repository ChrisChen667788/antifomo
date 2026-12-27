"""Run a private, in-memory local review desk. Stop with Ctrl+C."""

import argparse
import json
import math
import os
from copy import deepcopy
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import BoundedSemaphore

from forecast_io import ensure, fields, invalid

ROOT = Path(__file__).resolve().parent
MAX_BYTES = 384 * 1024
PAGES = {
    "/": ("hub.html", "text/html"),
    "/hub.css": ("hub.css", "text/css"),
    "/hub.js": ("hub.js", "text/javascript"),
    "/desk": ("review_desk.html", "text/html"),
}
CONCURRENCY = BoundedSemaphore(3)


def catalogue():
    from hub_commercial import tasks as commercial
    from hub_delivery import tasks as delivery
    from hub_evidence import tasks as evidence
    from hub_finance import tasks as finance
    from hub_governance import tasks as governance
    from hub_history import tasks as history
    from hub_learning import tasks as learning
    from hub_radar import tasks as radar
    from hub_sales import tasks as sales
    from hub_tender import tasks as tender

    result = {}
    for area, builder in (
        ("销售跟进", sales),
        ("商机雷达", radar),
        ("商机雷达", history),
        ("投标复核", tender),
        ("售前与商务", commercial),
        ("交付与服务", delivery),
        ("财务与经营", finance),
        ("证据与检索", evidence),
        ("岗位成长", learning),
        ("运营与地区", governance),
    ):
        for key, item in builder().items():
            ensure(key not in result and key.isascii() and key.isidentifier())
            ensure(callable(item["execute"]) and type(item["sample"]) is dict)
            options = item.get("options", {})
            ensure(
                type(options) is dict
                and all(
                    type(k) is str
                    and type(v) is list
                    and v
                    and all(type(n) is str for n in v)
                    for k, v in options.items()
                )
            )
            result[key] = {**item, "group": area}
    return result


def encode(obj):
    return json.dumps(
        obj, ensure_ascii=False, allow_nan=False, separators=(",", ":")
    ).encode("utf-8")


def bounded(data):
    # Avoid deeply nested or unbounded local requests. Never walk filenames.
    pending = [(data, 0)]
    total = 0
    while pending:
        obj, n = pending.pop()
        total += 1
        ensure(n <= 30 and total <= 20000)
        if type(obj) is dict:
            ensure(not {"__proto__", "prototype", "constructor"}.intersection(obj))
            pending.extend((v, n + 1) for v in obj.values())
        elif type(obj) is list:
            pending.extend((v, n + 1) for v in obj)
        elif type(obj) in (float, int):
            ensure(math.isfinite(obj) and abs(obj) <= 9007199254740991)


def execute(tasks, body):
    ensure(0 < len(body) <= MAX_BYTES)
    raw = json.loads(
        body.decode("utf-8"), object_pairs_hook=fields, parse_constant=invalid
    )
    ensure(type(raw) is dict and set(raw) == {"key", "data"})
    key = raw["key"]
    ensure(type(key) is str and key in tasks and type(raw["data"]) is dict)
    bounded(raw)
    result = tasks[key]["execute"](deepcopy(raw["data"]))
    ensure(type(result) is dict)
    result = {name: result[name] for name in ("headline", "columns", "rows", "notes")}
    ensure(
        isinstance(result["headline"], str)
        and type(result["columns"]) is list
        and 1 <= len(result["columns"]) <= 24
    )
    ensure(
        type(result["notes"]) is list
        and all(isinstance(v, str) for v in result["columns"] + result["notes"])
    )
    ensure(type(result["rows"]) is list and len(result["rows"]) <= 2000)
    for row in result["rows"]:
        ensure(isinstance(row, (list, tuple)) and len(row) == len(result["columns"]))
        ensure(all(type(v) in (str, int, float, bool) or v is None for v in row))
    encoded = encode(result)
    ensure(len(encoded) <= 2 * 1024 * 1024)
    return encoded


def server(tasks, port=0):
    from hub_exercises import exercise

    catalog = encode(
        [
            {
                "key": k,
                "exercise": exercise(k),
                "options": t.get("options", {}),
                **{f: t[f] for f in ("title", "group", "summary", "sample")},
            }
            for k, t in tasks.items()
        ]
    )
    pages = {
        url: ((ROOT / file).read_bytes(), mime) for url, (file, mime) in PAGES.items()
    }

    from progress_board import DOC, TRIALS, parse, render

    if set(tasks) == set(TRIALS):
        version_page = render(
            parse((DOC / "README.md").read_text()), available=tasks.keys()
        )
        pages["/roadmap"] = (version_page.encode("utf-8"), "text/html")

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def setup(self):
            super().setup()
            self.connection.settimeout(8)

        def respond(self, status, body=b"{}", mime="application/json"):
            self.send_response(status)
            self.send_header("Content-Type", mime + "; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header(
                "Content-Security-Policy",
                "default-src 'none'; connect-src 'self'; style-src 'self'; script-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"
                if self.path not in ("/desk", "/roadmap")
                else "default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'",
            )
            self.end_headers()
            try:
                self.wfile.write(body)
            except (BrokenPipeError, ConnectionResetError):
                pass  # The user moved on to another task.

        def same_origin(self, write=False):
            host = f"127.0.0.1:{self.server.server_port}"
            if self.headers.get_all("Host") != [host]:
                return False
            origins = self.headers.get_all("Origin")
            return (not write and not origins) or origins == ["http://" + host]

        def do_GET(self):
            if not self.same_origin():
                return self.respond(403)
            if self.path in pages:
                return self.respond(200, *pages[self.path])
            if self.path == "/catalog":
                return self.respond(200, catalog)
            return self.respond(404)

        def do_POST(self):
            if not self.same_origin(True) or self.path != "/review":
                return self.respond(403)
            if (
                len(self.headers.get_all("Content-Type") or []) != 1
                or self.headers.get_content_type() != "application/json"
                or self.headers.get("Transfer-Encoding") is not None
            ):
                return self.respond(415)
            size = self.headers.get("Content-Length", "")
            if (
                len(size) > 7
                or not size.isdecimal()
                or len(self.headers.get_all("Content-Length") or []) != 1
                or not 0 < int(size) <= MAX_BYTES
            ):
                return self.respond(413)
            if not CONCURRENCY.acquire(False):
                return self.respond(503)
            try:
                raw = self.rfile.read(int(size))
                ensure(len(raw) == int(size))
                output = execute(tasks, raw)
            except (
                ValueError,
                TypeError,
                KeyError,
                IndexError,
                ArithmeticError,
                RecursionError,
                TimeoutError,
                AttributeError,
                AssertionError,
                RuntimeError,
            ):
                # Keep input, paths and parser diagnostics out of responses.
                return self.respond(422)
            finally:
                CONCURRENCY.release()
            return self.respond(200, output)

    return ThreadingHTTPServer(("127.0.0.1", port), Handler)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=0)
    parser.add_argument(
        "--open-browser",
        action="store_true",
        help="Open the local URL in your default browser on explicit launch",
    )
    args = parser.parse_args()
    if args.port and not 1024 <= args.port <= 65535:
        parser.error("Choose a free user port or omit the option.")
    os.environ.update(
        DATABASE_URL="sqlite://",
        LLM_PROVIDER="mock",
        STRATEGY_LLM_PROVIDER="mock",
        WECHAT_AGENT_AUTO_START="false",
        WECHAT_URL_SEARCH_ENABLED="false",
        RESEARCH_JOB_WORKER_ENABLED="false",
        PENDING_ITEM_RECOVERY_ENABLED="false",
        LANGSMITH_TRACING="false",
        LANGCHAIN_TRACING_V2="false",
    )
    with server(catalogue(), args.port) as http:
        url = f"http://127.0.0.1:{http.server_port}/"
        print(url, flush=True)
        if args.open_browser:
            import webbrowser

            webbrowser.open(url, new=2)
        try:
            http.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()

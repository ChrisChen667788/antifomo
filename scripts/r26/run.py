"""Replay the R26 trial with disposable credentials and loopback-only servers."""

import argparse
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from contextlib import ExitStack, contextmanager
from pathlib import Path
from urllib.error import URLError

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]


@contextmanager
def serve(cmd, cwd, env, url, log):
    with log.open("w") as stream:
        proc = subprocess.Popen(
            cmd, env=env, cwd=cwd, stdout=stream, stderr=subprocess.STDOUT
        )
        try:
            for _ in range(300):
                if proc.poll() is not None:
                    raise RuntimeError("Local server exited before becoming ready")
                try:
                    with urllib.request.urlopen(url, timeout=3) as res:
                        if res.status == 200:
                            break
                except URLError:
                    time.sleep(0.25)
            else:
                raise RuntimeError("Local server timed out")
            yield
        finally:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(10)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--smoke",
        action="store_true",
        help="Check the fixture, sign-in, document ingestion, navigation and the two-tab write path",
    )
    parser.add_argument(
        "--r27", action="store_true",
        help="Include the R27 keyboard, approval, radar, divider and list probes",
    )
    parser.add_argument(
        "--r32", action="store_true",
        help="Include R27 and the admin, evidence, continuity, mobile and overflow probes",
    )
    parser.add_argument("--next", action="store_true", help="Run the candidate view, bid handoff, mapping rehearsal and clause checks on disposable data")
    parser.add_argument(
        "--r33", action="store_true",
        help="Seed the isolated 80-line tender and check workbench design and interactions",
    )
    parser.add_argument(
        "--r34", action="store_true",
        help="Include R33 checks plus queue density, contacts, approvals and long-bid navigation",
    )
    parser.add_argument(
        "--r34-surfaces", action="store_true",
        help="Rebuild and repeat the full R34 page audit, scroll checks and form interactions only",
    )
    parser.add_argument(
        "--r40", action="store_true",
        help="Run R35–R40 focus, accessibility and task probes plus the R34 baseline",
    )
    parser.add_argument(
        "--r40-only", action="store_true",
        help="Run just the R35–R40 interaction probes on a fresh build",
    )
    pair = parser.add_mutually_exclusive_group()
    pair.add_argument(
        "--r44", action="store_true",
        help="Repeat the R41–44 workflow, viewport, forms, R40 interactions and 102-state audit",
    )
    pair.add_argument(
        "--r44-baseline", action="store_true",
        help="Build the R40 reference UI in a temporary directory for paired tasks",
    )
    pair.add_argument(
        "--r48", action="store_true",
        help="Run R45–48 layout, reading, forms and accessibility checks",
    )
    pair.add_argument(
        "--r48-baseline", action="store_true",
        help="Build the pinned R44 reference for the R48 comparison",
    )
    args = parser.parse_args()
    if args.r44 or args.r44_baseline or args.r48 or args.r48_baseline:
        if any((args.r40, args.r40_only, args.r34_surfaces, args.r34, args.r33)):
            parser.error("Choose one browser suite")
        args.r33 = True
    if args.r40 or args.r40_only:
        if args.r34_surfaces or (args.r40 and args.r40_only):
            parser.error("Choose one browser suite")
        args.r34 = True
    if args.r34_surfaces:
        args.r34 = True
    if args.r34:
        args.r33 = True
    if args.r33 and (args.next or args.r32 or args.r27 or args.smoke):
        parser.error("--r33 uses a fresh, unmodified fixture")
    if args.next and (args.r32 or args.r27 or args.smoke):
        parser.error("--next uses its own isolated fixture")
    if args.r32:
        args.r27 = True
    if args.r27 and args.smoke:
        parser.error("--r27 and --r32 require a full run")
    os.umask(0o077)
    destination = ROOT / "output"
    destination.mkdir(exist_ok=True)
    edition = "next" if args.next else "r32" if args.r32 else "r27" if args.r27 else "r26"
    if args.r33:
        edition = "r34" if args.r34 else "r33"
    if args.r34_surfaces:
        edition = "r34-surfaces"
    if args.r40 or args.r40_only:
        edition = "r40"
    if args.r44 or args.r44_baseline or args.r48 or args.r48_baseline:
        edition = "r44-base" if args.r44_baseline else "r44"
    if args.r48 or args.r48_baseline:
        edition = "r48-base" if args.r48_baseline else "r48"
    out = Path(tempfile.mkdtemp(prefix=f"{edition}-trial-", dir=destination))
    print("Local results", out, flush=True)
    env = {
        k: v
        for k, v in os.environ.items()
        if k
        in {
            "HOME",
            "PATH",
            "TMPDIR",
            "LANG",
            "R26_PLAYWRIGHT",
            "AF_LIVE_TED",
            "AF_LOT_DEMO",
            "R26_CHROME",
            "PLAYWRIGHT_BROWSERS_PATH",
            "NODE_PATH",
        }
    }
    if sys.platform == "darwin":
        env.setdefault(
            "R26_CHROME", "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
        )
    if not env.get("R26_CHROME"):
        raise RuntimeError("Set R26_CHROME to a local Chrome executable")
    with tempfile.TemporaryDirectory(prefix="af-r26-") as tmp, ExitStack() as stack:
        d = Path(tmp)
        with socket.socket() as first, socket.socket() as second:
            for s in (first, second):
                s.bind(("127.0.0.1", 0))
            web, api = (str(sock.getsockname()[1]) for sock in (first, second))
        local = "http://127.0.0.1:"
        env.update(
            R26_TMP=tmp,
            R26_PORTS=f"webport={web}\napiport={api}",
            PYTHONDONTWRITEBYTECODE="1",
            COMMERCIAL_TEAM_MODE="true",
            COMMERCIAL_REFERENCE_REHEARSAL="true" if args.next else "false",
            COMMERCIAL_LOCAL_MODEL="",
            COMMERCIAL_LOCAL_DIGEST="",
            COMMERCIAL_MEMORY_CONFIG_PATH="",
            WECHAT_AGENT_AUTO_START="false",
            PENDING_ITEM_RECOVERY_ENABLED="false",
            RESEARCH_JOB_WORKER_ENABLED="false",
            LANGCHAIN_TRACING_V2="false",
            LANGSMITH_TRACING="false",
            LLM_PROVIDER="mock",
            STRATEGY_LLM_PROVIDER="mock",
            NEXT_TELEMETRY_DISABLED="1",
            NEXT_PUBLIC_COMMERCIAL_REDESIGN_SPACES="*",
            COMMERCIAL_CORS_ORIGINS=local + web,
            NEXT_PUBLIC_API_BASE_URL=local + api,
        )

        def run(cmd, cwd):
            subprocess.run(cmd, cwd=cwd, env=env, check=True)

        run([sys.executable, "-B", HERE / "seed.py", d / "store"], ROOT)
        env.update(DATABASE_URL="sqlite:///" + str(d / "store" / "r5.sqlite"))
        app = d / "app"
        app.mkdir()
        for f in ("src", "public"):
            if (args.r44_baseline or args.r48_baseline) and f == "src":
                # Both arms use this checkout's isolated seed, backend and tools.
                # Only extract the pinned source tree. Do not change the checkout.
                ref = "c866556c31b003bdc258969da26446724130b3c5"
                if args.r48_baseline:
                    ref = "2b6de7b16ce56b7b177f83376c5a798e830266b5"
                with (d / "reference.tar").open("wb") as archive:
                    subprocess.run(
                        ["git", "archive", "--format=tar", ref, "src"],
                        cwd=ROOT, env=env, stdout=archive, check=True,
                    )
                run(["tar", "-xf", str(d / "reference.tar")], app)
            else:
                shutil.copytree(ROOT / f, app / f)
        for f in (
            "package.json",
            "package-lock.json",
            "tsconfig.json",
            "next.config.ts",
            "postcss.config.mjs",
        ):
            shutil.copy(ROOT / f, app / f)
        (app / "node_modules").symlink_to(
            ROOT / "node_modules", target_is_directory=True
        )
        run(["npm", "run", "build", "--", "--webpack"], app)
        stack.enter_context(
            serve(
                [
                    sys.executable,
                    "-B",
                    "-m",
                    "uvicorn",
                    "app.main:app",
                    "--host",
                    "127.0.0.1",
                    "--port",
                    api,
                    "--no-access-log",
                ],
                ROOT / "backend",
                env,
                local + api + "/healthz",
                d / "api.log",
            )
        )
        stack.enter_context(
            serve(
                [
                    "node_modules/.bin/next",
                    "start",
                    "--hostname",
                    "127.0.0.1",
                    "-p",
                    web,
                ],
                app,
                env,
                local + web + "/commercial",
                d / "web.log",
            )
        )
        if args.r33:
            # Devices and tender probes jump to line 74 in the second lot.
            # Import it only into the temporary database created above.
            run(["node", HERE / "long.mjs"], out)
            # Drive the text scaling probe first. A hidden detail pane will
            # not be found by the initial screenshot or static axe checks.
            chrome = env.pop("R26_CHROME")
            if args.r44 or args.r44_baseline or args.r48 or args.r48_baseline:
                suite = HERE.parent / "r44"
                flags = ["--baseline"] if args.r44_baseline else []
                if args.r48:
                    flags = ["--r48"]
                run(["node", suite / "reading.mjs", *flags], out)
                if args.r48:
                    run(["node", HERE.parent / "r48" / "layout.mjs"], out)
                    run(["node", HERE.parent / "r48" / "chapters.mjs"], out)
                if args.r44 or args.r48 or args.r48_baseline:
                    run(["node", suite / "viewport.mjs"], out)
                run(["node", suite / "form.mjs", *flags], out)
                run(["node", suite / "roles.mjs"], out)
                if args.r44 or args.r48:
                    run(["node", HERE.parent / "r40" / "tasks.mjs"], out)
                    run(["node", HERE.parent / "r40" / "verify.mjs", ".", "--tasks-only"], out)
                    run(["node", HERE / "long-ui.mjs"], out)
                    run(["node", HERE.parent / "r33" / "targets.mjs"], out)
                    env["R26_CHROME"] = chrome
                    run(["node", HERE / "audit.mjs", "launch", "full", "axe"], out)
                    if args.r48:
                        env.pop("R26_CHROME", None)
                        for probe in (
                            "r33/glyphs", "r33/continuity", "r33/organization",
                            "r26/devices", "r26/tender-ui", "r32/flow", "r32/bounds",
                        ):
                            run(["node", HERE.parent / (probe + ".mjs")], out)
                        run(["node", HERE.parent / "r32" / "bounds.mjs", "--webkit"], out)
                        run(["node", HERE / "tender-large.mjs"], out)
                        run(["node", HERE.parent / "r33" / "verify.mjs"], out)
                        for probe in ("queue", "scenarios", "admin", "library", "verify"):
                            run(["node", HERE.parent / "r34" / (probe + ".mjs")], out)
                        run(["node", HERE.parent / "r40" / "verify.mjs"], out)
                return
            if args.r40_only:
                run(["node", HERE.parent / "r40" / "tasks.mjs"], out)
                run(["node", HERE.parent / "r40" / "verify.mjs", ".", "--tasks-only"], out)
                return
            if not args.r34_surfaces:
                run(["node", HERE / "tender-large.mjs"], out)
            # Puppeteer uses system Chrome. Other probes run on Playwright.
            env["R26_CHROME"] = chrome
            run(["node", HERE / "audit.mjs", "launch", "full", "axe"], out)
            env.pop("R26_CHROME")
            if args.r34_surfaces:
                for options in ([], ["--webkit"]):
                    run(["node", HERE.parent / "r32" / "bounds.mjs", *options], out)
                run(["node", HERE.parent / "r34" / "admin.mjs"], out)
                run(["node", HERE.parent / "r34" / "library.mjs"], out)
                return
            for probe in (
                "r33/glyphs", "r33/targets", "r33/continuity", "r33/organization",
                "r26/devices", "r26/long-ui", "r26/tender-ui",
                "r32/flow", "r32/bounds",
            ):
                print("Stage", probe, flush=True)
                run(["node", HERE.parent / (probe + ".mjs")], out)
            run(["node", HERE.parent / "r32" / "bounds.mjs", "--webkit"], out)
            if args.r34:
                for probe in ("queue", "scenarios", "admin", "library"):
                    print("Stage", "r34/" + probe, flush=True)
                    run(["node", HERE.parent / "r34" / (probe + ".mjs")], out)
            run(["node", HERE.parent / "r33" / "verify.mjs"], out)
            if args.r34:
                run(["node", HERE.parent / "r34" / "verify.mjs"], out)
            if args.r40:
                run(["node", HERE.parent / "r40" / "tasks.mjs"], out)
                run(["node", HERE.parent / "r40" / "verify.mjs"], out)
            return
        if args.next:
            run(["node", HERE.parent / "next" / "scenarios.mjs"], out)
            return
        stages = ["long", "filter", "continuity", "lifecycle"]
        if not args.smoke:
            stages += [
                "personas",
                "long-ui",
                "tender-ui",
                "tender-large",
                "devices",
                "audit",
            ]
        if args.r27:
            stages.extend(
                "../r27/" + name
                for name in (
                    "review",
                    "detail",
                    "edges",
                    "divider-ui",
                    "divider-access",
                    "terms-review",
                    "list-probe",
                )
            )
        if args.r32:
            stages.extend(
                "../r32/" + name for name in ("admin", "visual", "flow", "mobile", "bounds")
            )
        for stage in stages:
            print("Stage", stage, flush=True)
            run(
                ["node", HERE / (stage + ".mjs")]
                + (["launch", "full", "axe"] if stage == "audit" else [])
                + (["--r27"] if args.r27 and stage == "personas" else []),
                out,
            )
        if args.r32:
            run(["node", HERE.parent / "r32" / "bounds.mjs", "--webkit"], out)


if __name__ == "__main__":
    main()

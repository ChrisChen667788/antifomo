"""Run 48 business checks per isolated macOS worker, offline and during Product search failures."""
from __future__ import annotations

import argparse
from collections import Counter
from contextlib import contextmanager
from dataclasses import replace
from hashlib import sha256
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import importlib.metadata
import importlib.util
import json
import os
from pathlib import Path
import secrets
import shutil
import socket
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Thread
from time import sleep

ARMS = ("offline", "http503", "timeout")


@contextmanager
def endpoint(arm):
    """Only the parent owns a test socket. Every project has a distinct synthetic binding."""
    calls = Counter()
    if arm == "offline":
        yield 0, "", calls
        return
    token = secrets.token_urlsafe(32)

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def do_POST(self):
            if self.headers.get("Authorization") != "Bearer " + token:
                self.send_error(403)
                return
            payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            calls[self.path] += 1
            if self.path == "/product/add":
                cube, = payload["writable_cube_ids"]
                data = [{"cube_id": cube, "memory_id": payload["info"]["antifomo_record_id"]}]
            elif self.path == "/product/search":
                if arm == "http503":
                    self.send_error(503)
                    return
                sleep(1.5)
                data = {"text_mem": []}
            else:
                self.send_error(404)
                return
            response = json.dumps({"code": 200, "data": data}).encode()
            try:
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(response)))
                self.end_headers()
                self.wfile.write(response)
            except (BrokenPipeError, ConnectionResetError):
                pass

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as httpd:
        thread = Thread(target=httpd.serve_forever, daemon=True)
        thread.start()
        try:
            yield httpd.server_port, token, calls
        finally:
            httpd.shutdown()
            thread.join()


def worker(arm, port, output):
    """Run from a disposable source copy with Python user-site and environment imports disabled."""
    assert sys.flags.isolated and bool(port) == (arm != "offline")
    assert not shutil.which("memos") and not shutil.which("node")
    with socket.socket() as test:
        try:
            test.bind(("127.0.0.1", 0))
        except PermissionError:
            pass
        else:
            raise RuntimeError("The OS network sandbox did not block a listener")
    connections = Counter()

    def audit(event, args):
        if event == "socket.connect":
            if port and args[1] == ("127.0.0.1", port):
                connections["synthetic"] += 1
            else:
                connections["forbidden"] += 1
                raise PermissionError("Unexpected socket target")

    sys.addaudithook(audit)
    sys.path.insert(0, str(Path(__file__).parent))
    sys.argv = [sys.argv[0], "--mode", "candidate", "--out", str(output)]
    packages = ("memos", "memos_sdk", "memos_local", "memmy")
    assert not any(importlib.util.find_spec(name) for name in packages)
    assert not [d.name for d in importlib.metadata.distributions() if d.name and "memos" in d.name.lower()]
    from r14_team_cycle import (
        ARTIFACTS, CASES, ROLES, app, check, enable_plugin, instructions,
        read_outputs, review_procedure, run,
    )

    assert not app.state.commercial_memory_runtime.bindings
    cards_used = []
    counts = Counter()
    addresses = (f"http://127.0.0.1:{port}", os.environ.pop("SYNTHETIC_TRIAL_AUTH", ""))

    def exercise(day, i, c, request, space):
        sales, sa = f"s{i}", f"a{i}"
        authors = ["service", sales, sa, "delivery"]
        reviewers = ["delivery", "delivery", sales, sa]
        consumers = [sales, sa, "delivery", "service"]
        w = c["w"]
        project = w["op"]["id"]
        root = f"/api/commercial/spaces/{space}/memories"
        suffix = "?project_id=" + project

        def send(actor, method, path, body=None):
            return check(request(actor, method, path, body))

        def recall(k, text, assisted):
            payload = {"query": text, "limit": 4}
            if assisted:
                payload["use_providers"] = True
            data = send(consumers[k], "POST", root + "/recall" + suffix, payload)
            if assisted and data["reason"] in ("concrete_fact", "different_decisions"):
                assert data["provider_status"] == {} and not data["items"]
                counts["blocked_before_remote"] += 1
                # Independently exercise the omitted fault probe with an allowed procedure.
                fallback = instructions(i)[k][0]
                assert text != fallback
                assert recall(k, fallback, True)
                return []
            assert data["provider_status"] == ({"memos": "unavailable_local_fallback"} if assisted else {}), (data["provider_status"],data["route"],data["reason"],k)
            assert all(item["retrieval_mode"] == "local_lexical" for item in data["items"])
            counts["explicit_fallback" if assisted else "default_local"] += 1
            return data["items"]

        if day == 0:
            signal = send(sa, "GET", "/api/intelligence/signals/" + w["notice"]["id"])
            assert signal["revision_id"] == w["notice"]["revision_id"]
            evidence = {"resource_type": "evidence", "resource_id": signal["revision_id"],
                        "revision": signal["version"], "content_digest": signal["content_sha256"]}
            if port:
                enable_plugin(send, i, space, project, evidence, addresses)
                runtime = app.state.commercial_memory_runtime
                binding = runtime.bindings[-1].model_copy(update={
                    "timeout_seconds": 0.35, "cube_id": f"outage-project-{i}", "remote_user_id": f"team-{i}",
                })
                runtime = replace(runtime, bindings=(*runtime.bindings[:-1], binding))
                app.state.commercial_memory_runtime = runtime
            cfg = send(sa, "GET", root + "/configuration" + suffix)
            assert cfg["configured_providers"] == (["memos"] if port else [])
            assert not cfg["external_calls_default"] and cfg["local_source_guard_configured"]
            c["cards"] = []
            for k, (_, applies, stop, instruction) in enumerate(instructions(i)):
                text = (f"适用岗位：{ROLES[k]}\n适用情形：{applies}\n停止或转人工的条件：{stop}\n"
                        f"办理步骤：\n{instruction}\n交给下一岗的产物：{ARTIFACTS[k]}")
                card = send(authors[k], "POST", root + "/candidates" + suffix, {
                    "audience": "project", "destination": "memos" if port else "local", "kind": "procedure",
                    "idempotency_key": f"r15-{i}-{k}", "content": text, "source_refs": [evidence],
                })
                c["cards"].append(card)
            return
        if day == 1:
            for k, card in enumerate(c["cards"]):
                url = root + "/" + card["id"]
                accepted = review_procedure(request, authors[k], reviewers[k], url, card, suffix)
                assert accepted["status"] == "approved"
                assert accepted["reviewer_user_id"] != accepted["owner_user_id"]
                assert len({authors[k], reviewers[k], consumers[k]}) == 3
                counts["approved"] += 1
                if port:
                    receipt = send(reviewers[k], "POST", url + "/publish" + suffix)
                    assert receipt["status"] == "written" and receipt["remote_id_count"] == 1
                    counts["published_to_double"] += 1
            return
        if day == 5:
            bundle = request(sa, "GET", w["url"] + "/download?receipt_id=" + c["receipt"]["id"])
            assert bundle.is_success and sha256(bundle.content).hexdigest() == c["receipt"]["sha256"]
            c["export"] = bundle.text
            return
        if day not in (2, 4, 7, 9):
            return
        k = (2, 4, 7, 9).index(day)
        question = CASES[i - 1][k + 2]
        keyword = instructions(i)[k][0]
        target = c["cards"][k]
        natural = recall(k, question, bool(port))
        targeted = recall(k, keyword, bool(port))
        if port:
            # Per-request opt out while the failed connector remains configured.
            assert targeted == recall(k, keyword, False)
        assert targeted and targeted[0]["id"] == target["id"]
        first_right = bool(natural and natural[0]["id"] == target["id"])
        selected = natural[0] if first_right else targeted[0]
        assert all(selected[f] == target[f] for f in ("content", "content_digest", "source_refs"))
        assert {r["id"] for r in natural + targeted} <= {r["id"] for r in c["cards"]}
        step = selected["content"].split("办理步骤：\n")[1].split("\n交给")[0]
        c.setdefault("steps", []).append(step)
        cards_used.append({"project": i, "role": ROLES[k], "output": ARTIFACTS[k],
                           "natural": "correct" if first_right else ("wrong" if natural else "empty"),
                           "keyword_first": True, "adopted": "natural" if first_right else "scripted_keyword",
                           "step_sha256": sha256(step.encode()).hexdigest()})
        if k == 0:
            c["meeting_next_action"] = step
        elif k == 1:
            w["clause"]["check"] = step
        elif k == 2:
            c["handoff_review"] = step
        else:
            path = c["root"] + "/service-cases/" + c["case"]
            case = send("service", "GET", path)
            send("service", "POST", path + "/events", {
                "expected_revision": case["revision"], "action": "respond",
                "note": step, "idempotency_key": f"r15-respond-{i}",
            })
            outputs = read_outputs(c, send, sa)
            assert outputs == c["steps"] and all(item not in c["export"] for item in outputs)
            counts["reread_excluded_from_export"] += len(outputs)

    result = run(Path.cwd(), before_day=exercise)
    assert len(result["tasks"]) == 48 and all(t["success"] for t in result["tasks"])
    assert len(cards_used) == counts["approved"] == counts["reread_excluded_from_export"] == 16
    assert counts["explicit_fallback"] == (32 if port else 0)
    assert counts["default_local"] == (16 if port else 32)
    assert connections["forbidden"] == 0 and connections["synthetic"] == (48 if port else 0)
    assert all(batch["http"] == {200: 80} for batch in result["load"])
    assert result["retry_burst"]["persisted_per_command"] == [1, 1, 1, 1]
    assert not any(k.split(".")[0] in packages for k in sys.modules)
    result.update(
        arm=arm, seed="R15-outage-with-R14-questions", cards_used=cards_used, counts=dict(counts),
        network="deny network*; allow exact loopback test port" if port else "deny network*",
        forbidden_connects=connections["forbidden"], synthetic_connects=connections["synthetic"],
        no_memos_package_or_cli=True, node_absent_from_path=True, listener_bind_denied=True,
        langgraph=importlib.metadata.version("langgraph"),
        scope="In-process FastAPI, fresh migrated SQLite, 10 scripted identities, mock models. No real staff, no MemOS server.",
    )
    output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")


def main():
    if not __debug__:
        raise RuntimeError("Run without -O")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", required=True, type=Path, help="Directory for scoped trial receipts")
    parser.add_argument("--worker", choices=ARMS, help=argparse.SUPPRESS)
    parser.add_argument("--port", type=int, default=0, help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.worker:
        worker(args.worker, args.port, args.out)
        return
    if not Path("/usr/bin/sandbox-exec").is_file():
        raise SystemExit("macOS sandbox-exec is required; do not substitute an unsandboxed run")
    root = Path(__file__).resolve().parents[1]
    args.out.mkdir(parents=True, exist_ok=True)
    receipts = {}
    with TemporaryDirectory(prefix="af-outage-", dir="/tmp") as tmp:
        checkout = Path(tmp)
        for part in ("backend/app", "backend/alembic"):
            shutil.copytree(root / part, checkout / part, ignore=shutil.ignore_patterns("__pycache__", ".env*", "*.db"))
        for part in ("backend/alembic.ini", "scripts/r13_team_trial.py", "scripts/r14_team_cycle.py",
                     "scripts/r15_local_outage.py", "backend/tests/test_commercial_r12_bid.py",
                     "backend/tests/test_commercial_r7_radar.py", "backend/tests/test_r5_commercial_journey.py",
                     "backend/tests/test_commercial_memory_role_workflows.py"):
            (checkout / part).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(root / part, checkout / part)
        for arm in ARMS:
            with TemporaryDirectory(dir=tmp) as work, endpoint(arm) as (port, token, calls):
                policy = "(version 1)(allow default)(deny network*)"
                if port:
                    policy += f'(allow network-outbound (remote ip "localhost:{port}"))'
                target = Path(work) / "result.json"
                subprocess.run(["/usr/bin/sandbox-exec", "-p", policy, sys.executable, "-I",
                                str(checkout / "scripts/r15_local_outage.py"), "--worker", arm,
                                "--port", str(port), "--out", str(target)], cwd=work, check=True, env={
                    "HOME": work, "TMPDIR": work, "PATH": "/usr/bin:/bin", "LANG": "en_US.UTF-8",
                    "SYNTHETIC_TRIAL_AUTH": token, "PYTHONNOUSERSITE": "1",
                })
                result = json.loads(target.read_text())
                assert dict(calls) == ({"/product/add": 16, "/product/search": 32} if port else {})
                result["observed_http_requests"] = dict(calls)
                (args.out / f"{arm}.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
                receipts[arm] = result
                print(arm, result["counts"], result["status_codes"], flush=True)
    assert all(r["tasks"] == receipts["offline"]["tasks"] for r in receipts.values())
    assert all(r["cards_used"] == receipts["offline"]["cards_used"] for r in receipts.values())
    summary = {arm: {"passed": sum(t["success"] for t in r["tasks"]), "attempted": len(r["tasks"]),
                     "natural": dict(Counter(c["natural"] for c in r["cards_used"])),
                     "http_calls_to_double": r["observed_http_requests"], **r["counts"]}
               for arm, r in receipts.items()}
    (args.out / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n")


if __name__ == "__main__":
    main()

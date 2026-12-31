"""Headless console acceptance on one ephemeral database, never an existing account."""

import contextlib
import json
import os
import socket
import sys
import tempfile
import threading
from pathlib import Path


def serve():
    if (
        os.getenv("AF_ENTERPRISE_TEST") != "1"
        or os.getenv("WECHAT_AGENT_AUTO_START") != "false"
        or sys.stdout.isatty()
    ):
        raise SystemExit("Run via enterprise_browser.mjs with isolated tests enabled.")
    with (
        tempfile.TemporaryDirectory() as folder,
        contextlib.redirect_stdout(sys.stderr),
    ):
        os.environ.update(
            DATABASE_URL="sqlite:///" + folder + "/empty.db",
            COMMERCIAL_TEAM_MODE="true",
            RESEARCH_JOB_WORKER_ENABLED="false",
            PENDING_ITEM_RECOVERY_ENABLED="false",
        )
        sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "backend/tests"))
        import uvicorn
        from app.main import app
        from enterprise_app import create_app
        from pytest import MonkeyPatch
        from test_enterprise_team import session
        from test_r5_commercial_journey import migrated_team

        with (
            MonkeyPatch.context() as m,
            contextlib.closing(
                migrated_team("sqlite:///" + folder + "/clean.db", m)
            ) as data,
        ):
            team = next(data)
            url, auth = session(team)
            if os.getenv("AF_BROWSER_LINKED") == "1":
                if os.getenv("AF_BROWSER_GENERATION") in ("17", "18", "19", "20"):
                    from test_enterprise_semantic_team import exercise
                elif os.getenv("AF_BROWSER_GENERATION") in ("15", "16"):
                    from test_enterprise_retrieval_team import exercise
                elif os.getenv("AF_BROWSER_GENERATION") in ("13", "14"):
                    from test_enterprise_resolution_team import exercise
                elif os.getenv("AF_BROWSER_GENERATION") in ("11", "12"):
                    from test_enterprise_assurance_team import exercise
                elif os.getenv("AF_BROWSER_GENERATION") == "10":
                    from test_enterprise_operations_team import exercise
                else:
                    from test_enterprise_field_team import exercise

                exercise(team, url, auth, preview=True)
            candidate = create_app(
                "LAB",
                generation=int(os.getenv("AF_BROWSER_GENERATION", "6")),
                spaces=[team[1]["space"]],
            )
            candidate.dependency_overrides.update(app.dependency_overrides)
            server = uvicorn.Server(
                uvicorn.Config(
                    candidate, log_level="error", access_log=False, lifespan="off"
                )
            )
            with socket.socket() as sock:
                sock.bind(("127.0.0.1", 0))
                sock.listen()
                thread = threading.Thread(
                    target=server.run, kwargs={"sockets": [sock]}, daemon=True
                )
                thread.start()
                try:
                    # Deliver the one-use session through the parent process pipe only.
                    print(
                        json.dumps(
                            {
                                "project": url.split("/")[4],
                                "token": auth["admin"]["authorization"].split()[1],
                                **(
                                    {
                                        "editor": auth["editor"][
                                            "authorization"
                                        ].split()[1]
                                    }
                                    if os.getenv("AF_BROWSER_GENERATION")
                                    in (
                                        "8",
                                        "9",
                                        "10",
                                        "11",
                                        "12",
                                        "13",
                                        "14",
                                        "15",
                                        "16",
                                        "17",
                                        "18",
                                        "19",
                                        "20",
                                    )
                                    else {}
                                ),
                                "port": sock.getsockname()[1],
                            }
                        ),
                        file=sys.__stdout__,
                        flush=True,
                    )
                    sys.stdin.readline()
                finally:
                    server.should_exit = True
                    thread.join(15)


if __name__ == "__main__":
    serve()

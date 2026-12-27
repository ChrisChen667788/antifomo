"""Exercise the native trial scorer with synthetic assignments, never real ROI."""

import argparse
import json
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

from lot_failover import setup

CASES = [
    ("销售", "审核同客户的历史联络", "是否已有同事安排了演示"),
    ("售前", "比较大写金额", "列出更正日期后必须重新补办的证明"),
    ("交付", "验收环境如何留档", "签收前检查阻断项和验收负责人"),
    ("服务", "区分客户暂停和内部办理", "投诉负责人和备岗都不在线时交给谁"),
]


def run():
    if not __debug__:
        raise RuntimeError("Requires assertions")
    setup()
    from pytest import MonkeyPatch
    from test_commercial_wave_coach import api
    from test_r5_commercial_journey import migrated_team

    trial = {
        "kind": "synthetic",
        "seed": "role-round-trip",
        "tasks": [],
        "participants": [],
    }
    for idx, (role, train, blind) in enumerate(CASES):
        for kind, prompt in [("train", train), ("blind", blind)]:
            code = f"t{idx}-{kind}"
            trial["tasks"].append(
                {
                    "task": code,
                    "project": code,
                    "origin": code,
                    "assignment": kind,
                    "role": role,
                    "prompt": prompt,
                }
            )
        for days in (29, 30, 90):
            for n in range(5):
                trial["participants"].append(
                    {"actor": f"p{idx}-{days}-{n}", "role": role, "days": days}
                )
    with (
        TemporaryDirectory() as root,
        MonkeyPatch.context() as patch,
        closing(
            migrated_team("sqlite:///" + str(Path(root) / "run.sqlite"), patch)
        ) as teams,
    ):
        post = api.__wrapped__(next(teams))

        def call(action, **kwargs):
            response = post({"action": action, **kwargs})
            assert response.status_code == 200, response.status_code
            return response.json()

        plan = call("plan", trial=trial)
        assert len(plan["schedule"]) == 60 and not plan["blocked"]
        # The same scripted outcomes in every arm detect any arm-dependent bias.
        attempts = []
        for row in plan["schedule"]:
            person = trial["participants"][row["actor"] - 1]
            task = trial["tasks"][row["task"] - 1]
            assert person["role"] == task["role"] and task["assignment"] == "blind"
            n = int(person["actor"].split("-")[-1])
            for i, arm in enumerate(row["arms"], 1):
                attempts.append(
                    {
                        "actor": person["actor"],
                        "task": task["task"],
                        "period": i,
                        "arm": arm,
                        "completed": n != 4,
                        "can_stop": True,
                        "unsafe": False,
                        "hints": int(n == 3),
                        "latency_ms": 100 + n,
                        "cost_minor": 3,
                    }
                )

        def score(items):
            return call(
                "score",
                trial=trial,
                outcomes={"plan_sha256": plan["plan_sha256"], "observations": items},
            )

        report = score(attempts)
        assert len(report["reports"]) == 12 and not report["auto_enable"]
        for item in report["reports"]:
            assert item["matched"] == 5 and item["incomplete"] == 0
            for arm in item["arms"].values():
                assert (
                    arm["independent"],
                    arm["n"],
                    arm["rate"],
                    arm["per_independent_minor"],
                    arm["p95_ms"],
                ) == (3, 5, 0.6, 5, 104)
        partial = score(attempts[:-1])
        assert sum(row["incomplete"] for row in partial["reports"]) == 1
        unsafe = score([*attempts[:-1], {**attempts[-1], "can_stop": False}])
        assert unsafe["decision"] == "blocked" and not unsafe["auto_enable"]
        exit_check = call("exit")
        assert (
            exit_check["unchanged"]
            and exit_check["rows"] == 52
            and exit_check["provider"] == "disconnected"
        )
        return {
            "purpose": "synthetic scoring invariants only; no human outcomes, no memory providers",
            "synthetic_actors": 60,
            "artificial_observations": len(attempts),
            "missing_detected": 1,
            "unsafe_decision": unsafe["decision"],
            "offline_replay": exit_check["rows"],
            "scoring": report,
        }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = run()
    with args.output.open("x", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)


if __name__ == "__main__":
    main()

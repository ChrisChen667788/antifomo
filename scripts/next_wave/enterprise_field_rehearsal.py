"""Rehearse the multi-folder report with synthetic data only; never processes a real tenant."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory

from enterprise_field_report import summarize
from enterprise_fieldcheck import KINDS, run, visible
from enterprise_finder import search
from forecast_io import ensure
from test_enterprise_ops import WORKER, context


def sample(folder, name):
    c = context()
    c.update(project=f"fixture-{name}")
    c["_practice_search"] = lambda arm, q, role: search(
        {"_generation": 16 if arm == "baseline" else 18}, q, role
    )
    peer = {**c, "actor": WORKER}
    s = {}
    run(c, s, {"action": "open", "hours": 2, "kind": KINDS[0], "reviewer": WORKER})
    run(
        peer,
        s,
        {"action": "confirm", "stamp": visible(peer, s)["stamp"], "consent": True},
    )
    path = Path(__file__).with_name(f"enterprise_unseen_{name}.json")
    questions = json.loads(path.read_text())
    folder.mkdir()
    stamp = visible(peer, s)["stamp"]
    for i, (q, y) in enumerate(questions.items()):
        result = run(
            peer,
            s,
            {
                "action": "compare",
                "stamp": stamp,
                "question": q,
                "role": "交付",
                "expected": y.split(),
                "redacted": True,
            },
        )
        raw = json.dumps(
            {"version": 1, "verified_real": False, **result}, ensure_ascii=False
        )
        ensure(q not in raw and q not in str(s))
        (folder / f"{i}.json").write_text(raw, encoding="utf8")
    ensure(stamp == visible(peer, s)["stamp"])


def main():
    with TemporaryDirectory() as td:
        folders = []
        for name in ("sales", "service", "challenge"):
            folder = Path(td) / name
            sample(folder, name)
            folders.append(folder)
        report = summarize(folders, KINDS[0])
        ensure(
            report["files"] == 180 and report["folders"] == 3 and td not in str(report)
        )

        def reject(group, kind=KINDS[0]):
            try:
                summarize(group, kind)
            except ValueError:
                return
            raise AssertionError("invalid samples accepted")

        reject(folders[:1])
        reject([folders[0], folders[0]])
        reject(folders, KINDS[1])
        file = folders[-1] / "59.json"
        row = json.loads(file.read_text())
        for wrong in [
            {"question": "drop"},
            {"verified_real": True},
            {"kind": KINDS[1]},
            {"expected": ["unlisted"]},
        ]:
            file.write_text(json.dumps({**row, **wrong}))
            reject(folders)
        target = row["comparison"]["candidate"]
        target["exact"] = not target["exact"]
        file.write_text(json.dumps(row))
        reject(folders)
        print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

"""Generate a portable roadmap from the checked-in table. No external requests."""

import argparse
import html
import re
from pathlib import Path

HERE = Path(__file__).resolve().parent
DOC = HERE.parents[1] / "docs/next-wave"
ROW = re.compile(r"\| (\d+) \| ([^ |]+) \| ([^|]+) \| ([^|]+) \| (.+) \|")
LINK = re.compile(r"\[([^\]]+) ([0-9a-f]{7,40})\]\(([a-z-]+\.md)\)")
VERSION = re.compile(r"(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)(?:-rc\.([1-9]\d*))?")
STATES = [
    "本地候选",
    "前端预览",
    "离线预览",
    "本机联调",
    "交互原型",
    "隔离通过",
    "待验收",
]


def parse(raw, directory=DOC):
    entries = []
    group = ""
    last = None
    for line in raw.splitlines():
        if line.startswith("### "):
            group = line[4:].strip()
            continue
        if not (match := ROW.fullmatch(line)):
            continue
        i, version, title, test, mark = match.groups()
        semver = VERSION.fullmatch(version)
        if not semver or not group or int(i) != len(entries) + 1:
            raise ValueError("bad row or group")
        major, minor, patch, rc = semver.groups()
        key = (int(major), int(minor), int(patch), rc is None, int(rc or 0))
        if last and key <= last:
            raise ValueError("release order")
        last = key
        evidence = commit = ""
        if target := LINK.fullmatch(mark):
            state, commit, file = target.groups()
            evidence = (directory / file).read_text()
            if not evidence.strip():
                raise ValueError("empty evidence")
        else:
            state = mark
        if state not in STATES or not evidence:
            raise ValueError("invalid state")
        entries.append((i, major, version, group, title, test, state, commit, evidence))
    if len(entries) != 200 or len({item[4] for item in entries}) != len(entries):
        raise ValueError("missing or duplicate deliverable")
    return entries


# A single example can exercise several criteria. Links are only included
# in the server view and never imply that a version is approved.
TRIALS = {
    "historical": ["6.48"],
    "reading": ["4.10", "4.12"],
    "retrieval": ["4.21", "4.24"],
    "context": ["4.32"],
    "mentor": ["4.41", "4.43", "4.49"],
    "training": ["4.44", "6.30", "6.31", "6.32", "6.33", "6.34", "6.35", "6.36"],
    "cohorts": ["4.45", "4.46", "6.37", "6.39"],
    "ops": ["5.41"],
    "guarded": ["6.4", "6.5"],
    "locale": ["6.13", "6.14", "6.15"],
    "handoff": ["3.5"],
    "contacts": ["3.6"],
    "silence": ["3.9"],
    "forecast": ["3.10"],
    "procurement": ["3.12", "3.13", "3.14", "3.15"],
    "qualification": ["3.16", "3.17"],
    "funnel": ["3.19", "3.20"],
    "clauses": ["3.21", "3.22"],
    "amendment": ["3.23", "3.24"],
    "quote": ["3.25", "3.26"],
    "seals": ["3.27"],
    "kickoff": ["3.31", "3.32", "3.33"],
    "service": ["3.36", "3.37"],
    "retention": ["4.6", "4.7"],
    "partner": ["5.5", "5.7", "5.9"],
    "pipeline": ["5.11", "5.19"],
    "commerce": ["5.23", "5.24"],
    "settlement": ["5.25", "5.26", "5.27", "5.28"],
    "capacity": ["5.30", "5.31"],
    "benefit": ["5.38", "5.39"],
}


def render(rows, available=()):
    chunks = []
    available = set(available)
    targets = {
        short + ".0": key
        for key, versions in TRIALS.items()
        if key in available
        for short in versions
    }
    if available - set(TRIALS) or targets.keys() - {row[2] for row in rows}:
        raise ValueError("invalid trial mapping")
    for row in rows:
        index, major, version, group, title, check, state, commit, evidence = [
            html.escape(s) for s in row
        ]
        link = (
            f"<details><summary>查看实施范围 · {commit}</summary><pre>{evidence}</pre></details>"
            if evidence
            else "<small>需要冻结同一个发布提交，重新完成升级及回退验证。</small>"
        )
        if key := targets.get(version):
            link += f'<a class="trial" href="/#task-{key}" target="_blank" rel="noopener">试用相关场景 ↗</a>'
        if available and major == "6" and 20 <= int(version.split(".")[1]) <= 29:
            link += '<a class="trial" href="/desk" target="_blank" rel="noopener">打开标书复核台 ↗</a>'
        chunks.append(
            f'<article data-stage="{state}" data-major="{major}"><header><span>{index.zfill(3)}</span><strong>{version}</strong></header><div><small>{group}</small><h2>{title}</h2><p>{check}</p>{link}</div><aside>{state}</aside></article>'
        )
    template = (HERE / "progress_board.html").read_text()
    options = "".join(f"<option>{s}</option>" for s in STATES)
    cards = "".join(
        f"<div><dt>{s}</dt><dd>{sum(r[6] == s for r in rows)}</dd></div>"
        for s in STATES
    )
    return (
        template.replace("$CARDS", cards)
        .replace("$STATES", options)
        .replace("$BODY", "".join(chunks))
    )


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("destination", type=Path)
    args = cli.parse_args()
    page = render(parse((DOC / "README.md").read_text()))
    with args.destination.open("x", encoding="utf-8") as out:
        out.write(page)

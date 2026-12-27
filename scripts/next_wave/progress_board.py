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
STATES = ["本地候选", "前端预览", "离线预览", "交互原型", "隔离通过", "待验收"]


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
        if state not in STATES or (not evidence and state != "待验收"):
            raise ValueError("invalid state")
        entries.append((i, major, version, group, title, test, state, commit, evidence))
    if len(entries) != 200 or len({item[4] for item in entries}) != len(entries):
        raise ValueError("missing or duplicate deliverable")
    return entries


def render(rows):
    chunks = []
    for row in rows:
        index, major, version, group, title, check, state, commit, evidence = [
            html.escape(s) for s in row
        ]
        link = (
            f"<details><summary>查看实施范围 · {commit}</summary><pre>{evidence}</pre></details>"
            if evidence
            else "<small>需要冻结同一个发布提交，重新完成升级及回退验证。</small>"
        )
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

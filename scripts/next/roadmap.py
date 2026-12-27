"""Check the 200 candidate entries and render a standalone, searchable review copy."""

import html
import json
import re
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DOC = ROOT / "docs" / "next"
OUT = ROOT / "output" / "v3" / "roadmap.html"
LINK = re.compile(r"\[([^]]+)\]\(([^)]+)\)")
VERSION = re.compile(r"^\| (\d+\.\d+\.\d+) \|")


ENTRY = re.compile(r"^\|\s*([345]\.\d+)(?:\.0)?\s*\|")


def evidence(doc=DOC):
    rows = {}
    for path in sorted(doc.glob("v[345]-*.md")):
        for i, raw in enumerate(path.read_text().splitlines(), 1):
            match = ENTRY.match(raw)
            if not match:
                continue
            version = match[1] + ".0"
            cells = [v.strip() for v in raw.strip().strip("|").split("|")]
            if (
                version in rows
                or len(cells) != 3
                or not all(cells)
                or not path.name.startswith("v" + version[0] + "-")
            ):
                raise ValueError(
                    f"Invalid or duplicate record {version} in {path.name}:{i}"
                )
            rows[version] = {
                "本地进度": cells[1],
                "仍需验证或补齐": cells[2],
                "记录来源": path.name,
            }
    expected = {f"{major}.{i}.0" for major in (3, 4, 5) for i in range(60)}
    if set(rows) != expected:
        raise ValueError(
            f"Incorrect coverage: {sorted(expected.symmetric_difference(rows))}"
        )
    return rows


def grid():
    actual = evidence()
    for major in range(2, 6):
        path = DOC / f"v{major}.md"
        rows = {}
        for raw in path.read_text().splitlines():
            match = VERSION.match(raw)
            if not match:
                continue
            version = match[1]
            cells = [c.strip() for c in raw.strip("|").split("|")]
            if (
                len(cells) != (5 if major == 5 else 6)
                or not all(cells)
                or version in rows
            ):
                raise ValueError(f"Malformed or duplicate {version}")
            rows[version] = cells[1:]
        expected = [
            f"{major}.{i}.0" for i in (range(305, 325) if major == 2 else range(60))
        ]
        if list(rows) != expected:
            raise ValueError(f"Missing, extra or out-of-order releases in {path}")
        for version, values in rows.items():
            stage = "local" if major == 2 else "partial"
            labels = (
                ["前端", "服务与数据", "依赖", "验收"]
                if major != 5
                else ["依赖与实现", "正向验收", "反向验收"]
            )
            title = LINK.sub(r"\1", values[0])
            details = dict(zip(labels, values[1:], strict=True))
            if version in actual:
                details = {**actual[version], **details}
            yield version, stage, title, details


def validate():
    for md in DOC.glob("*.md"):
        for _, href in LINK.findall(md.read_text()):
            if (
                not href.startswith(("http://", "https://", "#"))
                and not (md.parent / href.split("#")[0]).resolve().is_file()
            ):
                raise FileNotFoundError(f"{md.name} -> {href}")


def render(rows=None):
    if rows is None:
        rows = list(grid())
    counts = Counter(row[1] for row in rows)
    labels = {"local": "本地实现", "partial": "部分实现", "planned": "待开发"}
    cards = []
    for version, stage, title, values in rows:
        body = "".join(
            f"<dt>{k}</dt><dd>{html.escape(v)}</dd>" for k, v in values.items()
        )
        cards.append(
            f'<details data-stage="{stage}" data-major="{version[0]}"><summary><code>{version}</code><b>{html.escape(title)}</b><span>{labels[stage]}</span></summary><dl>{body}</dl></details>'
        )
    return (
        Path(__file__)
        .with_name("roadmap.html")
        .read_text()
        .replace(
            "<!--progress-->",
            f"共 {len(rows)} 项候选。本地实现 {counts['local']} 项，部分实现 {counts['partial']} 项。展开可对照原定验收、工程进度与缺口。均未按版本发布。",
        )
        .replace("<!--records-->", "\n".join(cards))
    )


if __name__ == "__main__":
    validate()
    rows = list(grid())
    content = render(rows)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(content)
    OUT.with_suffix(".json").write_text(
        json.dumps(
            [
                {"version": v, "stage": stage, "title": title, "details": details}
                for v, stage, title, details in rows
            ],
            ensure_ascii=False,
            indent=2,
        )
        + "\n"
    )
    print("Validated the 200 candidate releases and local links. Review copy:", OUT)

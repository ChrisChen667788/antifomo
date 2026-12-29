"""Build paired, text-matched offline trials from twelve fictional projects."""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
from pathlib import Path

from .catalog import save
from .contest_cases import _topics
from .contest_render import _inspect

# Two separate briefs in each vertical. These are not independent real customers.
BRIEFS = (
    (
        "travel",
        "酒店改期",
        "预订部",
        "前台",
        "预订确认单",
        "改期细则",
        "预订系统",
        "团体订单的入住日有调整",
    ),
    (
        "industrial",
        "设备保养",
        "设备科",
        "技术员",
        "保养单",
        "保养规程",
        "设备台账",
        "产线停机窗口缩短",
    ),
    (
        "mobility",
        "行李补运",
        "地服组",
        "地勤员",
        "行李存根",
        "补运办法",
        "行李系统",
        "中转行李未能同机抵达",
    ),
    (
        "education",
        "实验室预约",
        "教务组",
        "助教",
        "预约单",
        "开放细则",
        "预约平台",
        "跨院系开放新增晚间场次",
    ),
    (
        "energy",
        "电表换装",
        "计量组",
        "装表员",
        "交接单",
        "换装规程",
        "表计系统",
        "旧表拆除前需要保存读数",
    ),
    (
        "cloud",
        "账号回收",
        "安全组",
        "管理员",
        "离岗单",
        "账号规范",
        "身份平台",
        "离岗后仍有遗留权限",
    ),
    (
        "industrial",
        "备件领用",
        "仓储组",
        "库管员",
        "领料单",
        "领用标准",
        "库存系统",
        "夜班出现跨库领料",
    ),
    (
        "travel",
        "会场预订",
        "会务组",
        "接待员",
        "场地确认单",
        "预订办法",
        "会务平台",
        "同一会场出现时段冲突",
    ),
    (
        "education",
        "课程学分认定",
        "教研组",
        "教务员",
        "课程证明",
        "认定办法",
        "教学平台",
        "学生申请转入外校学分",
    ),
    (
        "mobility",
        "失物招领",
        "站务组",
        "值班员",
        "领取回执",
        "保管细则",
        "失物台账",
        "乘客可跨站领取遗失物品",
    ),
    (
        "cloud",
        "租户扩容",
        "运维组",
        "工程师",
        "扩容申请单",
        "资源配额表",
        "资源平台",
        "大促前需要临时调高配额",
    ),
    (
        "energy",
        "风机检修",
        "运检组",
        "巡检员",
        "检修单",
        "安全规程",
        "风场平台",
        "沿海风场即将进入大风季",
    ),
)
ROLES = (
    "delivery",
    "sales",
    "service",
    "sales",
    "review",
    "delivery",
    "service",
    "management",
    "service",
    "management",
    "management",
    "delivery",
    "service",
    "review",
    "review",
    "delivery",
    "presales",
    "presales",
    "presales",
    "presales",
)
CUES = (
    "handover",
    "decision",
    "general",
    "general",
    "decision",
    "handover",
    "service",
    "decision",
    "service",
    "decision",
    "decision",
    "handover",
    "service",
    "acceptance",
    "acceptance",
    "handover",
    "architecture",
    "architecture",
    "architecture",
    "architecture",
)
THEMES = ("azure", "jade", "midnight")


def digest(data):
    return hashlib.sha256(data).hexdigest()


def briefs():
    for i, (industry, *facts, prompt) in enumerate(BRIEFS):
        for j, (family, layout, role, title, body) in enumerate(_topics(i % 9, *facts)):
            if family == "agenda":
                title = f"{facts[0]}试点要在会上确认的三件事"
                body[0] = f"{prompt}，谁来核实{facts[3]}？"
            if family == "dates":
                body[0] = f"{prompt}，下列日期均在同一年。"
            if family == "scope":
                body[0] = f"{prompt}，先试办新增业务。"
            yield {
                "id": f"p{i + 1:02d}-{j + 1:02d}",
                "project": f"pilot{i + 1:02d}",
                "client": f"demo{i + 1:02d}",
                "industry": industry,
                "domain": facts[0],
                "context": prompt,
                "role": role,
                "family": family,
                "audience": ROLES[j],
                "cue": CUES[j],
                "title": title,
                "body": body,
                "layout": layout,
                "theme": THEMES[(i + j // 4) % 3],
                "axis": (
                    "material"
                    if family in ("scope", "agenda")
                    else "palette"
                    if (i + j) % 4 == 0
                    else "composition"
                ),
            }


def candidate(row, side, layers):
    theme, layout = row["theme"], row["layout"]
    page = {
        "title": row["title"],
        "layout": layout,
        "body": row["body"],
        "image": "",
        "source": "业务方案演练",
        "notes": "",
        "locked": False,
    }
    if row["axis"] == "material":
        raw = (layers / ("porcelain.png", "sapphire.png")[side]).read_bytes()
        page["image"] = "data:image/png;base64," + base64.b64encode(raw).decode()
    elif side:
        if row["axis"] == "palette":
            theme = THEMES[(THEMES.index(theme) + 1) % 3]
        elif row["family"] == "exception":
            page["treatment"] = "focus"
        elif layout in {"evidence", "brief", "compare"}:
            page.update(layout="evidence", treatment="focus")
        else:
            # Preserve the explicit labels and row order without adding false arrows.
            page["layout"] = "evidence"
    return theme, page


def _intact(trace, code, chunk, side):
    if not trace.is_file() or trace.is_symlink():
        return False
    try:
        meta = json.loads(trace.read_text())
        if meta["source"] != code or len(meta["rows"]) != len(chunk):
            return False
        if digest(trace.with_suffix(".pptx").read_bytes()) != meta["pptx"]:
            return False
        for row, _, _ in chunk:
            bitmap = trace.parent / f"{row['id']}-{side}.png"
            if (
                bitmap.is_symlink()
                or digest(bitmap.read_bytes()) != meta["rows"][row["id"]]["sha"]
            ):
                return False
    except (OSError, KeyError, TypeError, ValueError):
        return False
    return True


def render(work: Path, layers: Path):
    from app.api.commercial_slides import Deck

    work.mkdir(parents=True, exist_ok=True)
    pairs = list(briefs())
    groups = {}
    for row in pairs:
        for side in (0, 1):
            theme, page = candidate(row, side, layers)
            key = (row["theme"], row["axis"] == "palette")
            groups.setdefault(key, {}).setdefault(side, []).append((row, theme, page))
    for (base, palette), arms in groups.items():
        for side, arm in arms.items():
            for k in range(0, len(arm), 20):
                chunk = arm[k : k + 20]
                name = f"{base}-{int(palette)}-{k}-{side}"
                deck = Deck.model_validate(
                    {
                        "title": "业务方案演练",
                        "theme": chunk[0][1],
                        "warnings": [],
                        "slides": [x[2] for x in chunk],
                    }
                ).model_dump()
                trace = work / (name + ".json")
                code = digest(json.dumps(deck, sort_keys=True).encode())
                if _intact(trace, code, chunk, side):
                    continue
                print(name, len(chunk), flush=True)
                results = {}
                for i, ((row, theme, page), check) in enumerate(
                    zip(chunk, _inspect(deck, work, name), strict=True), 1
                ):
                    png = base64.b64decode(check["png"].split(",")[1], validate=True)
                    (work / f"{row['id']}-{side}.png").write_bytes(png)
                    results[row["id"]] = {
                        "side": side,
                        "sha": digest(png),
                        "office": check["office"],
                        "recipe": check["recipe"],
                        "fail": check["fail"],
                        "optical": check["optical"],
                        "page": i,
                        "theme": theme,
                        "deck": name,
                    }
                save(
                    trace,
                    {
                        "source": code,
                        "rows": results,
                        "pptx": digest(trace.with_suffix(".pptx").read_bytes()),
                    },
                )
    print("Office batch complete")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("work", type=Path)
    p.add_argument("layers", type=Path)
    args = p.parse_args()
    render(args.work, args.layers)

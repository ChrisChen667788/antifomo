"""Reproducible synthetic holdout. Evaluate with fixed thresholds, never fit here."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from .scene_vision import SceneVision, _BusinessIntent, _bytes, _png, compare_finish

# Independent business phrases. First row is also used for page interventions.
_TEXT = {
    "chip": (
        "上线前先估算模型推理需要多少算力",
        "增加显卡能否缩短回答的等待时间",
        "本地大模型需要多少计算资源",
        "哪种处理器适合批量预测",
    ),
    "headset": (
        "由当班客服回访投诉客户",
        "值班员如何回应顾客的电话咨询",
        "接线员应该怎样解答来访者的问题",
        "售后人员致电用户确认问题已解决",
    ),
    "gate": (
        "收回过期账号的数据访问权限",
        "哪些同事有资格查看薪酬明细",
        "这套系统只允许管理员登录",
        "离职当天撤销员工的授权",
    ),
    "vault": (
        "按日期检索历史工单及其附件",
        "从哪里查到去年那份合同原件",
        "怎样找回当时的签收单据",
        "将原始记录归档备查",
    ),
}
_NEUTRAL = (
    "年会活动日程",
    "午餐选择与会场地址",
    "本季度营收变化",
    "线上会议改到下周三",
    "客服权限与档案",
    "不要用芯片",
)
# New phrases frozen after the explicit-cue recovery rule. Never use for tuning.
_HOLDOUT = {
    "chip": (
        "高峰期要给推理集群留多少余量",
        "怎样安排显存才能加载第二个模型",
        "边缘服务器需要几张加速卡",
        "单卡每秒可以生成多少个字",
    ),
    "headset": (
        "外呼坐席如何处理重复投诉",
        "客服电话何时转人工",
        "旅客打来电话反映行李丢失",
        "维修人员致电车主了解故障经过",
    ),
    "gate": (
        "项目结束后删除临时权限",
        "哪些操作先要得到主管授权",
        "怎样阻止无关人员浏览后台报表",
        "普通成员只能读取自己创建的数据",
    ),
    "vault": (
        "调取上季度的原始凭证",
        "过期合同怎样归档",
        "查找上次验收的纸质报告",
        "往年的检验单放在哪里",
    ),
}
_DISTRACTORS = (
    "新品上市计划",
    "周五的团建路线",
    "午休时间调整",
    "优先级如何排序",
    "算力与权限审批",
    "不使用耳麦",
)
_UNKNOWN = ("display", "disks", "bottle", "gift")
_GROUPS = ("reverse", "high", "alternate", "matte", "warm", "unlit", "unknown")


def _read(path):
    if path.is_symlink() or not path.is_file() or path.stat().st_size > 16 * 1024**2:
        raise ValueError("expected a local render")
    return path.read_bytes()


def _rgb(raw):
    image = _png(raw)
    canvas = Image.new("RGB", image.size, "white")
    canvas.paste(image, mask=image)
    return canvas.resize((128, 128), Image.Resampling.LANCZOS)


def _pixels(data):
    return np.asarray(_rgb(data), dtype=np.float32)


def _language(vision, examples, neutral):
    lexical = _BusinessIntent(None)
    rows = []
    for label, values in [*examples.items(), (None, neutral)]:
        for phrase in values:
            rows.append(
                {
                    "expected": label,
                    "text": phrase,
                    "phrases": lexical(phrase)["label"],
                    **vision.language(phrase),
                }
            )
    return rows


def _page(icon, tone, caption, font):
    image = Image.new("RGB", (960, 540), tone)
    im = _png(icon).resize((156, 156), Image.Resampling.LANCZOS)
    image.paste(im, (708, 192), im)
    draw = ImageDraw.Draw(image)
    draw.text(
        (92, 254), caption, font=font, fill="#153152" if tone == "white" else "white"
    )
    return _bytes(image)


def _intervene(vision, examples, font):
    result = {}
    names = list(_TEXT)
    rect = (708, 192, 156, 156)
    for index, name in enumerate(names):
        other = names[(index + 1) % len(names)]
        text = _TEXT[name][0]
        icon = examples["reverse", name]

        def inspect(subject, sentence, background="white", assigned=name):
            data = _page(examples["reverse", subject], background, sentence, font)
            return vision.inspect_page(
                data,
                expected=assigned,
                text=sentence,
                icon_box=rect,
                text_boxes=[(92, 250, 575, 48)],
            )

        result[name] = {
            "control": inspect(name, text),
            "night": inspect(name, text, "#102442"),
            "change_icon": inspect(other, text),
            "change_text": inspect(name, _TEXT[other][0]),
            "overlap": vision.inspect(
                icon, icon_box=rect, text_boxes=[(685, 234, 270, 55)]
            ),
            "detached": vision.inspect(
                icon,
                icon_box=rect,
                text_boxes=[(92, 250, 180, 48), (530, 250, 170, 48)],
                caption_index=0,
            ),
            "clipped": vision.inspect(icon, icon_box=(870, 192, 156, 156)),
            "matte_pair": compare_finish(icon, examples["matte", name]),
            "identical": compare_finish(icon, icon),
            "different_view": compare_finish(icon, examples["high", name]),
        }
    return result


def _hash(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def run(*, data, icons, dino, bge, font, out):
    import torch

    torch.set_num_threads(min(2, torch.get_num_threads()))
    out.mkdir(mode=0o700, exist_ok=False)
    vision = SceneVision(dino, icons, bge_dir=bge)
    body = ImageFont.truetype(str(font), 25)
    refs = {name: _read(icons / f"{name}.png") for name in _TEXT}
    seen = set()

    def unique(raw):
        image = _png(raw)
        fingerprint = hashlib.sha256(image.convert("RGBa").tobytes()).hexdigest()
        if fingerprint in seen:
            raise ValueError("duplicate reference/calibration/probe pixels")
        seen.add(fingerprint)
        return fingerprint

    gallery = {name: unique(raw) for name, raw in refs.items()}
    for name in (*_TEXT, "sphere", "dumbbell"):
        unique(_read(data / "calibration" / f"{name}.png"))
    for name in _TEXT:
        unique(_read(data / "calibration_unlit" / f"{name}.png"))
    baseline = {name: _pixels(raw) for name, raw in refs.items()}
    rows = []
    examples = {}
    sheet = Image.new("RGB", (940, 8 * 154 + 38), "white")
    draw = ImageDraw.Draw(sheet)
    title = ImageFont.truetype(str(font), 20)
    labels = {
        "gallery": "原图",
        "reverse": "反向视角",
        "high": "高视角",
        "alternate": "独立重建",
        "matte": "同色哑光",
        "warm": "暖色哑光",
        "unlit": "无光照",
        "unknown": "陌生物件",
    }
    for i, group in enumerate(("gallery", *_GROUPS)):
        top = i * 154 + 38
        draw.text((22, top + 51), labels[group], font=title, fill="#153152")
        for j, name in enumerate(_UNKNOWN if group == "unknown" else _TEXT):
            x = 147 + j * 195
            if group == "gallery":
                draw.text((x + 8, 4), name, font=title, fill="#153152")
                raw = refs[name]
            else:
                raw = examples[group, name] = _read(data / group / f"{name}.png")
                observation = vision.inspect(raw)
                sample = _pixels(raw)
                nearest = min(
                    baseline, key=lambda k: float(np.mean((baseline[k] - sample) ** 2))
                )
                rows.append(
                    {
                        "group": group,
                        "name": name,
                        "sha256_rgba": unique(raw),
                        "pixel_nearest": nearest,
                        **observation,
                    }
                )
            sheet.paste(_rgb(raw), (x, top))
    sheet.save(out / "views.png")
    interventions = _intervene(vision, examples, body)
    semantics = _language(vision, _TEXT, _NEUTRAL)
    holdout = _language(vision, _HOLDOUT, _DISTRACTORS)
    known = [r for r in rows if r["group"] != "unknown"]
    summary = {
        "new_text_holdout": {
            "hits": sum(
                r["expected"] is not None and r["label"] == r["expected"]
                for r in holdout
            ),
            "model_hits": sum(
                r["expected"] is not None and r.get("model_label") == r["expected"]
                for r in holdout
            ),
            "phrases_hits": sum(
                r["expected"] is not None and r["phrases"] == r["expected"]
                for r in holdout
            ),
            "abstained": sum(
                r["expected"] is not None and not r["label"] for r in holdout
            ),
            "neutral_rejected": sum(
                r["expected"] is None and not r["label"] for r in holdout
            ),
        },
        "known": len(known),
        "recognized": sum(r["observed"] == r["name"] for r in known),
        "pixel_nearest_hits": sum(r["pixel_nearest"] == r["name"] for r in known),
        "unknown_rejected": sum(
            r["observed"] is None for r in rows if r["group"] == "unknown"
        ),
        "groups": {
            g: sum(r["observed"] == r["name"] for r in known if r["group"] == g)
            for g in _GROUPS[:-1]
        },
        "text_hits": sum(
            r["expected"] is not None and r["label"] == r["expected"] for r in semantics
        ),
        "phrases_hits": sum(
            r["expected"] is not None and r["phrases"] == r["expected"]
            for r in semantics
        ),
        "text_abstained": sum(
            r["expected"] is not None and not r["label"] for r in semantics
        ),
        "neutral_rejected": sum(
            r["expected"] is None and not r["label"] for r in semantics
        ),
        "clean_controls": sum(
            not obj[k]["issues"]
            for obj in interventions.values()
            for k in ("control", "night")
        ),
        "counterfactual_hits": {
            k: sum(code in item[k]["issues"] for item in interventions.values())
            for k, code in (
                ("change_icon", "wrong_icon"),
                ("change_text", "text_icon_mismatch"),
                ("detached", "caption_detached"),
                ("overlap", "text_overlap"),
                ("clipped", "clipped"),
            )
        },
        "flat_shading": sum(
            "flat_shading" in r["issues"] for r in known if r["group"] == "unlit"
        ),
        "palette_shift": sum(
            "palette_shift" in r["issues"] for r in known if r["group"] == "warm"
        ),
    }
    report = {
        "summary": summary,
        "gallery": gallery,
        "model_hashes": {
            name: _hash(path / "model.safetensors")
            for name, path in (("bge", bge), ("dino", dino))
        },
        "rows": rows,
        "interventions": interventions,
        "semantics": semantics,
        "text_holdout": holdout,
    }
    (out / "report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False)
    )
    print(json.dumps(summary, ensure_ascii=False))


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("data", "icons", "dino", "bge", "font", "out"):
        parser.add_argument("--" + key, required=True, type=Path)
    run(**vars(parser.parse_args()))

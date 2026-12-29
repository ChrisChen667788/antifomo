"""Two independent layout decisions per synthetic brief, against a frozen static reference.

From the repository root, set PYTHONPATH=backend, register a named provider
using the application's normal secret environment reference, then run
python -m tools.slide_lab.contest DEST --provider NAME --live
Omit --live for offline scoring. No deck, user file or memory is sent.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import time
from collections import Counter
from pathlib import Path

from .catalog import save
from .contest_cases import cases
from .model import LAYOUTS

BASIC = (
    "你是企业PPT设计师。逐题根据受众、标题和原文为单页选择最合适的版式，每题独立。"
    "可选 brief 要点陈述，compare 双栏对照，evidence 证据呈现，journey 流程推演，layers 分层架构。"
    '只返回一个纯JSON对象，键为题号，值为一个上述英文版式名，例如 {"Q000":"brief"}。'
    "不改写正文，不解释。"
)
GUIDE = (
    "选版时先区分业务关系，再看关键词。不能把并列事项画成先后，不能把退回当成成功。"
    "关键是数字口径、时点变化或问题诊断时重在展示依据。"
    "职责并列时分点说明，互斥选择时并排展示，"
    "有先后依赖或例外回路时突出路径。技术图要让读者看清组件依赖和数据流向。"
)
PROMPTS = {"basic": BASIC, "guided": BASIC + GUIDE}
SIZE = 10


def _json(obj):
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def fingerprint(obj):
    return hashlib.sha256(_json(obj).encode()).hexdigest()


def batches(rows):
    ids = list(rows)
    for i in range(0, len(ids), SIZE):
        yield i // SIZE, ids[i : i + SIZE]


def payload(rows, ids):
    return _json(
        {k: {f: rows[k][f] for f in ("audience", "title", "body")} for k in ids}
    )


def _unique(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError
    return result


def parse(reply, ids):
    """Never echo/persist raw completions, extra fields, reasoning or error messages."""
    if not isinstance(reply, str) or len(reply) > 4096:
        raise ValueError("invalid answer")
    fenced = re.fullmatch(
        r"\s*\x60{3}(?:json)?\s*(\{.*\})\s*\x60{3}\s*", reply, re.IGNORECASE | re.DOTALL
    )
    if fenced:
        reply = fenced[1]
    try:
        data = json.loads(reply, object_pairs_hook=_unique)
    except (ValueError, RecursionError):
        raise ValueError("invalid answer") from None
    if (
        not isinstance(data, dict)
        or set(data) != set(ids)
        or any(x not in LAYOUTS for x in data.values())
    ):
        raise ValueError("invalid answer")
    return data


def contract(model):
    rows = cases()
    return {
        "version": 1,
        "model": model,
        "batch_size": SIZE,
        "case_sha256": fingerprint(rows),
        "prompts": PROMPTS,
        "reference": "Codex authored, static, not an API call",
    }


def collect(out, model, ask=None):
    """Resume whole validated batches only. Refuse drift. Fail fast, no automatic retry."""
    if out.is_symlink():
        raise ValueError("private directory required")
    out.mkdir(parents=True, exist_ok=True, mode=0o700)
    lock = out / "contract.json"
    spec = contract(model)
    if lock.is_symlink():
        raise ValueError("invalid contract")
    if lock.exists():
        if json.loads(lock.read_text()) != spec:
            raise ValueError("experiment changed")
    elif ask is None or any(out.iterdir()):
        raise ValueError("unverified directory")
    else:
        save(lock, spec)
    rows = cases()
    result = {name: {} for name in PROMPTS}
    for i, ids in batches(rows):
        text = payload(rows, ids)
        order = PROMPTS if i % 2 == 0 else reversed(PROMPTS)
        for name in order:
            path = out / f"{i:02}-{name}.json"
            code = fingerprint([spec, name, text])
            if path.is_symlink():
                raise ValueError("invalid batch")
            if path.exists():
                saved = json.loads(path.read_text(), object_pairs_hook=_unique)
                if saved["request"] != code:
                    raise ValueError("wrong batch")
                answers = parse(_json(saved["answers"]), ids)
            else:
                if ask is None:
                    raise ValueError("missing batch")
                start = time.monotonic()
                answers = parse(ask(PROMPTS[name], text), ids)
                seconds = round(time.monotonic() - start, 2)
                save(path, {"request": code, "answers": answers, "seconds": seconds})
                print(f"batch {i + 1} {name} {seconds}s", flush=True)
            result[name].update(answers)
    return result


def score(result):
    """Exact layout agreement is a directional proxy, not a human quality judgment."""
    rows = cases()
    groups = Counter({"gain": 0, "loss": 0, "both": 0, "neither": 0})
    by_topic = {}
    misses = []
    for key, row in rows.items():
        ref = row["reference"]
        a, b = (result[name][key] for name in PROMPTS)
        flag = (
            ("both" if a == ref else "gain")
            if b == ref
            else ("loss" if a == ref else "neither")
        )
        groups[flag] += 1
        by_topic.setdefault(row["topic"], Counter())[flag] += 1
        if flag != "both":
            misses.append(
                {
                    "id": key,
                    "topic": row["topic"],
                    "reference": ref,
                    "basic": a,
                    "guided": b,
                }
            )
    return {
        "n": len(rows),
        "paired": groups,
        "by_topic": by_topic,
        "misses": misses,
        "exact": {
            arm: sum(data[k] == r["reference"] for k, r in rows.items())
            for arm, data in result.items()
        },
        "changed": sum(result["basic"][k] != result["guided"][k] for k in rows),
        "human_votes": None,
    }


def live(out, p):
    from app.services import commercial_slides_provider as provider

    def ask(system, text):
        return provider.chat(p, system, text, max_tokens=3072)

    return collect(out, p.model, ask)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("dest", type=Path)
    cli.add_argument("--live", action="store_true", help="make up to 20 paid requests")
    cli.add_argument("--provider")
    args = cli.parse_args()
    if args.live:
        if not args.provider:
            cli.error("provide a registered provider")
        from app.services import commercial_slides_provider as provider

        try:
            result = live(args.dest, provider.resolve(args.provider))
        except provider.ProviderError:
            cli.error("provider unavailable, no automatic retries")
    else:
        model = json.loads((args.dest / "contract.json").read_text())["model"]
        result = collect(args.dest, model)
    print(_json(score(result)))


if __name__ == "__main__":
    main()

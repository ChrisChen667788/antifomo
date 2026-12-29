"""User-confirmed, scoped pairwise slide preferences. No implicit learning or hosted memory."""

from __future__ import annotations

import argparse
import fcntl
import json
import os
import re
from contextlib import contextmanager
from pathlib import Path

import numpy as np

from .catalog import save
from .duel import tally
from .model import LAYOUTS, preference
from .recall import retrieve
from .review import valid_profile
from .trials import _read

CUES = {
    "architecture": "技术组件调用结构 数据来源 权限 检索服务 纵向分层",
    "handover": "售前交付接手 验证记录 条件核对 三方确认",
    "tender": "投标授权原件 有效期 更正截止日 补件 待签发",
    "service": "工单答复 修订后复验 客户确认 服务关闭",
    "decision": "管理层经营决策 试点扩围 备选方案比较",
    "acceptance": "验收复核 例外题 检查原文 退回证据",
    "general": "通用汇报 要点摘要",
}
AUDIENCES = ("management", "sales", "presales", "delivery", "service", "review")
MODES = ("native", "local", "dense", "hybrid", "memos", "combined")


def _slug(value, pattern=r"[a-z0-9][a-z0-9_-]{0,47}"):
    if not isinstance(value, str) or not re.fullmatch(pattern, value):
        raise ValueError("invalid scope")
    return value


def _batch(value):
    return _slug(value, r"[0-9a-f]{24}")


@contextmanager
def library(root, owner, space, audience):
    """The local directory is private to its OS account. Scope names are not authentication."""
    if (
        audience not in AUDIENCES
        or not root.is_dir()
        or root.is_symlink()
        or root.resolve() == Path("/")
    ):
        raise ValueError("private folder required")
    d = root.resolve()
    for part in (_slug(owner), _slug(space), audience):
        d = d / part
        d.mkdir(mode=0o700, exist_ok=True)
        if d.is_symlink():
            raise ValueError("unsafe scope")
    with os.fdopen(
        os.open(d / ".lock", os.O_WRONLY | os.O_CREAT | os.O_NOFOLLOW, 0o600), "w"
    ) as stream:
        fcntl.flock(stream, fcntl.LOCK_EX)
        yield d


def checked(rows):
    if not isinstance(rows, list) or len(rows) > 16:
        raise ValueError("record shape")
    seen = set()
    for row in rows:
        if (
            not isinstance(row, dict)
            or set(row) != {"page", "cue", "winner", "loser", "bin"}
            or row["cue"] not in CUES
            or type(row["page"]) is not int
            or not 1 <= row["page"] <= 16
            or row["page"] in seen
        ):
            raise ValueError("bad memory")
        seen.add(row["page"])
        preference([[0] * 5] * 3, [{j: row[j] for j in ("bin", "winner", "loser")}])
    return rows


def record(folder, key, votes, cues, *, confirmed):
    if confirmed is not True:
        raise ValueError("human confirmation required")
    if (
        not isinstance(key, dict)
        or not isinstance(cues, list)
        or len(cues) != len(key["pages"])
        or any(c not in CUES for c in cues)
    ):
        raise ValueError("cue manifest")
    path = folder / (_batch(key["batch"]) + ".json")
    tally(key, votes)
    rows = []
    for i, v in enumerate(votes["votes"], 1):
        if v["page"] != i:
            raise ValueError("page order")
        if v["axis"] == "layout" and v["choice"] in ("A", "B"):
            rows.append(
                {
                    "cue": cues[i - 1],
                    **{k: v[k] for k in ("page", "bin", "winner", "loser")},
                }
            )
    checked(rows)
    if path.is_symlink():
        raise ValueError("invalid batch")
    if rows:
        save(path, rows)
    else:
        path.unlink(missing_ok=True)
    return len(rows)


def forget(folder, batch):
    (folder / (_batch(batch) + ".json")).unlink(missing_ok=True)


def entries(folder):
    rows = []
    for f in sorted(folder.glob("*.json")):
        _batch(f.stem)
        rows.extend(checked(_read(f, 16384)))
        if len(rows) > 2048:
            raise ValueError("split your workspace")
    return rows


def estimate(base, rows):
    """Fit a bounded L2-regularized Bradley–Terry model per content-length bucket."""
    if not valid_profile(base):
        raise ValueError("style")
    result = np.array(base["points"], dtype=int)
    for k in range(3):
        pairs = [
            (LAYOUTS.index(r["winner"]), LAYOUTS.index(r["loser"]))
            for r in rows
            if r["bin"] == k
        ]
        if not pairs:
            continue
        design = np.array([np.eye(5)[a] - np.eye(5)[b] for a, b in pairs])
        coef = np.zeros(5)
        for _ in range(12):
            prob = 1 / (1 + np.exp(-np.clip(design @ coef, -30, 30)))
            grad = design.T @ (1 - prob) - coef
            step = np.linalg.solve(
                np.eye(5) + design.T @ ((prob * (1 - prob))[:, None] * design), grad
            )
            coef += step
            if np.linalg.norm(step) < 1e-6:
                break
        result[k] += np.rint(3 * coef).clip(-3, 3).astype(int)
    return {**base, "points": result.clip(-8, 8).tolist()}


def suggest(folder, question, mode="local", bge=None, strict=False):
    """Search only active cue descriptions. Return suggestions, never apply a fuzzy hit."""
    if mode not in MODES or mode == "native":
        raise ValueError("retrieval mode")
    if mode in ("dense", "hybrid", "combined") and bge is None:
        raise ValueError("local BGE required")
    if (
        not isinstance(question, str)
        or not 1 <= len(question.strip()) <= 160
        or not question.isprintable()
    ):
        raise ValueError("use a short generic task")
    docs = sorted({r["cue"] for r in entries(folder)})
    if not docs:
        return {"requested": mode, "used": None, "suggestions": []}
    # The worker only sees controlled design descriptions and a short local search.
    rankings, info = retrieve(
        [CUES[k] for k in docs],
        [question],
        folder,
        bge=bge if mode in ("dense", "hybrid", "combined") else None,
        use_memos=mode in ("memos", "combined"),
        strict=strict,
    )
    selected = (
        mode if mode in rankings else ("hybrid" if "hybrid" in rankings else "local")
    )
    return {
        "requested": mode,
        "used": selected,
        "retrieval": info,
        "suggestions": [docs[i] for i in rankings[selected][0][:3]],
    }


def adapt(folder, base, cue):
    """Only a user-selected exact cue can modify the portable profile."""
    if cue not in CUES:
        raise ValueError("unknown cue")
    exact = [r for r in entries(folder) if r["cue"] == cue]
    return estimate(base, exact), {
        "cue": cue,
        "eligible": len(exact),
        "source": "confirmed_layout_votes",
    }


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--library", type=Path, required=True)
    parser.add_argument("--owner", required=True)
    parser.add_argument("--space", required=True)
    parser.add_argument("--audience", choices=AUDIENCES, required=True)
    sub = parser.add_subparsers(dest="action", required=True)
    add = sub.add_parser("record")
    for name in ("votes", "key", "cues"):
        add.add_argument("--" + name, type=Path, required=True)
    add.add_argument("--confirm-human", action="store_true", required=True)
    sub.add_parser("forget").add_argument("--batch", required=True)
    build = sub.add_parser("profile")
    build.add_argument("--cue", choices=CUES, required=True)
    lookup = sub.add_parser("suggest")
    lookup.add_argument(
        "--question",
        type=Path,
        required=True,
        help="Local JSON string with a non-sensitive design task",
    )
    lookup.add_argument("--mode", choices=MODES[1:], default="local")
    lookup.add_argument("--bge", type=Path)
    lookup.add_argument("--strict", action="store_true")
    build.add_argument("--fit", type=Path, required=True)
    build.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    try:
        with library(args.library, args.owner, args.space, args.audience) as folder:
            if args.action == "record":
                n = record(
                    folder,
                    _read(args.key, 65536),
                    _read(args.votes, 65536),
                    _read(args.cues, 8192),
                    confirmed=args.confirm_human,
                )
                print(json.dumps({"batch_votes": n}))
            elif args.action == "suggest":
                print(
                    json.dumps(
                        suggest(
                            folder,
                            _read(args.question, 4096),
                            args.mode,
                            args.bge,
                            args.strict,
                        )
                    )
                )
            elif args.action == "forget":
                forget(folder, args.batch)
                print(json.dumps({"remaining": len(entries(folder))}))
            else:
                metrics = _read(args.fit / "metrics.json", 262144)
                if metrics.get("personalized") or metrics.get("feedback_count"):
                    raise ValueError("start from unweighted style")
                style, meta = adapt(
                    folder, _read(args.fit / "style.json", 16384), args.cue
                )
                args.out.mkdir(mode=0o700, parents=True, exist_ok=False)
                save(args.out / "style.json", style)
                save(args.out / "metrics.json", {**metrics, "personalized": True})
                save(args.out / "receipt.json", meta)
                print(json.dumps(meta))
    except (ValueError, KeyError, TypeError, IndexError, RuntimeError, OSError):
        parser.error(
            "Check private inputs, vote origin, workspace or local model. No preference inferred."
        )


if __name__ == "__main__":
    main()

"""Project- and revision-bound competitive practice using only authorized, approved claims."""
from datetime import UTC, datetime, timedelta
import re
from uuid import UUID

from fastapi import HTTPException
from app.services import commercial_knowledge as kb
from app.services import commercial_r12_bid as books
from app.services import commercial_r7_sales as sales
from app.services.commercial_bid_quality import measures
from app.services.commercial_list_scope import project_list
from app.services.commercial_runtime import digest

STOP = kb.terms("技术要求 提供 需要 必须 具备 满足 实现 应当 是否 可以 功能 系统 服务 产品 平台 支持 能力 证明")
ROLES = {
    "sales": ("销售", "这项能力会影响哪一步业务？如果暂时不做，影响谁、影响多大？",
              "先问影响和优先级，再问客户是否愿意提供现网样本。"),
    "sa": ("售前", "两边能否用同一份数据、版本和环境复测？怎样判定达标？",
           "明确验证指标和复测条件，别把单次样例当成普遍表现。"),
    "delivery": ("交付", "现网依赖、验收责任与回退窗口分别由谁确认？",
                 "约定验收边界和回退责任，先核实系统依赖。"),
}


def tokens(value):
    normalized = re.sub(r"技术要求|必须|提供|需要|具备|应当|是否|可以|系统|服务|平台|支持", " ", value)
    return {t for t in kb.terms(normalized) - STOP if not t.isdecimal()}


def relevant(c, claim):
    demand = tokens(c["check"] + " " + c["pin"]["quote"])
    words = tokens(claim["title"] + " " + claim["scope"])
    overlap = demand & (words | tokens(claim["body"]))
    score = len(overlap) + len(overlap & words)
    return score, sorted(overlap)


def conflicting(a, b):
    normalize = lambda text: re.sub(r"\s+", "", text).casefold()
    if not all(normalize(a[key]) == normalize(b[key]) for key in ("subject", "product_version", "scope")):
        return []
    flags = set()
    for ka, va in measures(a["body"]):
        for kb_, vb in measures(b["body"]):
            if ka == kb_ and any(va[k] != vb[k] for k in ("amount", "direction", "strict")):
                flags.add(ka[0].upper() + " 口径不同")
    pattern = re.compile(r"(不支持|支持)([\u4e00-\u9fffa-z0-9]{2,28})")
    for left, feature in pattern.findall(normalize(a["body"])):
        for right, other in pattern.findall(normalize(b["body"])):
            if feature == other and left != right:
                flags.add(feature + " 支持状态相反")
    return sorted(flags)


def criterion(book, target):
    c = next((c for c in book["criteria"] if c["id"] == str(target)), None)
    if not c or c["status"] in ("retired", "changed") or book["impact"]["manual"] or book["impact"]["terminated"]:
        raise HTTPException(409, "本包原句或子项已变化，请复核当前依据。")
    return c


def signature(bid_id, view, c):
    return digest([str(bid_id), view["bid_revision"], c["id"], c["edition"], c["pin"], c["check"]])


def check_focus(db, actor, opp, focus, claim, *, saving=False):
    view = books.read(db, actor, opp.id, UUID(focus["bid_id"]))
    c = criterion(view, focus["target"])
    if saving and any(b["code"] in {"closed", "lot_inactive"} for b in view["blockers"]):
        raise HTTPException(409, "项目或标包已关闭。")
    if (not claim or signature(focus["bid_id"], view, c) != focus["stamp"]
            or relevant(c, claim)[0] < 2 or not any(s.get("quote") for s in claim["sources"])):
        raise HTTPException(409, "原句或竞品依据已变更，重新选择后再记录。")


def candidates(db, actor, oid, bid_id, target):
    with project_list(db, actor, oid) as window:
        ctx = books.load_sources(db, actor, window.opp, bid_id)
        revision, data = books.stored(db, actor, window.opp, bid_id, window=window)
        view = books.present(ctx, revision, data)
        c = criterion(view, target)
        rows = kb.search(db, actor, window.opp.space_id, kind=kb.CLAIM, opportunity_id=oid, limit=200)
        result = []
        now = datetime.now(UTC)
        for item in rows["items"]:
            if not item["usable"] or item["data"]["subject_type"] != "competitor":
                continue
            try:
                claim = sales.usable_claim(db, actor, window.opp, UUID(item["id"]), item["revision"])
            except HTTPException as exc:
                if exc.status_code in (403, 404, 409, 422):
                    continue
                raise
            score, shared = relevant(c, claim)
            quotes = [s["quote"] for s in claim["sources"] if s.get("quote")]
            if score < 2 or not quotes:
                continue
            result.append({
                **{k: claim[k] for k in ("subject","title","scope","product_version","limitations","body","expires_at")},
                "kind": item["data"]["claim_type"], "id": item["id"], "revision": item["revision"],
                "quotes": quotes[:3], "score": score, "terms": shared[:8],
                "expires_soon": datetime.fromisoformat(claim["expires_at"]) <= now + timedelta(days=14),
            })
        result.sort(key=lambda row: (-row["score"], row["expires_soon"], row["id"]))
        for row in result[:12]:
            conflicts = []
            for other in result:
                if row["id"] != other["id"] and (warnings := conflicting(row, other)):
                    conflicts.append({"title": other["title"], "warnings": warnings, "body": other["body"],
                                      "expires_at": other["expires_at"]})
            row["conflicts"] = conflicts[:4]
        return {
            "bid_id": str(bid_id), "target": str(target), "revision": revision, "bid_revision": ctx.bid_revision,
            "stamp": signature(bid_id, view, c), "items": result[:12],
            "limited": rows["total"] > len(rows["items"]) or len(result) > 12,
            "roles": [{"id": key, "label": title, "question": question, "advice": advice}
                      for key, (title, question, advice) in ROLES.items()],
        }

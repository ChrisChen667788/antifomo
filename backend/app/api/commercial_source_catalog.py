"""Owner-selected public columns. Installing one reuses normal source authorization."""

from urllib.parse import urlsplit
from uuid import UUID

from fastapi import APIRouter, HTTPException
from pydantic import Field
from sqlalchemy import select

from app.api.commercial_r8_radar import DB, Actor
from app.models.commercial_intelligence import SourceConfigRevision, SourceRegistration
from app.schemas.commercial_intelligence import SourceCreate, SourceUpdate, Strict
from app.services.commercial_source_parsers import static_parser_version
from app.services.commercial_identity import require_role
from app.services.commercial_intelligence import (
    create_source,
    source_out,
    update_source,
)
from app.services.commercial_r7_sales import require_open_space

router = APIRouter(
    prefix="/api/commercial/spaces/{sid}/source-catalog", tags=["public-source-catalog"]
)

# ID is stable across display-name changes. Use separately scoped entries for central and local notices.
COLUMNS = {
    "ccgp-central": (
        "中国政府采购网 · 中央招标",
        "全国",
        "ccgp",
        "https://www.ccgp.gov.cn/cggg/zygg/gkzb/",
    ),
    "ccgp-local": (
        "中国政府采购网 · 地方招标",
        "全国",
        "ccgp",
        "https://www.ccgp.gov.cn/cggg/dfgg/gkzb/",
    ),
    "ggzy-national": (
        "全国公共资源交易平台 · 交易公告",
        "全国",
        "ggzy",
        "https://www.ggzy.gov.cn/index.html",
    ),
    "gov-policy": (
        "中国政府网 · 政策文件",
        "全国",
        "gov_policy",
        "https://www.gov.cn/zhengce/",
    ),
    "hebut": (
        "河北工业大学 · 采购公告",
        "学校本级",
        "hebut",
        "https://zbcg.hebut.edu.cn/cggg/",
    ),
    "tibet-nr": (
        "西藏自治区自然资源厅 · 公示公告",
        "西藏",
        "tibet_nr",
        "https://zrzyt.xizang.gov.cn/gk/gsgg/",
    ),
    "shenzhen-hsa": (
        "深圳市医疗保障局 · 政府采购",
        "深圳",
        "shenzhen_hsa",
        "https://hsa.sz.gov.cn/xwzx/zfcg/",
    ),
}


# Some portals publish the index and its articles in separate directories.
COLUMN_PATHS = {
    "ggzy": ["/index.html", "/information/deal/html"],
    "gov_policy": ["/zhengce"],
}


class Register(Strict):
    authorization_ref: str = Field(min_length=1, max_length=500)


@router.get("")
def catalog(sid: UUID, db: DB, actor: Actor):
    require_role(db, sid, actor)
    return [
        {
            "key": key,
            "name": name,
            "region": region,
            "entry_url": url,
            "parser_key": parser,
            "capabilities": (
                ["首页最新政策", "同域政策原文", "附件链接"]
                if key == "gov-policy"
                else ["栏目列表", "同域详情", "静态下一页", "附件链接"]
            ),
            "parser_version": static_parser_version(parser),
        }
        for key, (name, region, parser, url) in COLUMNS.items()
    ]


def _upgrade_policy_entry(db, actor, sid, authorization_ref):
    """Re-registration upgrades an untouched legacy entry without breaking subscriptions."""
    old_url = "https://www.gov.cn/zhengce/zhengcewenjianku/"
    record = db.scalar(
        select(SourceRegistration).where(
            SourceRegistration.space_id == sid,
            SourceRegistration.idempotency_key == "public-catalog:gov-policy",
        )
    )
    if record is None:
        return None
    original = db.scalar(
        select(SourceConfigRevision.config).where(
            SourceConfigRevision.source_id == record.id,
            SourceConfigRevision.revision == 1,
        )
    )
    if not original or original.get("entry_url") != old_url:
        return None
    if original.get("authorization_ref") != authorization_ref:
        raise HTTPException(409, detail={"code": "idempotency_conflict"})
    # Honor subsequent edits, pauses and revocations exactly as normal catalog replays do.
    if (
        record.revision != 1
        or record.status != "active"
        or record.access_revoked
        or original.get("parser_key") != "gov_policy"
        or original.get("name") != COLUMNS["gov-policy"][0]
        or original.get("approved_domains") != ["www.gov.cn"]
        or original.get("path_prefixes")
        not in (["/zhengce"], ["/zhengce/zhengcewenjianku"])
    ):
        return source_out(record)
    cmd = SourceUpdate(
        **{
            **record.config,
            "entry_url": COLUMNS["gov-policy"][3],
            "path_prefixes": COLUMN_PATHS["gov_policy"],
            "expected_revision": record.revision,
            "access_revoked": False,
        }
    )
    try:
        return update_source(db, actor, record.id, cmd)
    except HTTPException as exc:
        if exc.detail != {"code": "source_revision_conflict"}:
            raise
        db.rollback()
        db.refresh(record)
        return source_out(record)


@router.post("/{key}/register")
def register(sid: UUID, key: str, cmd: Register, db: DB, actor: Actor):
    require_role(db, sid, actor, "owner")
    if key not in COLUMNS:
        raise HTTPException(404, "catalog_entry_unknown")
    require_open_space(db, sid)
    if key == "gov-policy":
        previous = _upgrade_policy_entry(db, actor, sid, cmd.authorization_ref.strip())
        if previous is not None:
            return previous
    name, _, parser, url = COLUMNS[key]
    parsed = urlsplit(url)
    return create_source(
        db,
        actor,
        SourceCreate(
            space_id=sid,
            name=name,
            column_name=name,
            entry_url=url,
            approved_domains=[parsed.hostname],
            path_prefixes=COLUMN_PATHS.get(parser, [parsed.path]),
            parser_key=parser,
            kind="policy" if parser == "gov_policy" else "procurement",
            authorization_ref=cmd.authorization_ref,
            collection_method="both",
            status="active",
            max_pages=5,
            max_items=4,
            max_bytes=262144,
            interval_minutes=1440,
            idempotency_key="public-catalog:" + key,
        ),
    )

"""Run the browser rehearsal backend with a single deterministic synthetic HTTP origin."""

import os
import sys
from pathlib import Path

from app.services import commercial_intelligence as intel
from app.services import commercial_track_discovery as discovery

ENTRY = "https://notice.example/industry/notice"
TITLE = "公共服务中心知识库平台采购公告"


def read(url, config, remaining, **kwargs):
    if url != ENTRY:
        raise ValueError("fixture_origin_not_registered")
    clauses = [
        TITLE,
        "采购人：公共服务中心",
        "项目编号：AI-TEST-01",
        "包号：01",
        "采购标的：知识库软件平台与知识检索服务",
        "预算金额：120万元",
        "资格要求：提供同类实施案例。",
        "投标截止时间：2030年12月10日 09时30分",
    ]
    body = (
        "<html><head><title>"
        + TITLE
        + "</title></head><body><article>"
        + "".join("<p>" + x + "</p>" for x in clauses)
        + "</article></body></html>"
    )
    return {
        "url": url,
        "status": 200,
        "mime": "text/html",
        "bytes": len(body.encode()),
        "body": body,
    }


if __name__ == "__main__":
    import uvicorn

    target = Path(sys.argv[1]).resolve()
    if (
        Path(os.environ.get("DATABASE_URL", "").removeprefix("sqlite:///")).resolve()
        != target / "delivery.sqlite"
        or not (target / "access.json").exists()
    ):
        raise ValueError("Requires the temporary rehearsal database")
    intel.http_read = read

    def offline(*args, **kwargs):
        raise ValueError("fixture_external_search_disabled")

    discovery.discover = offline
    uvicorn.run("app.main:app", host="127.0.0.1", port=int(sys.argv[2]))

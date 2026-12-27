"""Recheck a public, dated example on TED. No workspace, account, search text or model."""

import argparse
import json
import os
import sys
from hashlib import sha256
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))
os.environ.update(
    WECHAT_AGENT_AUTO_START="false",
    DATABASE_URL="sqlite:///:memory:",
    LLM_PROVIDER="mock",
)
from app.services.commercial_ted_search import Search, fetch, payload, replay

NUMBER = "885249-2026"
FIELDS = [
    "publication-number",
    "publication-date",
    "buyer-name",
    "procedure-type",
    "estimated-value-lot",
    "estimated-value-cur-lot",
    "deadline-receipt-tender-date-lot",
    "deadline-receipt-tender-time-lot",
]


def read_case():
    cmd = Search(
        action="ted_search",
        cpv="72000000",
        country="FRA",
        since="2026-12-21",
        until="2026-12-24",
        limit=3,
        confirmed=True,
    )
    result = replay(cmd, fetch(payload(cmd)))
    items = [
        {k: item[k] for k in ("number", "original", "published", "codes", "match")}
        for item in result["items"]
    ]
    query = {
        "query": f"publication-number = {NUMBER}",
        "scope": "ALL",
        "fields": FIELDS,
        "limit": 1,
        "page": 1,
    }
    raw = fetch(query)
    info = json.loads(raw)
    if (
        info.get("timedOut") is not False
        or info.get("totalNoticeCount") != 1
        or len(info["notices"]) != 1
    ):
        raise ValueError("No unique TED record")
    obj = info["notices"][0]
    if obj.get("publication-number") != NUMBER:
        raise ValueError("Unexpected TED notice")
    return {
        "api": "https://api.ted.europa.eu/v3/notices/search",
        "search": {**result, "items": items},
        "sample_in_current_page": any(i["number"] == NUMBER for i in items),
        "detail_query": query,
        "detail_sha256": sha256(raw).hexdigest(),
        "detail": {k: obj[k] for k in FIELDS},
        "link": "https://ted.europa.eu/en/notice/-/detail/" + NUMBER,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--live",
        action="store_true",
        required=True,
        help="Query only the fixed public example",
    )
    parser.parse_args()
    print(json.dumps(read_case(), ensure_ascii=False, indent=2))

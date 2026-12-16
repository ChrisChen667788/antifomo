"""Opt-in comparison using the eleven published notices from the 2.126 review."""
import argparse
import hashlib
import json
import sys
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from app.api.commercial_source_catalog import COLUMNS, COLUMN_PATHS
from app.services.commercial_intelligence import _extract, http_read
from app.services.commercial_source_parsers import parse_site_page
from app.services.commercial_track_candidates import classify_candidates
from app.services.commercial_track_subscriptions import scope_filter

AS_OF = "2026-12-11T15:45:18+08:00"
SAMPLES = {
    "ccgp-central": [
        "https://www.ccgp.gov.cn/cggg/zygg/gkzb/202612/t20261211_" + n + ".htm"
        for n in ("27862591", "27862545", "27862442", "27862429")
    ],
    "gov-policy": [
        "https://www.gov.cn/zhengce/202612/content_7087837.htm",
        "https://www.gov.cn/zhengce/content/202611/content_7087643.htm",
        "https://www.gov.cn/zhengce/202611/content_7086080.htm",
    ],
    "shenzhen-hsa": [
        "https://hsa.sz.gov.cn/xwzx/zfcg/content/post_" + n + ".html"
        for n in ("13106457", "13095668", "13092187", "13084548")
    ],
}
COMMON_TERMS = ["知识图谱", "知识库", "数字化"]
LOCAL_TERMS = ["数字化", "知识库", "数智化"]


def replay():
    rows, controls = [], []
    robots = {}
    for name, urls in SAMPLES.items():
        _, _, parser, entry = COLUMNS[name]
        address = urlsplit(entry)
        config = {"entry_url": entry, "approved_domains": [address.hostname],
                  "path_prefixes": COLUMN_PATHS.get(parser, [address.path.rstrip("/") or "/"]),
                  "parser_key": parser, "max_bytes": 524288, "_track_body_budget": True}
        for url in urls:
            reply = http_read(url, config, config["max_bytes"], robots_cache=robots)
            if reply.get("status") != 200 or "body" not in reply:
                raise RuntimeError(f"{url}: {reply.get('error')}")
            doc = parse_site_page(reply["body"], url, parser, expected="detail")["document"]
            text, title = doc["body"], doc["title"]
            facts = _extract(text, title=title)
            hit = dict(title=title, source_title=title, url=url, verified_detail=True,
                       source_kind="policy" if name == "gov-policy" else "procurement",
                       source_text=text, verified_purchaser=facts["buyer"]["value"])
            terms = LOCAL_TERMS if name == "shenzhen-hsa" else COMMON_TERMS
            config_filter = {"title_exclusions": ["监理"] if name == "shenzhen-hsa" else [],
                             "regions": [], "exclude_terms": []}
            exclusion = scope_filter(hit, config_filter)
            found = [] if exclusion else classify_candidates([hit], terms=terms, as_of=AS_OF)
            rows.append(dict(source=name, title=title,url=url,body_sha256=hashlib.sha256(text.encode()).hexdigest(),
                             filtered=exclusion, stage=found[0]["stage"] if found else None,
                             disposition=found[0]["disposition"] if found else None))
            if any(n in url for n in ("27862442","27862429")):
                c = classify_candidates([hit], terms=COMMON_TERMS + ["智能"], as_of=AS_OF)[0]
                controls.append({k:c[k] for k in ("title","url","disposition","stage","term_locations","fit","purchaser")})
    assert len(rows) == 11 and sorted(r["disposition"] for r in rows if r["disposition"]) == ["archived","policy_watch"], rows
    assert len(controls)==2 and all(c["disposition"]=="manual_review" for c in controls), controls
    assert controls[0]["term_locations"] == [{"term":"智能","fields":["purchaser"]}]
    assert {"purchaser","title"} <= set(controls[1]["term_locations"][0]["fields"])
    return {"evaluated_at":datetime.now(UTC).isoformat(),"business_clock":AS_OF,
            "scope":"fixed public notice URLs; bodies reloaded; synthetic load trial is separate",
            "notices":rows,"wide_keyword_controls":controls}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    args.output.write_text(json.dumps(replay(),indent=2,ensure_ascii=False)+"\n")

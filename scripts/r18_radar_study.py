"""Opt-in public replay. Only fixed official columns. Raw notices stay under ignored output/."""
from __future__ import annotations

import argparse
import hashlib
import json
from datetime import datetime, UTC
from pathlib import Path
import sys
from time import sleep
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from app.services.commercial_intelligence import http_read
from app.services.commercial_source_parsers import parse_site_page


STORE = ROOT / "output/r18/radar"
SOURCES = [
    ("ccgp", "https://www.ccgp.gov.cn/cggg/zygg/gkzb/"),
    ("ccgp", "https://www.ccgp.gov.cn/cggg/dfgg/gkzb/"),
    ("hebut", "https://zbcg.hebut.edu.cn/cggg/"),
]


def capture(destination, page_number=1):
    if destination.exists():
        raise ValueError("Choose a fresh output name")
    output = []
    robots = {}
    for parser, entry in SOURCES:
        if page_number == 2:
            if parser != "ccgp":
                continue
            entry += "index_1.htm"
        config = {"parser_key": parser, "entry_url": entry, "approved_domains": [urlsplit(entry).hostname],
                  "path_prefixes": ["/cggg"], "max_bytes": 262144}
        source = {"entry": entry, "pages": [], "status": "complete"}
        output.append(source)
        try:
            def read(url, role):
                sleep(2)
                result = http_read(url, config, 262144, robots_cache=robots)
                if "error" in result:
                    raise ValueError(result["error"])
                return parse_site_page(result["body"], url, parser, expected=role)

            listing = read(entry, "listing")["links"]
            source["available"] = len(listing)
            for url in listing[:20]:
                doc = read(url, "detail")["document"]
                source["pages"].append({
                    "url": url, "title": doc["title"], "body": doc["body"],
                    "observed": datetime.now(UTC).isoformat(),
                    "digest": hashlib.sha256(doc["body"].encode()).hexdigest(),
                })
        except ValueError as exc:
            source["status"] = str(exc)
        print(entry, len(source["pages"]), source["status"], flush=True)
    destination.parent.mkdir(parents=True, exist_ok=True)
    with destination.open("x") as handle:
        json.dump(output, handle, ensure_ascii=False)
    destination.chmod(0o600)



def configs():
    from app.services.commercial_track_subscriptions import Definition
    for name in ("ai-software", "infrastructure"):
        path = ROOT / "src/components/commercial" / (name + "-track.json")
        rule = json.loads(path.read_bytes())
        yield Definition(name=rule["name"], terms=rule["terms"], synonym_groups=rule["groups"],
                         title_exclusions=rule["skipTitles"], subject_exclusions=[rule["omit"]],
                         source_ids=["9082882b-d646-4f6c-ab38-807c6d0ec59d"],
                         idempotency_key="isolated-replay").model_dump()


def replay(page, rules):
    from app.services.commercial_track_reasons import classify, signal_hit
    from app.services.commercial_track_screening import inspect_lot
    from app.services.commercial_track_rescue import second_read

    sha = hashlib.sha256(page["body"].encode()).hexdigest()
    if page["digest"] != sha:
        raise ValueError("Changed original")
    cursor, spans = 0, []
    for i, raw in enumerate(page["body"].splitlines(keepends=True)):
        spans.append(dict(id=str(i), revision_id=sha, text=raw.rstrip("\r\n"), char_start=cursor))
        cursor += len(raw)
    signal = dict(id="fixture", source_id="local", revision_id=sha, title=page["title"],
                  url=page["url"], kind="policy" if "www.gov.cn" in page["url"] else "procurement",
                  spans=spans, facts={})
    hit = signal_hit(signal)
    matches = [row for cfg in rules for row in classify([hit], cfg, 1, page["observed"])]
    lanes = {inspect_lot(signal, row.get("package_id"))["lane"] for row in matches if not row.get("excluded")}
    missed = not matches and any(second_read(signal, cfg, 1, page["observed"]) for cfg in rules)
    primary = bool(lanes - {"equipment", "subscription"})
    return dict(url=page["url"], sha256=sha, observed=page["observed"], vocabulary=bool(lanes),
                lanes=sorted(lanes), first=primary, rescue=missed, first_and_rescue=primary or missed)


def report():
    history = ROOT / "docs/r16/2.163.3-radar"
    old = json.loads((history / "sample.json").read_bytes())
    extension = json.loads((history / "extension.json").read_bytes())
    background = {item["url"] for item in extension["infrastructure_hits_on_all"]}
    labels = json.loads((ROOT / "docs/r18/radar/labels.json").read_bytes())
    cache = {p["digest"]: p for f in (ROOT / "output/r16patch/public").glob("*.json")
             for source in json.loads(f.read_bytes())["sources"] for p in source["pages"]}
    rows, rules = [], list(configs())
    for oldrow in [*old["rows"], *extension["unique_extra_rows"]]:
        original = cache[oldrow["sha256"]]
        if oldrow["url"] != original["url"]:
            raise ValueError("Wrong page")
        rows.append(dict(**replay({**original, "observed": oldrow["observed"]}, rules),
                         group="known", verdict=oldrow["verdict"],
                         recorded=bool(oldrow["new"]) or oldrow["url"] in background))
    sources = json.loads((STORE / "private/cn1.json").read_bytes())
    sources.extend(json.loads((STORE / "private/cn2.json").read_bytes()))
    fresh, overlap = set(), 0
    for source in sources:
        for page in source["pages"]:
            if page["digest"] in cache or page["digest"] in fresh:
                overlap += 1
                continue
            fresh.add(page["digest"])
            group = "held_out" if source["entry"].endswith("index_1.htm") else "new"
            rows.append(dict(**replay(page, rules), group=group, verdict=labels[page["digest"]]))
    if fresh != set(labels) or len(rows) != len({r["sha256"] for r in rows}):
        raise ValueError("Unknown or repeated original")
    return dict(entries=[dict(entry=s["entry"], read=len(s["pages"]), status=s["status"]) for s in sources],
                overlap=overlap, rows=rows)


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("--capture", help="new, local-only JSON filename; overwriting is disabled")
    cli.add_argument("--page", type=int, choices=[1, 2], default=1)
    cli.add_argument("--report", action="store_true", help="replay local 2026-12-16 and 2026-12-18 caches")
    args = cli.parse_args()
    if args.capture:
        if Path(args.capture).name != args.capture or not args.capture.endswith(".json"):
            raise ValueError("Expected a file name ending with .json")
        capture(STORE / "private" / args.capture, args.page)
    elif args.report:
        (STORE / "public.json").write_text(json.dumps(report(), indent=2, ensure_ascii=False) + "\n")
    else:
        cli.print_help()


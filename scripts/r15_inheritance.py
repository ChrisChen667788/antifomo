"""Build and score synthetic role-card retrieval using only the production ranking module."""
import argparse
import csv
import hashlib
import json
import math
from pathlib import Path
import random
import sys
from time import perf_counter
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from app.services.commercial_experience_rank import rank_experience, needs_source

BASE = ROOT / "docs/r15"
QUESTIONS = list(csv.reader((BASE / "questions.tsv").read_text().splitlines(), delimiter="\t"))[1:]
BOOK = json.loads((ROOT / "docs/r14/questions.json").read_text())
assert len(QUESTIONS) == len(set(q[3] for q in QUESTIONS)) == 52
assert not {q[3] for q in QUESTIONS} & {q[2] for rows in BOOK["questions"].values() for q in rows}


def fixture(size):
    cards = []
    for key, role, title, step, stop, out in BOOK["cards"]:
        content = (f"适用岗位：{role}\n适用情形：{title}\n停止或转人工的条件：{stop}\n"
                   f"办理步骤：\n{step}\n交给下一岗的产物：{out}")
        cards.append(dict(id=key, title=title, content=content))
    # Archived generic methods already cleared for reuse. Old customer facts never enter this pool.
    groups = "制造 金融 园区 教育 物流 零售 传媒 医疗 能源 政务".split()
    products = "数据仓库 模型服务 终端设备 缓存 集群调度 知识助手 智能客服 文档抽取 代码助手 向量检索".split()
    operations = "客户回访纪要 竞争情报归档 演示预约 采购意向订阅 测试环境申请 发版登记 合同编号索引 用户培训 值班排班 交付物归档".split()
    topics = "联系人 设备清单 责任人 审批单 验收附件 截图 时间 备注 会议室 巡检表".split()
    for n in range(size - len(cards)):
        role = ["销售", "售前", "交付", "服务"][n % 4]
        title = f"{groups[n % 10]}{products[n // 10 % 10]}·{operations[n // 100 % 10]}·{topics[n // 1000]}"
        content = (f"适用岗位：{role}\n适用情形：{title}\n停止或转人工的条件：登记不完整时退回。\n"
                   f"办理步骤：\n按月归档{topics[n // 1000]}的索引和处理日期。\n交给下一岗的产物：登记记录")
        cards.append(dict(id=f"B{n:05}", title=title, content=content))
    random.Random(20261213).shuffle(cards)
    return dict(cards=cards, queries=[q[-1] for q in QUESTIONS])


def pack(n):
    return (json.dumps(fixture(n), ensure_ascii=False) + "\n").encode()


def score(n, raw):
    cases = fixture(n)
    if raw:
        assert raw["input_sha256"] == hashlib.sha256(pack(n)).hexdigest()
        assert [r["query"] for r in raw["results"]] == cases["queries"]
    rows = []
    records = [SimpleNamespace(**r) for r in cases["cards"]]
    for i, (role, kind, target, query) in enumerate(QUESTIONS):
        begin = perf_counter()
        local, _, choice = rank_experience(query, records, role=role)
        row = dict(role=role, kind=kind, target=target, query=query, disposition=choice,
                   local_ms=round((perf_counter() - begin) * 1000, 3), local=[r.id for r in local[:3]])
        if raw:
            results = raw["results"][i]
            ids = {r.id for r in records}
            ranks = {k: j for j, k in enumerate(results["ranked"]) if k in ids}
            # Ordinary dense+lexical RRF, equal weights. Same local authorization and fact gate.
            votes = {}
            if not needs_source(query):
                for order in ([r.id for r in local[:50]], [k for k, _ in results["cosine"]]):
                    for j, key in enumerate(order):
                        if key in ids:
                            votes[key] = votes.get(key, 0) + 1 / (61 + j)
            row["hybrid"] = sorted(votes, key=lambda k: (-votes[k], k))[:3]
            row["raw_plugin"] = list(ranks)[:3]
            assisted = rank_experience(query, records, ranks, role=role)[0]
            row["assisted"] = [r.id for r in assisted[:3]]
            row["plugin_ms"] = results["elapsed_ms"]
        rows.append(row)
    metrics = {}
    for mode in ("local", "hybrid", "raw_plugin", "assisted") if raw else ("local",):
        positives = [r for r in rows if r["target"] != "-"]
        hit = lambda r: r[mode][:1] == [r["target"]]
        metrics[mode] = dict(top1=sum(map(hit, positives)), top3=sum(r["target"] in r[mode] for r in positives),
            oral=sum(hit(r) for r in positives if r["kind"] == "口语"),
            high_risk_recommendations=sum(bool(r[mode]) for r in rows if r["kind"] == "高风险"),
            negative_empty=sum(not r[mode] for r in rows if r["target"] == "-"),
            by_role={role: sum(hit(r) for r in positives if r["role"] == role) for role in ("销售","售前","交付","服务")})
    return dict(size=n, synthetic=True, embedding=raw["embedding"] if raw else None, sample=dict(positive=40, oral=24, negative=12, high_risk=8),
                local_rank_p95_ms=sorted(r["local_ms"] for r in rows)[math.ceil(len(rows)*.95)-1],
                input_sha256=hashlib.sha256(pack(n)).hexdigest(), metrics=metrics, rows=rows)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("size",type=int,choices=[100,1000,10000])
    ap.add_argument("--build",type=Path)
    ap.add_argument("--results",type=Path)
    ap.add_argument("--output",type=Path)
    ap.add_argument("--holdout",action="store_true")
    args = ap.parse_args()
    if args.holdout:
        former = {q[3] for q in QUESTIONS}
        QUESTIONS = list(csv.reader((BASE / "holdout.tsv").read_text().splitlines(), delimiter="\t"))[1:]
        assert len(QUESTIONS) == len({q[3] for q in QUESTIONS}) == 52
        assert not former & {q[3] for q in QUESTIONS}
    if args.build:
        args.build.write_bytes(pack(args.size))
    if args.output:
        report = score(args.size, json.loads(args.results.read_text()) if args.results else None)
        args.output.write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n")
        print(report["metrics"])

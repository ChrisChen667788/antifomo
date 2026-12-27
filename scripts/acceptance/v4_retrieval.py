"""Run the actual opt-in CPU BGE path on a fixed synthetic corpus. No downloads."""

from __future__ import annotations

import json
import sys
from datetime import UTC, datetime
from pathlib import Path
from time import monotonic
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

# Role, reference, memory, novice question. No tuning takes place on this set.
CASES = [
    (
        "sales",
        "S01",
        "投标文件递交前，商务负责人须确认授权书原件。",
        "谁来核验投标授权书？",
    ),
    (
        "sales",
        "S02",
        "渠道伙伴有客户跟进权限，报价折扣由财务审批。",
        "给客户打折找谁签字？",
    ),
    (
        "sales",
        "S03",
        "采购公告更正后需要重排投标日程并通知伙伴。",
        "遇到标讯延期了怎么排时间？",
    ),
    (
        "presales",
        "P01",
        "标包一要求提供第三方兼容性检测报告。",
        "第一包缺了什么测试证明？",
    ),
    (
        "presales",
        "P02",
        "演示环境的服务器由客户准备，售前仅负责软件安装。",
        "做演示谁出机器？",
    ),
    (
        "presales",
        "P03",
        "偏离表必须标明技术条款的原文页码。",
        "写技术偏离表怎么引用出处？",
    ),
    (
        "delivery",
        "D01",
        "试运行结束需双方签署验收单才能申请支付尾款。",
        "最后一笔钱什么时候能收？",
    ),
    (
        "delivery",
        "D02",
        "需求变更必须先由项目经理评估额外人天。",
        "客户要加功能，谁估工作量？",
    ),
    ("delivery", "D03", "数据迁移异常须恢复原库并核查记录总量。", "搬库失败怎么回滚？"),
    (
        "service",
        "H01",
        "严重故障需要值班工程师在两小时内响应。",
        "出了严重故障多久要回电？",
    ),
    (
        "service",
        "H02",
        "年度维保到期前九十天由客户成功经理发起续约。",
        "服务快过期找谁续费？",
    ),
    (
        "service",
        "H03",
        "夜班交接单应保留未关闭工单和下一次回访时间。",
        "夜班换人时哪些事要写下来？",
    ),
]
NEGATIVES = ["花卉的最佳种植季节", "员工休假政策", "酒店早餐的供应时间"]


def trials():
    return [(role, ref, question) for role, ref, _, question in CASES] + [
        ("out_of_scope", None, q) for q in NEGATIVES
    ]


def measure(results):
    valid = [r for r in results if r["expected"]]
    return {
        "positive": len(valid),
        "hit1": sum(r["expected"] in r["top"][:1] for r in valid),
        "hit5": sum(r["expected"] in r["top"][:5] for r in valid),
        "negative": len(results) - len(valid),
        "false_answer": sum(bool(r["top"]) for r in results if not r["expected"]),
        "rows": results,
    }


def snapshot():
    return {
        "documents": [
            {
                "id": ref,
                "volume": "v",
                "rows": [
                    {
                        "ref": ref,
                        "mode": "text",
                        "usable": True,
                        "effective": text,
                        "page": 1,
                        "location": "1",
                    }
                ],
            }
            for _, ref, text, _ in CASES
        ]
    }


def main():
    import torch

    torch.set_num_threads(1)
    from app.services import commercial_v4_retrieval as r

    now = datetime.now(UTC)
    source = snapshot()
    state = {}
    start = monotonic()
    for action in ["build", "build", "activate"]:
        r.change(SimpleNamespace(action=action), state, source, {}, None, now)
    if state["active"]["id"] != r.bge.IDENTITY:
        raise RuntimeError("unverified checkpoint")
    output = {
        "synthetic": True,
        "torch": str(torch.__version__),
        "threads": torch.get_num_threads(),
        "index_ms": round((monotonic() - start) * 1000),
        "index": r.index_summary(state["active"], r.mark(r.corpus(source))),
    }
    for arm in ["lexical", "hybrid"]:
        results = []
        for role, ref, question in trials():
            cmd = SimpleNamespace(
                query=question,
                hybrid=arm == "hybrid",
                filters=False,
                expand=False,
                domain="",
                volume=None,
                historical=None,
                rerank=False,
            )
            start = monotonic()
            result = r.query(cmd, state, source, None, now)
            if result["path"] != arm:
                raise RuntimeError("unexpected fallback")
            group = result["groups"][0]
            results.append(
                {
                    "question": question,
                    "role": role,
                    "expected": ref,
                    "top": group["top"],
                    "vector_hits": group["semantic"],
                    "elapsed_ms": round((monotonic() - start) * 1000),
                }
            )
        output[arm] = measure(results)
    output_path = ROOT / "output/acceptance/v4-retrieval.json"
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(output, ensure_ascii=False, indent=2) + "\n")
    print(
        {
            arm: {k: v for k, v in output[arm].items() if k != "rows"}
            for arm in ("lexical", "hybrid")
        }
    )


if __name__ == "__main__":
    main()

"""One-time post-selection diagnostic for the shipped Chinese slide selector.

These entirely synthetic prompts are independent of the training and calibration
sets. This file does not export examples, change the model, or fit anything.
Once scored, these cases are regression tests, not a fresh selection holdout.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import time
from collections import Counter
from pathlib import Path

from .catalog import save

_ROUTES = ("layers", "journey", "evidence")
_CASES = (
    (
        "用一页给合作社讲清土壤探针、自动阀和灌溉主机之间怎么传信号",
        "用一页演示果农怎样在手机上给三个地块轮流浇水",
        "节水补助怎么证明符合申报条件，水量和地块面积分别以什么为准",
    ),
    (
        "给调度员画出集装箱码头岸桥定位系统的技术架构",
        "船到锚地之后码头各岗位怎么接力，一直说到第一只箱子落地",
        "客户质疑有一箱货交错了，哪些单号和时间戳能还原事实",
    ),
    (
        "给矿方解释井下无人车遇到岔道时由哪个控制器接管，信息来自哪里",
        "把无人车换班交接做成可照着执行的操作步骤",
        "无人车在巷道内的制动距离达标了吗，给出验收证据的整理方法",
    ),
    (
        "影院排片系统在总部和各个影厅之间如何分配存储与播放任务",
        "新片拿到密钥之后，放映员如何准备首场放映，做成一张培训页",
        "有个影厅申请加映，现有放映许可是否覆盖这次变更要查哪些信息",
    ),
    (
        "天文台的数据流从望远镜的探测器到科学家的工作站，中间有哪些计算节点",
        "给新来的观测员说明怎样提交申请、等候分配和领取观测结果",
        "展示本批观测数据的质量判据，哪些图像需要剔除",
    ),
    (
        "海上风机远程控制的各子系统之间有什么依赖关系",
        "请按登塔前、检修中和离场后列出来，值班工程师各要完成哪些事",
        "检修单位想结算尾款，列明还欠哪些记录以及谁的签字才算有效",
    ),
    (
        "博物馆导览耳机怎么知道游客站在哪件展品前，画一张连接示意图",
        "策展人借入一件文物直至归还的完整流程，一页讲完",
        "展品入馆时表面已有划痕还是运输途中碰坏的，看哪几份交接资料能分清",
    ),
    (
        "希望芯片设计团队看懂仿真集群、作业调度器和许可证服务器怎么配合",
        "做一次芯片投片前从设计冻结到版图交付的里程碑说明",
        "流片前哪些检查结果必须归档，豁免项怎么确认已经得到批准",
    ),
    (
        "养老机构床头呼叫系统由哪些硬件和软件组成，护士站与家属端各能看到什么",
        "老人夜间按了呼叫铃，值班人员应该怎么处置直到家属收到结果",
        "夜班是否在五分钟内到场，写清核对依据以及没有打卡记录时如何认定",
    ),
    (
        "帮市政客户梳理雨水泵站的感知层、控制层和指挥中心的职责边界",
        "暴雨预警发布后如何启动临时排涝并恢复常态，组织成时间线",
        "汛期演练报告中的排水能力是真是假，现场该留哪些可供复查的资料",
    ),
)
_NEUTRAL = (
    "把这份报告里所有小字号改大两号，其他地方先别动",
    "给董事会上用的演示稿拟两个正式一点的标题",
    "沿用公司上季度的标准封面，改掉日期和部门名称",
    "可以把资料库里的照片换成横版高清图吗",
    "请把这段面向投资人的文字压缩到七十个字以内",
    "品牌规范昨天更新了，帮我改一遍页脚的标识和配色",
    "只要演讲者备注，不需要生成新的幻灯片",
    "总结一下这份访谈里客户最关心的三个问题",
    "演示稿里哪一张图适合做会后海报的背景",
    "给现场听众写一段不超过三十秒的开场白",
)


def evaluate():
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "backend"))
    from app.services import commercial_slides_craft as craft
    from app.services import commercial_slides_intent as intent

    folder = os.environ.get("ANTIFOMO_SLIDES_BGE_DIR", "").strip()
    method = "bge" if folder else "tfidf"
    params = intent._parameters()[method]
    started = time.perf_counter()
    if folder:
        import torch

        torch.set_num_threads(min(4, torch.get_num_threads()))
        if not intent._encoder(folder, params["sha256"]):
            raise ValueError("local model unavailable")
    prompts = [q for row in _CASES for q in row] + list(_NEUTRAL)
    expected = list(_ROUTES) * len(_CASES)
    if len(set(prompts)) != len(prompts) or len(prompts) != len(expected) + len(
        _NEUTRAL
    ):
        raise ValueError("duplicate or incomplete holdout")
    fingerprint = hashlib.sha256(
        json.dumps([prompts, expected], ensure_ascii=False).encode()
    ).hexdigest()
    requests = [{"prompt": q, "material": "", "composition": "auto"} for q in prompts]
    n = len(expected)

    def report(choices):
        matches = [p for p, t in zip(choices[:n], expected, strict=True) if p == t]
        return {
            "test_hits": len(matches),
            "hits_by_route": dict(Counter(matches)),
            "test_assigned": sum(bool(p) for p in choices[:n]),
            "neutral_assigned": sum(bool(p) for p in choices[n:]),
            "neutral_distribution": dict(Counter(x or "abstain" for x in choices[n:])),
        }

    warm = time.perf_counter()
    legacy = report([craft.legacy_select(req) for req in requests])
    shipped = report([craft.select(req) for req in requests])
    elapsed = time.perf_counter() - warm
    hints = report([intent.suggest(q) for q in prompts])
    return {
        "suite_sha256": fingerprint,
        "method": method,
        "domains": len(_CASES),
        "positives": n,
        "neutral": len(_NEUTRAL),
        "thresholds": params["thresholds"],
        "load_seconds": round(warm - started, 3),
        "legacy": legacy,
        "suggest": hints,
        "actual_select": shipped,
        "select_and_legacy_seconds": round(elapsed, 4),
        "note": "A neutral assignment in select may be its mandatory default. Only suggest can reject.",
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    dest = parser.parse_args().out
    if dest.exists():
        parser.error("select a new report path")
    save(dest, evaluate())

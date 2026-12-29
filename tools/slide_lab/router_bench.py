"""Offline model-size ablation. Only the length prior sees private aggregate data.

The separate intent diagnostic is entirely synthetic. A frozen encoder can cache
the input to its final FFN output projection, allowing a genuine, reversible
low-rank delta on the last BERT block without training on proprietary text.
Run from repository root. No model files are downloaded, modified or exported.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import sys
import time
from pathlib import Path

import numpy as np

from .catalog import save
from .model import LAYOUTS, _observations, _prob, family_split, table_loop

ROUTES = ("layers", "journey", "evidence")
# Three requests per industry: component dependencies, ordered operations,
# acceptance or evidence. Group before splitting; no shuffled near-neighbours.
_TRAIN = (
    (
        "零售退货的店员端如何从检索服务查制度库",
        "顾客退货从提交小票到店长处理分几步",
        "退货要提供什么凭据，哪些情况需退回补证",
    ),
    (
        "银行开户系统的身份核验接口与核心账务怎样相连",
        "按时间顺序展示开户申请、身份验证和激活",
        "开户材料缺失时的拒收条件和所需证件",
    ),
    (
        "物流仓库的扫码枪、库存中心与运输系统分别承担什么",
        "入库操作从卸货、扫码到上架怎么走",
        "哪几份记录能证明入库数量没有差错",
    ),
    (
        "医院挂号平台的系统架构与号源数据来源",
        "挂号后到候诊再到诊室的就诊流程",
        "预约号源回放验收看哪些日志和原始单据",
    ),
    (
        "客服机器人底层有哪些知识模块和推理服务",
        "工单登记后谁复核、谁回访、何时关单",
        "关单要有客户确认，列明接收条件与例外",
    ),
    (
        "工厂产线的摄像头经边缘网关接入哪些质检组件",
        "讲清楚首件检查的流程和异常退回动作",
        "抽检合格判据及原始样本核查要求",
    ),
    (
        "智慧校园的教师端、课程引擎、题库分层关系",
        "考试开始前到阅卷归档的操作路径",
        "成绩复查需要哪些答题记录作为证据",
    ),
    (
        "新闻平台的推荐服务如何读取内容仓和兴趣画像",
        "新闻编辑、校对、排期和发布的先后顺序",
        "上线前审核的授权范围和版权凭证",
    ),
    (
        "酒店前台实际会调用哪些房态、订单和收款服务",
        "演示从预订、入住到退房的步骤",
        "核实押金是否已退需要对照哪张回单",
    ),
    (
        "法务助手的合同解析、条款索引和原文存放位置",
        "合同发起后按哪个次序会签和用印",
        "合同签发有哪几项必须核验的授权证据",
    ),
    (
        "施工现场传感器和安全中台之间的数据流",
        "隐患登记到整改再到复验的完整流程",
        "工程完工验收时照片与质量报告是否齐备",
    ),
    (
        "直播间、转码集群、内容分发的技术架构",
        "主播开播后如何一步步切换连麦和回放",
        "直播违规申诉的判定标准和留档依据",
    ),
    (
        "研究数据平台中实验台、计算节点和对象存储的关系",
        "试验第一步做什么，接着采集，最后如何归档",
        "判断研究结果可信需要哪些原始记录",
    ),
    (
        "园区门禁设备怎么连接权限服务和员工目录",
        "访客预约到入园再离开的路径",
        "核发通行证的前提及拒绝条件",
    ),
    (
        "基金投研终端所依赖的行情源和风控系统",
        "投顾下单经过哪些复核环节才能成交",
        "客户风险适配凭什么判定，材料有遗漏怎么办",
    ),
    (
        "餐厅自助点单和后厨打印机由哪些接口串起来",
        "顾客下单后按什么顺序出单、上菜和结账",
        "后厨食品安全评审时的温控留痕和批次依据",
    ),
    (
        "财务报账入口、查验组件与会计账套如何分工",
        "员工报销从贴票到打款的全流程",
        "报销能否通过要出示哪些票据和审批单",
    ),
    (
        "运维告警平台有哪几层，原始指标存放在哪",
        "一次机器故障是怎么被发现和恢复的",
        "哪些监控数据能证明故障已经消除",
    ),
)
_DEV = (
    (
        "让人一眼理解数字图书馆前端与馆藏索引的连接",
        "读者怎么一步一步续借馆藏",
        "逾期罚款的依据、豁免边界和申诉凭证",
    ),
    (
        "体育场检票员手机背后是哪几个服务在支撑",
        "观众买票进场的完整路径",
        "哪张票可入场，遇到重复检票如何判定",
    ),
    (
        "市民热线应用怎样从委办局库提取办事指南",
        "展示咨询、转办、跟进直至市民反馈的顺序",
        "市民投诉是否办结要检查什么回执",
    ),
    (
        "招聘门户的简历解析器、职位检索与人才表的职责",
        "候选人从投递到入职沿途经历的节点",
        "背调还缺什么证明，能否发出录用通知",
    ),
    (
        "气象门户从观测站到预报模型的组成架构",
        "天气警报发布前的值班操作",
        "怎么核实本次预报误差，比较实测和预测",
    ),
    (
        "家电控制器依赖的设备协议和本地规则引擎",
        "演示首次配网的操作顺序",
        "返修申请属于哪种保修范围，需要什么凭证",
    ),
)
_TEST = (
    (
        "机场值机屏上的座位信息从哪个库来，中间经谁转接",
        "托运行李要先做什么，然后才可以安检登机",
        "行李破损能赔多少，判断要用的原单和照片是什么",
    ),
    (
        "冷链温度大屏、车载探头和汇聚平台怎么接在一起",
        "温度超限后先通知谁，再去哪里拦截货物",
        "收货时凭什么知道没断过冷，少一段记录还能收吗",
    ),
    (
        "光伏电站一套远程监控到底由什么组成",
        "设备并网操作分解给新值班员看",
        "发电收益达标与否要对照哪几张电表读数",
    ),
    (
        "药店处方核验的小程序需要和哪些后台打交道",
        "配药台接过处方以后到交付给患者发生了什么",
        "什么样的处方不能受理，药师签名在哪里核实",
    ),
    (
        "车机导航的地图渲染、路线计算和路况源各在哪一端",
        "行车路线临时变更时用户要依次点哪里",
        "地图版本是否获准商用，检查地域限制和批件",
    ),
    (
        "保险理赔流程涉及的影像仓、定损模型和坐席端分工",
        "保单续约这件事，按经办先后列出每个人的动作",
        "什么时候可以认定理赔资料齐了，缺了啥得退件",
    ),
    (
        "燃气巡检系统端、边、云分别部署了什么",
        "沿着巡检员的一天排出开工至收工的节点",
        "泄漏排查完毕凭哪些报告才能确认现场安全",
    ),
    (
        "游戏商城里背包、支付和资产账本靠什么互通",
        "把玩家购买道具前后每一步画出来",
        "判定道具重复扣费要拿交易号核对哪些账目",
    ),
    (
        "档案数字化平台的文字识别、索引构建和在线阅览如何协作",
        "扫描一份档案直到能查到它，总共要经过几道工序",
        "档案扫描清晰度不够时，质检员依据哪条标准退回",
    ),
    (
        "环保监测项目评审需要看清采样终端和分析引擎的连接",
        "污染超标后的响应路径从接报一直讲到解除",
        "排放数据能否作为处罚依据，先检查校准文件和采样单",
    ),
    (
        "汽车租赁试点中订单中台到车锁的控制链路",
        "从选车开始一步一步说到还车和结清费用",
        "刮擦是否发生在租用期间，核实交车前后的影像",
    ),
    (
        "政采评审门户上查询标包时会访问什么模块、哪套数据",
        "专家签到、评审、回避和归档各在什么时间做",
        "投标延期后原件已到期，要补什么才可以签发",
    ),
)
_NEGATIVE = (
    "保留这份母版原有的颜色",
    "帮我把照片弄清楚",
    "今天股市怎么走",
    "做一个致谢页",
    "只改封面字体",
    "两种套餐按价格并排展示",
    "没想好要谈什么",
    "画一只蓝色的小鸟",
    "生成封面标题",
    "换个简洁一点的图标",
    "把这些重点分成四段",
    "全篇翻译成英文",
)


def semantic_data():
    groups = [*_TRAIN, *_DEV, *_TEST]
    text = [q for row in groups for q in row] + list(_NEGATIVE)
    n = 3 * len(_TRAIN)
    d = n + 3 * len(_DEV)
    h = 3 * len(groups)
    if len(set(text)) != len(text) or any(len(g) != 3 for g in groups):
        raise ValueError("duplicate or incomplete benchmark")
    return text, np.arange(h) % 3, (slice(n), slice(n, d), slice(d, h), slice(h, None))


def _extract(text, weights):
    """Cache CLS activations just before the final pretrained affine projection."""
    import torch
    from transformers import AutoModel, AutoTokenizer

    weights = weights.resolve(strict=True)
    torch.set_num_threads(min(torch.get_num_threads(), 4))
    started = time.perf_counter()
    tok = AutoTokenizer.from_pretrained(
        weights, local_files_only=True, trust_remote_code=False
    )
    model = (
        AutoModel.from_pretrained(
            weights,
            local_files_only=True,
            trust_remote_code=False,
            use_safetensors=True,
        )
        .eval()
        .requires_grad_(False)
    )
    if model.config.model_type != "bert":
        raise ValueError("BERT-type local model required")
    last = model.encoder.layer[-1].output
    pre = []
    res = []
    reference = []
    lat = []

    def store(_layer, inputs):
        pre.append(inputs[0][:, 0, :].clone())
        res.append(inputs[1][:, 0, :].clone())

    hook = last.register_forward_pre_hook(store)
    ready = time.perf_counter()
    with torch.no_grad():
        for i in range(0, len(text), 8):
            t = time.perf_counter()
            batch = tok(
                text[i : i + 8],
                return_tensors="pt",
                truncation=True,
                padding=True,
                max_length=128,
            )
            reference.append(model(**batch).last_hidden_state[:, 0, :].clone())
            lat.append((time.perf_counter() - t) * 1000)
    hook.remove()
    full = torch.cat(reference)
    feats = torch.cat(pre)
    skip = torch.cat(res)
    with torch.no_grad():
        raw = last.dense(feats) + skip
        if not torch.allclose(last.LayerNorm(raw), full, rtol=3e-4, atol=3e-5):
            raise ValueError("cached projection does not reproduce encoder")
    meta = {
        "model_type": model.config.model_type,
        "blocks": len(model.encoder.layer),
        "dimension": model.config.hidden_size,
        "parameters": sum(p.numel() for p in model.parameters()),
        "weights_bytes": (weights / "model.safetensors").stat().st_size,
        "load_seconds": round(ready - started, 3),
        "encode_seconds": round(sum(lat) / 1000, 3),
        "ms_per_prompt_batched": round(sum(lat) / len(text), 3),
        "checkpoint": weights.name
        if len(weights.name) == 40
        and all(c in "0123456789abcdef" for c in weights.name)
        else None,
        "device": "cpu",
        "max_batch": 8,
        "cache_check": True,
    }
    return feats, raw, last.LayerNorm, meta


def _adapter(parts, y, splits, rank, seed, epochs=60):
    import torch
    from torch import nn
    from torch.nn.functional import cross_entropy

    t = time.perf_counter()
    torch.manual_seed(seed)
    features, raw, norm, _ = parts
    tr, dev, _, _ = splits
    target = torch.as_tensor(y, dtype=torch.long)
    head = nn.Linear(raw.shape[1], len(ROUTES))
    groups = [{"params": list(head.parameters()), "lr": 0.003}]
    if rank:
        a = nn.Parameter(torch.empty(rank, features.shape[1]))
        b = nn.Parameter(torch.zeros(raw.shape[1], rank))
        nn.init.kaiming_uniform_(a, a=math.sqrt(5))
        groups.append({"params": [a, b], "lr": 0.001})

    def predict(s):
        x = raw[s]
        if rank:
            x = x + (features[s] @ a.T) @ b.T
        return head(norm(x))

    optimizer = torch.optim.AdamW(groups, weight_decay=0.01)
    parameters = [p for group in groups for p in group["params"]]
    best = float("inf")
    for epoch in range(1, epochs + 1):
        optimizer.zero_grad()
        cross_entropy(predict(tr), target[tr]).backward()
        optimizer.step()
        with torch.no_grad():
            loss = cross_entropy(predict(dev), target[dev]).item()
            if loss < best:
                best = loss
                winner = epoch
                states = [p.detach().clone() for p in parameters]
    with torch.no_grad():
        for p, state in zip(parameters, states, strict=True):
            p.copy_(state)
        scores = predict(slice(None)).softmax(-1).numpy()
    return scores, {
        "parameters": sum(p.numel() for p in parameters),
        "seed": seed,
        "epoch": winner,
        "dev_loss": round(best, 5),
        "seconds": round(time.perf_counter() - t, 3),
    }


def semantic(weights, parts=None, export=None):
    import torch
    from sklearn.feature_extraction.text import TfidfVectorizer
    from sklearn.linear_model import LogisticRegression
    from sklearn.metrics import log_loss
    from torch.nn.functional import normalize

    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "backend"))
    from app.services import commercial_slides_craft as craft

    text, y, splits = semantic_data()
    tr, dev, ts, neg = splits
    all_text = text + list(_CALIBRATION_NEGATIVES)
    guarded = {}
    params = {"version": 1, "routes": list(ROUTES)}

    def export_method(name, scores, settings):
        thresholds = _calibrate(scores[dev], y[dev], scores[len(text) :])
        guarded[name] = _evaluate_guard(
            scores[: len(text)], thresholds, text, y, splits
        )
        params[name] = {**settings, "thresholds": thresholds}

    out = {}

    def record(name, p, m):
        pred = p.argmax(1)
        m["dev_hits"] = int((pred[dev] == y[dev]).sum())
        m["test_hits"] = int((pred[ts] == y[ts]).sum())
        m["hits_by_class"] = [
            int(((pred[ts] == i) & (y[ts] == i)).sum()) for i in range(3)
        ]
        m["out_of_scope_assignments"] = [int((pred[neg] == i).sum()) for i in range(3)]
        out.setdefault(name, []).append(m)

    rows = [
        ROUTES.index(
            getattr(craft, "legacy_select", craft.select)(
                {"composition": "auto", "prompt": q, "material": ""}
            )
        )
        for q in text
    ]
    record("rules", np.eye(3)[rows], {"parameters": 0})
    t = time.perf_counter()
    vec = TfidfVectorizer(analyzer="char", ngram_range=(1, 2)).fit(text[tr])
    x = vec.transform(text)
    candidates = []
    for c in (0.1, 1, 10, 100):
        clf = LogisticRegression(C=c, max_iter=500).fit(x[tr], y[tr])
        candidates.append((log_loss(y[dev], clf.predict_proba(x[dev])), c, clf))
    loss, c, clf = min(candidates)
    record(
        "tfidf",
        clf.predict_proba(x),
        {
            "parameters": int(clf.coef_.size + clf.intercept_.size),
            "c": c,
            "vocabulary": len(vec.vocabulary_),
            "dev_loss": round(loss, 5),
            "seconds": round(time.perf_counter() - t, 3),
        },
    )
    if parts is None:
        parts = _extract(all_text, weights)
    _, raw, norm, meta = parts
    z = normalize(norm(raw)).detach()
    centroids = normalize(torch.stack([z[tr][y[tr] == k].mean(0) for k in range(3)]))
    bge_scores = (z @ centroids.T).numpy()
    record("centroid", bge_scores[: len(text)], {"parameters": centroids.numel()})
    with (weights / "model.safetensors").open("rb") as stream:
        sha = hashlib.file_digest(stream, "sha256").hexdigest()
    export_method(
        "bge",
        bge_scores,
        {"sha256": sha, "centroids": centroids.double().numpy().round(8).tolist()},
    )
    clfdata = {
        "bias": clf.intercept_.round(8).tolist(),
        "vocabulary": {
            g: [float(round(vec.idf_[j], 8)), *clf.coef_[:, j].round(8).tolist()]
            for g, j in sorted(vec.vocabulary_.items())
        },
    }
    from app.services.commercial_slides_intent import _scores

    portable = np.asarray([_scores(q, clfdata) for q in all_text])
    if not np.allclose(portable, clf.predict_proba(vec.transform(all_text)), atol=1e-6):
        raise ValueError("portable classifier mismatch")
    export_method("tfidf", portable, clfdata)
    if export:
        from .catalog import atomic

        atomic(
            export,
            json.dumps(
                params, ensure_ascii=False, separators=(",", ":"), allow_nan=False
            )
            + "\n",
        )
    for seed in (17, 43, 71):
        for rank in (0, 1, 4, 16):
            p, m = _adapter(parts, y, splits, rank, seed)
            record(f"lora_{rank}" if rank else "linear", p[: len(text)], m)
    return {
        "summary": {k: [m["test_hits"] for m in runs] for k, runs in out.items()},
        "encoder": meta,
        "methods": out,
        "guarded": guarded,
        "calibration_negatives": len(_CALIBRATION_NEGATIVES),
        "route_order": list(ROUTES),
        "split_sizes": [len(text[s]) for s in splits],
        "group": "industry",
        "note": "Forced classification for synthetic requests only; all 12 out-of-scope cases misrouted by construction.",
    }


_CALIBRATION_NEGATIVES = (
    "把这一页的圆角都统一一下",
    "换成适合暗色背景的字体颜色",
    "文字太挤了帮我重新排版",
    "总结季度业绩给部门负责人看",
    "帮我做一份客户方案的目录",
    "介绍公司近几年的发展情况",
    "请把中文翻译成地道的英文",
    "这个图标可以做成立体的吗",
    "背景图换成会议室的实景",
    "帮我写一份周末的出游计划",
    "地图上的标注能不能变大一点",
    "按上一次风格再生成一遍",
    "帮我概括这段话的中心思想",
    "帮我写一句抓人眼球的标题",
    "哪家餐厅更适合商务宴请",
    "演讲时该如何做一个自我介绍",
    "明天早上去机场会不会堵车",
    "这两家供应商的价格分别是多少",
)


def _calibrate(dev_scores, truth, negative_scores):
    # No out-of-scope accepts on calibration cases; do not consult the test set.
    def fields(scores):
        ranked = np.sort(scores, axis=1)
        return ranked[:, -1], ranked[:, -1] - ranked[:, -2]

    pos, m = fields(dev_scores)
    neg, n = fields(negative_scores)
    right = dev_scores.argmax(1) == truth
    best = (-1, -1, -1)
    selected = [2.0, 2.0]
    for high in [0, *np.ceil(neg * 1000 + 1) / 1000]:
        for gap in [0, *np.ceil(n * 1000 + 1) / 1000]:
            if np.any((neg >= high) & (n >= gap)):
                continue
            accept = (pos >= high) & (m >= gap)
            quality = (
                int((accept & right).sum() - 2 * (accept & ~right).sum()),
                -int((accept & ~right).sum()),
                -float(high + gap),
            )
            if quality > best:
                best = quality
                selected = [float(high), float(gap)]
    return selected


def _evaluate_guard(scores, thresholds, text, y, splits):
    from app.services.commercial_slides_intent import _decision

    _, dev, test, neg = splits

    def accepted(i):
        q = text[i]
        if not 8 <= len(q) <= 256 or sum("\u4e00" <= c <= "\u9fff" for c in q) < 6:
            return None
        return _decision(scores[i].tolist(), thresholds)

    def count(s):
        choices = [accepted(i) for i in range(s.start, s.stop)]
        return {
            "accepted": sum(r is not None for r in choices),
            "correct": sum(r == ROUTES[t] for r, t in zip(choices, y[s], strict=True)),
        }

    return {
        "dev": count(dev),
        "test": count(test),
        "test_neg_accepts": sum(
            accepted(i) is not None for i in range(neg.start, len(text))
        ),
        "thresholds": thresholds,
    }


def _rows(records):
    """Mirror eligibility and deck weighting exactly, exclude structural inputs."""
    x = []
    y = []
    w = []
    for deck in records:
        try:
            _, items = _observations([deck])
        except ValueError:
            continue
        x.extend(p["chars"] for p in items)
        y.extend(LAYOUTS.index(p["kind"]) for p in items)
        w.extend([1 / math.sqrt(len(items))] * len(items))
    if not x:
        raise ValueError("empty split")
    return np.asarray(x), np.asarray(y), np.asarray(w)


def _counts(cuts, rows):
    x, y, w = rows
    freq = np.zeros((len(cuts) + 1, len(LAYOUTS)))
    np.add.at(freq, (np.searchsorted(cuts, x), y), w)
    return freq


def _fit_table(fit, tune):
    from .model import _loss

    base = (fit.sum(axis=0) + 1) / (fit.sum() + len(LAYOUTS))
    best = np.zeros_like(fit, dtype=int)
    bestloss = _loss(tune, _prob(base, best))
    for strength in (128, 64, 32, 16, 8, 4, 2, 1):
        smoothed = (fit + strength * base) / (fit.sum(axis=1, keepdims=True) + strength)
        points = np.rint(6 * np.log(smoothed / base)).clip(-8, 8).astype(int)
        loss = _loss(tune, _prob(base, points))
        if loss + 1e-5 < bestloss:
            bestloss = loss
            best = points
    return base, best


def length(records, pilot):
    from .model import _loss

    if not pilot:
        raise ValueError("pilot exclusion required")
    chunks, n = family_split(records, pilot)
    train, dev, test = map(_rows, chunks)

    def report(freq, probs):
        return {
            "weighted_top1": round(
                float(freq[np.arange(len(freq)), probs.argmax(1)].sum() / freq.sum()), 5
            ),
            "weighted_log_loss": round(_loss(freq, probs), 6),
        }

    methods = []
    for num in (1, 3, 6, 12, 24):
        cuts = (
            [100, 200]
            if num == 3
            else np.unique(
                np.quantile(train[0], np.arange(1, num) / num, method="lower")
            ).tolist()
        )
        fit, tune, hold = (_counts(cuts, s) for s in (train, dev, test))
        base, points = _fit_table(fit, tune)
        probs = _prob(base, points)
        methods.append(
            {
                "parameters": points.size,
                "cuts": cuts,
                "points": points.tolist(),
                "validation": report(tune, probs),
                "test": report(hold, probs),
            }
        )
        if num == 3:
            original, ref = table_loop(fit, tune, hold)
            if points.tolist() != original or methods[-1]["test"] != ref["candidate"]:
                raise ValueError("baseline mismatch")
    current = methods[1]
    candidate = min(
        (
            m
            for m in methods[1:]
            if m["validation"]["weighted_top1"]
            >= current["validation"]["weighted_top1"]
        ),
        key=lambda m: m["validation"]["weighted_log_loss"],
    )
    enabled = (
        candidate["test"]["weighted_top1"] >= current["test"]["weighted_top1"]
        and candidate["test"]["weighted_log_loss"]
        < current["test"]["weighted_log_loss"]
    )
    prior = {
        "format": "af-length-v1",
        "layout_order": list(LAYOUTS),
        "cuts": candidate["cuts"],
        "points": candidate["points"],
        "enabled": enabled,
    }
    return {
        "families": n,
        "decks": [len(x) for x in chunks],
        "pages": [len(x[0]) for x in (train, dev, test)],
        "holdout_class_counts": np.bincount(test[1], minlength=len(LAYOUTS)).tolist(),
        "methods": methods,
        "selected_parameters": candidate["parameters"],
        "enabled": enabled,
        "note": "Weak template labels, not quality. Pre-layout input: visible character count only. Cuts inclusive.",
    }, prior


def integrated():
    """Evaluate the shipped adapter on the synthetic suite, respecting its opt-in."""
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "backend"))
    from app.services import commercial_slides_craft as craft
    from app.services import commercial_slides_intent as intent

    configured = os.environ.get("ANTIFOMO_SLIDES_BGE_DIR", "").strip()
    if configured:
        import torch

        torch.set_num_threads(min(4, torch.get_num_threads()))
        if not intent._encoder(configured, intent._parameters()["bge"]["sha256"]):
            raise ValueError("configured checkpoint not available")
    text, y, (_, dev, test, neg) = semantic_data()
    actual = [ROUTES[k] for k in y[dev.start :]]
    requests = [
        {"prompt": q, "composition": "auto", "material": ""} for q in text[dev.start :]
    ]
    legacy = [craft.legacy_select(r) for r in requests]
    start = time.perf_counter()
    current = [craft.select(r) for r in requests]
    elapsed = time.perf_counter() - start
    hints = [intent.suggest(r["prompt"]) for r in requests]
    override = [h or base for h, base in zip(hints, legacy, strict=True)]

    def hits(rows):
        matches = [v == rows[i] for i, v in enumerate(actual)]
        return {"dev": sum(matches[: len(y[dev])]), "test": sum(matches[len(y[dev]) :])}

    return {
        "bge": bool(configured),
        "baseline": hits(legacy),
        "integrated": hits(current),
        "hint_before_keyword": hits(override),
        "seconds": round(elapsed, 4),
        "hint_neg_accepts": sum(bool(c) for c in hints[len(actual) :]),
        "test_size": len(text[test]),
        "negative_size": len(text[neg]),
        "note": "Negative rejection measures suggest() only; final product selection still has a fallback.",
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pages", type=Path)
    parser.add_argument("--pilot", type=Path)
    parser.add_argument("--weights", type=Path)
    parser.add_argument(
        "--integration",
        action="store_true",
        help="Test the installed adapter with ANTIFOMO_SLIDES_BGE_DIR or its lightweight default",
    )
    parser.add_argument("--out", type=Path, required=True)
    a = parser.parse_args()
    if bool(a.pages) != bool(a.pilot) or not (a.pages or a.weights or a.integration):
        parser.error("supply --pages and --pilot, --weights, or --integration")
    os.umask(0o077)
    a.out.mkdir(parents=True, exist_ok=False)
    if a.integration:
        save(a.out / "integration.json", integrated())
    if a.pages:
        with a.pages.open(encoding="utf-8") as f:
            records = [json.loads(row) for row in f if row.strip()]
        result, prior = length(
            records, set(json.loads(a.pilot.read_text(encoding="utf-8")))
        )
        save(a.out / "length.json", result)
        save(a.out / "prior.json", prior)
    if a.weights:
        save(
            a.out / "semantic.json",
            semantic(a.weights, export=a.out / "intent-params.json"),
        )


if __name__ == "__main__":
    main()

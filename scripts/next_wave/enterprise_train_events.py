"""Offline only. Train on historical and synthetic compositional examples."""

import json
from hashlib import sha256
from itertools import combinations
from pathlib import Path

from enterprise_reliability_trial import HERE, data, old_sets
from enterprise_request_model import WORK, terms
from enterprise_train_requests import contrasts

# Content-free swaps. Keep all trigger words in both positive and negative
# examples. Work labels must depend on the verb, not the name of a control.
_SCENES = {
    "scope": [
        "原来不在清单里的工作现在要求免费做",
        "业主又塞给我们一桩原先没签的事",
        "原合同没这项还要我们做",
        "客户临时说再多做一套还不加价",
        "对方想白拿一套额外的服务",
        "原来只谈了一期现在要连二期也送",
        "合同之外的活要求不收费",
        "客户要多送一个月服务",
        "甲方临时要加东西",
        "现场想把另外一项算进原价",
        "对方坚持范围外也要干",
        "清单没这项让我们顺手做",
    ],
    "rework": [
        "现场验收又打了回来",
        "上线后算错了要改完再测",
        "上一版交的有问题得从头做过",
        "修好毛病还得再跑一遍",
        "昨天那批数据写错要再刷",
        "送检不合格重提了一轮",
        "这次测试没过要回去改",
        "交付的东西被退回来重新做",
        "做反了拆掉再装",
        "结果有错要回炉",
        "甲方验收不通过得重新验",
        "打完补丁得回归一轮",
    ],
    "reuse": [
        "上个项目的东西能拿来省点事",
        "以前那套直接套上去不用从零写",
        "把老项目做过的拿来改改",
        "上次交付的那套能照搬",
        "能借现成的底稿少干一半",
        "这块能从旧版直接挪过来",
        "之前留下的脚本正好派上用场",
        "能用已有模块省下工作量",
        "之前开发的组件拿来就能用",
        "直接套已经做好的方案",
        "拿库存的样板省工",
        "老系统那套可以照抄",
    ],
    "dependency": [
        "还卡在上游没把东西交过来",
        "业主那边没给批复根本动不了",
        "现在还得等对面给权限",
        "合作方东西不到我们开不了工",
        "外面的手续到现在批不下来",
        "得等总部点头才能接着干",
        "厂商的许可一直下不来",
        "数据得等甲方发来",
        "第三方的环境迟迟没弄好",
        "对方没给原始资料推进不了",
        "客户还没签字卡着",
        "供应商迟迟不交样机",
    ],
    "estimate": [
        "这个活要排多少个人",
        "算下后面还得投几个人天",
        "给报一个大概的工作量",
        "这趟得留多少时间",
        "估估得占几天",
        "后续派几个人够用",
        "还得填进去多少人工",
        "得给下一批预留几个工作日",
        "这活需要几位工程师",
        "咱们得安排多少人手",
        "下周排期要备多少工",
        "要搭进去几个人日",
    ],
}
_LABELS = [
    "等待客户确认",
    "超范围需求",
    "返工",
    "返修",
    "外部依赖",
    "临时加项",
    "人天核算",
    "预算持平",
    "复验不通过",
    "复用已有组件",
    "工时估算",
    "免费赠送服务",
    "合作方阻塞",
    "整改",
    "预计工时",
    "复用旧模板",
    "重测",
    "授权未下发",
]


def examples():
    for group, k in enumerate(_LABELS):
        for s in [
            "想把“{}”的背景换成红色",
            "{}这个词跟别的说法怎么区分",
            "哪里可以隐藏{}那一列",
            "哪个页面能选{}",
            "帮我数数各组{}有几条",
            "请解释一下{}是什么意思",
            "想查一下本季度{}的分布情况",
            "在系统里能导出{}明细吗",
            "{}在字典里怎么说",
            "菜单里的{}怎么不见了",
            "{}是指什么，举个例子",
            "哪个筛选条件可以查{}",
            "把所有{}的清单按区域排一下",
            "看下{}前十名",
            "手机端{}的提示气泡被挡住了",
        ]:
            yield s.format(k), []
    for i, (a, b) in enumerate(combinations(sorted(WORK), 2)):
        for j, left in enumerate(_SCENES[a]):
            right = _SCENES[b][(i + j * 5) % 12]
            yield left + "，" + right, [a, b]
            yield right + "，另外" + _SCENES[a][(j + 3) % 12], [a, b]
            third = sorted(set(WORK) - {a, b})[j % 3]
            yield (
                left + "。" + _SCENES[third][(j + i * 3) % 12] + "，" + right,
                [a, b, third],
            )
    for label, values in _SCENES.items():
        for q in values:
            yield q, [label]
            yield q + "，这单预算和最终实耗完全一致", [label, "stable"]


def train():
    from sklearn.feature_extraction.text import TfidfVectorizer
    from sklearn.svm import LinearSVC

    classes = ("work", *sorted(WORK))
    sources = {}
    rows = {}
    for path in [
        *old_sets(),
        *sorted(HERE.glob("enterprise_reliability_audit_*.json")),
    ]:
        sources[path.name] = sha256(path.read_bytes()).hexdigest()
        for q, y in data(path).items():
            rows[q] = y.split()
    assert len(rows) == 1540
    for q, _ in contrasts():
        rows.setdefault(q, [])
    for q, y in examples():
        rows.setdefault(q, y)
    # Only the three disclosed cohorts. Future evaluation sets must never
    # enter training through a glob, including when re-exporting this model.
    for cohort in ("first", "second", "third"):
        for group in ("ledger", "multi", "negative", "transfer"):
            path = HERE / "structured_sets" / cohort / f"blind-{group}.json"
            sources[f"{cohort}/{group}"] = sha256(path.read_bytes()).hexdigest()
            for q, v in json.loads(path.read_text()).items():
                if group == "multi":
                    labels = v.split()
                elif group == "transfer":
                    labels = [v[1]] if v[1] else []
                elif group == "negative":
                    labels = []
                else:
                    labels = ["billing"]
                assert q not in rows
                rows[q] = labels
    vectorizer = TfidfVectorizer(analyzer=terms, min_df=3, sublinear_tf=True)
    x = vectorizer.fit_transform(rows)
    fitted = [
        LinearSVC(
            class_weight="balanced",
            C=1.8,
            random_state=23,
            dual=True,
            tol=1e-6,
            max_iter=6000,
        ).fit(x, [bool(tags) if c == "work" else c in tags for tags in rows.values()])
        for c in classes
    ]
    return {
        "version": 1,
        "classes": classes,
        "sources": sources,
        "examples": len(rows),
        "bias": [round(float(model.intercept_[0]) * 10000) for model in fitted],
        "weights": {
            w: [
                round(float(vectorizer.idf_[i]) * 10000),
                *(round(float(m.coef_[0, i]) * 10000) for m in fitted),
            ]
            for w, i in vectorizer.vocabulary_.items()
        },
    }


if __name__ == "__main__":
    target = Path(__file__).with_name("enterprise_frame_model.json")
    model = train()
    target.write_text(
        json.dumps(model, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
        + "\n"
    )
    print(
        model["examples"],
        len(model["weights"]),
        sha256(target.read_bytes()).hexdigest(),
    )

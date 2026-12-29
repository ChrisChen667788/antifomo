"""Frozen synthetic design-cue benchmark. Independent of personal votes and deck files."""

from __future__ import annotations

import argparse
import json
import os
import time
from pathlib import Path
from statistics import median

from .catalog import save
from .recall import retrieve

# Each row contains an earlier cue, one related expression and one natural request.
# The expected label is the row ID; there is deliberately only one canonical answer.
CASES = {
    "sample": [
        (
            "模板去重时限制同一文稿相似构图重复入库",
            "同款模板反复出现如何去重",
            "这一批看起来全是一个模子印的",
        ),
        (
            "缺失母版字号的页面先排入人工核查",
            "模板里没有显式字号怎么处理",
            "读不到字有多大还能自动算优质吗",
        ),
        (
            "稀少的系统分层架构类样本保留单独评审配额",
            "分层架构样本过少怎么办",
            "别让大量汇报要点把技术图挤掉了",
        ),
        (
            "样本验收按文稿家族切分防止近似页面泄漏",
            "验收集怎样分配同系列页面",
            "别让考过的题换张皮再进考场",
        ),
        (
            "客户商标和敏感素材不得进入公共样例",
            "对外案例里能留客户商标吗",
            "打算公开展示，怎么避免暴露甲方身份",
        ),
        (
            "已被本人拒绝的参考页排除出正向训练集合",
            "被否决的样本还能正向训练吗",
            "我点了不喜欢，怎么还在照着学",
        ),
    ],
    "preference": [
        (
            "给管理层看季度经营复盘用结论式标题",
            "经营复盘的管理层标题如何写",
            "老板只有十秒钟，开头想直接知道判断",
        ),
        (
            "对技术评审解释检索组件时采用纵向分层结构",
            "检索服务技术评审页如何组织",
            "数据从底层到上层经过哪些模块",
        ),
        (
            "投标更正说明按授权有效期和截止日排时间线",
            "标包更正后的授权日期怎么排",
            "原件先到期还是先截标，把几个日子讲清",
        ),
        (
            "验收条件与退回补正条件使用同等视觉强调",
            "接收和退回的编号要不要同色",
            "没满足条件的那一项别让人看漏了",
        ),
        (
            "对比两个备选方案按同一维度左右并排",
            "怎么把两套方案按同一个维度比较",
            "甲乙各有什么取舍，最好能横着看",
        ),
        (
            "学习偏好严格区分销售和交付两个岗位",
            "销售偏好可以直接复制给交付吗",
            "换个听众就别沿用上个部门的口味",
        ),
    ],
    "vision": [
        (
            "投影现场分项说明不得因为学习模板而缩小字号",
            "投影时分项说明字体太小怎么办",
            "最后一排看不清那几行细字",
        ),
        (
            "图文左右重心偏移先调整面积和位置",
            "图文重心偏到右边",
            "整张看着一边倒，右边压得慌",
        ),
        (
            "短标签与右侧正文间空隙过宽应让出列宽避免孤行",
            "短标签旁说明出现孤行",
            "就最后两个字跑到下一行了，左边明明还空着",
        ),
        (
            "颜色太浅导致投影背景和字迹对比度不足",
            "浅灰文字与背景对比太低",
            "一开灯字就和底色融在一起了",
        ),
        ("页边文字被画布裁切需要退回重排", "边缘的文字被裁掉了", "屏幕外面还有半个字"),
        (
            "并列职责行的图标中心与对应说明逐行对齐",
            "图标和职责行没有对齐",
            "旁边的小图看不出指的哪一句",
        ),
    ],
    "material": [
        (
            "PSD 保留可见图层分组与透明度参数",
            "怎样学习 PSD 图层透明度",
            "源文件里哪些层是隐藏的",
        ),
        (
            "三维模型表面的金属度与粗糙度控制高光",
            "金属材质粗糙度如何影响阴影",
            "想要磨砂感，别像镜子那么亮",
        ),
        (
            "三维物件投影的视角与透视保持统一",
            "不同模型的透视方向乱了",
            "怎么让物体像从同一个机位拍的",
        ),
        (
            "责任人标识使用工牌图形，避免新增人员的加号",
            "责任人为什么不适合用加号",
            "那个头像让我以为要添加好友",
        ),
        (
            "品牌主色跟随企业母版已有配色，禁止覆盖",
            "企业母版颜色能换成新色板吗",
            "客户指定的蓝别让系统自动换了",
        ),
        (
            "退回补件使用向左回退箭头与文档组合",
            "补交材料用哪个箭头图标",
            "让人一眼知道这张单子要打回去",
        ),
    ],
    "duel": [
        (
            "匿名对照页随机排列候选并隐藏模型作者",
            "盲评怎样隐藏候选来源",
            "不要让人提前知道哪张是谁出的",
        ),
        (
            "标题改写和版式评比要固定另一个变量",
            "标题不同还可以评版式吗",
            "怎么判断赢的是字写得好还是排得好",
        ),
        (
            "平局、跳过及未选择不计胜负票",
            "跳过和打平会加权吗",
            "两份差不多，我不想硬选",
        ),
        (
            "同一批次重新导入反馈仅保留最后改判",
            "反馈重复导入能算几次",
            "上次手滑点反了，这次算新的",
        ),
        (
            "模型候选擅改数据或遗漏前提时取消入选资格",
            "生成页改动原始数字怎么办",
            "有个方案把预计写成承诺了，还能入围吗",
        ),
        (
            "自动检查都通过仍需复核真实放映画面",
            "两版排版检查都是满分怎么判断",
            "机器说都没问题，那就可以不用看成品了吗",
        ),
    ],
}
NEGATIVES = [
    "上海到广州的火车票",
    "查询全年公司营收金额",
    "如何重置邮箱密码",
    "想要一道糖醋排骨菜谱",
    "明天的天气如何",
    "诗句翻译成法文",
    "给我支付订单链接",
    "最近的公交车站",
    "删除个人网盘账号",
    "如何缝补破损衣物",
]


def run(out, bge):
    if out.exists():
        raise FileExistsError
    out.mkdir(mode=0o700, parents=True)
    docs = []
    questions = []
    expected = []
    labels = []
    groups = []
    for group, items in CASES.items():
        for i, (doc, *qs) in enumerate(items, 1):
            docs.append(doc)
            labels.append(group + str(i))
            for q in qs:
                questions.append(q)
                expected.append(len(docs) - 1)
                groups.append(group)
    # This trial measures retrieval only. No prompt/answers or votes are written to user stores.
    t = time.monotonic()
    rankings, meta = retrieve(
        docs, questions + NEGATIVES, out, bge=bge, use_memos=True, strict=True
    )
    count = len(expected)
    metrics = {}
    for arm, results in rankings.items():
        hit = [
            int(bool(row) and row[0] == i)
            for row, i in zip(results[:count], expected, strict=True)
        ]
        metrics[arm] = {
            "top1": sum(hit),
            "top3": sum(
                i in r[:3] for i, r in zip(expected, results[:count], strict=True)
            ),
            "direct": sum(hit[::2]),
            "spoken": sum(hit[1::2]),
            "by_task": {
                g: sum(h for h, group in zip(hit, groups, strict=True) if g == group)
                for g in CASES
            },
            "unrelated_with_candidate": sum(bool(row) for row in results[count:]),
        }
    base = "hybrid" if bge else "local"
    delta = {"rescues": [], "regressions": []}
    for i, target in enumerate(expected):
        before = target in rankings[base][i][:1]
        after = target in rankings["combined"][i][:1]
        if before != after:
            delta["rescues" if after else "regressions"].append(i + 1)
    searches = meta["memos"]["search_ms"]
    report = {
        "synthetic": True,
        "retrieval_only": True,
        "references": len(docs),
        "queries": count,
        "unrelated": len(NEGATIVES),
        "baseline": base,
        "comparison": delta,
        "arms": metrics,
        "component": meta,
        "query_median_ms": median(searches),
        "wall_seconds": round(time.monotonic() - t, 2),
        "corpus": dict(zip(labels, docs, strict=True)),
        "items": [
            {
                "id": i + 1,
                "query": q,
                "expected": labels[expected[i]] if i < count else None,
                "top3": {k: [labels[j] for j in r[i][:3]] for k, r in rankings.items()},
            }
            for i, q in enumerate(questions + NEGATIVES)
        ],
    }
    save(out / "experiment.json", report)
    return metrics


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--bge", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(run(args.out, args.bge)))

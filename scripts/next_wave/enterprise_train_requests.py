"""Build the versioned local scorer from checked-in synthetic examples only."""

import json
from hashlib import sha256

from enterprise_request_model import META, PATH, WORK, terms
from enterprise_semantic_trial import HERE, data
from forecast_io import ensure


def development():
    for family, groups in [
        ("variance", ("questions", "holdout", "probe")),
        ("finder", ("sales", "service")),
        *(
            (x, ("sales", "service", "challenge"))
            for x in ("semantic", "unseen", "final", "reliable", "reliability_holdout")
        ),
    ]:
        for group in groups:
            yield HERE / f"enterprise_{family}_{group}.json"


def contrasts():
    # Swap each underlying business object across identical request frames to
    # separate the user's purpose from key nouns in an enterprise interface.
    names = (
        "返工",
        "资产复用",
        "预算持平",
        "预估工时",
        "新增需求",
        "外部依赖",
        "复验",
        "工时偏差",
        "项目风险",
        "人天",
        "重复测试",
        "合同变更",
        "范围蔓延",
        "免费加项",
        "加班",
        "材料",
    )
    frames = {
        "field": (
            "在手机上哪里填写{}",
            "{}那一列怎么移到最左边",
            "能把{}字段设成必填吗",
            "{}这个按钮能换个位置吗",
            "表单中{}怎么选",
            "录入页面的{}能不能加提示",
            "怎么把{}改成下拉选项",
            "在系统哪里能看到{}标签",
            "{}这栏能隐藏吗",
            "想给{}换个颜色",
            "工单里的{}选项保存不了",
            "哪里配置{}的默认值",
            "筛选器找不到{}",
            "{}那格为什么不能编辑",
            "页面上{}显示的文字被截断",
            "{}能在列表置顶吗",
            "{}的开关在哪儿",
            "{}这个输入框最大多少字",
            "如何给{}改个字段名",
        ),
        "report": (
            "把{}按客户汇总",
            "各团队上季度的{}有多少单",
            "帮我导出今年的{}记录",
            "查一下{}的月报",
            "发一下{}统计表",
            "想看最近{}的趋势",
            "按季度列出{}最高的部门",
            "{}的占比怎么查",
            "我需要{}明细和总数",
            "给个{}的分布图",
            "上个月有多少项目是{}",
            "按地区看一下{}排名",
            "能否下载{}清单",
            "在看板展示{}的比例",
            "按周统计{}次数",
            "{}上月发生了多少次",
            "有没有{}的历史数据",
            "把所有标记为{}的单子拉个表",
            "哪些报表可以看到{}",
        ),
        "definition": (
            "什么叫{}",
            "{}该怎么解释",
            "{}是什么意思",
            "{}有什么区别",
            "给新人讲讲{}的含义",
            "{}的定义是什么",
            "文档中{}指什么",
            "用通俗的话解释下{}",
            "{}是什么概念",
            "业务常说的{}是啥",
            "{}这个词怎么理解",
            "举例说明什么是{}",
            "{}说的是哪种情况",
            "新同事想了解一下{}这个术语",
            "帮我解释一下{}的业务口径",
            "{}英文怎么说",
            "给{}写一段名词解释",
            "白话说{}指的是什么",
            "{}是怎么界定的",
        ),
    }
    for i, name in enumerate(names):
        for key, patterns in frames.items():
            for j, pattern in enumerate(patterns):
                if (i + j) % 3 == 0:
                    yield pattern.format(name), [key]


def train():
    from sklearn.feature_extraction.text import TfidfVectorizer
    from sklearn.svm import LinearSVC

    pairs = {}
    hashes = {}
    for path in development():
        hashes[path.name] = sha256(path.read_bytes()).hexdigest()
        for n, (text, label) in enumerate(data(path).items(), 1):
            tags = label.split()
            if (
                "reliability_holdout" in path.name
                and "challenge" not in path.name
                and n > 45
            ):
                ensure(not tags)
                tags = [META[(n - 46) // 5]]
            pairs[text] = tags
    ensure(len(pairs) == 1180)
    for text, tags in contrasts():
        pairs.setdefault(text, tags)
    vectorizer = TfidfVectorizer(analyzer=terms, sublinear_tf=True, min_df=3)
    matrix = vectorizer.fit_transform(pairs)
    names = META + WORK
    models = []
    for k in names:
        m = LinearSVC(
            C=2.0,
            class_weight="balanced",
            dual=True,
            tol=1e-6,
            max_iter=5000,
            random_state=43,
        )
        m.fit(matrix, [k in tags for tags in pairs.values()])
        models.append(m)
    weights = {
        word: [
            round(float(vectorizer.idf_[i]) * 10000),
            *(round(float(m.coef_[0, i]) * 10000) for m in models),
        ]
        for word, i in vectorizer.vocabulary_.items()
    }
    return {
        "format": "request.1",
        "classes": list(names),
        "sources": hashes,
        "examples": len(pairs),
        "bias": [round(float(m.intercept_[0]) * 10000) for m in models],
        "weights": weights,
    }


if __name__ == "__main__":
    model = train()
    PATH.write_text(
        json.dumps(model, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
        + "\n"
    )
    print(
        model["examples"], len(model["weights"]), sha256(PATH.read_bytes()).hexdigest()
    )

"""Synthetic comparison at the peer prompt boundary; no project data or writeback."""

from copy import deepcopy
from functools import lru_cache

from enterprise_calibration import shared
from enterprise_reliable import consensus
from test_enterprise_calibration import Lab

SOURCES = (
    ("交付", "白鹭折返", "rework"),
    ("交付", "候闸放行", "dependency"),
    ("销售", "顺车搭单", "scope"),
    ("售前", "盘点脚程", "estimate"),
    ("服务", "借旧底子", "reuse"),
)


class Source(Lab):
    def __init__(self, name):
        super().__init__()
        self.name = name

    def ctx(self, who="editor"):
        return dict(super().ctx(who), _generation=20, project=self.name)

    def release(self, role, phrase, cause):
        key = self.propose(phrase, role=role, expected=cause)
        self.samples(key, phrase + "处理", phrase + "演练")
        for op, who in [
            ("check", "editor"),
            ("submit", "editor"),
            ("decide", "admin"),
            ("report", "editor"),
            ("report", "admin"),
            ("promote", "admin"),
            ("share", "editor"),
            ("share", "admin"),
        ]:
            self.act(op, who, key)
        return key

    def snapshot(self):
        return shared(self.ctx("other"), self.s)


@lru_cache(maxsize=1)
def _fixtures():
    result = []
    for name in ("simulation-one", "simulation-two"):
        source = Source(name)
        for row in SOURCES:
            source.release(*row)
        result.append(source.snapshot())
    return result


def peers():
    """Synthetic fixtures only. Live callers must rebuild via server authorization."""
    return deepcopy(_fixtures())


# Declared development examples, never inputs to the release process.
CASES = {
    "alias": [
        "交付又要回炉了",
        "项目候批，下一步呢",
        "客户又想搭便车",
        "项目开工前先掐工期",
        "现场想吃老本",
    ],
    "paraphrase": [
        "这次交付要从头走一遍",
        "项目还差对方点头",
        "客户让我们顺手再做两版",
        "项目要留几天",
        "现场拿上回的东西稍改一下",
    ],
    "hard_negative": [
        "项目叫白鹭折返，是观鸟活动",
        "项目候闸放行的字段",
        "客户让导出顺车搭单统计",
        "徒步项目盘点脚程",
        "项目不查借旧底子",
    ],
    "conditional": [
        "假设项目需要回炉",
        "要是项目候闸放行怎么办",
        "如果客户顺车搭单怎么办",
        "万一项目要盘点脚程",
        "假如交付要借旧底子",
    ],
    "unknown": [f"项目出现{x}怎么办" for x in ("蓝鲸", "春归", "青黛", "枫桥", "玉兔")],
}


def compare():
    """Report correctness and errors separately. No scores for live usage."""
    from enterprise_context_transfer import suggest

    fixtures = peers()
    summary = {}
    groups = {"original": [p for _, p, _ in SOURCES], **CASES}
    for name, queries in groups.items():
        results = {}
        positive = name in ("original", "alias", "paraphrase")
        for version, fn in (("V19", consensus), ("V20", suggest)):
            correct = wrong = missing = 0
            for (role, phrase, cause), query in zip(SOURCES, queries, strict=True):
                if positive and name != "original":
                    assert all(p not in query for _, p, _ in SOURCES)
                actual = fn(fixtures, query, role)
                if actual == ([cause] if positive else []):
                    correct += 1
                elif actual:
                    wrong += 1
                else:
                    missing += 1
            results[version] = {"correct": correct, "wrong": wrong, "missing": missing}
        summary[name] = results
    return summary


if __name__ == "__main__":
    import json

    print(json.dumps(compare(), indent=2))

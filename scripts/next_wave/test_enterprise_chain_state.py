"""Cross-sentence references, alternatives, withdrawals, and causal traces."""

import json

import pytest

from enterprise_chain_state import advance
from enterprise_structured import route
from test_enterprise_lifecycle import assert_consistent, seed


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        (
            "甲方还没给白名单，供应商还没给密钥。前者已经给齐，后者承诺明天给。",
            "dependency",
        ),
        (
            "客户要加合同外培训，试运行报告被打回要返工。前者撤回了，后者怎么处理？",
            "rework",
        ),
        (
            "客户要加合同外培训，试运行报告被打回要返工。前者怎么谈？后一项已经处理完。",
            "scope",
        ),
        ("客户和原厂都没给账号，前者已经发来，后者还是没给。", "dependency"),
        (
            "原厂承诺发证书。它还没到。拿不到它就不能联调，联调过不了就不能投产。",
            "dependency",
        ),
        (
            "客户想免费加一套合同外的推送，需要重估工期。如果客户撤销这个需求，就不用重估了。",
            "scope estimate",
        ),
        ("客户提出额外培训，需要重新估人天。培训取消了，因此不用再估。", ""),
        ("客户提出合同外新增，另要我们估算培训人天。只谈前者。", "scope"),
        ("原厂没开白名单。没有它就没法联调，所以无法复验。", "dependency"),
        ("甲方和厂商分别负责账号和证书，前者已交，后者未交。", "dependency"),
        (
            "原厂说他们只差最后一个审批。这个批了才能开账号，账号开了才能联调。",
            "dependency",
        ),
        ("客户没开权限。没有它我们不能重测，重测不过就不能上线。", "dependency"),
        ("厂商没有交脚本，人天还没估。前者已经解决了。", "estimate"),
        (
            "甲方的账号和客户的密钥都还没到。只要任意一个到位就能联调。现在账号到了。",
            "",
        ),
        (
            "甲方的账号和客户的密钥都还没到。需要两个都到位才能联调。现在账号到了。",
            "dependency",
        ),
        ("旧模板和旧课件本打算复用。前者不能用了，后者仍然可以。", "reuse"),
        ("供应商没发证书。我们决定换用自家证书，不用再等他们。", ""),
        (
            "供应商退回了我们交的接口，要求重新做。甲方账号没发，没法复测。",
            "dependency rework",
        ),
        ("客户想加合同外的报表，供应商又没给账号。后者已解决，前者又被撤回。", ""),
        ("供应商没给账号，客户也没给账号。客户账号已收到。", "dependency"),
        ("甲方没给测试账号，供应商又没给密钥。前者已解决，后者也解决了。", ""),
        ("供应商还没开权限，甲方没给密钥。后者已发来，前者也已经开通。", ""),
        ("客户临时要求加合同外看板。仅为这项新增要估实施人天。这个需求已撤回。", ""),
        (
            "客户临时要求加合同外看板。另一个项目要估实施人天。这个需求已撤回。",
            "estimate",
        ),
        ("原厂没给测试账号，甲方还没给证书。两项都落实了。", ""),
        ("甲方和供应商分别负责证书和账号。前者没交，后者已开通。前者也已经交了。", ""),
        ("客户要求新增一份合同外的巡检，原厂账号没开。暂时只看后者。", "dependency"),
        ("旧脚本想复用，人天需要估。只看前者。", "reuse"),
        ("合同没含巡检，客户又要免费加。供应商没发口令。前者暂缓，后者也收到。", ""),
        (
            "甲方和厂商都要交证书。前者没给，后者没给。前者给了，后者仍欠着。",
            "dependency",
        ),
        (
            "客户要加合同外功能，厂商没给权限。后者已解决。客户又提出重估投产人天。",
            "scope estimate",
        ),
        ("原厂之前没给账号。现在账号已开，但对方随后收回。", "dependency"),
        ("旧模板和旧课件想复用。前者弃用，后者也不用了。", ""),
        (
            "客户要求增加合同外的批量导入。为此要估人天。如果客户取消这项，就不需要估了。",
            "scope estimate",
        ),
        (
            "客户提了合同外扩展，甲方还没交账号。前者已取消，后者要继续催。",
            "dependency",
        ),
        ("客户要加一个合同外功能，还要估上线人天。后者已经排好。", "scope"),
        ("客户想加合同外功能，原厂的账号还没到。只想问后者。", "dependency"),
        (
            "厂商承诺交密钥。它到现在仍没到，联调不能做，所以上线只能顺延。",
            "dependency",
        ),
        ("原厂和客户都没开账号。原厂说今天发，客户承诺明天给。", "dependency"),
        (
            "原厂和客户都没开账号。原厂说今天发，客户承诺明天给。两边实际上都已经开了。",
            "",
        ),
        (
            "原厂和客户都没开账号。原厂说今天发，客户承诺明天给。客户刚发来了。",
            "dependency",
        ),
        (
            "客户还没开账号，原厂还没给密钥。只要任一个到位就可以联调。原厂预计明天给。",
            "dependency",
        ),
        (
            "客户还没开账号，原厂还没给密钥。只要任一个到位就可以联调。原厂刚给了密钥。",
            "",
        ),
        (
            "客户还没开账号，原厂还没给密钥。两者都齐才能联调。原厂刚给了密钥。",
            "dependency",
        ),
        (
            "客户还没开账号，原厂还没给密钥。两者都齐才能联调。原厂刚给了密钥。客户也已开账号。",
            "",
        ),
        ("原厂和客户都没发资料。前者发了。后者还没发。", "dependency"),
        ("原厂和客户都没发资料。前者发了。后者也发了。", ""),
        ("客户说合同外加项已经撤销。现在又要求照旧加。", "scope"),
        (
            "客户想免费加合同外功能，后面决定放弃。后来他们反悔了，还是得按原要求追加。",
            "scope",
        ),
        ("部署人天怎么估？今天已敲定，后续还有多少人天要重新估？", "estimate"),
        ("客户额外要加合同外功能，后来他们取消了。这个需求又恢复了。", "scope"),
        (
            "上次给客户的交付件有错，返工复验通过。结构又出了新问题，仍要重做。",
            "rework",
        ),
        (
            "客户要加合同外推送，为此要估算开发人天。后来推送被撤了，另外还要估交付人天。",
            "estimate",
        ),
        ("我们计划用旧课件。它被停用，决定从头写。", ""),
        ("原厂承诺给测试账号，今天通知暂时不发。没它进不去，不能联调。", "dependency"),
        (
            "客户先说要加合同外审计。为了这个新增，现场要排多少人天？现在审计取消了。",
            "",
        ),
        ("甲方没交资料。已补交。接着厂商没交证书，验收停了。", "dependency"),
        ("客户和供应商都欠我们账号，前者已补，后者没到。", "dependency"),
        ("客户加项已撤回。但仍想找以前应对加项的经验。", "scope"),
        ("客户想加合同外的功能。它的报价撤回了，功能还要做。", "scope"),
        ("客户想加合同外的功能。如果客户撤回，就不用再估这个功能的工作量。", "scope"),
        ("客户提出合同外新增需求。只为这项加人，要怎么估工时？后来这项被撤了。", ""),
        (
            "客户想新增上线培训，合同之外。因为这项追加才需要等厂商提供账号。培训撤回了。",
            "",
        ),
        ("原厂没交样本。若原厂明天交了，就能联调。", "dependency"),
        ("甲方没交账号，厂商没发密钥。前者已经给了。后者也已到位。", ""),
        ("甲方账号开通，厂商密钥也给了。前者又失效了。", "dependency"),
        ("甲方账号开通，厂商密钥也给了。后者又过期了。", "dependency"),
        ("原厂证书被撤回，导致环境无法部署，系统无法正式联调。", "dependency"),
        ("原厂在开通机房数据库权限。权限已经开通。交付后验收失败要求返工。", "rework"),
    ],
)
def test_references_and_conditions(text, expected):
    result = route(text)
    assert_consistent(text, result, expected)
    assert not result["guidance"]["question"]


def test_suppliers_with_same_required_resource():
    text = "原厂没给账号，客户也没给账号。客户已经给了账号。"
    result = route(text)
    assert_consistent(text, result, "dependency")
    assert [e["part"] for e in result["events"] if e["causes"]] == [1]


def test_each_blocked_stage_inherits_its_prerequisite():
    text = "原厂承诺发证书。它还没到。拿不到它就不能联调，联调过不了就不能投产。"
    result = route(text)
    assert_consistent(text, result, "dependency")
    _, start, *effects = result["events"]
    assert start["link"] == "condition" and start["actor"] == "external"
    assert start["causes"] == ["dependency"]
    assert len(effects) == 2
    for row in effects:
        assert row["link"] == "consequence" and row["causes"] == ["dependency"]
    exported = json.dumps(result, ensure_ascii=False)
    assert not any(x in exported for x in ("原厂", "证书", "联调", "投产"))


@pytest.mark.parametrize("source", ["project", "reviewed", "selected"])
def test_explicit_override_survives_ordinal_restriction(source):
    text = "客户要求新增一份合同外的巡检，原厂账号没开。暂时只看后者。"
    base = seed(text)
    base["routes"]["scope"] = source
    assert advance(text, base, "交付", set())["routes"]["scope"] == source


def test_protected_negative_survives_reference():
    text = "客户要求新增一份合同外的巡检，原厂账号没开。暂时只看后者。"
    base = seed(text)
    base["routes"].pop("dependency", None)
    base["excluded"] = ["dependency"]
    result = advance(text, base, "交付", {"dependency"})
    assert "dependency" not in result["routes"] and "dependency" in result["excluded"]


def test_budget_status_unchanged_by_reference_resolution():
    text = "甲方没给账号，厂商没给证书。前者已给。项目预算五万元，已付五万元，还有尾款未付。"
    result = route(text)
    assert result["comparison"]["status"] == "ambiguous"
    assert result["guidance"]["origin"] == "ledger"
    assert result["guidance"]["question"]
    assert "stable" not in result["routes"]

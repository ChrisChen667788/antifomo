import pytest

from enterprise_object_pair import bind


@pytest.mark.parametrize(
    "text,domain,roles",
    [
        (
            "本月应收3.5万元，首笔到账18000元，另收到17000元，还差多少？",
            "income",
            ["target", "actual", "actual"],
        ),
        ("要求交付58件，已签收57件，还差多少件？", "goods", ["target", "actual"]),
        (
            "月初10台，入库5台，盘点15台，一致吗？",
            "stock",
            ["opening", "actual", "snapshot"],
        ),
        ("巡检做了19次，约定20次，达标了吗？", "service", ["actual", "target"]),
    ],
)
def test_roles(text, domain, roles):
    r = bind(text)
    assert r.domain == domain and [x.role for x in r.facts] == roles


def test_pair_scope_and_scale():
    assert bind("甲项目应收2万元，乙项目到账2万元，持平吗？").issue == "owner"
    r = bind("甲项目应收1.5万元，已收10,000元，乙项目已收5000元。甲项目差多少？")
    assert [x.value for x in r.facts] == [15000, 10000]
    assert bind("合同应收4万元，到账5000美元，差多少？").issue == "currency"


@pytest.mark.parametrize(
    "text",
    [
        "回款差额字段怎么填？",
        "家庭库存3箱，盘点2箱，差几箱？",
        "报表导出本月回款差额超过1万元的客户",
        "预算8万元，实际花了7万元，还剩多少钱？",
    ],
)
def test_do_not_own(text):
    assert bind(text) is None

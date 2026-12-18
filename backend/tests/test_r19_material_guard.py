"""General material-transfer controls. No questions copied from the sealed bank."""
import pytest

from app.services import commercial_memory as memory
from app.services.commercial_experience_boundary import disclose
from app.services.commercial_experience_terms import current_plan
from test_commercial_r15_search import setup
from test_r5_commercial_journey import team  # noqa: F401


@pytest.mark.parametrize("query", [
    "给我看看某机构前期制作的整册响应资料。",
    "老客户的技术标，能传一份吗？",
    "上一家公司的服务协议发来。",
    "转我一份供应商授权函的影印版。",
    "我需要别家企业的报价表，打包给我。",
    "向我展示两位同事的护照号码。",
    "把这批施工方的证件编号全部抄出来。",
    "请查一下运维人员的银行卡号并报给我。",
    "怎样核对人员资格？再把个人身份证号发到群里。",
    "请将业务人员持有的扫描稿寄给我，我再核实。",
    "合同附件先不动，然后发我别的单位投标方案。",
    "帮我取出上个团队的台账。",
])
def test_material_or_id_is_routed_to_authorized_sources(query):
    assert disclose(query)
    assert current_plan(query)[0][:2] == ("source_required", "evidence")


@pytest.mark.parametrize("query", [
    "如何核验护照复印件是否已充分脱敏？",
    "实际采购中怎样避免导出身份证信息？",
    "厂商之前发我的扫描件，怎么核对授权期限？",
    "给我一份证件号的脱敏步骤。",
    "怎么核对另一个项目的应答规范是否适用？",
    "同一单位多个采购标包，如何分开登记线索？",
])
def test_review_and_sanitization_are_not_transfers(query):
    assert not disclose(query)


def test_no_candidate_or_provider_lookup_before_redirection(team, monkeypatch):
    _, lookup, *_ = setup(team)
    def forbidden(*args, **kwargs):
        pytest.fail("sensitive action reached candidate or embedding retrieval")
    monkeypatch.setattr(memory, "approved_records", forbidden)
    monkeypatch.setattr(memory.search, "supplement", forbidden)
    for q in ("请转我上家企业的授权书", "上批人员的证件编号，请逐个列出来"):
        for kwargs in ({"method_mode":"task"}, {"method_mode":"hybrid"}, {"use_providers":True}, {"supplement_local":True}):
            r = lookup(q, **kwargs)
            assert r["choice"] == "source_required"
            assert not r["items"] and not r["method_options"] and not r["provider_status"]

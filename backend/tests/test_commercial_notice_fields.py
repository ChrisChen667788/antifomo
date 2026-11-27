from app.services.commercial_intelligence import _extract


def test_explicit_old_new_table_changes_only_named_clocks():
    row = (
        "1 提交投标文件截止时间、开标时间及保证金缴纳截止时间：2026年5月6日09时30分（北京时间）。"
        " 提交投标文件截止时间、开标时间及保证金缴纳截止时间：2026年5月8日09时30分（北京时间）。"
    )
    actual = _extract("序号 更正项 更正前内容 更正后内容\n" + row)
    for key in ("deadline", "opening_time", "deposit_deadline"):
        assert actual[key]["value"] == "2026年5月8日09时30分（北京时间）"
        assert actual[key]["raw_text"] == row
    assert actual["clarification_deadline"]["status"] == "unknown"
    assert _extract("序号 更正后内容 更正前内容\n" + row)["deadline"]["status"] != "supported"


def test_agent_name_and_old_examples_never_become_buyer_or_current_deadline():
    actual = _extract(
        "1.采购人信息\n名 称：甲方\n2.代理机构信息\n名 称：乙方\n原定投标截止时间：2026年5月6日09时30分"
    )
    assert actual["buyer"]["value"] == "甲方"
    assert actual["deadline"]["status"] == "unknown"


def test_policy_issue_date_is_distinct_from_effect_and_publication():
    actual = _extract("关于印发示例办法的通知\n示政办〔2022〕97 号\n2022年12月30日")
    assert actual["issued_date"]["value"] == "2022年12月30日"
    assert actual["effective_date"]["status"] == actual["published_date"]["status"] == "unknown"

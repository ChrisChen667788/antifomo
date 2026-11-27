"""Use distinctly different text from the public document evaluation."""

from app.services.commercial_quality import candidates, evaluate


def index(body):
    start = 0
    spans = []
    for n, line in enumerate(body.splitlines()):
        spans.append(
            {
                "id": str(n),
                "revision_id": "source-r1",
                "text": line,
                "char_start": start,
                "page_no": None,
            }
        )
        start += len(line) + 1
    return candidates({"spans": spans})


def test_reversed_correction_columns_and_later_unrelated_section():
    lines = index(
        "序号 更正后内容 更正前内容\n1 说明。开标时间：2025年5月10日。开标时间：2025年5月3日。\n四、其他事项\n1 说明。执行时间：2026年1月。执行时间：2026年2月。"
    )
    current, _ = evaluate("当前开标时间", "ranked", lines, 1)
    older, _ = evaluate("更正前原定的开标时间", "ranked", lines, 1)
    assert "10日" in current["text"] and "3日" in older["text"]
    assert all(not item["_version"] for item in lines if "执行时间" in item["text"])


def test_signature_cannot_substitute_for_web_publication_even_on_the_same_pdf():
    entries = index(
        "— 12 —\n市政府关于印发测试办法的通知\n某政办〔2024〕8号\n2024年 3月4日\n— 13 —\n第一条 适用范围。"
    )
    assert "2024年" in evaluate("文件落款日期是哪天？", "ranked", entries, 2)[0]["text"]
    assert (
        evaluate("官网实际发布时间是什么？", "ranked", entries, 2)[0]["references"]
        == []
    )


def test_current_source_context_alone_cannot_answer_different_task():
    entries = index("招标文件在评审场地领取。\n本次更正事项为采购文件。")
    assert (
        evaluate("招标文件变更后故障工单的响应时限是多少？", "ranked", entries, 2)[0][
            "references"
        ]
        == []
    )


def test_named_signature_requires_recorded_person_and_correct_batch():
    body = index(
        "首版已签署。\n第二批签署人林冬已用数字证书完成签名，第三批签署人尚未签署。"
    )
    method = "field_checked"
    assert (
        "林冬"
        in evaluate("第二批完成电子签名的签署人是谁？", method, body, 2)[0]["text"]
    )
    assert not evaluate("第三批完成签字的是谁？", method, body, 2)[0]["references"]
    assert not evaluate("已有哪个签署人？", method, index("文件已完成签署。"), 2)[
        0
    ]["references"]


def test_dimension_can_precede_value_but_cannot_use_energy_as_power():
    rows = index(
        "机组功率铭牌未填写；耗电量为420千瓦时。\n管道气热值按MJ/m3：37.2登记。"
    )
    assert "37.2" in evaluate("管道气热值是多少MJ/m3？", "field_checked", rows, 2)[0]["text"]
    assert evaluate("机组功率为多少千瓦？", "field_checked", rows, 2)[0]["references"] == []
    assert (
        evaluate(
            "额定功率是多少？", "field_checked", index("耗能记录：额定功率 85 千瓦时。"), 2
        )[0]["references"]
        == []
    )


def test_optional_field_filter_cannot_change_deployed_retrieval():
    rows = index("合同签署人的姓名未披露，纸质材料已签署。")
    question = "合同签署人姓名是什么？"
    ranked = evaluate(question, "ranked", rows, 2)[0]
    assert ranked["references"]
    assert evaluate(question, "grounded_draft", rows, 2)[0]["references"] == ranked["references"]
    assert evaluate(question, "field_checked", rows, 2)[0]["references"] == []

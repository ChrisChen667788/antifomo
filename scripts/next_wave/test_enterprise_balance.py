"""Standalone budget-relation regressions. No model, database or evaluation corpus."""

from enterprise_balance import analyze


def _expect(status, *questions):
    for question in questions:
        result = analyze(question)
        assert result["status"] == status, (question, result)


def test_1725_exact_decimals():
    _expect("equal", "预算0.1元，实际0.1000元", "预算零元，结算0.00元")
    _expect("different", "预算0.1元，实际0.10000000000000001元", "预算35元，实付-35元")


def test_1726_grouped_fullwidth_numbers():
    _expect("equal", "计划￥１２，００４．３０，最终实付12,004.3元")
    _expect("different", "原估1,001,050元，支出1,001,005元")


def test_1727_magnitude_conversions():
    for units in (1, 4, 26, 830):
        _expect("equal", f"计划{units}万，实际{units * 10}k")
        _expect("different", f"计划{units}万，实际{units}元")
    _expect("equal", "预算0.03亿元，实际3 million CNY")


def test_1728_chinese_financial_numerals():
    _expect(
        "equal",
        "预算壹萬零陆佰伍拾圓整，实耗10,650元",
        "原估二点七五万，实际两万七千五百",
        "预算壹亿零叁萬零捌元，实付100030008元",
    )
    _expect("different", "预算肆仟伍佰元整，实际四千五百零一元")


def test_1729_currency_identity():
    _expect("equal", "预算HK$60，实付六十港币", "预算美元920，结算920 USD")
    _expect(
        "ambiguous",
        "预算9万元，实际9万美元",
        "预算100日元，支出100人民币",
        "预算€76，实际£76",
    )


def test_1730_english_labels():
    _expect(
        "equal",
        "$750 budgeted, $750 spent",
        "BUDGET: GBP 0.6k. Actual cost £600.",
        "Which jobs came in exactly on budget?",
    )
    _expect("different", "EUR 850 planned, EUR 805 spent", "We overspent the budget.")


def test_1731_reversed_pairs():
    for budget in (37, 189, 504):
        for delta in (-1, 0, 1):
            plan, actual = f"预算{budget}元", f"实际用了{budget + delta}元"
            _expect(
                "different" if delta else "equal", plan + actual, actual + "，" + plan
            )


def test_1732_approved_and_measured_totals():
    _expect(
        "equal", "批复六千。决算6000元", "支出和批的额度完全一致", "计划和实耗均为3万元"
    )
    _expect("different", "原估三十人日，实耗二十九人天")
    _expect("ambiguous", "核定经费4000元", "预估3000元，计划3000元")


def test_1733_elided_unit():
    _expect("equal", "计划排了二十个人天，最后用了二十个", "原估35工时，汇总三十五")
    _expect("different", "预留七十个人日，最后用了七个")


def test_1734_minutes_and_hours():
    for hours in (1, 3, 17):
        _expect("equal", f"预留{hours}小时，实际用了{hours * 60}分钟")
        _expect("different", f"planned {hours} hours, spent {hours * 60 - 1} minutes")
    _expect("equal", "预算1.5小时，实耗90分钟")


def test_1735_dimensional_checks():
    _expect(
        "ambiguous",
        "预估1人天，实耗8小时",
        "计划4天，实际4人天",
        "计划80元，实耗80个工时",
        "计划两人，实际也两人",
        "预算1人月，实耗1人天",
    )


def test_1736_staff_times_duration():
    _expect("equal", "计划3人×4天，实际2人×6天", "原估四个人干三天，实耗十二个人日")
    _expect("different", "计划两人做三天，最后两人做了四天")


def test_1737_price_times_time():
    _expect(
        "equal", "预算8小时×125元/小时，实付1000元", "预算2元/分钟×3小时，实际360元"
    )
    _expect("equal", "Planned 2h at $12/h, spent $24")
    _expect("different", "计划150元/时×3小时，实际支出451元")


def test_1738_rate_alone_insufficient():
    _expect(
        "ambiguous",
        "计划120元/小时，实付120元",
        "计划单价50元，实际单价50元",
        "预算费率和实际费率一致",
        "预算100元/人天×5小时，实际500元",
    )


def test_1739_rounding_and_approximations():
    _expect(
        "ambiguous",
        "预计约 5 万元，结算50,000元",
        "实际与预算基本持平",
        "预算偏差四舍五入后为零",
        "Spent roughly $75, planned $75",
    )


def test_1740_bounds_and_ranges():
    _expect(
        "ambiguous",
        "预计四至六个工时，实际四个工时",
        "预算5-7万元，实耗5万元",
        "预算不超过8万，实际8万",
        "planned between 5 and 8 hours, spent 5 hours",
    )


def test_1741_one_sided_and_open_questions():
    _expect(
        "ambiguous",
        "没有超支",
        "费用在预算内",
        "Within budget",
        "有没有预算偏差？",
        "实际不比预算多",
    )
    _expect("different", "支出低于预算", "实际比计划多了三百元")


def test_1742_negation_scope():
    _expect(
        "different",
        "并非零偏差",
        "结算没有和预算持平",
        "Actual costs didn't match the budget.",
    )
    _expect("ambiguous", "排除预算持平", "计划40元，实际不是40元")
    _expect("equal", "别看返工，只看预算持平")


def test_1743_zero_gap():
    _expect(
        "equal",
        "成本偏差为零",
        "差额是0.000元",
        "no cost variance",
        "cost delta is zero",
    )
    _expect("different", "预算偏差非零", "差额-0.01元", "cost variance 0.02%")


def test_1744_execution_percentage():
    _expect("equal", "预算执行率为百分之一百", "实际花了预算的100.00%")
    _expect("different", "预算使用率99.99%", "实际等于预算的105%")
    _expect("ambiguous", "预算执行率将近100%", "执行率100")


def test_1745_explicit_balance_and_two_bounds():
    _expect(
        "equal",
        "总投入打平了",
        "结算和批复金额分毫不差",
        "预算恰好用光",
        "没超支，也没有结余",
        "no underspend and no overspend",
    )


def test_1746_separate_incidental_counts():
    _expect(
        "equal",
        "返工用了三小时，预算6千，实际6000元",
        "原估十五人天，重做了一遍，实耗15人天",
        "实际支出和预算相同，但工时低估了",
    )
    _expect("different", "报价和回款刚好相等，但结算61元，预算60元")


def test_1747_conflicting_evidence():
    _expect(
        "ambiguous",
        "预算6万，结算7万，却说持平",
        "预算30元，实付30元，成本差额1元",
        "原预算10万，调整后预算20万，实际20万",
        "预算持平，但实际超支",
    )


def test_1748_other_subjects():
    _expect(
        "absent",
        "报价三万元，回款30000元",
        "回款和报价分毫不差",
        "发票金额和付款额相同",
        "计划装六台服务器，实际装了六台",
        "The invoice matched the quote",
        "股价和昨天持平",
        "",
    )


def test_1749_explanation_privacy():
    for template, expected in (
        ("预算{n}元，实际{n}元", "equal"),
        ("预算{n}元，实际0元", "different"),
        ("预算{n}元，实耗{n}小时", "ambiguous"),
        ("报价{n}元，回款{n}元", "absent"),
    ):
        first = analyze("合成代号云杉" + template.format(n=98761))
        second = analyze("合成代号水杉" + template.format(n=5918))
        assert first == second
        assert set(first) == {"status", "basis"}
        assert first["status"] == expected
        assert first["basis"] and all(
            "\u4e00" <= c <= "\u9fff" or c == "、" for c in first["basis"]
        )

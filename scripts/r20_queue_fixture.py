"""Reproducible browser-only accounts, tasks and notices in the temporary R16 team."""

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo


def seed(team):
    from test_commercial_r7_radar import source, capture, ok

    req, ids = team
    src = source(team, "procurement")
    today = datetime.now(ZoneInfo("Asia/Shanghai")).replace(hour=15, minute=30, second=0, microsecond=0)
    samples = [
        ("滨江数据中心", "企业知识检索平台升级", "确认复测样本和验收口径", -1),
        ("北辰制造", "产线质检模型适配", "约技术负责人核对部署环境", 0),
        ("青屿港务", "港区多模态巡检", "同步两份授权函的有效期", 1),
        ("青峰研究院", "研发文档协作中心", "补齐数据分级说明", 2),
        ("东亭商业银行", "智能客服坐席辅助", "复核服务窗口和并发量", 4),
        ("云岚能源", "配电站设备健康评估", "核对现场勘查日期", 5),
        ("清远智造", "设备维护智能助手", "准备两周验证计划", 10),
        ("澄湾交通", "交通事件分析平台", "确认招标文件变更范围", None),
    ]
    for i, (company, title, action, days) in enumerate(samples):
        key = "queue-review-" + str(i)
        signal = capture(
            req,
            src,
            title,
            key,
            f"采购人：{company}。第 0{i + 1} 包，{title}。软件平台采购，项目需实施、部署和交付。",
        )
        account = ok(
            req(
                "editor",
                "POST",
                "/api/commercial/accounts",
                dict(space_id=ids["space"], name=company, signal_ids=[signal["id"]], idempotency_key=key),
            )
        )
        ok(
            req(
                "editor",
                "POST",
                "/api/commercial/opportunities",
                dict(
                    space_id=ids["space"],
                    account_id=account["id"],
                    signal_id=signal["id"],
                    title=title,
                    owner_id=ids["editor" if i % 3 else "admin"],
                    next_action=action,
                    deadline=(today + timedelta(days=days)).isoformat() if days is not None else None,
                    reason="核对采购公告",
                    idempotency_key=key,
                ),
            )
        )

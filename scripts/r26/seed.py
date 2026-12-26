"""Create only synthetic Anti-FOMO screenshot fixtures in a new private directory."""

from contextlib import contextmanager
from datetime import datetime, timezone, timedelta
import json, os, sqlite3, sys
from pathlib import Path
from uuid import uuid4

os.umask(0o077)
ROOT = Path(__file__).resolve().parents[2]
DIR = Path(sys.argv[1]).expanduser().resolve()
DIR.mkdir(exist_ok=True, parents=True, mode=0o700)
if any(DIR.iterdir()):
    raise SystemExit("Requested synthetic fixture directory must be empty")
DIR.chmod(0o700)
DB = DIR / "r5.sqlite"
os.environ.update(
    DATABASE_URL="sqlite:///" + str(DIR / "bootstrap.sqlite"),
    COMMERCIAL_TEAM_MODE="true",
    WECHAT_AGENT_AUTO_START="false",
    RESEARCH_JOB_WORKER_ENABLED="false",
    PENDING_ITEM_RECOVERY_ENABLED="false",
    LANGSMITH_TRACING="false",
    LANGCHAIN_TRACING_V2="false",
)
sys.path[:0] = [
    str(ROOT / "backend"),
    str(ROOT / "backend/tests"),
    str(ROOT / "docs/r22/release"),
]
os.chdir(DIR)
import pytest
import test_r5_commercial_journey as r5, test_r21_promises as r21, team_trial
from test_commercial_r7_radar import ok, capture
from test_r22_deals import room
from test_r22_service import Board, establish, moment
from test_r22_bids import Desk
from test_r22_practice import send, queue, get
from fastapi.testclient import TestClient

now = datetime.now(timezone(timedelta(hours=8)))


def date(days, hr=16):
    return (
        (now + timedelta(days=days))
        .replace(hour=hr, minute=0, second=0, microsecond=0)
        .isoformat()
    )


DATA = {
    "service": (
        "云沚零售集团",
        "门店知识检索与服务升级",
        "首批 80 家门店已完成上线。知识查询接口按 24 小时服务，约定两小时内响应。须在并发 50 路下完成复验，检索延时控制在 300 毫秒内。验收后 30 日内付款。",
        "核对复验记录，准备二期扩容清单",
        24,
    ),
    "deal": (
        "沧帆智造",
        "智能客服工单分流",
        "客服运营部与财务部约定，从三个服务中心抽取 200 笔脱敏工单，以平均处理时长为验收指标，从 45 分钟缩短至 15 分钟。技术部负责联调，数据须留在客户内网。",
        "周三与客户复核夜班试验样本",
        12,
    ),
    "bid": (
        "星峤产业园",
        "园区智能运营平台采购",
        "第 02 包涵盖园区智能问答、知识管理、内网部署与培训服务。资格证明、评分依据分别核对。联合体成员均须出具原厂授权书。",
        "向厂商追补投标授权书，确认质保起算日",
        9,
    ),
    "practice": (
        "栖云轨道交通",
        "设备巡检智能助手",
        "首批只覆盖两个车辆段。试点验收须由运维处和信息中心共同签字，设备日志不得离开内网。扩面预算须待试点复验通过后另行上会。",
        "确认试点验收人和可使用的日志范围",
        6,
    ),
    "policy": (
        "湛禾智能装备",
        "制造业数字化改造申报",
        "本轮申报优先支持试点产线。企业须在申报前完成自评、投入明细归档和现场改造计划。",
        "约财务核对投入凭证与申报口径",
        1,
    ),
    "risk": (
        "澄野物流",
        "仓配异常预警试点",
        "首批仓配样本由运营部门脱敏后提供。接口联调与异常事件分类须在试点前确认，预算由区域总部评审。",
        "补充总部预算联系人，再锁定联调窗口",
        5,
    ),
    "visit": (
        "泊临港务",
        "港区作业调度优化",
        "港区现有三个调度班组。调度计划依赖人工复核，夜班执行记录将作为优化依据。",
        "收集夜班调度记录，约现场访谈",
        8,
    ),
}
NAMES = {
    "admin": "林岚 · 销售",
    "editor": "陈晗 · 售前",
    "manager": "顾衡 · 负责人",
    "legal": "余晴 · 法务",
    "finance": "周远 · 财务",
    "delivery": "宋唯 · 交付",
    "service": "沈悦 · 服务",
    "backup": "郑帆 · 服务",
}
access = {"projects": {}}
identity = r5.bootstrap_identity


def bootstrap(db, **kw):
    role = kw["username"].split(".")[-1]
    if role in NAMES:
        kw["name"] = NAMES[role]
        if role == "admin":
            kw["space_name"] = "华东业务组（演示）"
        access[role] = {"username": kw["username"], "password": kw["password"]}
    return identity(db, **kw)


def project(t, signal, name="service"):
    req, ids = t
    account, title, body, next_action, days = DATA[name]
    acc = ok(
        req(
            "editor",
            "POST",
            "/api/commercial/accounts",
            dict(
                space_id=ids["space"],
                name=account,
                signal_ids=[signal["id"]],
                idempotency_key="account-" + name,
            ),
        )
    )
    deadline = (
        date(days) if name != "policy" else (now + timedelta(hours=7)).isoformat()
    )
    opp = ok(
        req(
            "editor",
            "POST",
            "/api/commercial/opportunities",
            dict(
                space_id=ids["space"],
                account_id=acc["id"],
                signal_id=signal["id"],
                title=title,
                owner_id=ids["editor"],
                next_action=next_action,
                reason="初步核对公开材料，安排内部评审。",
                deadline=deadline,
                idempotency_key="project-" + name,
            ),
        )
    )
    access["projects"][name] = opp["id"]
    return opp


def additional(w, key):
    req, ids = w["request"], w["ids"]
    acct, title, body, _, _ = DATA[key]
    signal = capture(req, w["src"], acct + " · " + title, key, body)
    opp = project((req, ids), signal, key)
    path = "/api/commercial/opportunities/" + opp["id"]
    staffing = path + "/staffing"
    rev = ok(req("admin", "GET", staffing))["revision"]
    for role in ["manager", "legal", "finance"]:
        rev = ok(
            req(
                "admin",
                "POST",
                staffing,
                {
                    "action": "grant",
                    "role": role,
                    "user_id": ids[role],
                    "expected_revision": rev,
                    "idempotency_key": str(uuid4()),
                },
            )
        )["revision"]
    return {
        **w,
        "signal": signal,
        "opp": opp,
        "path": path,
        "endpoint": path + "/promises",
    }


def mkdeal(w):
    r = room.__wrapped__(w)
    tx = r["send"]
    roles = [
        (
            "sponsor",
            "客服运营总监",
            "backing",
            None,
            "牵头试点，负责统一三个中心的工单分类。",
        ),
        ("economic", "财务负责人", "backing", None, "将按每千单处理成本审核扩面预算。"),
        ("technical", "平台架构师", "backing", "sponsor", "确认工单接口和回滚窗口。"),
        (
            "security",
            "数据安全主管",
            "concern",
            "technical",
            "日志须在内网处理，需提交脱敏规则。",
        ),
        (
            "procurement",
            "采购经理",
            "unknown",
            "economic",
            "试验报告提交后再确认比选时间。",
        ),
        (
            "legal",
            "法务专员",
            "backing",
            "procurement",
            "合同中单列数据处理和删除范围。",
        ),
    ]
    for seat, alias, stance, via, note in roles:
        tx("seat", seat=seat, alias=alias, stance=stance, via=via, note=note)
    r["metric"](note="三地合计 200 笔工单，按接入到结单的平均时长比较。")
    a = r["plan"](
        due=date(1),
        seat="sponsor",
        customer_task="抽取三地各班组的脱敏工单",
        note="确认样本分布与统计口径。",
    )["next_id"]
    tx("done", item=a, note="运营部已确认 200 笔工单清单。")
    b = r["plan"](
        due=date(3),
        customer_task="补充夜班样本并确认复测时间",
        seat="technical",
        note="首批夜班工单占比较低，须单独复核。",
        depends=a,
    )["next_id"]
    r["plan"](
        due=date(5),
        customer_task="安排财务和采购联合评审",
        seat="economic",
        note="引用复测结果核对扩面回收期。",
        depends=b,
    )
    tx(
        "compare",
        alternative="internal",
        ours=12,
        theirs=19,
        limitation="样本仅覆盖三个试点中心，夜班占比偏低。",
        note="相同工单、相同统计窗口，以客户现有自研分流流程作对照。",
    )
    tx(
        "check_trial",
        "editor",
        decision="accept",
        note="核对样本数量和工单时间戳，夜班补样后再评估扩面。",
    )
    category = "best_case" if "best_case" in r["read"]()["categories"] else "pipeline"
    tx(
        "forecast",
        category=category,
        closes=date(10),
        note="已具备业务发起人与预算路径，暂不作签约承诺。",
    )
    tx(
        "check_forecast",
        "manager",
        decision="accept",
        note="维持争取，待夜班复测与采购排期明确后再升级。",
    )


def mkbid(w):
    b = Desk({"req": w["request"], "ids": w["ids"], "url": w["path"] + "/channels"})
    clauses = [
        "须提供原厂对本标包的专项投标授权书。",
        "所有知识库及推理服务必须部署在园区内网。",
        "同类项目验收案例按数量评分，最高 6 分。",
        "系统质保期须覆盖正式上线后 24 个月。",
        "提供不少于 3 场管理员培训，满分 4 分。",
    ]
    b.edition(
        title="招标文件 · 技术与资格要求（第二次更正）",
        lot="02",
        page=18,
        deadline=date(9),
        confirmation="已对照第二次更正公告和采购文件第 18 页。",
        text="\n".join(clauses),
    )
    for n in [1, 2, 3, 4, 5]:
        b.assign(
            line=n,
            due=date(n % 3 + 1),
            category="scored" if n in [3, 5] else "required",
        )
    b.answer(
        line=2,
        response="全栈内网部署，知识检索与推理均不出域。",
        quote="模型、向量索引与审计日志部署在园区专网。",
        reference="部署方案 V2 · 第 6 页",
        valid_to=date(120),
    )
    b.send("review", "manager", line=2, allow=True, reason="已核对部署拓扑和数据流向。")
    b.answer(
        line=3,
        response="提交三个已验收案例，按评分规则逐项列明。",
        quote="附合同范围、验收日期与签章页索引。",
        reference="业绩证明册 · 第 12–18 页",
        valid_to=date(90),
    )
    b.send(
        "ask", "editor", line=4, question="质保期限从系统上线日还是终验签字日开始计算？"
    )
    b.answer(
        line=5,
        response="安排 4 场管理员培训，配套考核与回放。",
        quote="两场基础配置、两场运维及应急演练。",
        reference="培训计划 · 附表 3",
        valid_to=date(60),
    )
    b.send(
        "review", "manager", line=5, allow=True, reason="场次与培训内容符合评分要求。"
    )
    print("bid", b.book["counts"])


def coaching(w):
    quote = "试点验收须由运维处和信息中心共同签字"
    first = send(
        w,
        "attempt",
        quote=quote,
        rationale="先向运维处确认试点验收日期，再安排设备联调。",
    )["items"][0]
    send(
        w,
        "return",
        "manager",
        entry=first["id"],
        reason="responsibility",
        advice="需要两方签字。补上信息中心的验收负责人，并明确谁来批准日志访问。",
    )
    updated = send(
        w,
        "attempt",
        correction=first["id"],
        quote=quote,
        rationale="由销售约运维处和信息中心共同确认签字人，售前整理内网日志使用边界，试点复验通过后再讨论扩面。",
    )["items"][0]
    send(
        w,
        "approve",
        "manager",
        entry=updated["id"],
        advice="本轮先锁定双签名单与日志授权，复验时带回双方确认的记录。",
    )


def service(w):
    w["terms"].update(
        currency="CNY",
        amount="360000.00",
        quote_ref="Q-126 · 门店一期",
        payment="验收后 30 日内付款",
        clause="服务范围以首批门店清单为准",
        scope="首批 80 家门店的知识检索与问答服务",
        objective="高峰期查询延时控制在 300 毫秒内",
        customer_tasks="提供脱敏问题集及测试环境",
        risk="高峰并发与索引切换冲突",
        exclusions="未含二期门店与外部系统改造",
        schedule="分两批上线，首批观察 7 天",
        acceptance="50 路并发复测合格，客户服务中心签字",
        expiry=date(45),
    )
    quote = "知识查询接口按 24 小时服务"
    ent = send(
        w,
        "attempt",
        quote=quote,
        rationale="先确认服务响应时限与客户验收标准，由交付负责人和客户共同核对。",
    )["items"][0]
    send(
        w,
        "approve",
        "manager",
        entry=ent["id"],
        advice="跟进客户签收和复测记录，保留服务指标的前后口径。",
    )
    establish(w)
    send(w, "followup", entry=ent["id"], outcome="applied")
    b = Board(w)
    b.send(
        "open", title="午间高峰知识检索延迟", note="50 路并发下检索耗时超过合同约定。"
    )
    b.send("respond", note="已定位索引分片热点，临时切换只读副本。")
    b.plan(
        test="回放高峰查询，核对 50 路并发下的延迟。",
        rollback_plan="切回原索引并恢复旧分片配置。",
        note="灰度启用热点分片的只读副本。",
    )
    b.send("approve", "manager", note="同意在维护窗口内灰度切换。")
    b.send("apply", "delivery", note="已完成分片扩容并切换只读副本。")
    b.send("pass", note="50 路并发复测通过，无检索失败。")
    b.send("resolve", note="检索延迟已恢复至约定范围内。")
    b.send("verify", note="客服负责人确认知识检索恢复。")
    b.send(
        "receipt",
        "delivery",
        reference="验收单 YS-061 · 门店检索复验",
        received_at=moment(),
        note="客户服务中心与信息部共同签收。",
    )
    b.value(
        metric="检索延迟 P95",
        unit="毫秒",
        before="680",
        after="238",
        note="同一批 200 条脱敏问题，50 路并发，内网复测。",
    )
    b.send("review", "manager", note="基线和复测口径一致，允许用于二期需求访谈。")
    b.send("receive", "admin", note="与运营负责人复盘高峰体验，确认二期门店清单。")


def main():
    tr = {
        "Synthetic service": "门店知识检索服务",
        "Implementation": "门店检索交接规范",
        "Prove clean responses": "复验以 50 路并发下的检索延时为准。",
        "Test": "检索服务",
        "Evidence": "已核对客户签发范围",
        "REST": "门店知识检索接口",
        "API": "检索问答服务",
        "Key": "内网环境和脱敏问题集",
        "Live data": "未经授权的生产日志",
        "Three clean responses": "50 路并发下，检索延时 P95 不超过 300 毫秒",
        "Ready": "已确认现场和复验条件",
        "Shift": "按合同服务范围冻结首批门店",
        "Contract SVC-1 / signed copy": "客户验收单已签收",
        "Invoice 110": "一期回款凭据已核对",
        "Checked with the project team": "已核对首批门店范围和服务时限。",
    }
    orig = TestClient.request

    def tx(self, *a, **kw):
        if isinstance(kw.get("json"), dict):
            body = kw["json"]
            kw["json"] = {
                k: tr.get(v, v) if isinstance(v, str) else v for k, v in body.items()
            }
        return orig(self, *a, **kw)

    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(TestClient, "request", tx)
        mp.setattr(r5, "bootstrap_identity", bootstrap)
        mp.setattr(r21, "bootstrap_identity", bootstrap)
        mp.setattr(
            r21,
            "capture",
            lambda req, src, *a: capture(
                req,
                src,
                "门店知识检索服务 · 签发及验收要求",
                "first",
                DATA["service"][2],
            ),
        )
        mp.setattr(r21, "project", project)
        mp.setattr(r21, "win", lambda w: team_trial.advance(w, []))
        with contextmanager(r5.migrated_team)("sqlite:///" + str(DB), mp) as t:
            with contextmanager(r21.office.__wrapped__)(t, DIR) as w:
                access["space"] = w["ids"]["space"]
                allw = {
                    k: additional(w, k)
                    for k in ["visit", "risk", "policy", "practice", "bid", "deal"]
                }
                print("projects established", flush=True)
                mkbid(allw["bid"])
                mkdeal(allw["deal"])
                print("deal ok", flush=True)
                coaching(allw["practice"])
                extra = room.__wrapped__(allw["risk"])
                extra["contact"](
                    alias="区域运营经理", note="单一联系路径，尚未接触预算审批人。"
                )
                demo = allw["policy"]
                att = send(
                    demo,
                    "attempt",
                    quote="企业须在申报前完成自评",
                    rationale="核对产线自评表后向财务申请出具改造投入清单。",
                )["items"][0]
                send(
                    demo,
                    "return",
                    "manager",
                    entry=att["id"],
                    reason="timing",
                    advice="先锁定申报截止时间和财务盖章排期，再安排材料核查。",
                )
                print("coaching ok", flush=True)
                service(w)
                print("service ok", flush=True)
                print(
                    [
                        (r["tool"], r["flags"])
                        for r in queue(w, projects=list(access["projects"].values()))
                    ]
                )
                with TestClient(r21.app) as c:
                    for role in ("admin", "manager", "service", "editor", "delivery"):
                        assert (
                            c.post(
                                "/api/commercial/auth/login", json=access[role]
                            ).status_code
                            == 200
                        )
    with sqlite3.connect(DB) as db:
        db.execute("pragma wal_checkpoint(truncate)")
        assert db.execute("pragma integrity_check").fetchone() == ("ok",)
    (DIR / "access.json").write_text(json.dumps(access, indent=2) + "\n")
    print("Seeded successfully", DIR, flush=True)


def create_documents(d):
    from test_bid_documents import paragraph, word, workbook, pdf

    d.mkdir()
    clauses = [
        "2.5 运营平台安全方案，最高 10 分，未提供不得分。",
        "2.6 审计功能最高 6 分，截图与第三方检测报告二者齐备计分。",
        "2.7 适配能力须交原厂能力证明或承诺函。",
        "2.8 核心服务不得转包。",
        "2.9 应提供授权书，原厂直接投标除外。",
        "3.0 普通项负偏离超过 5 项视为无效响应。",
    ]
    for n in range(7, 77):
        topic = [
            "售后服务站点响应",
            "批量导入进度可见",
            "交付项目组履历",
            "登录审计追溯",
            "质量复核机制",
            "内网部署适配",
            "异地演练记录",
            "验收人员培训",
            "实施排期与资源",
            "平台容量配置",
        ][(n - 7) % 10]
        if n == 74:
            topic = "园区夜间断网演练必须提交独立复核报告，须注明恢复时间"
        clauses.append(f"第 {n} 项 · {topic}。提供第 {n} 组验证记录。")
    (d / "技术要求.docx").write_bytes(word("".join(map(paragraph, clauses))))

    def rows(sheet):
        sheet.append(["服务阶段", "验收材料", "核验周期"])
        sheet.append(["试运行", "普通项 · 巡检月报", "30 天"])
        sheet.append(["移交", "普通项 · 培训签到记录", "90 天"])

    (d / "服务验收.xlsx").write_bytes(workbook(rows))
    (d / "补充附件.pdf").write_bytes(
        pdf("Acceptance training must include a signed record.", None)
    )
    (d / "原厂授权.pdf").write_bytes(
        pdf("This document is a synthetic template for internal review only.")
    )


if __name__ == "__main__":
    main()
    create_documents(DIR.parent / "long")

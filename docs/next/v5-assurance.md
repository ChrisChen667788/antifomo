# V5 联调与验收记录

| 环节 | 本次可复核的结果 | 留给生产试点的验证 |
|---|---|---|
| CRM 商机核对 | 官方 Django CRM 的 SQLite 迁移和 ORM 写入成功。两部门 4 笔合成交易，原始映射一致 4/4，错部门 4/4 不返回交易，改动金额或阶段及币种 4/4 命中差异，核查前后库文件 SHA-256 一致 | 目标客户的 CRM 版本、身份提供商、实例与租户映射、只读授权、在线回调、增量同步与实际回写均未核 |
| 组织与财务权限 | 不同组织的请求被拒。过期商机映射同时隐藏对应发件与回执。收款权限撤回后，收款明细、分期、分期未结余额及对账操作不可见。登记期间成本需要财务或主管权限 | 真实的入离转调、集团法人隔离、第三方目录失联、跨法人共用人员及云端配置需联合复核 |
| 分期与冲正 | 工作台支持另一名获权人逐笔录入并核对流水号、入账时间、对账单摘要、金额、币种、期次与原凭据。SQLite 隔离测试新增 4 项通过 | 仍需真实银行或财务系统的独立流水、结算账户及对账日截止口径。金额核对不验证原件真伪 |
| 组织级投入产出 | 复用现有指标记录和冻结流程，在 2 个合成项目、4 个岗位、24 组同题对照上验证聚合计算。现金 ROI 保持空值 | 需要可核验的员工任务、归属期间、工时费率、增量成本、同口径对照、可归因的现金收益和财务签核 |

## 业务端操作

在「合同履约与成效核对」选合同，完成签约核实、分期、核销或冲正。由另一位财务人员或主管打开「核对银行流水与到账凭据」，按原件输入银行交易号与时间，只录入本地计算的对账单文件 SHA-256，填写币种、最小货币单位金额、期次和收款凭据号。原件不交给模型。复核人不能是该条到账登记人，同一项目内的多份合同不能重用银行流水号。先核原收款，再核其冲正。任何一条核对成功后，仍有未核流水的合同不能结项。为兼容旧账，完全没有开展流水复核的合同仍可按原流程内部结项，结项不能用作银行确认。

该路径依赖已授权的财务人员手工输入证据。不同项目的相同流水号仍需财务系统统一核对。当前没有对外转账、真实银行接口、自动审批、跨币种折算或自动发起催收。

## Django CRM 快照复现

上游使用 [Django CRM 固定提交](https://github.com/DjangoCRM/django-crm/tree/5f7dd4550864a4e67adb00f43a1f031dd88f02d4)。在临时空目录创建独立的 Python 3.13 环境，使用其 requirements.txt，SQLite 路径省去 MySQL、PostgreSQL 驱动。禁网运行 `python manage.py migrate --noinput`。仅在这份新建的空白库中通过 `python manage.py shell` 生成以下样例，业务 CRM 严禁运行此段。

```python
from datetime import date
from decimal import Decimal
from django.contrib.auth.models import Group
from django.db import transaction
from crm.models import Currency, Stage, Deal

with transaction.atomic():
    currency = Currency.objects.create(name="SGD", auto_update=False)
    for key in ("A", "B"):
        dept = Group.objects.create(name="V5 sandbox " + key)
        stage = Stage.objects.create(name="review", department=dept)
        for i in (1, 2):
            Deal.objects.create(
                name=f"Synthetic trial {key}{i}", ticket=f"trial{key}{i}",
                department=dept, stage=stage, currency=currency,
                amount=Decimal("4820.23") + i,
                next_step="Check", next_step_date=date(2030, 1, 1),
            )
```

确保两部门 ID 依次为 1、2。关闭数据库后在 Anti-FOMO 根目录执行以下命令。测试仅读取快照，未连接企业网络。对比结果仅含汇总计数、输入行号与差异字段名。

```bash
backend/.venv311/bin/python -B scripts/acceptance/v5_django_trial.py /path/to/detached/crm_db
```

普通核对入口使用下列计划格式。外部编号取 Django CRM 的 ticket，通过字段对应表将 CRM 阶段转成工作台阶段。金额是未税主币单位，两位小数，不能与合同分值直接比较。每项映射必须未过期，项目及外部编号不能重复。

```json
{
  "organization": "00000000-0000-0000-0000-000000000001",
  "instance": "00000000-0000-0000-0000-000000000011",
  "department_id": 1,
  "stages": {"review": "proposal"},
  "deals": [{
    "project": "00000000-0000-0000-0000-000000000101",
    "external": "trialA1",
    "until": "2099-01-01T00:00:00Z",
    "expected": {"stage": "proposal", "currency": "SGD", "amount": "4821.23"}
  }]
}
```

```bash
backend/.venv311/bin/python -B scripts/acceptance/v5_audit.py \
  --organization 00000000-0000-0000-0000-000000000001 --plan /path/to/plan.json \
  crm --instance 00000000-0000-0000-0000-000000000011 --snapshot /path/to/detached/crm_db
```

计划和源库要来自受控、独立复核的只读导出。SQLite 须为已关闭、完成检查点的独立副本。打开方式使用 `mode=ro&immutable=1`，检测日志、WAL 或共享内存文件后拒绝处理。禁止指向活动库。计划、组织号与部门号是操作者提供的参数，不能独立证明调用者已获企业授权。命令行退出码 0 表示一致，1 表示发现差异，2 表示输入不完整、范围不符或快照无效。生产系统不得将这个命令直接暴露为用户可指定路径或部门号的网络接口。

## 组织级工时价值复算

```bash
backend/.venv311/bin/python -B scripts/acceptance/v5_roi_trial.py
backend/.venv311/bin/python -B scripts/acceptance/v5_roi_trial.py --plan > /tmp/v5-synthetic-plan.json
backend/.venv311/bin/python -B scripts/acceptance/v5_audit.py \
  --organization 00000000-0000-0000-0000-000000000001 --plan /tmp/v5-synthetic-plan.json roi
```

输入为费率表编号、币种、岗位小时成本（最小货币单位）及同一组织下两份以上已冻结项目协议。协议必须有独立复核、相同期间、样本类型、指标口径、方法配置、完整六类分摊和有效配对。按任务号及类别和设备分摊标识防重。重新计算结果须与冻结摘要一致。禁止同一成本凭证换编号重复分摊，来源真实性与设备跨项目分摊规则仍需财务复核。

试算采用纯假设数字。原生每题 300 秒，销售、售前、交付、服务使用本地方案分别 210、240、270、300 秒。每岗每项目 3 题，按小时 72、96、78、60 新元估值。总工时差 1,080 秒，工时估值 24.30 新元。假设项目每类成本 3 新元，原生占 25%，本地占 75%，共两个项目、六类成本，增量为 18 新元。净估值 6.30 新元除以增量成本，得到 **35% 假设工时价值回报率**。这是用来验证公式的固定测试数，不能用于产品提效宣传、现金 ROI 或采购决策。增量成本非正时不输出比例。等待、后台耗时及签约额均不折算成收益。

## 验证入口

- [离线对表和复算](../../backend/app/services/commercial_v5_assurance.py) · [授权及财务逻辑](../../backend/app/services/commercial_portfolio.py) · [定向用例](../../backend/tests/test_commercial_v5_assurance.py)
- [CRM 实测脚本](../../scripts/acceptance/v5_django_trial.py) · [工时价值复算](../../scripts/acceptance/v5_roi_trial.py) · [PostgreSQL 并发核查](../../scripts/acceptance/v5_postgres.py)
- 本地输出保存在 `output/acceptance/v5-*`。这些文件与合成数据演练配套，不能替代真实交付签收单。

## PostgreSQL 并发与冷恢复

使用 PostgreSQL 16.15 及私有 Unix socket，在临时空集群迁移完整应用数据库，走现有商业团队登录与项目 API。仅对同一合成项目施压。8 轮各 8 个并发 POST，另做一次撤权与 7 个读请求并发起跑。64 个请求不等于 64 笔提交。以独立 SQL 会话检查账本版本和实际入账，关闭 PostgreSQL，物理复制数据目录，用副本重启并重读。

| 批次 | 返回状态 | 核查结论 |
|---|---|---|
| 相同幂等键与相同金额 | 8 个 200 | 仅新增 1 笔 |
| 重放原键并改金额 | 8 个 409 | 不可篡改 |
| 不同键重用已入账凭证 | 8 个 409 | 无重复入账 |
| 不同键同时抢记一张新凭证 | 1 个 200、7 个 409 | 仅新增 1 笔 |
| 错用另一企业编号 | 8 个 403 | 不能跨组织写入 |
| 撤权完成后提交旧核对请求 | 8 个 403 | 重新读取无收款明细和余额 |
| 财务重新获权后并发复核 | 1 个 200、7 个 409 | 只核对 1 次 |
| 第二张凭证复用第一张银行号 | 8 个 409 | 改用独立银行号才可复核 |

与撤权同时发起的 7 个读取仍看到原权限下的数据。测试证明提交撤权后的新请求会被拒，未证明在途响应会被中断，也未检验生产身份缓存、跨地域复制或异地接管。账本初始 9 个版本，2 笔入账、2 笔核对后达到 13 个连续版本，数据库事务标识均不同。净入账 150,000 分，即 1,500 新元，两笔均完成核对。冷恢复后复核一致。由于同机负载高，本轮仅判断账务一致性，不据此推荐生产吞吐或延迟指标。

```bash
backend/.venv311/bin/python -B scripts/acceptance/v5_postgres.py --pg-bin /path/to/postgresql/bin
```

测试自行创建并关闭临时集群，不接受业务数据库地址。以 `output/acceptance/v5-postgres.json` 的 `status` 为 `passed`、`cold_restore` 为 `true` 和脚本退出 0 作为本项通过条件。

# R3-M1 商业工作台：启动与内测手册

日期：2026-10-30。适用开发分支：`codex/r3-commercial-212-214`。面向 AI 行业与企业数字化转型的销售、方案架构师和商业化产品团队。

从 `/commercial` 进入团队工作台。先使用合成资料验证“来源 → 客户 → 商机 → 诊断 → 下一步 → 审阅”，再组织有授权资料的真实团队走查。开发里程碑 2.12–2.14 与包版本、Git tag、远端 release 是不同口径；当前 `package.json` 仍为 `2.9.5`。本手册不宣称已发布 2.14。

工程结果与仍待完成的验证以 [开发进度](development-progress.json)、[2.12 验收记录](acceptance-2.12.md)、[2.13–2.14 验收记录](acceptance-2.14.md) 为准。合成测试、模拟角色操作和 loopback HTTP fixture 不能替代真实销售/SA 验收、真实来源可用性或 MemOS/Memmy 的效果评估。

## 1. 在独立数据库启动

需要 Python 3.11、Node.js/npm，以及该开发分支的源码。下面从仓库根目录开始；已有 `.venv311` 可直接复用，不必重建。安装依赖是操作者的显式操作，本手册不会自动安装或连接外部服务。

```sh
cd backend
python3.11 -m venv .venv311
.venv311/bin/python -m pip install -r requirements.txt

# 首次内测选择独立数据库；不要把示例路径替换为未经备份的业务库。
mkdir -p "$HOME/.local/share/antifomo-r3"
export DATABASE_URL="sqlite:///$HOME/.local/share/antifomo-r3/uat.sqlite"
export COMMERCIAL_TEAM_MODE=true
export COMMERCIAL_CORS_ORIGINS='http://localhost:3010,http://127.0.0.1:3010'
export PENDING_ITEM_RECOVERY_ENABLED=false
export RESEARCH_JOB_WORKER_ENABLED=false
export WECHAT_AGENT_AUTO_START=false
export LANGCHAIN_TRACING_V2=false
export LANGSMITH_TRACING=false

.venv311/bin/alembic upgrade head
```

本轮 R3 迁移链到 `20261030_0045`。团队模式要求显式迁移，不在启动时自动建表。迁移保留旧报告与历史；只接纳结构相符的预建表，冲突会报错，不会自动删除或重建业务数据。已有数据库先按部署的备份流程制作并验证可恢复副本，再升级。

PostgreSQL 使用已声明在 requirements 中的 `pg8000` 驱动，连接 URL 形式为 `postgresql+pg8000://USER@HOST:PORT/DATABASE`。凭据通过部署方的私有环境配置提供。临时测试容器的无密码配置不适用于真实部署。`COMMERCIAL_TEST_POSTGRES_URL` 仅供迁移测试使用，目标必须是可丢弃的空库，不要指向业务库。

## 2. 创建空间和真实登录账号

仍在 `backend`，保留上述 `DATABASE_URL`。离线管理员 CLI 会交互读取两次口令；口令至少 12 个字符，不通过命令行参数、日志或源码保存。

```sh
.venv311/bin/python -m app.services.commercial_identity \
  --username r3-owner --name '内测空间负责人' \
  --persona product --space-name 'AI与数字化内测'
```

记录 CLI 返回的 `user_id` 和 `space_id`。新空间创建者是 `owner`。将下面的 `SPACE_UUID` 替换为刚创建的空间 UUID，分别建立销售和 SA 账号：

```sh
.venv311/bin/python -m app.services.commercial_identity \
  --username r3-sales --name '内测销售' --persona sales \
  --space-id SPACE_UUID --role reviewer

.venv311/bin/python -m app.services.commercial_identity \
  --username r3-sa --name '内测方案架构师' --persona sa \
  --space-id SPACE_UUID --role editor
```

业务身份与权限角色分开：默认销售为 reviewer，SA/产品为 editor；viewer 只读，owner 管理空间成员和组织配置。现有账号不能通过重复 bootstrap 静默覆盖；显式 `--reset-password` 会重置口令并撤销旧会话。新成员应加入已有空间，避免为每位用户误建独立空间。

## 3. 启动前后端

后端终端保留同一数据库与团队模式环境：

```sh
.venv311/bin/uvicorn app.main:app --host 127.0.0.1 --port 8000
```

另开终端，在仓库根目录运行：

```sh
npm ci
NEXT_PUBLIC_API_BASE_URL=http://127.0.0.1:8000 npm run dev
```

打开 `http://localhost:3010/commercial`。前端 API 地址来自环境配置，不沿用旧页面 localStorage 中的服务地址覆盖。生产构建时须在 `npm run build` 前设置相同的 `NEXT_PUBLIC_API_BASE_URL`；浏览器与后端位于不同主机时，使用部署方的 HTTPS 地址并准确配置 CORS origin。

登录凭据仅存在当前页面内存，刷新页面需要重新登录。会话撤销或权限失效会清空/隐藏当前内容。团队模式仅开放迁移过的可信接口，旧单用户页面和工具入口可能返回拒绝；旧 ResearchWorkflowEngine/ResearchJob 的兼容保留不代表它们具备新商业运行时的恢复保证。

## 4. 配置研究范围并录入第一份资料

1. owner 登录，在“组织配置”中填写组织名称、2–3 个研究主题、行业/地区与供给范围。可参考 [三主题合成配置](organization-profile.synthetic.json)。保存产生 revision；没有批准的能力材料时保持能力适配待核。
2. 在“情报雷达 → 来源与健康”登记来源，填写完整域名、授权依据、读取范围和小规模预算。来源启用表示配置允许执行，不能表示网站已采集成功。
3. 首次演练可登记 `https://fixture.example/start`、批准域名 `fixture.example`，并使用人工导入合成正文。这个域名仅用于离线演练，不执行网站抓取。
4. 对已审核的真实来源，配置 owner/space 可读范围后再选择刷新。API 只排入持久任务队列；需要下面的 worker 实际执行。HTTP 403、页面改版和无正文会保留失败状态，不当作“没有新商机”。
5. 在“雷达收件箱”核对原文、发布时间、采集时间、字段出处与未知项。手工导入仍显示“授权导入，来源未独立核实”，不能因成功入库变成已核业务事实。

来源解析支持有明确正文容器的 HTML、RSS/Atom，以及中国政府采购网、全国公共资源交易平台和中国政府网政策的三个受限静态模板；模板需精确匹配站点及来源类型。附件保存链接及未抓取状态。模板仅通过合成 DOM 合同验证，真实页面覆盖率、动态渲染、验证码或附件解析仍需单独验证。完整来源合同见 [intelligence-contract.md](intelligence-contract.md)。

## 5. 运行来源 worker 与恢复

在独立的后端终端设置同一个数据库与团队模式环境，使用已初始化的活动账号和空间 UUID：

```sh
# 仅为到期的有效订阅排队。
.venv311/bin/python -m app.services.commercial_intelligence \
  --space-id SPACE_UUID --actor-id ACTIVE_ACCOUNT_UUID

# 排队并处理该账号/空间的待运行或租约已到期任务。
.venv311/bin/python -m app.services.commercial_intelligence \
  --space-id SPACE_UUID --actor-id ACTIVE_ACCOUNT_UUID --execute

# 进程重启后仅恢复已有队列，不新增采集任务。
.venv311/bin/python -m app.services.commercial_intelligence \
  --space-id SPACE_UUID --actor-id ACTIVE_ACCOUNT_UUID --drain
```

这是有数据库访问权限的服务端操作入口，`actor-id` 不是公网身份认证。运行时重新检查活动账号、空间成员和来源权限。调度器可按部署需要定期调用 `--execute`，本次变更没有替用户安装后台守护进程或定时任务。

运行记录展示阶段、已提交输出、预算和工具回执。重启可复用已提交阶段；同源有效任务和刷新间隔限制会阻止重复抓取。暂停来源/订阅会阻止后续受其约束的任务继续执行；已经发出的 HTTP 读取不能撤回。`reconcile_required` 表示外部调用结果未知，应先按 [运行时合同](runtime-contract.md) 核对回执，再由 owner 对账，不自动重试。取消不会清除历史或撤回已经发生的外部读取。

## 6. 可选 Memmy / MemOS

默认保持 `COMMERCIAL_MEMORY_CONFIG_PATH` 为空，主业务闭环可独立运行。本地经验候选、批准和来源权限仍由 Anti-FOMO 管理；外部提供者不会自动启用，也不扫描个人 CLI 配置或历史记忆。

要准备外部接入，由管理员在仓库之外建立专用 JSON 文件，例如 `/absolute/private/antifomo-memory.json`：

```json
{
  "version": 1,
  "bindings": [],
  "opportunity_projects": {},
  "reconciliation_grants": []
}
```

```sh
chmod 600 /absolute/private/antifomo-memory.json
export COMMERCIAL_MEMORY_CONFIG_PATH=/absolute/private/antifomo-memory.json
# 在保留数据库和团队模式变量的终端重启后端，使配置生效。
```

空 bindings 仍是本地模式。非空配置的字段与关闭状态模板见 [Memory ADR 第 10 节](memory-integration-adr.md#10-服务端配置与启动接线)。POSIX 文件必须为仅所有者可访问（通常 0600/0400），不能放在 `.memmy` 或 `.memos` 中；配置加载只验证格式和范围，不联网。

真正启用需同时满足：组织 `memory_policy`、服务端 binding、确切来源 revision/hash 对目标范围的披露授权、查询/记录外送开关以及 `processing_authorized`。Memmy 绑定当前个人 owner、仅使用 literal loopback IP 的 Memory API；MemOS 使用自托管 core 的固定 cube/服务身份，不能填 Cloud CLI 地址或凭据。写入和搜索可能触发模型/embedding，不能把“本地服务”视为零费用或零外部处理。

个人与项目经验在独立范围召回，来源撤权或过时后不继续使用。商业工作台的本地项目范围使用商机 ID，核对本项目主公告和当前修订。启用项目增强需将 `opportunity_projects` 中该商机 ID 显式映射到自身，并配置同项目的服务绑定。错配或缺少映射时商机诊断只查当前项目本地经验。候选只选一个投影目标；提升团队经验重新建候选并审阅。API “写入成功”不证明 Memmy 异步处理完成或已可检索。未知外写保持待对账，删除仅使用登记的精确远端 ID。

诊断默认 `local`，只查本地已审项目经验。`none` 跳过经验。`memmy / memos / both` 需明确选择，可能回退至本地，按实际 provider 状态核对。个人召回正文仅在当前调用者响应中显示，不保存到共享诊断或自动整理的内部草稿，也不把未知事实补成肯定结论。

## 7. 三个合成内测案例

使用独立演练空间；原文可以明确写成“合成样本声明”，避免误入真实客户资料。每个“是/否”诊断项都从当前原文选择支撑片段，无法确认则保持未知。通用路径为：owner/SA 导入 → 销售确认客户主体和商机 owner → 销售填写诊断 → 保存下一步 → owner 确认阶段 → SA 整理内部草稿 → 有权限的人审阅。

| 案例 | 合成原文与诊断输入 | 应观察的行为 | 不可当作结论 |
|---|---|---|---|
| 知识问答 | 制度检索耗时有业务痛点；代表文档质量已检查、使用已获授权。场景选“知识问答与服务台”，为 pain/value、data ready、data authorized 分别选引用，供给适配未知 | 保留现有系统比较基线；RAG 是候选；显示最多三个发现问题和能力待补项；保存负责人验证动作 | 不能据此承诺检索准确率、收益或本组织一定能交付 |
| 一次性 ERP 迁移 | 一次迁移有明确价值，迁移接口与实施条件有授权样本。场景选“一次性系统迁移”，勾选一次性任务 | 保留“流程、规则或迁移服务”机会，不因为无需 AI 或非重复任务排除；记录单次验收范围和下一步 | 不能将候选路线写成已签合同或自动进入后续阶段 |
| 经营分析待补证 | CRM/ERP 口径冲突、数据质量未就绪，团队能力未批准。场景选“经营分析与数据”，数据就绪选“否”并附证据，能力适配未知 | 给出 BI/数据治理路线，进入补证队列；上界高不能替代下界排序；安排数据对账与能力/伙伴核查 | 不能把数据未知、资格未知视为满足，也不能把客户需求与本组织能力混为一项 |

每例完成后，在“今日工作”核对归属队列、下一步和期限；未知期限应可见。推进“需求发现”至少要有当前有效诊断中的业务痛点/价值肯定项和退出证据。更后阶段按 [业务合同](business-contract.md) 的退出条件逐项确认。阶段操作由商机当前 owner 发起，不能用模型建议自动代替。

采购附加演练：用明确合成的采购人强标识、项目号、包号导入邀请公告和更正公告，先登记提交截止，再指定同类型旧截止进行更正。只有明确相同项目和包才撤销旧提醒；包号未知不自动关联。日期只有“另行通知”时保持 unknown；结果/终止公告或已过期提交时间不得推荐投标。提醒在工作台显示，本轮没有自动对外通知或投标提交。

## 8. 由真实销售 / SA 填写的反馈

以下表格是待填写模板，不能把脚本操作人、合成 reviewer 或开发者自测写成客户/业务团队签字。

| 字段 | 待填写内容 |
|---|---|
| 日期、操作者与业务角色 | 待真实操作者填写 |
| 案例 ID、行业、授权依据、资料范围 | 明确合成 / 已授权真实资料；敏感内容保存于内部系统 |
| 任务目标与原做法 | 例如会议前准备、政策解读或资格补证 |
| 使用前耗时 / 使用后耗时 | 记录计时口径和起止点，不凭印象填写节省比例 |
| 建议可用性 | 接受 / 修改后接受 / 拒绝，并写具体原因 |
| 事实错误、遗漏条件、错误肯定断言 | 关联原文 revision/span 与输出版本 |
| 路线是否合理 | AI / 非 AI / 先补基础条件，以及 SA 解释 |
| 记忆实验组与命中状态 | none / Memmy / MemOS / both；真实 provider / 本地回退 / 无命中 |
| 需要修改的下一步、owner、期限 | 保留操作者和修订记录 |
| 验收结论 | 可扩大内测 / 修改后复测 / 暂停；签署人和日期待填写 |

测记忆收益时固定模型、预算、资料和任务集，分别冻结四组记忆快照，防止上一组输出污染下一组。比较重复提问、漏约束、无证据建议、任务耗时与调用成本；仅完成协议测试不能填写“效果已提升”。

## 9. 自检与停止

按用户 2026-10-30 的要求，后续版本暂缓微信公众号相关测试，保持微信桌面代理关闭，不操作用户鼠标。在隔离环境运行 `npm run check:commercial`；它扫描测试文件名与正文，排除涉及微信/WeChat/Weixin的测试文件与微信采集Node组，再运行 lint、其余前后端测试、公开URL防护和 production build。排除清单写入 `non-wechat-check-result.json`，暂缓不等于通过。不要在本轮使用包含微信测试的历史 `npm run check`。迁移、权限、持久恢复、业务闭环、记忆边界分别有 `backend/tests/test_commercial_*.py`；规则合成样本见 [路线样本](business-route-golden.synthetic.json)，来源合成样本见 [来源 fixture](../../backend/tests/fixtures/commercial_intelligence/gold_cases.json)。最终结果以当前提交对应的验收记录为准，本手册不重复维护测试数量。

用 Ctrl-C 停止自己启动的前后端进程。需要回退时先停止团队写入、保留数据库与审计回执；R3 downgrade 不删除历史表，不等于恢复到旧数据快照。恢复应在隔离库验证后再切换，不能依靠删表或 `create_all` 修补未知结构。界面仅记录对客材料的审阅用途，不会自动发消息、报价、提交投标或修改外部 CRM。

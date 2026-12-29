# 商业工作台 · 独立试用与复核

2.19–2.21 新增的验收、恢复与离线源码包复现步骤见[工程交接](2.21-ai-handoff.md)。

开发与试用从 `/commercial` 登录。离线图册和 `/commercial/preview/r5` 用于查看设计；它们使用演示数据。以下步骤从仓库根目录开始。Node/npm 与 Python 3.11 的安装方式见[项目说明](../../README.md)。

## 在独立目录启动团队服务

使用 Node.js 22、npm 和 Python 3.11。以下命令适用于 macOS 或 Linux。请在默认分支的仓库根目录执行 `npm run version:check`，然后安装依赖。旧库先按[升级规程](../../PUBLISHING.md)制作独立副本。

```sh
python3.11 -m venv backend/.venv311
backend/.venv311/bin/python -m pip install -r backend/requirements.txt
npm ci
```

下面的临时目录只用于这次演练。记下其路径，可以在下次启动时连接同一套练习记录。

```sh
cd backend
R5_TRIAL_DIR="$(mktemp -d)"
export DATABASE_URL="sqlite:///$R5_TRIAL_DIR/team.sqlite"
export COMMERCIAL_TEAM_MODE=true
export COMMERCIAL_CORS_ORIGINS='http://127.0.0.1:3010,http://localhost:3010'
export WECHAT_AGENT_AUTO_START=false
export RESEARCH_JOB_WORKER_ENABLED=false
export PENDING_ITEM_RECOVERY_ENABLED=false
export LANGCHAIN_TRACING_V2=false
export LANGSMITH_TRACING=false
.venv311/bin/python -m alembic upgrade head
.venv311/bin/python -m alembic current
.venv311/bin/python -m app.services.commercial_identity --username trial-owner --name '试用负责人' --persona product --space-name '商业工作台试用'
```

3.0.0-rc.11 的迁移头为 `20261227_0055`。如果仍显示历史版本 `20261213_0052`，先确认当前源码分支、虚拟环境及数据库路径。管理员命令交互读取口令并返回空间 ID。在同一终端使用该空间 ID 创建销售、售前、交付和服务成员。每人使用独立账号，可以检验跨人读回和独立复核。

```sh
R5_SPACE_ID='<上一步返回的 space_id>'
.venv311/bin/python -m app.services.commercial_identity --username trial-sales --name '试用销售' --persona sales --space-id "$R5_SPACE_ID"
.venv311/bin/python -m app.services.commercial_identity --username trial-sa --name '试用售前' --persona sa --space-id "$R5_SPACE_ID"
.venv311/bin/python -m app.services.commercial_identity --username trial-delivery --name '试用交付' --persona delivery --space-id "$R5_SPACE_ID"
.venv311/bin/python -m app.services.commercial_identity --username trial-service --name '试用服务' --persona service --space-id "$R5_SPACE_ID"
.venv311/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

在另一终端的仓库根目录运行前端，打开 `http://127.0.0.1:3010/commercial`。

```sh
NEXT_PUBLIC_COMMERCIAL_REDESIGN_SPACES='*' NEXT_PUBLIC_API_BASE_URL=http://127.0.0.1:8000 npm run dev
```

仅在独立试用空间使用 `*`。已有团队把星号替换为获准试用的空间 ID，多个 ID 用逗号分隔。生产构建前也要配置该变量。未配置或在地址后加 `?layout=stable` 时使用原布局。布局开关不改变数据权限。

团队模式由服务端验证身份和空间权限。初次启动是空空间。管理员在“情报雷达 → 来源与健康”登记来源及许可；若试用材料含附件，登记正文和附件的可读范围。可用已获准的手工导入材料建立信号与商机。正式站点的抓取权限、覆盖与运营频率由来源负责人确认。

## 在隔离的旧库副本中开通原资料所有人

全新数据库没有历史报告。要复核迁移，先用已获准的数据库备份恢复出一份独立副本，将该终端的 `DATABASE_URL` 指向副本，执行上面的 Alembic 升级，在副本上准备目标空间并取得它的 `space_id`。SQLite 在线备份应使用 SQLite 的 backup 接口，以包含已提交的 WAL 内容。

管理员通过原库的资料归属及团队记录核对实际所有人的 UUID，然后在副本上为该用户首次开通登录。命令使用新的登录名，保留原用户姓名和既有空间角色。原有成员如需编辑权限，由空间所有人另行授权。

```sh
R5_LEGACY_USER_ID='<已核对的原资料所有人 UUID>'
.venv311/bin/python -m app.services.commercial_identity --existing-user-id "$R5_LEGACY_USER_ID" --username trial-legacy-author --persona sa --space-id "$R5_SPACE_ID" --role editor
```

原所有人登录后授权具体报告，目标空间所有人再预演、提交和复核批次。已绑定账号继续使用现有登录名。重复绑定、用户名冲突或同时要求重置密码会被拒绝。生成六张正式行动卡需使用能通过正式门槛的报告，证据不足时工作台引导补证。[从旧库升级到团队读回的完整用例](../../backend/tests/test_commercial_legacy_enrollment.py)

## 用同一条商机做岗位试用

| 岗位 | 操作 | 由下一位同事检查 |
|---|---|---|
| 资料所有人、空间管理员 | 在旧资料迁移中授权，预演后提交一个批次。 | 另一位已授权成员读回来源版本。撤回批次后重新检查可见性。 |
| 销售 | 从雷达分派信号，在“客户与商机”打开或建立商机。选六卡、安排拜访，记录客户答复、下一步和负责人。 | 售前登录自己的账号，在今日或商机行动中读回同一条任务。 |
| 售前、主管 | 用资料与引用固定已审答案版本；对证据不足之处登记缺口。按需发起会审，主管就具体问题批注。 | 另一位有权同事确认缺口负责人和决定草稿，原计划仍可回查。 |
| 投标协作人 | 从采购类型的信号建立商机，按标包录入条款，分开撰写和复核。导入更正并按用途冻结。 | 检查澄清与投标两类截止、受影响行及未决项。 |
| 交付、服务 | 已赢单商机形成待接收项目。从已审材料或冻结标包接收承诺；用实际数据登记 POC，冻结范围后移交运维包。 | 服务人员认领本人事项。分别打开同一版 Markdown 和 Word，对照内容摘要、排除项、未决项和回退步骤。 |

真实客户验收需要签收单等凭据并由另一位有权人员核验。软件演练保留合成材料标记。真实角色评价可直接填写[岗位试用记录](2.14-岗位验收.md)。

## 从空目录复跑七版浏览器验收

这条路径会新建 SQLite、六个合成岗位账号、一条用于演练授权和撤回的旧 Focus，以及一条仓储知识库商机，适合接手人验证代码或在本机演示。初始化脚本会拒绝已有数据的目录。测试账号信息仅写入该目录的 `synthetic-access.json`，文件权限为 `0600`。

在第一个终端，从仓库根目录运行。记下脚本输出的演练目录，供第三个终端使用。

```sh
R5_BROWSER_DIR="$(mktemp -d)"
backend/.venv311/bin/python scripts/r5_provision_team_browser.py --directory "$R5_BROWSER_DIR"
export DATABASE_URL="sqlite:///$R5_BROWSER_DIR/team.sqlite"
export COMMERCIAL_TEAM_MODE=true
export COMMERCIAL_CORS_ORIGINS=http://127.0.0.1:3067
export WECHAT_AGENT_AUTO_START=false RESEARCH_JOB_WORKER_ENABLED=false PENDING_ITEM_RECOVERY_ENABLED=false
export LANGCHAIN_TRACING_V2=false LANGSMITH_TRACING=false
cd backend
.venv311/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8367
```

第二个终端在仓库根目录启动前端。

```sh
NEXT_PUBLIC_API_BASE_URL=http://127.0.0.1:8367 npm exec -- next dev --hostname 127.0.0.1 --port 3067
```

第三个终端在仓库根目录运行无头浏览器。脚本在 macOS 上默认使用已安装的 Google Chrome，其他安装位置通过 `CHROME_PATH` 指定。运行后可以在本机 `http://127.0.0.1:3067/commercial` 查看写入的模拟拜访、会审、引用、标包和 POC。

```sh
R5_BROWSER_DIR='<第一个终端输出的演练目录>'
COMMERCIAL_E2E_SEED="$R5_BROWSER_DIR/synthetic-access.json" \
COMMERCIAL_E2E_WEB=http://127.0.0.1:3067 COMMERCIAL_E2E_API=http://127.0.0.1:8367 \
R5_BROWSER_RECEIPT="$R5_BROWSER_DIR/browser.json" node scripts/r5_team_browser.mjs
```

回执记录两个账号换班后能读到的内容、本人待办的分派和完成、拜访保存后丢失响应的重试结果，以及七阶段的 390px 日夜检查。浏览器在后台启动并自行登录。

结束演练可分别在启动前后端的终端按 Ctrl+C。原始报告迁移演练另见上方旧库副本步骤。

## 重运行工程验证

在仓库根目录运行。第一条覆盖 lint、前端测试、监测脚本、生产构建、后端用例，并按用户要求筛除微信公众号与桌面采集测试。其余命令分别检查业务导出、执行器协议或临时 PostgreSQL；数据库和凭据均由演练脚本隔离。交付导出复核会从 `PATH` 调用 LibreOffice 的 `soffice` 和 Poppler 的 `pdftotext`，运行前可用 `command -v soffice pdftotext` 检查。

```sh
R5_RESULT_DIR="$(mktemp -d)"
COMMERCIAL_CHECK_OUTPUT="$R5_RESULT_DIR/regression.json" npm run check:commercial
backend/.venv311/bin/python scripts/r5_delivery_replay.py --receipt "$R5_RESULT_DIR/delivery.json"
node scripts/r5_delivery_browser.mjs "$R5_RESULT_DIR/document-browser.json"
backend/.venv311/bin/python scripts/r5_harness_comparison.py --output "$R5_RESULT_DIR/harness.json"
```

全量回归若要运行 PostgreSQL 空库迁移用例，运行第一条命令前将 `COMMERCIAL_TEST_POSTGRES_URL` 指向一套全新的、可丢弃的空测试库。未设置时，pytest 会将这一项标记为跳过。本次[完整回归回执](2.12-2.18-non-wechat.json)包含此用例。

三执行器对照可用 `--candidate-python` 指定单独安装了 `pydantic-ai-slim==1.107.10` 的解释器。它通过离线模型回放固定样本。PostgreSQL 复核可运行 `backend/.venv311/bin/python scripts/r5_pg_team_rehearsal.py --pg-bin /path/to/postgres/bin --receipt "$R5_RESULT_DIR/postgres.json"`。数据库升级、恢复与旧版回查结果已存入[工程记录](development-status.md)。逐项实现与相关测试入口可查[任务表](tasks.json)。

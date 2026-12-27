# Anti-FOMO 版本与升级指南

**3.0.0-rc.1** 是合并后的第一个候选版本。开发从 GitHub `main` 开始，试用直接克隆所在平台的默认分支。历史首访、商机跟进、标包复核、签发、交付和服务功能一起安装。无需先安装经典版，也无需按 V3、V4、V5 逐个切换分支。

[启动团队工作台](docs/r5/team-quickstart.md) · [本次合并核验](docs/releases/3.0.0-rc.1.md) · [业务验收范围](docs/acceptance/README.md) · [重要更新](CHANGELOG.md)

## 从哪里取得代码

| 平台 | 入口 | 用途 |
|---|---|---|
| GitHub | [main](https://github.com/ChrisChen667788/antifomo/tree/main) | 开发、评审、合并和持续集成的主线 |
| ModelScope | [项目默认分支](https://modelscope.cn/models/haozi667788/antifomo) | 同一产品版本。平台使用 `master`，文档链接和两份视频采用该平台路径与 Git LFS |
| 其他只读镜像 | 平台默认分支 | 跟随 GitHub 更新。安装前核对实际提交及版本 |

在团队后端启动后，用以下命令核对一套部署。前端 HTML 里也保留 `anti-fomo-version` 元数据，便于检查浏览器缓存中的旧构建。GitHub 与 ModelScope 的提交号可能不同，平台适配不改变应用代码。

```sh
git rev-parse HEAD
npm run version:check
curl -fsS http://127.0.0.1:8000/healthz
```

## 过去的版本去了哪里

| 旧入口 | 合并前的 GitHub 快照 | 现行处理 |
|---|---|---|
| 经典版 `main` | [2.46.2 · 2d616a1](https://github.com/ChrisChen667788/antifomo/tree/2d616a1224c027c01c6886fcb44ea9cf958a7553) | 保留首访与交付工作流、来源审核和服务重试修复 |
| `commercial-workbench` | [2.304 · e44181e](https://github.com/ChrisChen667788/antifomo/tree/e44181eb18237bc7b569102e346e6c819caf9987) | 保留团队协作、界面优化、图册和历史基准 |
| `preview-v3-v5` | [开发预览 · bebf603](https://github.com/ChrisChen667788/antifomo/tree/bebf60388a1ef990f71b6c533df05f9c52017e6b) | 保留候选功能、隔离演练和未验收项 |
| 两条旧 `codex/*` 功能分支 | [证据控制](https://github.com/ChrisChen667788/antifomo/commit/dc551c827314c57f6dea9f7bf20292692417f341) · [采集证据](https://github.com/ChrisChen667788/antifomo/commit/fd212a302b0a43afeadea67623449bc030c665e5) | 历史已归入主线。采集功能仍然单独配置，未执行微信公众号或桌面采集测试 |

历史链接固定到提交。旧分支名称只作兼容或追溯，不接受独立的功能迭代。[200 条研发记录](docs/next/README.md)继续沿用原编号。旧证据报告中的 2.9.5 标识只对应当时的校验规则。

## 已有数据库怎么升级

1. 选定维护窗口。记录当前提交、前后端版本、数据库迁移版本及文件存储位置。停止采集、定时写入和业务写入，备份数据库与附件。用独立环境验证备份可以恢复。
2. 先在单独目录安装新代码。让 `DATABASE_URL` 指向**可销毁的升级副本**，附件也使用副本。检查环境中未启用外部发送、采集和自动处理。首次试用可直接按团队启动指南建新库。
3. 在后端目录核对当前修订、唯一目标和实际升级结果。经典版常见起点为 `20261118_0048`，工作台为 `20261213_0052`，本候选目标为 `20261227_0055`。以库中记录为准。如有未知修订或多个目标，先停止升级并核查来源。

```sh
cd backend
export WECHAT_AGENT_AUTO_START=false
export PENDING_ITEM_RECOVERY_ENABLED=false RESEARCH_JOB_WORKER_ENABLED=false
: "${DATABASE_URL:?Set DATABASE_URL to an isolated disposable copy}"
.venv311/bin/python -m alembic current
.venv311/bin/python -m alembic heads
.venv311/bin/python -m alembic upgrade head
.venv311/bin/python -m alembic current
```

4. 分别用项目经理和受限成员核对空间数、历史修订、附件读取、标包边界、服务时钟与回款权限。数据库结构升级和[历史引用迁移演练](docs/acceptance/history.md)是两件事。演练开关默认关闭。没有现网数据平移或自动改写旧签发回执。
5. 如检查失败，停止新进程，恢复先前代码、数据库及附件的一致快照。切换后如已产生新业务记录，先保存增量、核对重放方式和负责人，再确定恢复点。降级迁移可能拒绝处理已有数据，不要直接把旧程序指向已升级的库。

## 今后怎样管理版本

- 功能分支从 `main` 分出，评审后回到 `main`。修复只合并一次，其他平台分发同一快照。提交合并与正式发版分开进行。
- `package.json` 给出产品版本。兼容修复增加补丁号，兼容新增增加次版本号，不兼容变更增加主版本号。候选验证继续使用 `-rc.2`、`-rc.3`。合并计划项不会自动产生新发布。
- 更新 npm 版本时同步锁文件、`backend/app/__init__.py`、三份 README、当前状态与更新记录。运行 `npm run version:check`。正式发布时标签使用 `v` 加完整版本。标签与源码不匹配会导致 CI 失败。
- 提交前运行 `npm run security:scan`，按下方命令将本次回执输出到独立目录。CI 还会核验 PostgreSQL、办公文件、Smoke 与 Focus 路径。不要用历史回执替代当次检查。

```sh
mkdir -p output/release
COMMERCIAL_CHECK_GROUPS=4 COMMERCIAL_CHECK_PROVENANCE=1 \
  COMMERCIAL_CHECK_OUTPUT="$PWD/output/release/commercial.json" npm run check:commercial
```

## English

Use the default branch for a new installation. GitHub `main` is the development line. The former branches identify historical snapshots. Check `npm run version:check` and `GET /healthz` against the browser's `anti-fomo-version` metadata. Back up the database and attachments together and test a restore before upgrading a disposable copy. Schema revision `20261227_0055` does not activate the reference rehearsal or establish production readiness. Roll back the application and data together. See the [test record](docs/releases/3.0.0-rc.1.md) for outstanding checks.

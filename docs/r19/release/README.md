# 商业工作台 2.243.2 本地候选验收

[逐版索引](../README.md)从 commercial-workbench 的 b958cb8 继续。25 个业务版本各两项，源码共同验收，未生成 50 个安装包或 50 个标签。保留 LangGraph、本地经验与工作记录服务。前端和后端应使用同一提交。沿用迁移头 20261213_0052 和原 npm 根版本，本轮没有数据库表结构升级。未改动远端分支。

## 验收判定

| 项目 | 本机证据 | 限制 |
| --- | --- | --- |
| [全量回归](verified.json) | 129 个前端文件 461 项、275 个后端文件 1,673 项、两组 Node 4 和 5 项。ESLint、生产构建和各测试共六步退出码为零 | 34 个文件和 2 个 Node 组按策略排除。公众号相关关键字也已过滤。排除项不计通过 |
| 变更稳定性 | 1,725 个回归输入的汇总 SHA-256 在前后相同。新增文件内 78 个后端与 23 个前端用例已包含在总数中 | 运行时采用隔离 SQLite 和临时 PostgreSQL。新增单独脚本与局部测试不重复计入。旧影片输出目录有 5 条 ESLint 警告，既有订阅路由有一条 Ruff B008 提示 |
| 浏览器 | [采购](../radar/radar.json) 7、[销售联访](../sales/report.json) 8、[交付与服务](../service/report.json) 8，共 23 个检查点，包含导航和状态切换。另有[经验页](../search/README.md)的接口结果回放 | 前三组使用真实本地接口和虚构成员，经验页在组件内重放合成接口结果。本批保留 20 张原图。虚构成员不代表用户签收 |
| [安装](install.json) | 在新的空目录用同一包安装后端与前端依赖，版本、锁文件、字体与工具通过预检 | 当前 Mac 的 Python 3.11、Node 22 和本地依赖。非通用双击安装程序 |
| [恢复与回退](recover.json) | 空环境、恢复、回退三条路径各 7 项通过。只读副本阻止写入，损坏文件隔离，过期权限被拒。模拟中断后切回原候选 | 原有业务恢复剧本。未证明所有新增对象在另一台机器上都能迁移。独立操作人和正式发布批准均为否 |
| [成本与隐私](../service/README.md) | 1,000 组日历、7,500 个金额情景独立复算，另有 6 个计划修订的降权核查 | 试算不读取公司日历，金额仅基于输入假设，未核实真实节省或订单增量 |
| [检索](../search/README.md) | 新边界题未见误推，原卡在首轮业务题中有改善 | 两套库共同超过默认检索的准入条件未通过。保留原默认，外部记忆关闭 |
| [公开公告](../radar/next.md) | 两批新增去重共 88 份，累计 391 份。独立后测 40 份，可判 36 份，优先队列有 2 份有效与 1 份误报 | 无法证明次读节省工时。首批 1 份、后测 4 份及上轮复查的 5 份缺件仍待核，旧批其他未判项也不算负例 |

保留[现有测试策略](../../../AGENTS.md)。公众号与桌面代理继续延期，未使用桌面鼠标。两项连续 24 小时检查、真实团队试点、跨机复现、外部记忆独立对照、生产部署和远端同步均未作为通过项。销售联访暂未覆盖工作区按角色导出。后续建议见[调研和优先级](../study/README.md)。

## 复现

从完整源码包根目录使用 Python 3.11、Git、Node 22。安装和启动见[团队指南](../../r5/team-quickstart.md)。完整检验需要本项目的 backend/.venv311、锁定的 npm 依赖与独立空 PostgreSQL 实例。COMMERCIAL_TEST_POSTGRES_URL 指向测试实例，ANTIFOMO_TEST_PG_BIN 指向配套工具目录。不得指向业务数据库。

~~~sh
export WECHAT_AGENT_AUTO_START=false
export COMMERCIAL_CHECK_GROUPS=4 COMMERCIAL_CHECK_PROVENANCE=1
out=$(mktemp -d)
export COMMERCIAL_CHECK_OUTPUT="$out/verified.json"
npm run check:commercial
python3.11 docs/r19/radar/recount.py
python3.11 docs/r19/radar/audit_next.py
node docs/r19/service/check-calendar.mjs
backend/.venv311/bin/python docs/r19/service/check-figures.py
node scripts/r16_pipeline_ui.mjs --joint-discovery
node scripts/r16_pipeline_ui.mjs --outcomes
~~~

[核验脚本](verify.py)使用标准库和 Git 检查编号、文档链接、补丁前后代码摘要、两批公告统计、工时与成本源码、截图尺寸、统一回执和三条恢复路径。[本轮核对结果](evidence.json)还传入了实际候选包路径，核对 1,862 个文件和清单。脚本不运行线上请求，不重做耗时的工程测试。

~~~sh
python3.11 docs/r19/release/verify.py
python3.11 docs/r19/release/verify.py /path/to/Anti-FOMO-commercial-native-2.243.2.zip
~~~

## 候选包

本机候选 SHA-256 为 527aa95dd4167f829515511c1022a4c1987d6e681c722c937b62158701152762。原生候选含运行源码、迁移、选定夹具和测试脚本。完整文档、其他截图与宣传物料请从源码快照读取。两种压缩包均不包含个人配置、工作数据库、原始采集缓存和全量第三方安装依赖。公开回执可以离线重计，按原时间点重分类仍需原始缓存。

按[原生依赖说明](../../r16/handoff.md)准备 WHEELS 和 FONTS。前端安装还需 npm 缓存或网络。下面用于从完整源码单独构建，使用新包自己的摘要。

~~~sh
set -e
out=$(mktemp -d)
zip="$out/workbench.zip"
python3.11 scripts/r15_handoff.py pack "$zip" --version 2.243.2
sha=$(shasum -a 256 "$zip" | cut -d' ' -f1)
python3.11 scripts/r16_native.py recover "$zip" --sha256 "$sha" --wheels "$WHEELS" --fonts "$FONTS" --output "$out/recover.json"
python3.11 scripts/r16_native.py install "$zip" --sha256 "$sha" --wheels "$WHEELS" --fonts "$FONTS" --output "$out/workbench-install.json" --destination "$out/workbench"
~~~

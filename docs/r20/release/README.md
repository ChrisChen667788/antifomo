# 商业工作台 2.246.2 本机工程验收

完整源码、原生候选、离线界面页三件产物分别核对。六项增量由同一棵代码树合并验收。仅供本地工程试用，未对外发布。

最终回归通过。后端 1,684 项，前端 494 项，Node 两组分别 4 项和 5 项。构建成功。1,750 个被测文件的前后摘要一致。按仓库的排除规则，34 个包含相关内容的测试文件和两个 Node 组未运行，详见回执。合成用例、界面检查和时间复算各自统计，不能相加当作独立用户数。

## 可核查的记录

| 项目 | 本轮结果与解释 |
| --- | --- |
| [代码与回归](verified.json) | 按仓库约定运行 check:commercial，含 ESLint、Vitest、两组 Node 检查、Next 生产构建与后端分组测试。通过的数量以[逐项计数](evidence.json)为准。校验[代码路径](code.json)中每个文件的内容，防止把之前的测试结果算给新代码 |
| [界面](../showcase.html) | 新版 4 条隔离流程，21 个检查点，另加 2 张原版对照。点击操作和授权判断使用临时服务与测试账号。移动为 390 像素模拟视口。[离线复核](offline.json)用 1440 × 990 浅色和 390 × 844 深色各打开 23 张图，验证原图解码、切换、放大、关闭、页面宽度及无外部请求 |
| [派单与权限](../organization/README.md) | 双人同时认领返回 200 和 409。100 条队列分别按 10 位和 1 位申请人复测，记录逐页条数、重复、漏项、未授权和读取次数。没有进行生产并发压测 |
| [时间](../global/time.json) | 11 个时区、392 个 UTC 时刻。业务代码与 Python 独立复算 4,312 次。跨年、夏令时和半小时偏移均在范围内 |
| [空目录安装](install.json) | 在本机新的空目录安装，核对锁定依赖和工具。发行候选包含运行源码、迁移、选定夹具和测试。完整说明、图像和宣传物料从源码包读取。原生包需要另外准备依赖、字体、Python 3.11、Node 22 及构建环境 |
| [恢复与回退](recover.json) | 既有空环境、恢复、回退三条业务路径每条 7 步，另检查只读限制、损坏隔离和过期权限。不代表所有新对象的跨机迁移和角色导出已签收 |
| [独立校验](verify.py) | 逐个检查回归条目、输入文件、截图、统计、文档链接和安装回执。传入原生包时再校对摘要、清单版本及清单外各文件与完整源码的一致性 |

## 发现问题后如何处理

1. 第一轮检查后重新复核权限，发现旧的售前人选校验没有考虑所有关联客户资料，且过期记录会占满列表。补上写入前的来源核对和每页 20 条的分页。资料只允许创建者读取时保持原权限。
2. 补齐队列局部切换、商机表单、经典导航离开时的未保存提醒。工作空间被拒绝访问后，先刷新授权再允许切换。
3. 一次浏览器复验中密码显隐首次操作超时。将登录输入与按钮可用性绑定到页面交互就绪，并增加服务端 HTML 到浏览器接管的回归用例。
4. 100 条申请的深页重复读取较多。优化同请求已验证信息的复用，并在返回前复核。后续要在更多申请人和数据源、生产同型数据库上测试游标翻页。
5. 最终版本独立打包并重新执行上述检查。旧宣传片本地生成目录中仍有 5 条 ESLint 警告。既有收件箱组件测试输出 jsx 属性提示。未改动这些历史文件。

## 复现步骤

从完整源码根目录按[团队启动指南](../../r5/team-quickstart.md)安装项目依赖。准备本地 Chrome，独立空 PostgreSQL 测试实例和工具，分别设置 COMMERCIAL_TEST_POSTGRES_URL 及 ANTIFOMO_TEST_PG_BIN。当前测试使用本地 PostgreSQL 16 与临时 SQLite。重跑会生成带本机时间和时长的记录。需要保留原记录时请使用源码副本。

~~~sh
set -e
out=$(mktemp -d)
export WECHAT_AGENT_AUTO_START=false
export COMMERCIAL_CHECK_GROUPS=4 COMMERCIAL_CHECK_PROVENANCE=1
export COMMERCIAL_CHECK_OUTPUT="$out/verified.json"
npm run check:commercial
node scripts/r16_pipeline_ui.mjs --workbench-review
node scripts/r16_pipeline_ui.mjs --joint-discovery --duty
node scripts/r16_pipeline_ui.mjs --joint-discovery --project-nav
node scripts/r16_pipeline_ui.mjs --global-handoff
node docs/r20/global/check-time.mjs | diff - docs/r20/global/time.json
backend/.venv311/bin/python docs/r20/organization/capacity.py --team
backend/.venv311/bin/python docs/r20/organization/capacity.py
python3.11 docs/r20/release/bundle.py
node docs/r20/release/showcase.mjs
python3.11 docs/r20/release/verify.py /path/to/Anti-FOMO-commercial-native-2.246.2.zip
~~~

按[原生依赖说明](../../r16/handoff.md)准备 WHEELS 和 FONTS。前端安装需可用 npm 缓存或网络。需要从源重新打包时使用新产物自己的哈希。

~~~sh
set -e
out=$(mktemp -d)
zip="$out/workbench.zip"
python3.11 scripts/r15_handoff.py pack "$zip" --version 2.246.2
sha=$(shasum -a 256 "$zip" | cut -d' ' -f1)
python3.11 scripts/r16_native.py recover "$zip" --sha256 "$sha" --wheels "$WHEELS" --fonts "$FONTS" --output "$out/recover.json"
python3.11 scripts/r16_native.py install "$zip" --sha256 "$sha" --wheels "$WHEELS" --fonts "$FONTS" --output "$out/workbench-install.json" --destination "$out/workbench"
~~~

## 试用边界

遵循[仓库约定](../../../AGENTS.md)。公众号、微信桌面采集和连续 24 小时稳定性继续延期。没有运行桌面鼠标操作、外部售前通知、付费推理、跨境材料同步、真实人员试用、跨机安装或生产发布。本轮没有改变本地经验库、LangGraph 和可选 MemOS 的默认行为。原先的试点、遗留项和原有材料出处见[上一轮记录](../../r19/release/README.md)。

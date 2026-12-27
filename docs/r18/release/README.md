# 商业工作台 2.218.2 · 本机候选验收说明

本轮范围为 [2.194.1–2.218.2 的 50 个子版本](../README.md)。基于工作台分支 5e2e05b，复用当前项目与工单修订，不需要新增数据库表。部署时前后端使用相同源码。主仓库默认分支和镜像未在本轮变更。包内版本是商业工作台的交接编号，根目录 npm 版本仍沿用原工作区约定。

## 能复验到哪一步

1. **检索效果**　[40 道首测](../search/validation.json)的任务模式在业务题中 22/28 首选正确，6 道留空。旧方式为 19/28。任务模式丢失了第 17 题，未达到切换默认的条件。开发题、首测和 BGE 单例耗时分别见[方法实验](../search/README.md)。没有自动打开增强或外部记忆。
2. **公开商机**　[国内样本](../radar/README.md)累计 303 篇去重正文，公开链接可查。两次新读的有效阳性仅 4 和 1 篇。第二次最初漏掉唯一的阳性，回放修正不能用来外推。104 到 96 人分钟是历史样本按每篇 4 分钟计算的首轮阅读量，读完后读材料总量不变。英国发布接口只做适配。
3. **投标取舍**　[两个合成账号](../presales/report.json)在 60 分钟场景给出可补工作的 15 分条件覆盖，独立复核和异议引用通过。分值只来自示例文件，不能当作投标评分或成交概率。
4. **内部协办与变更**　[两人演练](../service/report.json)核查工单状态和交付依赖。缺当前版通过记录的条目先要求补测。暂停审批失效会使旧协办失效。实机检查包含 1440、390 像素布局。[独立穷举](../service/schedule.json)另测关键路径与机动时间。
5. **安装与恢复**　[空目录安装](install.json)和[恢复演练](recover.json)使用同一份原生候选，SHA-256 为 `7ec6ca82b6b7289172a8ecd9698af175f94ee43d99fb88e654eff723abfbac9e`。在同一台 Mac 的新目录验证空库、恢复后、回退后三条路径。每条依次验证认领、核包、建卡、分人复核、签发 Word/PDF、交付接收和工单首响，均为 7/7。另核对了旧权限失效及故障隔离。没有独立操作员签收。
6. **代码回归**　仅使用商业工作台统一入口，合成账号与临时 SQLite、独立空白 PostgreSQL 实例。第一轮进行中修复了交付与协办问题，因此不以该轮判定最终结果。最终以构建前后摘要一致的回执为准。项目检查之外另行保留检索准入失败的原始结果，不得以自动化全绿替代效果门槛。

## 复现顺序

日常启动见[团队指南](../../r5/team-quickstart.md)。先确保 Node 22、Python 3.11、前端锁文件依赖、后端虚拟环境和独立测试数据库已准备好。不要将测试环境变量指向业务库。完整核查在仓库根目录进行，使用后端虚拟环境和单独的 PostgreSQL 实例，实例与管理工具路径分别通过 COMMERCIAL_TEST_POSTGRES_URL、ANTIFOMO_TEST_PG_BIN 设置。

~~~bash
export WECHAT_AGENT_AUTO_START=false
export COMMERCIAL_CHECK_GROUPS=4 COMMERCIAL_CHECK_PROVENANCE=1
export COMMERCIAL_CHECK_OUTPUT=output/r18/local-check.json
npm run check:commercial
python3.11 docs/r18/radar/recount.py
node docs/r18/service/check-schedule.mjs
node scripts/r16_pipeline_ui.mjs --bid-strategy
node scripts/r16_pipeline_ui.mjs --service-review
~~~

首次使用空目录准备[原生依赖](../../r16/handoff.md)，通过 WHEELS 和 FONTS 指向已校验的 Python 轮子与字体目录。前端安装仍需可用的 npm 缓存或网络。原生候选包含运行源码、数据库迁移、测试和选定夹具，未内嵌整套依赖或宣传资料。复用同一包时比对上文摘要。独立构建请使用自己生成的摘要。

~~~bash
set -e
out=$(mktemp -d)
zip="$out/workbench.zip"
python3.11 scripts/r15_handoff.py pack "$zip" --version 2.218.2
sha=$(shasum -a 256 "$zip" | cut -d' ' -f1)
python3.11 scripts/r16_native.py recover "$zip" --sha256 "$sha" --wheels "$WHEELS" --fonts "$FONTS" --output "$out/recover.json"
python3.11 scripts/r16_native.py install "$zip" --sha256 "$sha" --wheels "$WHEELS" --fonts "$FONTS" --output "$out/install.json" --destination "$out/workbench"
~~~

## 历史遗留项与后续准入

| 事项 | 本轮进度 | 剩余条件 |
|---|---|---|
| 经验召回与拦截 | 单次任务匹配、解释、并排对照已接入，旧题改作开发集 | 下一组独立题先验证交付口语与首访资金问题，原命中零损失、反例零误荐，记录澄清后的处理时间 |
| 软件商机误报与漏报 | 设备、订阅分流，保留未命中查漏和原文 | 按时间再抽未看过的公告，补核附件，分开报首读准确率、漏报率和总阅读工时 |
| 新人标包与竞品配合 | 工时、修订、复核和反证在项目内办理 | 用未知标书观察新人独立完成率、资深同事救场次数和错承诺，不能用模拟得分代替销售收益 |
| 外部组织记忆 | 沿用[既有隔离与核销边界](../../r17/memory/README.md)，不作为启动依赖 | 真实提供者逐 ID 撤权、队列与多库删除、成本及同题对照尚待独立验证 |
| 生产和渠道 | 本机候选与恢复演练，CRM 未外写，未向客户或第三方发送数据 | 微信整块与桌面控制继续跳过，两项 24 小时验证延期。真人试点、跨机器复现、生产部署和本轮远端同步均不计入通过项 |

## 最终回执与自检

[完整回归记录](verified.json)包含 ESLint、Vitest、两组 Node 测试、Next.js 生产构建和后端四组测试。六步退出码均为 0，前端 124 个文件 438 项通过，后端 270 个文件 1,595 项通过，另有 Node 4 + 5 项通过。构建前后 1,678 个输入文件的 SHA-256 汇总一致。回执中的排除文件和组不计入通过。第一轮期间源码变更退出 2，该次记录仅保留在本地构建目录。

ESLint 无错误，6 条警告中 5 条来自工作区旧宣传片输出，另 1 条来自交付差异组件清理时递增请求序号的 React ref 提示。该序号用于忽略失焦后迟到的响应。Git 空白检查另报 9 个 Python 文件末尾有多余空行，保持本轮评测封存与归档字节一致。没有将这些提示计为测试失败或隐去。

[核验脚本](verify.py)检查 50 个子版本顺序、文档本地链接、独立题与封存文件摘要、公告样本重算、三个工作流 21 个页面检查的 PNG 尺寸与滚动宽度、排期源码摘要、测试结果及安装回执。岗位经验另有独立页面截图，未重复计入 21 个检查。传入本轮原始 zip 时，还会核对完整性及全部 1,814 个文件与工作区的字节。[本轮汇总](evidence.json)里的 search_default_switch_passed 为 false 是实验结果。

~~~bash
python3.11 docs/r18/release/verify.py
# 可选，使用本轮原生候选归档逐文件对照
python3.11 docs/r18/release/verify.py output/r18/Anti-FOMO-commercial-native-2.218.2.zip
~~~

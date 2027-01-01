# Anti-FOMO · V21–V24 业务语义专项

**先在隔离工作台试用，保留人工核验。** 最新工作台 `/console` 为 `24.49.0-alpha.5`，业务实现固定在 `86325d6`，基线为 `0246fd5`（V20.13）。沿用工作台第 20 代存储结构和接口开关。公开产品 `/commercial` 仍为 `3.0.0-rc.12`。本次同步候选源码，未切换公共入口或创建正式发布标签。

[机器可读结果](metrics.json) · [全部合成题](questions/) · [上一轮](../event-wave/README.md)

[39 秒实机演示](../media/logic-24/review.mp4) · [20 组宽窄屏对照和 6 张原始操作帧](../media/logic-24/gallery.md) · [独立工作台启动](../structured-wave/README.md#复现)

## 200 项研发目标如何验收

按原有跨系列编号方法，第 801–1000 项各有独立版本号、验收条件和可执行主测试。分四个依赖快照集成，随后追加纠错提交。实际发行状态为一个独立预发布候选。主测试覆盖有明确边界的行为，不能证明可处理任意业务表达。

| 研发目标及逐项索引 | 首次集成 | 做出的改变 |
| --- | --- | --- |
| [V21.0.0–21.49.0](goods.md) | `f95a492` | 分开核对发货、送达、签收与验收。复验只补计首次合格部分。按物料、库位和盘点时点核账。 |
| [V22.0.0–22.49.0](settlement.md) | `57d2aa6` | 分开处理应收变更、入账、预约转账、退款和冲正。按约定服务计算完成量，排除取消、重复和非合同服务。 |
| [V23.0.0–23.49.0](ownership.md) | `5513e2f` | 跟踪事项、岗位、前置条件、撤回与恢复。区分已移交、拟移交及转交被驳回。 |
| [V24.0.0–24.49.0](review.md) | `532e8cc` | 区分报表、术语和业务请求。提供凭证核对、临时复算、交接清单及离线阶段识别评测。 |

## 实际能帮助团队做什么

- 交付核对发货时，合同约定 60 台，物流已接手 56 台，余下 4 台只是打包放在仓库。工作台提示实际低于要求，核对出库和承运交接记录。没有发运凭证时应先补证。
- 销售核对回款时，先后收到 800 元、1,180 元，第一笔被冲回，净到账为 1,180 元。对照生效应收额，不能按全部收齐处理。无法确定冲回哪一笔时追问。
- 服务经理核对全年保养时，10 次上门中 2 次仅做抢修，按保养口径计 8 次。查询重开工单的去重数量时，避免把统计请求推荐为返工任务。
- 售前交接时，先看哪些事项仍需处理、当前由谁牵头、原文在哪一段。勾选表示本次已核对，不能发起改派、关闭工单或替人签批。

这些是合成场景的计算实例。界面只返回核对方向、证据类别与待确认项，复算时由用户在当前页面录入数值并确认单位。手动选择和已审核分类优先。原始题面、客户标识和金额不写入新的凭证摘要。本地复算不能作为银行、物流或客户确认的替代凭据。

## 先看未见题，再看已知问题修复

三批题均由独立出题代理使用合成材料制作。将题目文件摘要与版本记录在本地，测试进程只接收角色和问题。每批首测在查看该批错误前运行。第一批之后的引擎已吸收前一批反馈。所有回放均在最终代码上执行。三批条件不同，不能把分数累加或当作连续趋势。

| 题组与校验 | 基线 | 当时的候选首测 | 最终修订回放 | 首测提交 |
| --- | ---: | ---: | ---: | --- |
| [第一批](seal.sha256) | 96/144 | 99/144 | 144/144 | `532e8cc` |
| [第二批](confirm.sha256) | 44/96 | 45/96 | 95/96 | `03726d3` |
| [第三批](audit.sha256) | 54/96 | 54/96 | 56/96 | `813d141` |

**第三批首测与基线逐题得失相同。** 阶段判断由 31/48 提高到 41/48。阶段正确，并不能保证数量和责任归属正确。明确数量的 32 题中只完整算对 15 题，另有 15 题不必要地追问。16 题缺证场景未强给等于或不等于的结论。32 道交接题严格命中 14 道，其中多意图 8/16。16 道边界题有 1 次误触发。首测后专门处理了 Z025 的待提货误计和 H07 的报表误分。回放还剩 40 道，分布为 16 道明确数量题、2 道缺证题、18 道交接题和 4 道边界题。最终代码尚无第四批未见题成绩。

数量题要求比较结论正确、需要澄清时主动追问，明确题还要求两侧数量和单位完全正确。阶段单独计分。业务事项要求有效标签集合完全相符，单独的岗位名称和证据定位由主测试覆盖。边界题要求没有误触发、未给数量结论且类别正确。第一批的缺证冒进从基线 6/24 一度升至 8/24，出现过 P040、P045、D036 三道回退，已保留原始分数。第二批的两次错误持平已补测，剩余 M13 日常问句未误触发，但被要求补充信息。

## 本地模型的实际贡献

固定本机缓存的 `BAAI/bge-large-zh`，CPU 离线运行。将七类业务阶段识别与数量计算拆开。使用历史 240 题作为训练参考，遮蔽数值，组合完整上下文和核心问句，以类别加权的核岭分类器排序。评测前检查重复编号、相同文字及数字替换近似题。分差低于 0.08 时允许拒答。

| 阶段识别 | 字符基线 | BGE 问句 | 联合排序 |
| --- | ---: | ---: | ---: |
| 历史分组交叉验证 | 137/240 | 155/240 | 238/240 |
| 第一批 | 47/72 | 48/72 | 71/72 |
| 第二批 | 27/48 | 34/48 | 48/48 |
| 第三批 | 28/48 | 35/48 | 48/48 |

P003 上问句模型判断正确，联合排序反而出错。模型属于离线实验，尚未证明接入后能改善数量归属、金额判断和工作效率。默认业务路径未启用自动模型决策。后续应先验证跨句实体指向和计量范围，再在独立项目上测量过度澄清与错误持平的代价。

## 工程回归和业务效果分开看

- 旧版 492 题严格命中 412→463。能完整复算的明确题 123→149（共 168），过度追问 40→17，阶段 208→243（共 252）。交接 140→160（共 160）。本组无新增严格失分和错误持平。
- 旧版 544 题按原判定 542→542。历史 1,540 题为 1,505→1,506。六组各 280 题相对本次基线没有新增回退或错误持平。不同组存在重叠，未合算。过程中旧脚本因代码更新触发快照不一致，旧版并行测试已停止，以下验收以最后冻结版本重新执行的结果为准。
- 销售、交付两岗各 8 个虚构试用者，每岗 64 个任务。其中可以独立处理的任务各 46 个。销售独立完成 37→38、正确处置 55→56。交付独立完成 40→40、正确处置 56→56。两岗脚本错误提交均为零。其余处置包括合理暂缓。脚本调用时长不等于人工耗时。没有真人新人样本，无法确定学习成本或实际 ROI。
- 828 道问题对照工作台 HTTP 和函数调用，路由、数量判断、操作引导、事件全部一致。另检查凭证提示、步骤、交接清单、上下文版本、缓存头及敏感字段。匿名请求 401、外部身份 403。该检查衡量接口一致性。
- 当前引擎 340 项专项测试通过。隔离历史套件 4,820 项通过，核查 891 项研发目标，其中含本轮 200 个主测试。各组有重叠。浏览器实跑 68 个检查点，涵盖 Chromium 1360 像素浅色和 WebKit 320 像素深色、已关联及未关联身份。脚本未检出横向溢出或异常占位符。中间快照曾在 WebKit 登录断言失败，冻结版本完整重跑通过。离线复核页另在 320、390、1360 像素验证筛选、翻页及展开。
- 本轮仅验证隔离工作台和相关工程链路。未运行公开版全栈回归、公众号采集、实体设备或真实外部系统。没有生产 CRM 或财务写入，也没有外发客户数据。PPT 模块未改。

## 复核成本 · 离线检索性能

基线 `0246fd5` 与候选快照 `aaac336` 在同一台 Apple M1 Max 上，用 CPython 3.11.2 调用空项目的 `enterprise_finder.search`。每版用全部 828 题预热一次，再按 AB、BA、BA、AB 顺序交替运行四轮。每轮打乱题序，同轮两版使用完全相同的顺序。每版 3,312 次调用，单进程串行，未绑核，未裁剪异常值。各版结果摘要在自身四轮中稳定。该测量不包括启动、HTTP、数据库、浏览器、外部模型或人工耗时。

| 指标 | V20.13 | V24 α5 | 相对变化 |
| --- | ---: | ---: | ---: |
| 中位数 | 6.44 ms | 9.37 ms | +45.49% |
| 第 95 百分位 | 28.59 ms | 43.75 ms | +53.03% |

四轮的中位数和 P95 均上升，轮间存在系统负载波动。下一步应定位较慢的分句与跨句校验，在固定问句和相同条件下再次比较。不能从这里推算线上吞吐、团队节省工时或生产承诺。

[结构化回执](finder24.json) · [未裁剪原始纳秒样本](timings.json) · [复测脚本](../../scripts/benchmark_finder24.py)

回执中的 samples_sha256 以 Python 的 `json.dumps(samples, sort_keys=True, ensure_ascii=False).encode()` 结果计算。下列命令需要包含上述两个 Git 对象的 GitHub 完整历史。若使用单独打包的源代码或仅保留快照的镜像，请先从 GitHub 获取历史版本。

```bash
OUT=$(mktemp -d)
backend/.venv311/bin/python -I -B scripts/benchmark_finder24.py --out "$OUT/finder24.json" --samples "$OUT/timings.json"
```

## 如何复核

在含上述 Git 对象的本地仓库根目录运行。历史比较需要基线的完整目录。增量包的 Git bundle 包含基线之后的本轮提交，应用前需已有基线对象。使用项目的 Python 3.11 测试环境。浏览器还需已装 Chromium、WebKit 的 Playwright。离线模型对照额外需要已有的权重缓存、NumPy、PyTorch、Transformers 与 threadpoolctl。

```bash
set -e
B="$PWD/backend/.venv311/bin/python"
N=scripts/next_wave
OUT=$(mktemp -d)
for revision in 0246fd5 889af2c 532e8cc 03726d3 813d141; do
  mkdir "$OUT/$revision"
  git archive "$revision" "$N" | tar -xf - -C "$OUT/$revision"
done
export PYTHONPATH="$PWD/backend:$PWD/backend/tests:$PWD/scripts:$PWD/$N:$PWD"
export AF_ENTERPRISE_TEST=1 AF_TEST_CLONE_SCHEMA=1 DATABASE_URL=sqlite://
export WECHAT_AGENT_AUTO_START=false WECHAT_URL_SEARCH_ENABLED=false
export PENDING_ITEM_RECOVERY_ENABLED=false RESEARCH_JOB_WORKER_ENABLED=false
export COMMERCIAL_TEAM_MODE=false LLM_PROVIDER=mock STRATEGY_LLM_PROVIDER=mock
export HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 LANGSMITH_TRACING=false LANGCHAIN_TRACING_V2=false
unset AF_FINDER_BGE_DIR AF_ORDER_ENABLED
BASE="$OUT/0246fd5/$N"
for lock in seal confirm audit; do
  (cd docs/logic-wave/questions && shasum -a 256 -c "../$lock.sha256")
done
for pair in 532e8cc: 03726d3:--confirm 813d141:--audit; do
  ref=${pair%:*}
  "$B" "$N/enterprise_logic_trial.py" --baseline "$BASE" --candidate "$OUT/$ref/$N" ${pair#*:} --out "$OUT/first-$ref.json"
  "$B" "$N/enterprise_logic_trial.py" --baseline "$BASE" ${pair#*:} --out "$OUT/replay-$ref.json"
done
"$B" "$N/enterprise_logic_integration.py" --http --out "$OUT/http.json"
"$B" "$N/enterprise_logic_integration.py" --roles-against "$BASE" --out "$OUT/tasks.json"
AF_BASE_PYTHONPATH="$OUT/889af2c/$N" "$B" scripts/check_history.py --jobs 4 --output "$OUT/history"
```

可选对照与浏览器验收单独运行。沿用第 20 代工作台入口。测试服务只在本地回环地址生成临时项目。

```bash
"$B" "$N/enterprise_stage24.py" --out "$OUT/cross.json"
for cohort in new final audit; do
  "$B" "$N/enterprise_stage24.py" --external "docs/logic-wave/questions/$cohort-num.json" --out "$OUT/$cohort-model.json"
done
for linked in 1 0; do
  AF_BROWSER_GENERATION=20 AF_BROWSER_LINKED="$linked" node "$N/enterprise_semantic_browser.mjs" "$OUT/ui-$linked"
done
```

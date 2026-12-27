# 2.194.1–2.198.2 · 岗位经验怎么查、何时不能用

**结论**　默认仍用本地检索。新加的「按任务找方法」在 40 道独立合成题中，28 道方法题首选正确从 19 增至 22，首选错误从 4 降到 0，12 道应留空的问题误推从 2 降到 0。它也漏掉了原来正确的 1 道销售首访题，未满足预先写下的零损失条件。保留单次试用，未启用自动路由。两条路径都可以在不安装 MemOS、不下载模型的环境中运行。

## 给一线同事

1. 在工作台进入岗位经验，找到「查找当前可用经验」。直接按回车或「检索当前有权使用的经验」沿用原有检索。提问前，可展开「按岗位选择示例问法」，按销售、售前、交付或服务选择一条，仅填入输入框。把场景改成实际工作，去掉客户名、联系方式和真实金额。
2. 例如交付新人要问「验收样本换过了，如何核对复测环境？」。点「按任务找方法」只查当前权限下已审核的本地团队方法。即使之前勾了提供者，本次也不会调用外部服务，下次回到普通检索。若显示需要补充条件，请补上业务对象和要做的动作。遇到本单事实、原件、报价、授权或具体时间核验，依项目档案处理。
3. 两条方法都适用时，先看适用条件、何时暂停及交接物。每条结果附匹配依据、版本、来源数和采用前自查。勾选只在本次阅读保留，不能代替审批、采纳或客户确认。缺少结构化字段时不推断暂停条件。
4. 只有项目内提供「用本机向量复核」。这一步可能较慢，需本机已配置离线模型。超时、未安装、证据不足或返回无关候选时保留任务顺序。换问题或切回主按钮即可退出。

![隔离项目接口返回的两条复测方法，通过实际组件对照适用条件和交接物](method.png)

组件特写使用两条合成的已审方法。无头浏览器验证了 1180 与 390 像素下的展开、勾选、切换岗位、清除旧结果和改写问题。截图展示工作台中的组件，未模拟真人验收。

## 为什么这样改

[R17 的同题回放](../../r17/memory/README.md)曾发现，普通混合通过同一前置规则后，方法题能比本地多命中 10 道，但给 5 道应当留空的问题附了候选。直接扩大召回会把看似相关的经验误当成本单依据。以下资料用于设计取舍，未将第三方产品的效果视为本项目实测。

- [Glean 的内容验证](https://docs.glean.com/get-started/golive/populate-content)与 [SharePoint 搜索可见性](https://learn.microsoft.com/en-us/sharepoint/make-site-content-searchable)提示要分别判断知识状态、来源可见性和访问权。这里仅重排当前可读、已审、本地、团队范围的方法，并在返回前再查权限与版本。
- [Haystack DocumentJoiner](https://docs.haystack.deepset.ai/docs/documentjoiner)展示了多路检索与结果合并的分工。这里先要求问题和方法都能辨认出业务对象与动作，再取交集，向量通道不能引入新方法。
- [Azure AI Search 的 RRF](https://learn.microsoft.com/en-us/azure/search/hybrid-search-ranking)基于名次融合。[Qdrant 的检索阈值](https://qdrant.tech/documentation/search/)展示了如何排除低分候选。这里沿用本机工作进程的阈值和间距，仅给通过阈值的向量首选一票。两条通路的分数都不表示答案正确的概率。

## 十个可验收子版本

每项均有独立回归。下表中的函数名对应[后端测试](../../../backend/tests/test_r18_search.py)或[界面测试](../../../src/components/commercial/r18-memory.test.tsx)。入口均在岗位经验的检索区，接口为 `POST /api/commercial/spaces/{space_id}/memories/recall`，项目内附 `?project_id={project_id}`。

| 版本 | 入口与交付内容 | 对应代码 | 单项验收和限制 |
| --- | --- | --- | --- |
| 2.194.1 | 岗位经验的三种模式。逐分句检查索要原件、报价、隐私或密钥的动作，先问方法又索取资料也转项目档案 | [disclose](../../../backend/app/services/commercial_experience_boundary.py) 与 [current_plan](../../../backend/app/services/commercial_experience_terms.py) | originals 5 项。保留核验步骤的正常问法。规则不能覆盖所有自然语言 |
| 2.194.2 | 提问分流。行政事务转内部服务台，含设备词的招采仍可查。任务不清时先补对象和动作 | [outside](../../../backend/app/services/commercial_experience_boundary.py) 与 [recall](../../../backend/app/services/commercial_memory.py) | office 4 项。默认模式仍有两道新行政反例误荐，见下文 |
| 2.195.1 | 按任务找方法。销售归属、预算、授权、偏离、交付范围、复测、计时与回退等 12 类组合规则。查找不依赖卡号、题号和行业客户名 | [TOPICS 与 profile](../../../backend/app/services/commercial_experience_match.py) | topics 9 项。两个独立信号才进入任务检索，单词不强猜，独立题只覆盖其中 8 类 |
| 2.195.2 | 结果排序。分辨适用情形与正向步骤，排除暂停、反例、交接物作为正向证据。无结构卡只从正文取证 | [support 与 recommend](../../../backend/app/services/commercial_experience_match.py) | positive_sections 2 项。否定短句仅覆盖明确前缀，仍需阅读原文 |
| 2.196.1 | 单次选择任务模式。只收窄已有权限，拒绝与提供者、旧补查、澄清回答同时使用。阶段加问题超长时前端提示精简 | [请求约束](../../../backend/app/schemas/commercial_memory.py)、[API 类型](../../../src/lib/api/commercial-memory.ts)、[主面板](../../../src/components/commercial/memory-panel.tsx) | local_choice 1 项，含回到默认与错误组合 422。无全局启用开关 |
| 2.196.2 | 项目内手动向量复核。只让本机模型在前三个已核实候选的首位同主题子集中投票，无法补入外来卡 | [recall](../../../backend/app/services/commercial_memory.py) 与 [combine](../../../backend/app/services/commercial_experience_match.py) | hybrid 2 项，含超时、未安装、候选不符、第二名翻转、第三名不能直升首位。另有本机实测 |
| 2.197.1 | 每条返回展示任务、匹配位置、最多 3 个共同词和来源数。不给旧响应编造解释 | [MatchReview](../../../src/components/commercial/r18-memory.tsx) | 2 项，含旧服务兼容与自查计数。词语相同不代表已被授权 |
| 2.197.2 | 4 岗 8 个可改写问题，按岗位选择只填入，不自动提交。切换任务清除旧结果和提供者选择 | [MethodTools](../../../src/components/commercial/r18-memory.tsx) 与 [主面板](../../../src/components/commercial/memory-panel.tsx) | 2 项。岗位选择不会更改身份、权限或正式任务归属 |
| 2.198.1 | 请求完成前再次核验权限、来源、审批与版本。结果已过期则整批撤回，要求刷新 | [recall](../../../backend/app/services/commercial_memory.py) | access 2 项，含复核中撤权、跨空间 403、敏感与不明任务不读候选。仍受原界面显示时限约束 |
| 2.198.2 | 两条结构化结果并排比较适用性、暂停条件和交接物，窄屏上下排列。独立题一次评测，防止只报提升题 | [MethodComparison](../../../src/components/commercial/r18-memory.tsx)、[样式](../../../src/components/commercial/r18-memory.module.css)、[隔离评测](../../../scripts/r18_search.py) | 对照 1 项，缺字段、过期或主检索不展示。独立评测未过零损失门槛 |

## 接口与实际边界

`method_mode` 缺省为 `baseline`，沿用原本地排序和原有授权链，新增全量问题的资料索取与行政判别。`task` 和 `hybrid` 均要求 `use_providers=false`。任务模式仅在授权范围内放宽首轮字面过滤，不对其他项目搜索。先通过正式审核、来源、权限和停止条件，再检查方法主题。重排后对要显示的版本和摘要再核一次。已失效候选不回传来源或索引标记。

手动复核复用[现有本地 BGE 工作进程](../../../backend/app/services/commercial_skill_search.py)，只向其传递本项目可用的结构化方法。沿用余弦阈值 0.62、前两名间距 0.055 和 15 秒超时。任务名次得分 `1/(60+名次)`，向量首选额外加 `0.025/61`。单次投票可在前两名间调整，不足以将第三名直接推到首位。旧的普通补查入口仍按旧契约工作。

[本机接口探针](probe.json)对同一交付复测问题使用两条结构化项目方法。默认耗时 21.9 毫秒，任务模式 21.0 毫秒，离线模型复核 8765.3 毫秒，模型返回 matched，顺序不变。该单次冷启动只说明链路可用，无证据支持启用自动补查。大库任务模式需检查更多授权记录，未验证万卡下的任务模式端到端时延。


## 回放结果及未解决项

[R17 原题](../../r17/memory/questions.tsv)已用于开发。独立的 [R18 留出题](holdout.tsv)由未参与检索实现的另一位代理预先冻结，题面 SHA-256 为 `f11c3b6ef94510a4d4f8d55c943135f2d365839c4d79215aeef2c2c4fd7304d2`。先固定[代码、脚本、题集摘要和判定条件](seal.json)，再读取题面并跑一次。没有根据留出结果调参。后续复跑只能算回归。

两组均通过实际登录接口创建一个合成项目、八条 R15 通用方法正文和对应的合成来源，审核后由同一有权用户逐题搜索。四岗是问题分类，未模拟四人的权限差异。每道只取第一次推荐的首位，不把追问后猜对算成正确。正题缺少候选一律算留空，即使是主动要求核验原件。反例有任意候选就算误荐。两组使用普通正文卡，没有结构字段，故均仅比较默认与任务模式，不将向量实验混入。

| 题集和模式 | 正题首选正确 | 正题选错 | 正题留空 | 反例误荐 | 接口中位耗时 |
| --- | ---: | ---: | ---: | ---: | ---: |
| [开发集](development.json) 默认 | 33/56 | 7 | 16 | 0/16 | 23.7 ms |
| 开发集按任务 | 47/56 | 1 | 8 | 0/16 | 26.9 ms |
| [独立题](validation.json) 默认 | 19/28 | 4 | 5 | 2/12 | 14.0 ms |
| 独立题按任务 | 22/28 | 0 | 6 | 0/12 | 18.1 ms |

独立正题首选正确率从 67.9% 升至 78.6%，留空率也从 17.9% 升至 21.4%。本地进程内 ASGI 请求时间含权限核验，未计用户等待、网络或人工核查成本，不能外推到真实团队的处理时长。

| 岗位 | 开发集首选正确，默认 → 按任务 | 独立题首选正确，默认 → 按任务 | 独立题按任务的留空位置 |
| --- | --- | --- | --- |
| 销售 | 10 → 13 / 14 | 4 → 5 / 7 | 17、32 |
| 售前 | 7 → 11 / 14 | 5 → 6 / 7 | 28 |
| 交付 | 10 → 12 / 14 | 4 → 4 / 7 | 13、26、38 |
| 服务 | 6 → 11 / 14 | 6 → 7 / 7 | 无 |

- **独立题变化**　默认在第 16、20、28、31 题选错，在第 13、26、27、32、38 题留空。第 24、33 题是行政活动，却返回了售前和服务卡。任务模式补回第 16、20、27、31 题。第 28 题从错误推荐转为澄清，第 17 题从正确推荐转为澄清，导致零损失条件失败。两道行政反例都已留空。
- **独立题剩余困难**　第 13、26、32、38 题分别涉及未签承诺、单位可比性、采购意向和样本替换，两种方式均转依据核验。第 17、28 题分别涉及首访资金关系和技术符合性，任务模式要求补充条件。后续应单独测试“向用户追问一个条件后能否给出步骤”，同时保持首轮指标独立。
- **开发集剩余困难**　默认首选错误位置为第 2、18、21、26、31、50、55 题。任务模式仍错第 26 题，技术偏离与授权证明混淆。第 9、19、23、36、41、46、51、53 题均转依据核验，没有当作成功。逐题答案在回执中保留了选择、路径与期望类型。
- **历史回归**　[对照摘要](replay.json)覆盖 16、100、1000、10000 张卡的旧本地规则回放。A、B、C、E、F 与上轮逐项一致，D 的 ai-2-4 从澄清改为不匹配，仍然在候选读取前停止。四种规模的 D、E、F 风险题均未返回候选。旧接口 G–J、K、L、M 分别为 248/248、64/64、8/8、64/64，与原回执逐题一致。历史回归验证默认模式，没有用来证明新模式的泛化能力。

### 后续准入

本轮封定的必要条件是任务模式首选正确数高于默认、不能丢失默认已正确的题、不能产生新的错误首选、反例误荐为零。此次整体不通过。建议下一轮先处理交付与售前如何核验条件，再评估是否值得切换默认。

1. 用新的独立题和来源已审核的不同卡库重试，分开统计短口语、跨岗位、多意图、原件及无对应任务。保留本轮 40 题作公开回归。不要把这 40 题改写成规则。
2. 零损失和零误荐门槛不变。额外记录每岗正确数、澄清后的第二轮有效率、完成前人工核验分钟数、撤权前后来源是否可见。区分实际记录和模拟假设。
3. 用两条以上同主题、不同暂停条件的方法做有模型和无模型的配对测试，并对 1000 和 10000 张卡的端到端权限扫描、首屏 P95、冷启动成本单独评估。若向量复核没有额外收益，仅保留手动或关闭。生产切换需另行决定。

## 工程复现

`docs/r18/search` 下文件均为开发和验收资料，**应用运行与离线部署不依赖此目录**。源码包若要复评，应保留 `holdout.tsv`、`seal.json`、R15 的 `memos/cycle.json`、R17 的 `memory/questions.tsv`、相关脚本和测试夹具。只在专用测试环境运行。以下命令在 Bash 或 Zsh 中从仓库根目录开始，使用已安装项目依赖的 Python 和 Node，回执写入新的临时目录，不覆盖历史资料。

```sh
set -eu
export RUN="$(mktemp -d)" ROOT="$PWD"
cd backend
export PYTHONPATH=.:tests:../scripts DATABASE_URL="sqlite:///$RUN/base.sqlite"
export LANGSMITH_TRACING=false PENDING_ITEM_RECOVERY_ENABLED=false RESEARCH_JOB_WORKER_ENABLED=false
python ../scripts/r18_search.py development "$RUN/development.json"
python ../scripts/r18_search.py holdout "$RUN/validation.json"

python -m pytest -q tests/test_r18_search.py tests/test_r17_experience_tasks.py \
  tests/test_commercial_r16_local_language.py tests/test_commercial_r16_authority.py \
  tests/test_commercial_r16_experience.py tests/test_commercial_r15_search.py \
  tests/test_commercial_r16_candidates.py tests/test_commercial_r16_retrieval.py \
  tests/test_commercial_memory*.py tests/test_commercial_r15_memory.py \
  -k 'not wechat and not weixin'

python ../scripts/r16_local_regression.py "$RUN/regression.json"
for key in g-to-j k l m; do
  R16_QUESTIONS="$ROOT/docs/r16/2.163.3-search/cases/$key.json" \
  R16_RESULTS="$RUN/$key.json" python -m pytest -q ../scripts/r16_recall_check.py
done
python ../scripts/r18_search_replay.py "$RUN" "$RUN/replay.json"

# 可选。有本地模型时预先设置 COMMERCIAL_LOCAL_BGE_DIR，未设置则只验证回退。
R18_PROBE="$RUN" python -m pytest -q ../scripts/r18_search_api.py
cd "$ROOT"
npx vitest run src/components/commercial/{r18-memory,intelligence-business,method-copies,skill-activity,skill-field}.test.tsx
# 默认使用 macOS 的 Google Chrome，也可通过 CHROME_PATH 指定本地 Chromium。
node scripts/r18_search_ui.mjs "$RUN"
```

本轮后端上述关联回归 252 项、前端 5 个文件 46 项通过。另行运行了[离线模型探针](../../../scripts/r18_search_api.py)、[无头组件演练](../../../scripts/r18_search_ui.mjs)和[历史对照](../../../scripts/r18_search_replay.py)。独立评测由 [validation.json](validation.json) 的 `summary.passed` 表示，成功生成文件不代表达标。脚本核查封定文件摘要，后续代码变化应建立新轮次，不要重写本轮摘要。

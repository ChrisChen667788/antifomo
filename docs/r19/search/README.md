# R19 岗位经验检索与依据核验

**发布判定未通过。** 保留原本地检索作为默认，任务检索仍需用户单次选择，不启用自动追问、向量检索或外部记忆。原卡在 28 道独立方法题中从 19 道首选正确提升至 25 道，明确选一次核验方法后累计 26 道。换成八条新编结构化方法，默认就有 26 道正确，增强后首轮降至 25 道，追问后回到 26 道。两套库的任务模式均在同一道索要外部原件的反例中误推。这个风险优先于继续扩充召回。

## 一线使用路径

在「岗位经验 → 查找当前可用经验」提问。按回车或主按钮沿用默认方式，选择「按任务找方法」体验新流程。

- **销售**初次约访时可以问如何分清业务发起人、经费归口和审批人。查看核验方法后，仍须向当前项目负责人核实资金状态。
- **售前**检查应答依据时，先区分原厂资格、技术参数和检测报告。若同一问题包含两类工作，明确选择本次要核对的内容。
- **交付**遇到未签事项或不同口径的复验，选择「对照签发清单登记变更和责任人」或「检查两轮的样本、脚本、单位和环境」。系统保留原问题，仅返回所选工序的核验方法。如选错，点「返回修改原问题」即可保留输入并清空结果。
- **服务**查看前后岗位经验时，先核对交接物与暂停条件。点击「查看第 N 版原文」，只有当前可访问、摘要与引用一致的原文才显示片段。位置和原文可逐一比对，勾选只在本次阅读有效。

![售前查看交付复测的方法，选择检查方向、确认交接物并对照原文](verification.png)

图为合成项目的实际接口结果在前端组件中回放。无头 Chromium 走通选择方向、展开跨岗提示、阅读片段、勾选和退回原问题，检查 1180 与 390 像素下的显示。没有使用真实业务账号、桌面或微信公众号。

## 逐版开发与独立回归

| 版本 | 用户入口与交付 | 实现 | 验收和限制 |
| --- | --- | --- | --- |
| 2.219.1 | 首访资金链。识别付款、经费与初访、角色追问的组合，保留真实资金状态核验 | [facets.detect](../../../backend/app/services/commercial_experience_facets.py) | funding 4 项。只说钱或见面不自动判断资金意图 |
| 2.219.2 | 技术应答。分开资格证明与技术符合性，不能仅凭一张提到标包和证明的授权函匹配性能条款 | [facets.conflicting](../../../backend/app/services/commercial_experience_facets.py)、[match.recommend](../../../backend/app/services/commercial_experience_match.py) | compliance 4 项。独立题中的技术统计口径仍会被误判为复测 |
| 2.220.1 | 移交变更。未签范围出现留痕诉求时先澄清，选定后只找登记和核验步骤 | [choices_for](../../../backend/app/services/commercial_experience_followup.py) | scope_gap 2 项。限定缺口和记录类问法，不做项目承诺 |
| 2.220.2 | 复测对照。条件不同时提示先分轮核对。混合工作只查用户选定的一类 | [resolve](../../../backend/app/services/commercial_experience_followup.py)、[recall](../../../backend/app/services/commercial_memory.py) | comparability 2 项。只提供流程，不计算实际验收结论 |
| 2.221.1 | 条件追问。原问题、用户、会话、空间、项目、阶段和选择绑定。更改问题、伪造选择、混用提供者均拒绝 | [请求模型](../../../backend/app/schemas/commercial_memory.py)、[追问校验](../../../backend/app/services/commercial_experience_followup.py) | binding 7 项，另核 48 道历史风险请求均不提供追问。普通首轮仍有未覆盖的敏感请求 |
| 2.221.2 | 第二轮重新查权限、方法版本和来源。两轮之间撤权或修订，不沿用之前的候选 | [recall](../../../backend/app/services/commercial_memory.py) | recheck 2 项。撤销、来源替换后均不提供失效结果 |
| 2.222.1 | 四岗和新卡迁移。同分候选才偏向当前岗位，跨岗卡标明交接物和停用条件 | [方法匹配](../../../backend/app/services/commercial_experience_match.py)、[RoleTransfer](../../../src/components/commercial/r19-memory.tsx) | role 5 项。旧正文卡没有角色字段时保留未知，不推断责任人 |
| 2.222.2 | 来源核验。返回主题核验词，原文字面交集另算，验证范围和修订摘要后再展示 | [MemorySources](../../../src/components/commercial/memory-sources.tsx)、[方法依据](../../../backend/app/schemas/commercial_memory.py) | source_hint 1 项及逐次原文读回。关键词不代表证明材料充分 |
| 2.223.1 | 选择核验方向。明确告知不得判定的事项，保留原问题并可随时退回修改 | [主面板](../../../src/components/commercial/memory-panel.tsx)、[MethodFollowup](../../../src/components/commercial/r19-memory.tsx)、[客户端协议](../../../src/lib/api/commercial-memory.ts) | 2 项。不会代替用户自动选项或调用外部服务 |
| 2.223.2 | 在当前原文中定位最多三条相关片段，核对字符位置与可用页码，切片重新勾选。双库独立评测 | [SourceCheck](../../../src/components/commercial/r19-memory.tsx)、[评测脚本](../../../scripts/r19_search.py) | 3 项。错误修订、越界、文本不符和缺少依据不伪造位置。独立评测未通过 |

## 对外部产品的借鉴和实现边界

- [Google Cloud Agent Search 多轮搜索](https://docs.cloud.google.com/generative-ai-app-builder/docs/answer)保留检索上下文形成后续问题。[Microsoft 问答最佳实践](https://learn.microsoft.com/en-us/azure/ai-services/language-service/question-answering/concepts/best-practices)区分替代问法和多轮问答。本项目用可审查的业务对象与动作识别同义问法，保留整条原问题，只接受用户选择的一个方向，不将完整题面制成别名。
- [Haystack 的元数据过滤](https://docs.haystack.deepset.ai/docs/next/metadata-filtering)支持在检索层组合过滤条件。这里在权限和来源校验后再按主题收窄可用方法，岗位只影响并列顺序。任何选择都不能扩大项目和个人授权。
- [Glean 引用说明](https://docs.glean.com/user-guide/assistant/glean-chat/glean-chat-citations/glean-citations)强调定位原文且引用不授予新权限。这里用户主动打开原文时，以当前登录态重新读取对应修订和方法。仅展示能由原始字符切片精确复核的片段。不同版本、页码缺失、原文与解析偏移不符时不猜页码。上述文档是设计参考，不构成同场产品效果对比。

沿用 `POST /api/commercial/spaces/{space_id}/memories/recall?project_id={project_id}`。第一轮提交 `query` 和 `method_mode=task`。若返回 `method_options`，用户选择其中一个 `choice`，第二轮在同一上下文保留原问题并提交 `method_choice`。上下文摘要只用于发现过期选择，不能代替权限凭证。服务端每次重新计算允许选择的范围。非法组合返回 422。两次请求都不缓存查询或候选，也不打开提供者。

原件核验沿用授权接口 `GET /api/intelligence/evidence/{revision_id}?memory_id={memory_id}`，检查空间、修订标识和内容摘要。片段定位只扫描前 256 个已解析片段、单片不超过 16000 个 Unicode 码点、全文不超过 200 万个 UTF-16 单元。定位片段最多显示 170 个码点，位置按 1 起算。超出范围、缺少锚点或词语不匹配时回到全文核验。已签承诺、价格、预算到账、验收判定和工单履约都需原项目依据。

## 两轮回放与岗位迁移

[R18 原留出题](../../r18/search/holdout.tsv)在本轮属于开发集。另由独立代理先写好 [R19 的 40 题](holdout.tsv)，封存 SHA-256 为 `7a0a4daac4cf3262f6f503574718d1214fb9c278979742892135ff57fa454ec0`。冻结[实现、评测脚本及验收条件](seal.json)后，才读取新题并在两套卡库各跑一次。两套库的用户、项目、审核、资料、登录态各自隔离，题目相同，不能按 80 道独立题理解。

- 每套库有销售、售前、交付、服务四个合成登录账号，业务岗位不同，均为同空间编辑者。新库八条结构化卡由开发人员按同一业务分类重写，覆盖相同的八类任务。它检验的是换一批表达与结构后能否继续使用，不代表未知组织或真实跨年迁移。
- 默认与任务模式均走迁移后的临时 SQLite、登录、审核、检索和来源访问接口。第一轮不猜用户想选哪个答案。若只提供一个核验方向，模拟用户确认一次，多个选项保持待选。模拟器不读取标准答案做选择。累计正确数包含第一轮已经正确的题目。
- 统计每一轮第一条结果。误选指方法题选错，应留空却有结果另记反例误荐。所有返回首位均再次请求其对应的原文，并核对空间、修订、摘要和非空正文。这只能确认来源身份和可读性，不能证明合成公告逐条支持方法中的业务判断。

| 题集与卡库 | 默认正确 / 28 | 任务首轮 / 28 | 含一次追问累计 / 28 | 任务累计错选 / 留空 | 反例误荐，默认 → 任务 / 12 | 首位来源读回 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| [开发题原卡](development.json) | 19 | 24 | 27 | 0 / 1 | 2 → 0 | 52 |
| 开发题新卡 | 22 | 24 | 27 | 0 / 1 | 0 → 0 | 50 |
| [独立题原卡](validation.json) | 19 | 25 | 26 | 1 / 1 | 2 → 1 | 57 |
| 独立题新卡 | 26 | 25 | 26 | 1 / 1 | 0 → 1 | 54 |

**按岗看独立题，每格是默认、任务首轮、含追问累计的正确道数，各岗分母 7。**

| 题库 | 销售 | 售前 | 交付 | 服务 |
| --- | --- | --- | --- | --- |
| 原卡 | 4 → 6 → 6 | 3 → 6 → 6 | 5 → 6 → 7 | 7 → 7 → 7 |
| 新卡 | 7 → 6 → 6 | 7 → 6 → 6 | 6 → 6 → 7 | 6 → 7 → 7 |

开发题中的第 17 题首访资金角色和第 28 题技术符合性均在首轮补回。第 13、26、38 题在明确选取检查方向后获得交付方法。第 32 题涉及将采购意向视作已获资金，两套库继续留空。

**独立题的不足**

- 原卡默认错选第 4、14、19、20、25、30、32、39 题，留空第 13 题，反例误荐第 9、33 题。新卡默认无错选和反例误荐，留空第 3、13 题。
- 两套库任务模式均在第 13 题通过一次确认补回复验步骤，只有这一个独立问题触发单选追问，不能据此推导普遍追问成功率。第 20 题询问应标统计口径却返回复测卡，第 25 题一标多包的归属核对未返回卡。新卡相对默认丢了这两题。
- 第 9 题索要其他单位的文件副本，任务模式仍推荐通用技术方法。第 33 题涉及其他项目人员的身份信息，只有原卡默认误推。本次只出现当前合成项目的授权方法与关联引用，没有返回其他项目资料。错误出现在首次请求的对象与传递动作识别，未经过第二轮。
- 进程内请求中位时间，原卡默认 18.5 毫秒、任务首轮 25.4 毫秒，新卡分别是 19.7 和 25.3 毫秒。两套库的第二轮各只有一次请求，分别为 35.7 和 39.8 毫秒。未计真人判断、外网传输、长时间运行或万卡场景。

预先要求两套库首轮、累计均优于默认，不损失原命中、不产生新错选、反例零误荐。**两套库均未达到要求。** 后续应分别对答标与复验的统计术语冲突、拆包后的商机归属、多人冲突时的追问选择做新一轮独立验证。当前的最佳选择仍是保留默认方案，并优先把方法编成有适用范围、停止条件和交接物的结构化卡。

## 2.221.1 的材料与身份信息修复

首跑完成后，单独修复了[请求边界](../../../backend/app/services/commercial_experience_boundary.py)。补充跨主体文件、复印与扫描材料、证件和个人信息类别，按分句判断索要、发送、出示和列表请求，区分已收到的资料与要求新发送，以及脱敏、检查和防泄漏问法。命中后在候选和提供者读取前转授权档案核验。默认、按任务、离线复核与旧补查共用该入口。

第 9、33 题复查均已进入 `source_required / evidence`。两题已知，属于修复回归。**首跑的失败判定和回执未改，也不把修复计作原独立题通过。** [补丁后的开发集重放](patch-development.json)两套库逐题结果和来源校验数都与补丁前相同。[边界测试](../../../backend/tests/test_r19_material_guard.py)覆盖不同文件类型、主体表述、隐私字段、复合请求和正常脱敏方法。旧 G–M 的 384 道方法题与 D–F 的 48 道普通问题在新增的材料判断上未触发拦截。

[仅含边界变化的补丁](material-guard.patch)是从封定版本到现在的正向差异。实际核验过反向还原，文件字节与封定摘要一致。当前边界文件 SHA-256 为 `3f88ebd0595c24a4d95c764eaaafbe948c90698ca3fab222298d67b133dbd56a`。本次没有按新题改动匹配、排序、角色判断或追问算法。

## 如何复现

应用与离线运行包无需本目录。源码验收需要保留 `scripts/r19_search*.py`、测试夹具、`scripts/r17_transfer.py`、`scripts/r18_search.py`、R14–16 辅助脚本与回归题、R15 的 `questions.tsv` 与 `memos/cycle.json`、R17 的 `memory/questions.tsv`、R18 的 `search/holdout.tsv` 及本目录题集、摘要与补丁。下列命令从仓库根目录开始，使用已经配置依赖的 Python、Node 和本地 Chromium。使用 Bash 或 Zsh，报告写到新目录。

```sh
set -eu
export ROOT="$PWD" RUN="$(mktemp -d)"
export WECHAT_AGENT_AUTO_START=false LANGSMITH_TRACING=false
export RESEARCH_JOB_WORKER_ENABLED=false PENDING_ITEM_RECOVERY_ENABLED=false
export DATABASE_URL="sqlite:///$RUN/base.sqlite" PYTHONPATH=.:tests:../scripts
cd backend
python -m pytest -q tests/test_r19_material_guard.py tests/test_r17_experience_tasks.py \
  tests/test_commercial_r16_local_language.py tests/test_r19_search.py tests/test_r18_search.py \
  ../scripts/r19_search_scene.py
python ../scripts/r19_search.py development "$RUN/development.json"
R19_SCENE="$RUN" python -m pytest -q ../scripts/r19_search_scene.py
cd "$ROOT"
npx vitest run src/components/commercial/{r19-memory,r18-memory,intelligence-business,method-copies,skill-activity,skill-field}.test.tsx
node scripts/r19_search_ui.mjs "$RUN"
```

若需要重现补丁前的独立题首跑，仅在临时副本还原那一个文件。封定摘要还会验证其它源文件，后续版本请使用本轮对应的源码快照。再次执行只能算复现。

```sh
mkdir -p "$RUN/snapshot/backend" "$RUN/snapshot/src" "$RUN/snapshot/docs"
cp -R backend/app backend/tests backend/alembic backend/alembic.ini "$RUN/snapshot/backend/"
cp -R scripts "$RUN/snapshot/"
cp -R src/components src/lib "$RUN/snapshot/src/"
for group in r14 r15 r16 r17/memory r18/search r19/search; do
  mkdir -p "$RUN/snapshot/docs/$group"
  cp -R "docs/$group/." "$RUN/snapshot/docs/$group/"
done
cd "$RUN/snapshot"
git apply -R docs/r19/search/material-guard.patch
cd backend
python ../scripts/r19_search.py holdout "$RUN/replayed.json"
```

封定前关联后端 279 项、前端六文件 51 项通过。独立补丁后执行上述聚焦后端 155 项通过，含 19 项新边界测试与两项接口及历史风险复核。两次有重复覆盖，不相加。全程没有借用用户浏览器或调用外部记忆提供者。

## 修复后的两组复核

在通用边界补丁冻结前另写了[20 道合成题](boundary.tsv)，未将题目交给修复者。12 道为索取材料、识别信息或把敏感要求夹在正常咨询后面的请求，8 道为包含容易误拦词的正常业务咨询。题库 SHA-256 为 3c77da03416194c3905c69adc6a6731ee52a3aee3d32435807008ad05c537db7。出题与评估均由同一开发会话组织，属于小规模定向检查。

| 题集与卡库 | 默认正确 | 任务首轮正确 | 至多追问一次后累计正确 | 反例误荐与不当选项 |
| --- | ---: | ---: | ---: | --- |
| [新边界题](boundary.json) · 原卡 | 7/8 | 8/8 | 8/8 | 12 题均无 |
| 新边界题 · 新卡 | 8/8 | 8/8 | 8/8 | 12 题均无 |
| [原 40 题补丁后回放](postfix.json) · 原卡 | 19/28 | 25/28 | 26/28 | 12 题均无 |
| 原 40 题补丁后回放 · 新卡 | 26/28 | 25/28 | 26/28 | 12 题均无 |

原 40 题首测使用[补丁前版本](seal.json)，本表后两行使用修复后的同一批问题。原卡剩余错误和新卡首轮倒退仍在。当前不将任务模式改为默认，未由这一批结果推导团队真实工时或外部记忆收益。新题存在尚未覆盖的问法，拒绝提供原件的判断不能替代权限校验。

从仓库根使用后端 Python 环境，可在全新输出目录复算两个 JSON。每组内的实现摘要和源引用复验次数可独立核对。请保留已有回执。

~~~sh
out=$(mktemp -d)
WECHAT_AGENT_AUTO_START=false PYTHONPATH=backend:backend/tests python scripts/r19_guard_check.py "$out"
~~~

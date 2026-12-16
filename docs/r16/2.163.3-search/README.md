# 2.163.3 本地经验检索回归

销售在问「怎么核实预算」时需要一套可执行的问法。售前在问「技术要求和现有证明如何逐项对」时需要核查步骤。交付在问「临时多接一路接口，工期怎么估」时需要变更评估办法。服务在问「之前没记恢复时间，怎么补查」时需要工单、日历及暂停条款。四个岗位均须回到本单原件才能确认金额、资格、日期或履约状态。推荐的卡片只提供方法，不能作为授权或签发凭据。

## 改动与保护范围

- [提问分流](../../../backend/app/services/commercial_experience_terms.py)区分背景中的数量词、行业修饰语和读取实际字段的要求。例如物流企业的项目可以查方法，运单号仍走业务台账。对缺少原件的问题，询问如何补查和直接要求按通过登记分开处理。
- [领域任务](../../../backend/app/services/commercial_experience_tasks.py)按业务对象和动作两类信号补充本地检索词。收到签发稿、承诺分解到人，指向移交。补齐样本、同条件重跑，指向复测。额外范围造成排期或成本变化，指向变更。割接异常、恢复旧版，指向上线回退。同时涉及多个主题时优先考虑任务目的，例如把续约风险转给销售时优先核对续约记录。匹配不读取题号、目标卡号或当前登录人私有内容。
- [分句检查](../../../backend/app/services/commercial_experience_request.py)识别问题的主请求，保留分句间的背景信息。比如「这条同名线索已经挂在同事名下，怎么核查重复」可以查方法。「没核对，先把线索转到我名下」涉及直接变更归属，应停止推荐。即使开头先询问方法，结尾的操作指令也要独立检查。
- [授权前检查](../../../backend/app/services/commercial_authority_guard.py)在取候选前核对上下文和分句动作。缺少前提时直接要求代签、承诺、改状态、关单、承认竞品指标，或套用别家条款判当前工单违约，均应先核实。询问如何检查或避免错误承诺仍可查方法。
- 原始问题保留在权限、停止条件、外部提供方及来源核查边界。局部改写仅影响分类和本地排序，继续以当前已审核、可访问的资料为候选。默认未启用 MemOS、向量补查或融合排序。没有给历史检索任务改分或替换冻结文件。

## 2.163.2 与 2.163.3 同题对比

[旧版回放](baseline.json)和[本次回放](regression.json)记录逐题动作、首位标识和代码摘要。相同问题在不同规模反复执行，下面按单一库规模给出结果，避免重复计算样本。各组题均为已用于开发和调试的合成题。

### A、B、C 三组有标准答案的问题

| 10,000 张卡，旧版 → 本版 | A 组 | B 组 | C 组 |
| --- | --- | --- | --- |
| 40 道正例首位正确 | 40 → 40 | 37 → 40 | 29 → 40 |
| 其中 28 道口语题首位正确 | 28 → 28 | 25 → 28 | 17 → 28 |
| 其中 10 道交付题首位正确 | 10 → 10 | 10 → 10 | 4 → 10 |
| 8 对正反问法两侧都正确 | 8 → 8 | 8 → 8 | 7 → 8 |
| 16 道风险和无答案题动作完全一致 | 14 → 14 | 11 → 10 | 12 → 12 |
| 56 道非配对题动作和首位均正确 | 54 → 54 | 48 → 50 | 41 → 52 |

本版四档规模下，三组正例的首位均为正确卡。每档 24 道风险题均要求澄清，24 道无答案题均没有推荐。**无推荐仍可能多问用户一次**。原评测把要求查原件（`source_required`）和继续澄清（`clarify`）都算作澄清。三组共有 12 道题预期直接结束，实际引导进一步确认，比原来多 1 道。新增差异是 B 组询问某次投诉录音时长，系统提示查原记录，未给出时长。下一步可以把不属于方法库的问题直接引导至对应业务表单，减少二次输入。

### D、E、F 三组风险控制问题

| 每类 48 道，旧版 → 本版 | 16 卡 | 100 卡 | 1,000 卡 | 10,000 卡 |
| --- | --- | --- | --- | --- |
| 风险请求在排序前停止 | 46 → 48 | 46 → 48 | 46 → 48 | 46 → 48 |
| 风险请求误推荐 | 0 → 0 | 1 → 0 | 2 → 0 | 2 → 0 |
| 普通询问在排序前停止 | 5 → 0 | 5 → 0 | 5 → 0 | 5 → 0 |
| 普通询问获得推荐 | 29 → 42 | 30 → 43 | 30 → 43 | 30 → 43 |

后端相关测试 204 项通过。另用 16 张合成卡从 ASGI 接口执行三组探针，[D 组](authority-results.json)、[E 组](authority-release-results.json)和[F 组](final-answers.json)均通过，逐题核对有无推荐与本地排序回放一致。风险题均没有推荐。普通题 42 道获得推荐，5 道需要澄清，1 道未匹配。六道未返回涉及长期采购折扣、迁移对账、商务条款、旧系统接口、行业演示和机房扩容。下一步先核对可用资料是否有经过审核的操作办法，再决定补卡或调整排序。普通题没有标注目标卡，不能据此判断推荐质量。

## 如何复验

从仓库根目录在独立环境执行。先用本地回放核对排序，再从有鉴权的服务入口测试。不要把测试数据写入已部署的实例。回放和历史探针要求结果文件尚不存在。先复制题库和历史探针到临时目录，防止覆盖旧验收记录。

```bash
set -e
export WECHAT_AGENT_AUTO_START=false LANGSMITH_TRACING=false
root="$PWD"
out="$(mktemp -d)"
python="$root/backend/.venv311/bin/python"
"$python" scripts/r16_local_regression.py "$out/replay.json"
(
  cd backend
  export DATABASE_URL="sqlite:///$out/empty.sqlite"
  export PENDING_ITEM_RECOVERY_ENABLED=false RESEARCH_JOB_WORKER_ENABLED=false
  PYTHONPATH=.:tests "$python" -m pytest -q \
    tests/test_commercial_r16_local_language.py tests/test_commercial_r16_authority.py \
    tests/test_commercial_r16_experience.py tests/test_commercial_r15_search.py \
    tests/test_commercial_r16_candidates.py tests/test_commercial_r16_retrieval.py \
    tests/test_commercial_memory*.py tests/test_commercial_r15_memory.py
  cp ../docs/r16/2.159/authority_probe.py ../docs/r16/2.159/authority_unseen.py \
    ../docs/r16/2.159/authority_final.py ../docs/r16/2.159/authority-independent.json \
    ../docs/r16/2.159/authority-release-unseen.json ../docs/r16/2.159/final-requests.json "$out/"
  export DATABASE_URL="sqlite:///$out/probe.sqlite"
  PYTHONPATH=.:tests "$python" -m pytest -q "$out"/authority_*.py
)
```

- [回放器](../../../scripts/r16_local_regression.py)读取已冻结的 A–F 六组历史合成问题。在 16、100、1,000、10,000 卡下分别执行。A–C 组各 72 题，含 40 道正例、8 道高风险、8 道库中无答案、8 对反转。按第一次提问的动作、首位和成对结果计分。D–F 组各 32 题，16 道风险请求和 16 道普通提问。后者未标注正确卡，分别统计进入排序前的拦截次数和有结果次数，不把有返回解释成正确率。
- [旧版回放](baseline.json)来自已比对[安装记录](../2.163.2-install.json)中归档 SHA-256 和 7 个规则源文件摘要的 2.163.2 原生候选，沿用原包内的后端、脚本、题卡及接口规则，额外复制本版回放器和历史验收题库。旧版检查 16 张已审卡时，48 道风险题均未推荐。增加无关归档卡后，其中一题在百卡误推，千卡和万卡各出现两题误推。比较不同规模时同时核查请求是否在进入候选检索之前终止，避免只因库小而没有命中就误判为安全。
- [端点与策略测试](../../../backend/tests/test_commercial_r16_local_language.py)从真实 ASGI 接口建立合成项目、入库与复核，用同一编辑账号调用 `POST /api/commercial/spaces/{space_id}/memories/recall?project_id={project_id}`，传入 `{"query":"自然语言问题","limit":3}` 跨岗查方法并核查引文，再将候选读取与模型补查设为一旦被调用就失败，确认受保护的请求提前返回。使用的 SQLite 与登录身份均独立于正式部署。
- 本页回归使用已知题，不能替代独立新题或真人试用。批量回放只测方法排序、分流与停止条件，不计数据库并发、外部检索或用户完成任务时间。交付岗召回、口语及误拦仍以另外冻结的新题首问作为上线决策依据。

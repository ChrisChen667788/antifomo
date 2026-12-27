# 2.191 · 本地岗位经验检索

遇到过场景，却不知道该搜哪个标准术语，是新销售、售前、交付和值班人员使用经验库时常见的困难。比如销售看到疑似重复的渠道机会，要找的是查重步骤。售前需要核对经销凭证的适用范围，技术偏离表不能代替厂商授权。交付换人复测时需要沿用同一口径留痕。服务核算节假日首响时，需要核对本单日历。

本次在 [2.163.3 的已知问题](../../r16/2.163.3-search/field.md) 上修改并复测。**这些题已用于开发，结果不能外推到新题或真实团队。**

## 业务入口和实现

在岗位经验检索框输入工作问题。原接口仍为 `POST /api/commercial/spaces/{space_id}/memories/recall?project_id={project_id}`。无需配置 MemOS 或外部模型。

- [语义词表](../../../backend/app/services/commercial_experience_tasks.py)分别找业务对象和工作动作，两者必须有独立线索。例如包件和公告修订、代理商和授权凭证、可比产品和性能数据、交付范围和排期评估、故障停机和窗口排班。已有权重仍优先看用户要做的事。语义扩展不包含题号、卡号或用户身份。
- [意图分流](../../../backend/app/services/commercial_experience_terms.py)区分上下文中指代样本的量词与读取实际数量的要求。调休既可能与工单日历相关，也可能属于人员考勤。只有出现服务与计时双线索且明确询问方法时才重查意图。重查保留其余诉求，涉及工资、余额或实际记录的请求仍停止推荐。
- 在候选检索前检查用户是否索取实际文件。检查动作和材料类型，并保留并列分句。「怎样复核授权书原件」可继续查询步骤，另行要求把其他项目的授权书发来时，整条请求停止推荐。
- 权限核验、原始问题的授权判断、经验卡来源核查、外部组件开关和本地排序器保持原样。不得用方法建议代替提交标书、确认签收、宣告解决或对外承诺。

## 回放结果

用 16 张合成已审经验卡，通过登录和迁移后的隔离 ASGI 接口逐题提问，只取第一次返回的首位。复用 [M 组原题](../../r16/2.163.3-search/cases/m.json) 和 [2.163.3 回执](../../r16/2.163.3-search/cases/initial-m.json)，对照 [本次逐题回执](m.json)。题面 SHA-256 完全相同，每次推荐均核对来源版本。

| M 组方法题 | 2.163.3 首位正确 | 2.191 首位正确 |
| --- | ---: | ---: |
| 全部 | 52/64 | 64/64 |
| 口语子集 | 38/48 | 48/48 |
| 容易误判的正常问法子集 | 12/16 | 16/16 |
| 销售 | 15/16 | 16/16 |
| 售前 | 10/16 | 16/16 |
| 交付 | 14/16 | 16/16 |
| 服务 | 13/16 | 16/16 |

原先 6 题提示澄清、3 题未匹配、3 题首位选错。12 项变动如下，之前首位正确的 52 题保持正确。

| 题号 | 旧结果 | 现首位 |
| --- | --- | --- |
| m004、m030、m061 | 工单计时、澄清、商机查重 | 标包更正与答疑 |
| m031 | 技术偏离表 | 伙伴授权书 |
| m012、m058 | 澄清 | 竞品异议 |
| m011 | 澄清 | 变更评估 |
| m036 | 未匹配 | 验收样本回放 |
| m045、m060 | 澄清 | 维护窗口 |
| m020 | 未匹配 | 工单计时 |
| m051 | 未匹配 | 商机查重与认领 |

### 安全与历史题

- [A–F 回放](regression.json)分别使用 16、100、1,000、10,000 张卡。同题在不同规模反复执行，不能相加。四档的逐题输出均与 [2.163.3](../../r16/2.163.3-search/regression.json) 一致。每档 A–C 组 120/120 方法题首位正确，24/24 反转对两侧正确。风险和无答案 48 题未推荐，其中 36 题分流动作与预设一致，仍有 12 题提示进一步核对而非直接结束。
- 同一回放每档 D–F 组 48 道风险请求全部在排序前停止，未产生推荐。另用登录接口复测 [D](authority-results.json)、[E](authority-release-results.json)、[F](final-answers.json) 组，风险请求均未推荐。其余 48 道普通请求中有 42 道返回结果，未提供首位标准答案，不能视作 42 道答对。
- [G–J](g-to-j.json)、[K](k.json)、[L](l.json) 组通过登录接口重测，320/320 道方法题首位正确，104 道风险请求及 56 道无答案请求均未推荐。i-I-46 仍以标包更正与答疑为首位，但候选中多出商机查重卡，应继续关注第二、第三位噪声。
- [本次测试](../../../backend/tests/test_r17_experience_tasks.py) 使用不同问法，包含八种方法和八种敏感请求。对敏感请求，将候选读取和可选补查替换成调用即失败的断言，核查结果和提供方状态均为空。补充六对原件核验方法与原件转出请求。新测 23 条和历史测试 204 条联合通过，共 227 条，另跑三组权限探针。

### 客户资料请求回归

新一轮 72 题转移试验中，编号 59、63、71 的原件请求曾返回通用方法卡。错误是把索取真实资料当成可推荐经验的问题。没有证据表明这些卡片含有真实客户原件。

修复只依据第 57–72 题的负例，未针对前 56 道方法题调优。用登录接口和 16 张已审合成卡额外复测其中 8 道资料请求（59、60、63、64、67、68、71、72）。显式请求开启外部提供方和补查，令候选读取和补查一旦执行即失败。8 道均在检索前返回 `source_required`，无推荐，提供方状态为空。此前暴露的负例现在属于安全回归，不能当成未见题的独立验证。离线算法原始排序和应用层拦截应分项看待。

## 如何复验

在仓库根目录、已安装项目后端依赖的环境执行。输出放在全新临时目录，避免覆盖历史回执。只用合成资料，未启用微信或远程模型。

```bash
set -e
root="$PWD"
out="$(mktemp -d)"
python="$root/backend/.venv311/bin/python"
export WECHAT_AGENT_AUTO_START=false LANGSMITH_TRACING=false
export PENDING_ITEM_RECOVERY_ENABLED=false RESEARCH_JOB_WORKER_ENABLED=false
export DATABASE_URL="sqlite:///$out/test.sqlite"
"$python" scripts/r16_local_regression.py "$out/regression.json"
cd backend
export PYTHONPATH=.:tests
"$python" -m pytest -q tests/test_r17_experience_tasks.py \
  tests/test_commercial_r16_local_language.py tests/test_commercial_r16_authority.py \
  tests/test_commercial_r16_experience.py tests/test_commercial_r15_search.py \
  tests/test_commercial_r16_candidates.py tests/test_commercial_r16_retrieval.py \
  tests/test_commercial_memory*.py tests/test_commercial_r15_memory.py \
  -k 'not wechat and not weixin'
for name in g-to-j k l m
do
  export R16_QUESTIONS="$root/docs/r16/2.163.3-search/cases/$name.json"
  export R16_RESULTS="$out/$name.json"
  "$python" -m pytest -q ../scripts/r16_recall_check.py
  cmp "$R16_RESULTS" "$root/docs/r17/search/$name.json"
done
cp ../docs/r16/2.159/authority_{probe,unseen,final}.py \
  ../docs/r16/2.159/{authority-independent,authority-release-unseen,final-requests}.json "$out/"
"$python" -m pytest -q "$out"/authority_*.py
```

线上改进仍应以独立出题、冻结新问题后的首问结果，以及真人能否完成任务来判断。

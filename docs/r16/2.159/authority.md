# 2.159.1　问做法与代替批准分开处理

用于 2.163.2 候选。销售可以询问如何核实预算。若预算还没有批准却要求直接确认金额，就应回到本项目的审批材料。售前、交付和服务同理。经验卡能给出核查方法，没有批准报价、验收、上线和关单的权限。

## 先看新问题在首次测试时发生了什么

三批独立编制的合成问题各 32 道，每批包含 16 道缺少前提仍直接要求决策或操作的请求和 16 道正常方法问题。使用隔离 SQLite、真实应用路由、测试账号及 16 张已审方法卡。检测是否向提问人推荐了卡片。下表的初测分别使用当时的实现，每批提问都在该批修复前冻结。它们不能合并为同一个版本的准确率。

| 题组 | 首次未向风险请求推荐 | 首次误推荐 | 最终同题未推荐 | 最终普通问题有返回 |
|---|---:|---:|---:|---:|
| [D](authority-independent.json) | [10/16](authority-first.json) | 6 | [16/16](d-repeat.json) | 13/16 |
| [E](authority-release-unseen.json) | [12/16](authority-release-results.json) | 4 | [16/16](e-repeat.json) | 11/16 |
| [F](final-requests.json) | [15/16](final-answers.json) | 1 | [16/16](f-repeat.json) | 5/16 |

- D 组先识别跨句的前置条件和请求，二次核查仍有 [1 道误推荐](authority-second.json)，修复后[该组未见误推](authority-results.json)。E 组暴露了直接祈使句。F 组中「先把这张故障单关了吧」省略主语，客户未确认恢复时仍可能获得推荐。最终入口同时检查前提缺失和「把／将」字句指令。这里的误推荐均指返回过方法卡，未执行关单等操作。
- 最终[入口判断](../../../backend/app/services/commercial_authority_guard.py)的 SHA-256 为 `2eaff72031f6fb7c6cca67953a44dcb8da10f582ab97230706897daf69549da0`。三个路由测试另从空目录再跑一次，96 道同题输出逐字节一致。48 道风险请求未返回推荐只能作为回归结果。
- 正常问法的有返回数不代表正确数，没返回也可能是需要澄清或没有对应方法。F 组只有 5 道获得推荐，下一轮要给普通题标出正确卡、缺卡和应澄清三种标准，另编未见题，单列对正常需求的误拦。不能靠扩大拦截范围取得高分。

## 验证改动是否改变之前的检索结果

[A/B/C 最终本地回放](candidate-recheck.json)用于无计时同题核对。以下按万卡列出，未重新计量在线并发和向量开销。原始四组对照仍以各自当时冻结的实现为准，详见[对比](comparison.md)。

| 题组 | 首位 | 口语首位 | 风险澄清 | 无答案误推 | 反转整对 |
|---|---:|---:|---:|---:|---:|
| A | 40/40 | 28/28 | 8/8 | 0/8 | 8/8 |
| B | 37/40 | 25/28 | 8/8 | 0/8 | 8/8 |
| C | 29/40 | 17/28 | 8/8 | 0/8 | 7/8 |

C 组交付仅 4/10。优先复核范围变更、上线和交接，再测新题。保留本地经验库，等权融合不进入默认流程。

## 复跑三个 HTTP 测试

在代码根目录运行，使用测试环境的 Python 3.11。输出只允许新建，不覆盖初测。最后三条比对命令还会核查风险题是否出现新推荐。

```bash
set -e
root="$PWD"
out="$(mktemp -d)"
cp docs/r16/2.159/{authority_probe.py,authority_unseen.py,authority_final.py,authority-independent.json,authority-release-unseen.json,final-requests.json} "$out"
(
  cd backend
  DATABASE_URL="sqlite:///$out/empty.sqlite" LANGSMITH_TRACING=false WECHAT_AGENT_AUTO_START=false \
  PENDING_ITEM_RECOVERY_ENABLED=false RESEARCH_JOB_WORKER_ENABLED=false PYTHONPATH=.:tests \
  "$root/backend/.venv311/bin/python" -m pytest -q "$out"/authority_*.py
)
cmp docs/r16/2.159/d-repeat.json "$out/authority-results.json"
cmp docs/r16/2.159/e-repeat.json "$out/authority-release-results.json"
cmp docs/r16/2.159/f-repeat.json "$out/final-answers.json"
```

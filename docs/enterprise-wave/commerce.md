# 商务会签和到账复核

企业候选操作台的 `commerce` 模块采用商机的登录账号、空间、可编辑人员清单和修订号。项目编辑成员可以查看本项目的报价、金额、凭证摘要和复核账号。只在获准的隔离项目内使用脱敏材料。此处的管理员配置与会签复核不构成对客承诺或正式授权。所有结果保持 `approved=false`、`posted=false`、`close_allowed=false`。

## 先用两个账号走一遍

1. 管理员 A 打开「设置会签规则」，指定销售、财务、服务三个岗位的复核人。可先用 A 扮演三岗。B 在同一商机打开「模拟报价差异」，可导出拟议规则增减的会签项，再用「提交报价复核」把实际订单按现行规则分派。未设规则时，模拟使用明确标出的演练基线。
2. A 登录查看超折扣、低毛利、超账期和非标承诺，逐项核对或退回。复核、验收与退回都须提供对应脱敏凭证的 64 位小写 SHA-256。系统记录该摘要，原件真伪和数据口径由人工核查。
3. 所有待审项通过后，财务 A 登记已确认比例和累计已开金额。样例总额 160 分，已确认 5000 基点，累计开票 40 分。B 测试申请 40 分和 41 分，后者暂停。试算不占额度、不生成发票。
4. B 在「交接合成流水」选 A 为接收人。演练合同 C1 期初待收 100 美元，收款 100 美元，冲正 25 美元。对应银行收入 719.50 元、扣款 180.50 元，均已计入每笔 0.50 元手续费。A 先核计划行 1，此时「检查账期异常」列出第 2 行。再复核第 2 行，检查单可送人工处理。两次提交相同批次将标记重复。接收人可凭证退回异常批次。

## 操作和验证边界

| 版本 | 动作 | 可复查结果 |
| --- | --- | --- |
| 5.20.0 | `policy`、`quote` | 只有管理员可指定规则和实名岗位。每个 SKU 分开检查折扣、毛利，整单检查付款账期。报价人与财务、所涉会签人分开。 |
| 5.21.0 | `simulate` | 比较现行与拟议规则，输出会签增删和报价差异。浏览器可保存 JSON。复核队列和有效规则均不变。 |
| 5.22.0 | `review_quote` | 非标承诺交指定服务复核人。只允许核对本人名下的未处理项目。退回后须重新提交，换规则后历史结果留档。 |
| 5.23.0 | `quote` | 使用服务端保存的同合同上一版，逐项比较数量、金额、交期及增删。旧报价失效，同代号不允许换币种。 |
| 5.24.0 | `milestone`、`invoice` | 财务登记累计已确认比例，按合同最小单位向下取整。已开金额不能通过换版降低。提供剩余额度和超额暂停提示。 |
| 5.25.0 | `cash`、`review_cash`、`reassign_cash`、`withdraw_cash` | 独立登录的指定成员按计划行号复核。交接人或管理员可改派待核批次。保留分行确认和改派历史，退回异常批次后留痕。 |
| 5.26.0 | `cash` | 同批次按合同、期次、币种计算期初未清减分笔到账加冲正。超收标记异常。 |
| 5.27.0 | `cash` | 显示汇兑凭据摘要、源币种、目标币种、生效时段、分子分母和手续费。只使用本批次提交的凭据。 |
| 5.28.0 | `cash` | 冲正必须关联原收款号、原银行流水、相同期次与币种。累计超过原额或缺失原记录时整批停止显示余额。 |
| 5.29.0 | `close_check` | 按批次和期间列出未确认、银行与计划重复、跨期、超收、缺失与换汇异常。支持导出。无有效批次也不能进入人工复核。 |

## 输入约定

表单和高级编辑器共用同一组命令。金额用整数分，比例用整数基点。项目账号均用登录系统的 UUID。组织、项目及提交人不得用命令覆盖。

- `policy` 提供 `rules` 和 `reviewers`。后者包含 `sales_lead`、`finance` 和 `service_lead`，必须属于当前可编辑人员。`rules.service_reviewer` 固定为 `service_lead`。报价输入 `contract`、`currency`、`terms_days`、`promises` 和最多 80 项 `lines`。模拟另传 `candidate`。单行格式见[离线报价](../next-wave/commerce.md)。
- `review_quote` 提供 `quote_id`、`checks`、`decision` 和 `evidence`，决定可填 `checked` 或 `return`。`milestone` 提供 `quote_id`、`accepted_bps`、`billed` 和 `evidence`。`invoice` 提供 `quote_id` 和正数 `requested`。
- `cash` 的 `plan`、`statement`、可选 `fx` 是原样 UTF-8 文本字符串，留空的 `fx` 视作未提供。校验文件摘要时空格和换行也计入。[字段与计算精度](../next-wave/settlement.md)沿用原有核对器。组织须等于当前空间，每条计划归属当前商机。另填 `reviewer` 及 `balances` 数组，每个元素含 `contract`、`phase`、`currency` 和 `outstanding`。计划和银行明细各不超过 300 行，仍受操作台输入大小限制。
- `review_cash` 提供 `batch_id`、`lines` 和 `evidence`。`reassign_cash` 提供 `batch_id` 和新的 `reviewer`。`withdraw_cash` 提供 `batch_id` 与 `evidence`。`close_check` 无额外参数。

计划与明细按完整批次提交。检查范围是同一商机的已导入记录，同银行账户内跨批次查重，每批需自行提供准确期初余额。不会把不同批次余额相加或自动结转。跨项目核对请另用[隔离多项目工具](../next-wave/settlement.md)。跨期冲正缺少本批次原始收款时须人工调查。当前不接银行，不核验真实合同签署、原件真伪或个人岗位资质。不能据此认定已实现生产对账和财务关账。

## 源码和专项复测

[业务逻辑](../../scripts/next_wave/enterprise_commerce.py) · [前端](../../scripts/next_wave/enterprise_commerce.js) · [验收案例](../../scripts/next_wave/test_enterprise_commerce.py)

在仓库根目录，沿用已安装依赖的 Python 3.11 环境。

```sh
export PYTHONPATH=backend:scripts:scripts/next_wave WECHAT_AGENT_AUTO_START=false WECHAT_URL_SEARCH_ENABLED=false
backend/.venv311/bin/python -m pytest -q scripts/next_wave/test_enterprise_commerce.py scripts/next_wave/test_commerce.py
```

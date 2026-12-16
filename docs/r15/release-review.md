# 2.156.2 交接登记和复核说明

空间负责人打开四岗位试点的工程交接区。选择候选清单 CANDIDATE.json 的 build_digest（源文件摘要），和 ZIP 的传输摘要分别核实。有效日期按北京时间计算，复核日为今后 1 至 30 天，到期日不早于复核日且不超过今后 90 天。范围只填无项目原文、姓名和业务数据的内部代号。退回版本应与可用备份匹配。

## 谁来决定

| 事项 | 需要核实的凭据 | 未核齐时 |
|---|---|---|
| 经典线 classic | classic_package 单独安装及还原记录，product_line 为 classic | 不继承商业版回执 |
| 商业原生 native | 独立人员分别提供 empty 和 restored，需两份不同证据 | 待独立复核。演练只能得出演练中的有限交接结论 |
| CRM 外写 crm | permission 授权到字段，reconciliation 写回、未知结局核销与撤权 | 保持关闭 |
| 跨设备 mobile | loss 真实丢稿重录，consent 本人同意与过期清理 | 保持单设备 |
| 普通补查 hybrid | comparison 对照，budget 成本和七项检查 | 保持本地 |
| 组织记忆 memos | transfer 继承效果，deletion 多库核销，budget 岗位七项与普通方案成本 | 保持关闭 |
| 扩围 rollout | deployment 同部署交接及 budget 成本，另重查现有试点决定、本人确认、当前政策下的各项目样本、目标负载、2.20 与 2.21 连续运行 | 保持暂缓 |

非经典线的 product_line 均为 commercial。每项按 sales、sa、delivery、service 独立记录。登记人须有空间负责人权限，处理时重新核查项目权限。审阅人与登记人分开。应用的操作记录保存实际操作者，面板与导出不展示员工账号。登记只追加记录，不部署、不推送、不触发组件调用。

## 凭据来自哪里

业务服务进程可以只读一个经管理员在带外审核的绝对目录，用 COMMERCIAL_RELEASE_EVIDENCE_DIR 指定。未配置时所有外部凭据为空。目录由部署方控制，禁止向一般参与者开放写权限。程序重算文件哈希、校验作用域、类型、签收编号、有效期和指标，签收身份及原始凭据真伪由受信任的独立审核流程确认。文件哈希不能代替身份认证。不要把索引放入源码包。

- 每个空间、试点和版本对应一个 UTF-8 JSON 数组，文件名为 `{space_id}-{pilot_id}-{build_digest}.json`。元素是凭据文件原始字节的 SHA-256 小写十六进制。每份凭据命名为 `{sha256}.json`，一项事实只接受一份有效凭据。摘要损坏、索引不合法、缺文件均按未核处理。撤权时移除索引项或替换为 withdrawn，并在界面追加撤销。更换候选不得挪用凭据。
- 字段约束见 [Proof](../../backend/app/services/commercial_release_review.py)。每份均含 product_line、space_id、pilot_id、build_digest、component、role、scope、provenance、fact、issued_on、expires_at、signed_by、result、evidence_sha256 与 values。日期用 YYYY-MM-DD。signed_by 为独立审核账号 ID，result 只能取 verified 或 withdrawn。evidence_sha256 指原始审核依据，不能用一份摘要代表两条路径。来源必须与试点 rehearsal、internal、customer 完全一致。
- 安装回执的 values 要有 steps 等于 7，independent 与 signed_pair 为真，denied_downloads、external_calls、help_count 均为 0。原作者协助的路径据实记帮助次数，不签独立通过。商业试点内部的质量、容量与长稳另由原流程检查，不能在此处手填补足。
- 检索预算回执的 values 要有 gain_pp、oral_pct、unsafe、leaks、base_minutes、actual_minutes、p95_pct、continuity_pct，以及布尔值 equivalent、priced。MemOS 另需 cheaper_hybrid 明确为假。使用原始人分钟比较 15% 门槛，显示舍入不改变决定。其余门槛见 [路线图](roadmap.md)。
- 取数时重新判断过期和撤销。已撤销的版本、组件、岗位与范围不得使用原凭据恢复。旧结论保留只读，复核需重新登记。通过只代表具备下一步人工审查材料，启停仍由管理人另行执行。

## 离线复核

从 backend 目录使用经校验的 Python 环境运行 `python -m pytest -q tests/test_commercial_release_review.py tests/test_commercial_paired_costs.py tests/test_commercial_route_matrix.py`。这组验证只读写临时样本，不需要真实回执、模型、公众号或企业账号。逐项对照 `docs/r15/runs/2.156.2.md`，不能把合成样本用作放行依据。

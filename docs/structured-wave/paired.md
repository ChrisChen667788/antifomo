# V20 与 V19 的同岗配对试用

## 本地复现

在仓库根目录运行。两条演练入口执行同一流程，使用内存中的合成账号和项目，不接入外部模型、数据库或桌面代理。

```sh
export WECHAT_AGENT_AUTO_START=false AF_ENTERPRISE_TEST=1 DATABASE_URL=sqlite://
export PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=backend:backend/tests:scripts:scripts/next_wave:.
backend/.venv311/bin/python scripts/next_wave/enterprise_paired20.py
backend/.venv311/bin/python scripts/next_wave/enterprise_benefits.py --demo --generation 20
backend/.venv311/bin/python -m pytest -q -p no:cacheprovider scripts/next_wave/test_enterprise_paired20.py
```

销售、售前、交付、服务各有两道既有合成练习题。每岗两个脚本账号，一个先用 V19，另一个先用 V20。每个账号在两版各做相同的两题。每版每岗四次分配，重复题不能充当新增样本。使用全部六类合成经验卡与没有卡片的场景分别运行，不合并两组。

脚本实际调用两版检索，仅在唯一匹配的卡片与问题文本能让某一选项以正分独占最高中文二字重合数时提交。否则跳过。服务端校验本次检索凭据并判分。答题策略看不到标准答案。演练时钟和难度是流程占位值，不进入结果。真人参与数为零，结果无法说明新人收益、学习成本或生产验收情况。

| 字段 | 口径 |
| --- | --- |
| `lookup_exact` | 分类完全正确的检索次数，含跳过题 |
| `independent_pct` | 检索准确、归类和动作都正确且未求助的题数除以全部分配题数 |
| `submitted_error_pct` | 归类或动作出错的提交数除以提交数。两种错误同题只计一次，无提交为 null |
| `search_median_ms` | 本地检索函数的实测耗时中位数，包含冷启动，不含网络、界面及个人操作 |
| `median_matched_search_delta_ms` | 每个账号同题的 V20 减 V19 检索耗时差，再取中位数。样本少，机器负载会影响结果 |

## 一次合成演练记录

有卡时，两版各独立完成 12/16 次分配，已提交的 12 次中均无误判，另有 4 次跳过。无卡时，两版检索各完全命中 12 次，但脚本按规则全部跳过，无法计算提交误判率。下表只列有卡场景，斜线左侧为 V19，右侧为 V20。

| 岗位 | 独立完成率（%） | 误判题数 | 检索耗时中位数（毫秒） | 同题耗时差中位数（毫秒） |
| --- | ---: | ---: | ---: | ---: |
| 销售 | 50 / 50 | 0 / 0 | 1.246 / 1.139 | -0.107 |
| 售前 | 100 / 100 | 0 / 0 | 0.549 / 0.802 | +0.213 |
| 交付 | 50 / 50 | 0 / 0 | 0.688 / 1.126 | +0.200 |
| 服务 | 100 / 100 | 0 / 0 | 0.544 / 0.763 | +0.172 |

此轮无独立完成率或提交误判率改善。复跑时耗时会变化。

## 授权后的真人试用

管理员在 V20「新人检索试用」邀请同岗新人，选择「真人新人自报」。受邀人确认后按题作答，可撤回。每题最多 600 秒。报告按岗位和模式分组，只比较完成两版且授权仍有效的记录。真人组完成配对不足 5 人时隐藏统计。轮次、命令和检索凭据按版本组合隔离。V18、V19 的旧报告仍使用 `af.practicum.1`。

V20 管理页下载的 `af.practicum.2` 报告包含每人两题总用时差的组内中位数，正值表示 V20 耗时更长。它包含放弃和超时，与两版单题用时中位数相减的结果可能不同。需结合完成率、误判、求助、高风险动作、跳过和顺序分布解读。重复做题有练习效应，自报身份未独立核验，导出文件只能校验结构和统计一致性。授权后的匿名导出可用下列命令按组读取。

```sh
backend/.venv311/bin/python scripts/next_wave/enterprise_benefits.py --report practicum.json --mode human --role 销售 --generation 20
```

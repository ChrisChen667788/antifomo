# 延期后的证明复算与答疑影响清单

收到采购方正式答复后，负责人先核对标包和答复版本。工具将答复中明确提及的报价行和技术条款定位至原文件页码，重新计算延期对已使用证明的影响，再按当前责任岗位列出待办。全程离线，无自动发送、改价、审批或投标。

## 复现

在仓库根目录使用已有后端 Python 环境。以下命令只在临时目录生成演示文件。

```bash
PY=backend/.venv311/bin/python
CLI=scripts/next_wave/amendment.py
D=$(mktemp -d)
for part in view ledger answers plan books
do
    "$PY" -B "$CLI" example "$part" > "$D/$part.json"
done
"$PY" -B "$CLI" review --view "$D/view.json" --ledger "$D/ledger.json" \
    --answers "$D/answers.json" --plan "$D/plan.json" --books "$D/books.json" \
    --simulate-at 2026-10-02T00:00:00Z
```

合成样例中，A 包原定 12 月 1 日递交，履约至次年 1 月 15 日。证书到 1 月 31 日原本足够。答疑把递交改至次年 2 月 1 日，开标和履约也相应推迟。

- 财务在 `targets` 找到报价表第 1 行 A-1 及标书第 1 页。建议先核对计价口径，再复查金额。
- 售前在第 2 页找到 TECH-09，并从 `extensions` 看到证书对新递交、开标、履约均存在缺口。原逐包复核也需要续期。
- `pending_notifications` 按计划内责任人序号和岗位汇总。样例两位责任人有三条待办。该清单仅供人工核实，`sent` 永远为 0。

## 输入准备

在仓库外使用获授权、同一时点的本地材料。每份 JSON 最大 12 MiB。正式检查去掉模拟时刻。建议先运行 `example` 查看字段。

| 文件 | 对应来源及核对方法 |
| --- | --- |
| `view` | 当前可见的 `/bidroom/volumes` 返回。复用 [条款索引](../../scripts/next_wave/clauses.py) 对照工作区版本、标包权限时效、源文件分卷、解析行号及每行的引用指纹。缺页、受阻或隐藏的目标不可用 |
| `ledger` | [逐包复核清单](../../scripts/next_wave/clauses_lots.py)。同一份证明在不同卷、不同条款的复核不能替用。包含证明摘要、独立复核人、到期时间和撤销状态 |
| `answers` | 将[正式答疑详情](../../backend/app/services/commercial_bid_clarifications.py)放到 `items` 列表中，保留采购方、买方标识、采购编号、标包、信号和修订 ID、状态及答复原句。只用当前匹配的详情，历史修订和只有标题的候选均不可用 |
| `books` | 有报价影响时提供。每项绑定卷和标包，`sheet` 用 [报价核对](../../scripts/next_wave/quotes.py) 同一格式。按原始行 ID 精确查找，保留计算差异代码，输出不含单价和总价 |
| `plan` | 人工登记标包、采购身份、答复位置、原行引用、类型、变动方向和责任人有效岗位。答复和原行文本按未裁剪 UTF-8 计算 SHA-256。报价表摘要使用 `clauses.digest(sheet)`。责任人序号从 `owners` 第一行起算。失效、未指派或缺少岗位的人单列问题，不加入通知队列 |

## 如何解释结果

- 只处理明确写有「标包：A」这类单包标记的结构化正式答复。原文及历史目标行都必须唯一出现相同的独立编号。A-1 不会命中 A-10。动作和范围由人工标注，工具核对定位和版本，不能自动穷举全部受影响条款。
- 延期使用答复中的「递交截止」「开标时间」「履约时间」和明确时区。仅支持顺延。未变动里程碑沿用原记录，若新递交时间晚于原开标，先单查递交并提示重核后续日期。不推算新日期。
- 只复算原已审定的证明组合，不自动替换成其他证书。按[采购复核规则](notices.md)检查纸面有效期、里程碑和连续覆盖。分开提示证明缺口与标包复核即将过期。新旧日期覆盖均正常仍需人工决定。
- 退出码 0 代表生成复核清单，2 代表输入错误或关联不明确。离线数据无法发现导出后发生的撤权、答疑撤回或责任人变动。不得把外部输入当成审批结果。工具只向终端输出定位信息、岗位、日期及问题代码。

## 测试

```bash
PYTHONPATH="$PWD/backend:$PWD/scripts/next_wave" AF_AMENDMENT_EXPORT_TEST=1 \
    DATABASE_URL="sqlite:///$D/amend-test.db" WECHAT_AGENT_AUTO_START=false \
    WECHAT_URL_SEARCH_ENABLED=false RESEARCH_JOB_WORKER_ENABLED=false \
    backend/.venv311/bin/python -B -m pytest -q -p no:cacheprovider scripts/next_wave/test_amendment*.py
```

通过 32 项。含 31 项本地规则与命令行测试，以及 1 项隔离 SQLite 后端接口测试。接口测试真实生成、解析并分配两页合成 PDF，登记和独立复核证明，再对照导出的工作台数据。答疑、报价与责任人登记均为演练输入，未触发对外操作或实盘业务。

# 设计经验图与改判回放

一页架构图初选了 A 稿，复审时改选 B 稿，重排后才采用 C 稿。下一份汇报能沿用什么？工作台可以分别查到初选、改判、修改原因、修改动作和定稿。查询“当前因为图标风格选中的方案”时，初选的理由不再计入当前结果。没有明确上传最终稿的记录会保留“尚未定稿”。

这是本地工具。默认查询读取 [选稿台](choiceboard.md) 使用的个人决策账本，无需安装 MemOS。另有一个**只接收合成数据**的独立验证程序，可调用上游 MemOS 的 PostgreSQL 图存储。

## 使用方法

在仓库根目录、装有演示文稿模块依赖的 Python 3.11 环境中执行。事先把 LAB 设为个人私有目录，下面的代码为示例代号，应和选稿使用的目录与代号一致。不要把真实姓名、客户名或项目名当成代号。

~~~sh
python -m tools.slide_lab.design_graph \
  --root "$LAB/private" --owner me --space demo --project rollout \
  --client client1 --industry retail --audience review \
  --cross-project --cue architecture --reason tone --summary
~~~

- 省略 `--summary` 可以查看已获授权的稿件指纹、修订历史和图中的关系。避免把完整结果存入共享目录。
- `--cross-project` 仅允许接收已授权的项目经验，同一客户、行业、受众、操作者与工作空间仍是必要条件。省略参数只读当前项目。
- `--cue`、`--reason` 和 `--change` 按最新可见决策筛选，命中的决策会带出同一授权期内的历史。未提供理由的记录不会推断为喜欢某种视觉风格。
- `--at` 接收 Unix 秒数，时间上限为当前时刻。同秒的修订按账本顺序排列。加上 `--compare-from` 可以比较两个时点，比较模式不再叠加其他筛选或 `--summary`。

~~~python
from pathlib import Path
from tools.slide_lab.decision import Scope
from tools.slide_lab.design_graph import compare, query

scope = Scope("me", "demo", "rollout", "client1", "retail", "review")
root = Path("private")  # 替换为个人账本的私有根目录
view = query(root, scope, transfer=True, cue="architecture")
for story in view["stories"]:
    latest = story["history"][-1]
    print(story["project"], latest["reason"], latest["change"], story["adopted"])
report = compare(root, scope, transfer=True, before=1735689600, after=1767225600)
print(report["transitions"])
~~~

## 如何解读

每个决策只在当前汇总中计算一次，多个原因可同时计数。查询产生的图包含项目、客户代号、行业、受众、决策、修订、时间、主题、稿件指纹、理由与动作。

| 路径 | 含义 |
| --- | --- |
| 项目 → CONTAINS → 决策 → CURRENT → 修订 | 当前生效的那次选择 |
| 修订 → SUPERSEDES → 上次修订 | 在当前授权范围内回看历次调整 |
| 修订 → CHOSEN 或 REJECTED → 稿件 | 同一组方案保留了谁、淘汰了谁 |
| 修订 → BECAUSE 或 CHANGED → 标签 | 当时记录的原因或修改动作 |
| 修订 → FINAL_AT_REVISION → 稿件 | 该次修订时提交的最终稿 |
| 决策 → ADOPTED → 稿件 | 仍然有效的最终采用稿，最多一份 |

比较两个时间点时，新增、改判和未变按决策主体去重。只有同一组稿件恰好互换选择才计为反选。原因变化、修改动作变化、采用稿变化可能同时发生，不能直接相加。这个对照描述已记录的选择，不能证明某个行业存在普遍偏好，也不直接给排序器加权。

撤回会隐藏整条历史，收回共享会隐藏该决策在其他项目中的历史。重新同意共享后从新的授权记录开始。比较通过同一份有效记录重建两个时间点，后来的撤权同样适用于历史查询。撤回与物理删除由原决策账本负责。对已经被用户另存的报告无法追溯撤权，应按私有文件保管。

本地读取复用现有库锁和目录检查，会在缺少目录时创建空目录与锁文件。不会修改选择、保存第二份图库或发送网络请求。代号仅用于本机范围筛选，不能充当服务端身份鉴权。多人共用应分别配置独立的操作系统账户与私有目录。

## 复现隔离实验

准备可信的 MemOS 2.0.36 源码目录、包含 pgvector 的 PostgreSQL 二进制目录和 psycopg2 等依赖。源码校验沿用 [固定摘要](../../scripts/acceptance/v4_memos.py)。PG_BIN 指向包含 initdb、postgres 的 bin 目录，MEMOS_SRC 指向含 memos 包的 src 目录。每个独立依赖目录可追加一个 `--deps`。SCRATCH 是已有的短路径私有目录，数据库套接字路径需短于 104 字节。REPORT 和 DEMO 是尚不存在的输出文件路径。

~~~sh
python -m tools.slide_lab.design_graph_trial \
  --scratch "$SCRATCH" --binaries "$PG_BIN" --source "$MEMOS_SRC" \
  --deps "$TRIAL_DEPS" --output "$REPORT"

python -m tools.slide_lab.design_graph_demo \
  --receipt "$REPORT" --scratch "$SCRATCH" --output "$DEMO"

python -m pytest -q tools/slide_lab/test_design_graph.py \
  tools/slide_lab/test_decision.py tools/slide_lab/test_decision_history.py
~~~

实验只接受程序内置的合成事件，不接受外部账本、连接串或现有数据库。它在权限为 0700 的随机目录初始化新库，只监听 Unix 套接字。第一次进程写入初选与改判，正常关闭 PostgreSQL，再启动新数据库进程和新 Python 进程复读。依赖从调用者指定的可信路径导入，子进程清除继承的服务配置并拦截常规 Python 网络和外部命令调用。该机制不构成操作系统级沙箱。

### 合成样例实测

在 PostgreSQL 18.7、pgvector 0.8.7 上调用 MemOS 2.0.36 原版 `PostgresGraphDB`，核对每次写入后的字段、边集合、按理由回查当前定稿的结果，以及其他租户的不可见性。

| 阶段 | 可见决策 | 可见修订 | 定稿 | 节点 | 边 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 初选 | 2 | 2 | 0 | 20 | 21 |
| 改判 | 2 | 3 | 1 | 25 | 31 |
| 正常重启 | 2 | 3 | 1 | 25 | 31 |
| 收回共享 | 1 | 1 | 0 | 12 | 11 |
| 重新共享 | 2 | 2 | 0 | 20 | 21 |
| 撤回共享项目的选择 | 1 | 1 | 0 | 12 | 11 |
| 撤回最后一项 | 0 | 0 | 0 | 0 | 0 |

共写入并删除 33 个节点、42 条边，更新 1 个当前修订指针。7 个阶段各查询图标风格、色调、视觉平衡 3 个理由，21 次结果与本地一致。空结果也计入一致性检查。离线演示仅保留这组人工构造的阶段快照。

权限判断、事件解释和节点构建由本地程序完成。MemOS 负责存储、更新、查图、删除和重载。实验采用固定的独热标签向量，没有运行语言模型、视觉模型或语义编码器。尚未验证完整的自动记忆提取与演化、并发故障恢复、真人跨项目收益，也未将个人数据接入实验库。生产默认路径保持本地。

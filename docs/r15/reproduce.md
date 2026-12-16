# R15 复核与隔离复跑

[返回结论](README.md) · [项目配置](../r3/quickstart-and-uat.md) · [接入与关停](../r3/memory-integration-adr.md#10-服务端配置与启动接线)

## 无需安装 MemOS 的复核

从仓库根目录运行。离线计分读取历史回执，不调用外部服务。使用 Python 3.11 以上。后端测试用项目测试环境，前端用 Node 22。避免覆盖本轮回执，复跑另建临时目录。

~~~sh
export COMMERCIAL_MEMORY_CONFIG_PATH='' WECHAT_AGENT_AUTO_START=false
export DATABASE_URL=sqlite:// PENDING_ITEM_RECOVERY_ENABLED=false RESEARCH_JOB_WORKER_ENABLED=false
export LANGCHAIN_TRACING_V2=false LANGSMITH_TRACING=false
OUT=$(mktemp -d)
PY=backend/.venv311/bin/python
shasum -a 256 -c docs/r15/holdout/frozen.sha256
"$PY" scripts/r15_admission.py | diff - docs/r15/admission.json
"$PY" scripts/r15_secondary_check.py | diff - docs/r15/secondary.json
"$PY" scripts/r15_memos_review.py | diff - docs/r15/memos/score.json
for n in 100 1000 10000; do
  "$PY" scripts/r15_inheritance.py "$n" --holdout \
    --results "docs/r15/holdout/raw-$n.json" --output "$OUT/rank-$n.json"
done
(cd backend && .venv311/bin/python -m pytest -q tests/test_commercial_r15_memory.py \
  tests/test_commercial_memory*.py tests/test_commercial_closed_loop.py \
  tests/test_commercial_experience_review.py tests/test_commercial_business.py)
COMMERCIAL_CHECK_OUTPUT="$OUT/check.json" npm run check:commercial
~~~

`scripts/r15_admission.py --require-pass` 预期退出码为 2。当前证据不支持提升默认策略。脚本不改配置，缺少真人数据时保留待验。排序耗时会随机器变化，复核时比对输入摘要和逐题名次。单独的[断网演练](outage/README.md)需要 macOS 沙箱。[负载演练](load/README.md)使用临时 PostgreSQL。页面演练、旧页缓存边界见[浏览器回执](ui/validation.md)。

## 重新生成插件侧结果

需要 [MemOS 固定源码](https://github.com/MemTensor/MemOS/tree/3a16e5fe3048a209f722806f4123fa2e533588fd) 和[三层实验的独立依赖与模型](memos/README.md)。`PLUGIN` 指向源码下的 `apps/memos-local-plugin`，根目录已有匹配 Node ABI 的依赖。以下 `MODEL_PY` 为单独的模型解释器，`BGE` 为 BAAI/bge-large-zh 离线快照。原始万卡使用 Apple MPS，其他机器可切换 CPU。实验不使用个人插件数据库。

~~~sh
DEVICE=mps
for n in 100 1000 10000; do
  "$PY" scripts/r15_inheritance.py "$n" --holdout --build "$OUT/input-$n.json"
  "$MODEL_PY" scripts/r15_memos_batch.py --input "$OUT/input-$n.json" \
    --plugin "$PLUGIN" --model "$BGE" --device "$DEVICE" --output "$OUT/raw-$n.json"
  "$PY" scripts/r15_inheritance.py "$n" --holdout \
    --results "$OUT/raw-$n.json" --output "$OUT/new-$n.json"
done
# 仅限使用相同模型缓存和固定源码的上限诊断
"$MODEL_PY" scripts/r15_scan_control.py --plugin "$PLUGIN" --device "$DEVICE" \
  --output "$OUT/scan-control.json"
~~~

普通混合组将本地检索与同一 BGE 的余弦名次按 RRF 等权融合。插件原始组直接读技能排名。工作台辅助组只给本地可用候选少量名次加分。万卡对照在临时副本中向技能仓库的向量查找传入 `hardCap=10000`，原始对照用相同输入和存档排名。上限诊断默认从 Hugging Face 本地缓存读取 `b5d9f5c027e87b6f0b6fa4b614f8f9cdc45ce0e8`，不联网下载。两份结果均为离线排序。

[开发题](questions.tsv)和[独立题](holdout.tsv)分开。去掉 `--holdout` 只跑开发题。冻结清单覆盖排序、编码、试题构造、接口演练和计分脚本，不覆盖所有服务代码。后加的事实分流在服务入口执行。直接复跑旧排序仍可见初测误推，复跑现有接口则应对照修正后的回执。所有已公开题只能用于后续回归。

## 可销毁的 Product API 环境

**只允许全新、无业务数据、仅回环的独立实例。** 命令会写入合成内容，有的探针还会尝试删除。不要指向既有服务、真实账号、共享图或向量库。关闭临时服务和销毁目录是实验收尾步骤，不能用来证明服务自身已正确执行删除。

沿用[历史环境搭建步骤](../r6/20261124-memos-product.md)，源码改用上文固定提交。Java 21、Neo4j Community 5.26.6 带 APOC、Qdrant 1.15.3、Redis 7.2.8 和仅本机 Ollama 的 qwen3:0.6b 分开起空实例。使用仅回环且无其他访问者的临时测试网络，测试图库不启用持久凭据。为 Python 3.11 环境补齐对应依赖，本次另用 ollama 0.6.5、prometheus-client 0.26.0、pytz 2026.6、jiter 0.19.0、tenacity 9.2.1。预置 GPT-2 tokenizer 和 tiktoken 的 gpt2、cl100k_base、o200k_base 缓存。模型只读。服务脚本重建环境变量，用随机占位值，限制 Python 网络目的地。

先为各组件分配不同的临时端口。下列变量是实验路径和端口，分别在独立终端运行模型、Product 和演练。服务启动器按本次临时运行参数整理，已做健康检查。原始实测使用对应临时启动脚本。模型服务与 Product 路径使用各自的 Python 环境。

~~~sh
# 第一个终端
"$MODEL_PY" scripts/r15_bge_loopback.py --model "$BGE" --port "$EMBED_PORT"
# 第二个终端。UPSTREAM 指向固定提交根目录，先用原始源码
SRC="$UPSTREAM/src"
"$PRODUCT_PY" scripts/r15_product_server.py --src "$SRC" --deps "$DEPS" --deps "$SCHEMA_DEPS" \
  --hf-home "$HF_DIR" --tiktoken-cache "$TICKS" --product "$PRODUCT_PORT" \
  --bolt "$BOLT_PORT" --qdrant "$QDRANT_PORT" --embed "$EMBED_PORT" \
  --ollama "$OLLAMA_PORT" --redis "$REDIS_PORT"
# 第三个终端
"$PY" scripts/r15_product_trial.py --isolated-product-port "$PRODUCT_PORT" \
  --holdout --output "$OUT/product-original.json"
~~~

测试临时修复时，执行 `"$PY" scripts/r15_product_sandbox.py "$UPSTREAM/src" "$OUT/patched"`。脚本先核对文件哈希，只向单独的新目录写副本。在启用重排且缺查询向量时对问题补算一次向量。用 `SRC="$OUT/patched"` 重启独立服务，再将演练输出改为另一文件。省略 `--redis` 只用于降级对照。生成模型、调度、负载和提取结果会随执行变化，不能用单次耗时担保性能。

| 回执 | 复核要点 |
|---|---|
| [默认写入一](product-fine-1.json) · [默认写入二](product-fine-2.json) | 文件名沿用试验名，未显式指定写入模式。23.307 和 5.172 秒后均 HTTP 200 且记录为空 |
| [快速](product-fast-fast.json) · [精细](product-fast-fine.json) · [混合](product-fast-mixture.json) | 快速写入再分别查询。未开启 Redis。单记录探针沿用 llama.cpp 提供的 Qwen 向量，仅观察回执及删除。精细组未通过阳性对照 |
| [无队列](product-workbench.json) · [断开](product-disconnect.json) | 四岗工作台，切换 BGE。无队列时混合检索日志提示降级，不能认定全部能力生效 |
| [有队列原版](product-queue.json) · [临时修复](product-patched.json) | 开发题。原版在重排取首条向量时遇到空值。另见[服务端日志聚合](product-diagnostics.json)，告警按行计，未收录原始日志 |
| [修复版初测](holdout/product-patched.json) · [事实分流后](postfix-queue.json) · [无队列分流后](postfix-product.json) | 52 个合成问题，各做本地与增强两次诊断。末两组仅为已知题回归 |

删除探针见[单记录循环](../../scripts/r6_memos_product_cycle.py)及历史搭建步骤，增加 `--add-mode fast` 和 `--search-mode fast`、`fine` 或 `mixture`。按登记 ID、所属测试库、唯一标记、图和向量两侧以及保留对照逐项核实。不能证明唯一归属时停止定向清理。此次没有修改正式安装、向第三方发送项目材料或运行个人记忆导入。

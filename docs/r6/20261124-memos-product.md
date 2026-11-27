# MemOS 官方服务实测与删除核验

2026 年 11 月 24 日在独立本机端口启动固定提交的官方 MemOS API、Neo4j 和 Qdrant，通过 Anti-FOMO 的真实 HTTP 绑定写入合成招标经验。两次写入均取得可检索的 ID。**上游返回删除成功后，应用已搜不到该 ID，Neo4j 的节点也已经消失，但 Qdrant 仍保留向量和正文。** 在第二组仅对登记的 ID 做独立运维清理，并核对同项目另一条经验，才完成这条记录的跨存储清除。[完整回执](20261124-memos-product.json) · [请求模型与独立文本库前置复核](20261124-memos-contract.md)

## 逐项证据

| 阶段 | 原经验 | 同项目对照 |
|---|---|---|
| 写入与读取 | 两次独立写入耗时 18.525 秒和 21.880 秒，均按返回 ID 搜回。第二组在 Neo4j 查到 1 个节点，Qdrant 查到一个 1024 维向量，正文 258 字符并包含合成凭据号。另一个空 cube 搜索结果为 0。 | 独立清理前以快速模式新增一条不同凭据的经验，用时 1.180 秒。它有独立图节点、1024 维向量、159 字符的正文，查询可命中自己的 ID。 |
| 应用发出正式删除 | 两次上游均返回成功。第二组应用搜索中目标消失，Neo4j 精确查询为 0。Qdrant 返回同一 ID，正文 SHA-256 与删除前相同。 | 此刻尚未对对照记录执行任何删除。 |
| 独立运维清理 | 取得原写入回执，用该 ID 和本轮生成的 cube 双条件匹配 Qdrant。操作 73 完成后，Neo4j 和 Qdrant 均查不到原 ID。原问题只返回另一条合法经验。 | 独立清理前后均查到原图节点、原向量和相同的正文 SHA-256，按对照问题仍可搜回。 |

上游 `/product/get_memory_by_ids` 在目标尚可通过应用搜索且两个存储都存在时，也曾返回空数组。本次分别从图、向量库及应用查询核验。库外备份、日志、第三方部署的保留策略与数据清理仍须在各自环境单独审计。[逐次请求与三处读回](20261124-memos-product.json)

第三条全新合成材料使用与两次成功写入相同的 fine 提取路径，在此次设定的 512 个输出 token 上限下得到未闭合的 JSON。上游在 10.212 秒后返回 HTTP 200 和空列表，Anti-FOMO 给出 `invalid_provider_receipt`。本机两次成功写入也均超过绑定的默认 10 秒，本轮超时设置为 60 秒。这几条记录可定位异常和确定待测工况，生产超时值需要按真实流量测量。[失败样本及实测耗时](20261124-memos-product.json)

## 为什么需要独立回执

此固定版 `handle_delete_memories` 在显式 ID 分支调用树存储，返回一个成功状态。Neo4j Community 后端的这段代码执行图节点删除，未同步删除 Qdrant point。此次运行保留了这个上游行为。独立运维动作只针对新生成且已匹配的合成 ID。它未向应用绑定授予图或向量数据库的管理权限。[MemOS 上游删除处理](https://github.com/MemTensor/MemOS/blob/64388b50e2a15528bcdf032e65a1ac792bcf63ee/src/memos/api/handlers/memory_handler.py#L371-L474) · [Neo4j Community 图存储实现](https://github.com/MemTensor/MemOS/blob/64388b50e2a15528bcdf032e65a1ac792bcf63ee/src/memos/graph_dbs/neo4j_community.py#L940-L1075)

## 在独立环境复验

本次用原生进程、临时数据目录和未占用的回环端口，未启动个人容器。源码提交为 `64388b50e2a15528bcdf032e65a1ac792bcf63ee`，MemOS 包内部版本 2.0.33，`/health` 返回的 API 版本为 1.0.1。独立依赖、模型与数据文件在本轮峰值观测约 580 MiB，已有本机模型通过只读文件复用。关闭过程中，上游未启用的 RabbitMQ 调度器记录了缺失 `_io_loop_thread` 属性的异常，Uvicorn 随后正常退出。已复查六个专用端口全部关闭，并移除本轮临时运行目录。

1. 按同一提交解出上游源码。以 Java 21 启动独立 Neo4j Community 5.26.6，在此次新实例的 plugins 中启用发行包自带的 APOC。将 Bolt 和 HTTP 绑定到 `127.0.0.1` 的独立端口。用独立目录启动 Qdrant 1.15.3 原生服务，HTTP 和 gRPC 同样只监听回环地址，关闭遥测。两份发行包的 SHA-256 已进入回执。本次使用新建的无业务数据本机实例，以下流程会真实写入和删除合成数据。[Neo4j 原版发行包](https://dist.neo4j.org/neo4j-community-5.26.6-unix.tar.gz) · [Qdrant 原版发行包](https://github.com/qdrant/qdrant/releases/tag/v1.15.3)
2. 在一次性 Python 3.11 环境中准备该提交的依赖。本轮在 Anti-FOMO 后端现有依赖之外，向临时目录补充了 `qdrant-client==1.17.1`、`neo4j==5.28.3`、`grpcio==1.80.0`、`protobuf==7.34.1`、`chonkie==1.6.4`、`chonkie-core==0.10.1`、`jieba==0.42`、`nltk==3.9.4`、`rank-bm25==0.2.2`、`redis==6.4.0`、`pika`、`async-timeout` 等。词表先单独缓存到临时目录，包括 `gpt2` 的 tokenizer 文件及 tiktoken 的 `gpt2`、`cl100k_base`、`o200k_base`。运行时设 `HF_HUB_OFFLINE=1`、`PYTHON_DOTENV_DISABLED=1` 和 `NO_PROXY=*`。
3. 本机 Ollama 0.31.1 以已安装的 `qwen3:0.6b` 生成文本。其实测生成实例不提供 embeddings，另将同一已有 GGUF 只读交给 llama.cpp 8680，参数为 `--embeddings --pooling mean --alias local-review-vector --device none --threads 2 --ctx-size 1024 --parallel 1` 并指定临时监听端口。先用 `/v1/embeddings` 确认实际返回 1024 维向量。这种测试模型配置不用于推断真实中文业务的召回质量。
4. 启动 `python -m uvicorn memos.api.server_api:app --host 127.0.0.1 --port "$product_port"`。将 `PYTHONPATH` 指到固定源的 `src` 和独立依赖目录，`MEMOS_BASE_PATH` 和 `FILE_LOCAL_PATH` 指到新建的空目录。使用下表填写运行配置。本次在 Python 网络出口仅允许这些明确的回环端口，程序未获得云端或客户凭据。
5. 等待 `/health` 返回 healthy 后，从 Anti-FOMO 根目录运行下方的独立操作脚本。只传此次自行创建的三个回环端口。脚本创建随机项目、cube 和标记，不接受待删除 ID 参数。运维清理仅处理本轮生成且经图、向量和正对照验证过的一个 ID。若模型空提取，保留失败回执。用独立新案例复测。完成后关闭所有独立实例并清理试验目录。[可复运行的正负对照脚本](../../scripts/r6_memos_product_cycle.py)

| 配置 | 试验值 |
|---|---|
| `NEO4J_URI`、`QDRANT_HOST`、`QDRANT_PORT` | 仅指向两个新建实例的 Bolt 与 Qdrant HTTP 端口。Neo4j HTTP 仅用于运维独立读回。 |
| `OPENAI_API_BASE`、`MEMRADER_API_BASE`、`MOS_CHAT_MODEL`、`MEMRADER_MODEL` | 指向本机 Ollama 的 `/v1`，模型名称均为 `qwen3:0.6b`。使用临时的本地协议占位值。 |
| `MOS_EMBEDDER_BACKEND`、`MOS_EMBEDDER_PROVIDER`、`MOS_EMBEDDER_MODEL` | 使用 `universal_api`、`openai`、`local-review-vector`。`MOS_EMBEDDER_API_BASE` 指向隔离 llama.cpp 的 `/v1`，`EMBEDDING_DIMENSION=1024`。 |
| `MOS_MAX_TOKENS`、`MEMRADER_MAX_TOKENS` | 均为 512。 |
| `MOS_RERANKER_BACKEND`、`MOS_FEEDBACK_RERANKER_BACKEND` | 均为 `cosine_local`。 |
| `ENABLE_INTERNET`、`ENABLE_CHAT_API`、`MEMSCHEDULER_USE_REDIS_QUEUE` | 均为 `false`。 |

```sh
backend/.venv311/bin/python scripts/r6_memos_product_cycle.py --product-port "$product_port" --neo4j-http-port "$neo4j_http_port" --qdrant-port "$qdrant_port" --prove-isolated-cleanup --output /tmp/memos-isolated-result.json
```

## 在 Anti-FOMO 办理撤回与核销

1. 在记忆工作台撤销经验后，本地立即停止召回。有项目权限的复核人打开相应项目的「团队已审阅经验 → 已撤销」，可以查看单独的回执清单。清单只显示记录编号、对象数和状态，已撤回正文不会重新出现。仍待删除时，点击「按原对象编号请求远端删除」。同一笔删除只派发一次，上游应答后保持待核查。
2. 管理员在获准的存储环境里按同一绑定、项目与原操作核对图存储和向量存储，保留各自证据。将证据登记到现有私有服务端配置的 `reconciliation_grants`。需要 `memory_id`、`binding_key`、`operation_key`、`proof_ref`、带时区的 `expires_at`，以及 `confirmed_absent: true`、与原写入回执完全相同的 `inspected_remote_ids`、`graph_evidence_ref`、`vector_evidence_ref`。此类凭证的 `remote_ids` 留空，它用于登记发现的远端对象。两项 evidence ref 分别指向可复查的独立核验记录。
3. 空间编辑者或负责人在已撤销页填写凭证编号并核对。服务端检查凭证授权、有效期、绑定、操作和完整对象集合，核验通过后才显示「远端已确认删除」。旧账本中只有 `deleted` 的 MemOS 行会重新列为待核查，旧对账号也可能只是曾用于找回写入 ID。对完全没有写入 ID 的历史不确定记录，可以按原操作查两套存储，以空的 `inspected_remote_ids` 和两份独立凭证核实缺席，结果记为「已取消」。从未发布的经验或派发前已取消的记录沿用原状态。
4. 负责人重新打开已退出的空间，面板重新列出仍须对账的记忆投影，历史退出时的清单另外保留。核销后待办消失。已退出空间仍可办理原号核验，工作台没有跨库批量清理命令。已有的离线归档仍是当时的快照。新生成的负责人归档会纳入更正后的待办。

正式服务实测和应用测试使用各自独立的合成记录。实机回执的 `operator_verified_cycle.isolated_operator_cleanup` 记录目标 ID 在两套存储中的前后对照，以及同 cube 的另一条正对照。应用专项覆盖旧回执有 ID、旧回执无 ID、缺失单侧证据、对象错配、重复删除、退出当时及重新打开后的待办。[实机回执](20261124-memos-product.json) · [应用回归](../../backend/tests/test_commercial_memos_absence.py) · [授权凭证校验](../../backend/app/services/commercial_memory_config.py)

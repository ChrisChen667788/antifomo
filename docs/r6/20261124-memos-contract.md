# MemOS 本地接口与文本记忆复核

Anti-FOMO 当前的项目记忆绑定与固定版 MemOS 2.0.33 三项请求模型兼容。实际调用了现有 `MemOSCoreProvider`、上游 Pydantic 模型、上游文本记忆实现及上游按 ID 删除处理函数，使用一条合成招标资料和同一个固定项目。独立进程的网络连接全部禁用。[逐步回执](20261124-memos-contract.json) · [复核脚本](../../scripts/r6_memos_contract_review.py)

| 操作 | 实测到了哪一步 |
|---|---|
| 写入 | 现有绑定构造 `/product/add` 的 JSON，上游 `APIADDRequest` 接受全部字段。验证同步模式、writable cube、空对话历史和操作号。上游 `NaiveTextMemory` 写入显式文本，绑定从符合 `MemoryResponse` 的合成外层返回读出原 ID。 |
| 检索、重开 | 现有绑定构造 `/product/search` 的 JSON，上游 `APISearchRequest` 接受全部字段。上游文本引擎按查询词排名。在新建实例重新加载磁盘文件后，绑定仍从 `SearchResponse` 的指定 cube 中读出同一 ID。 |
| 删除、重开 | 绑定仅提交登记的 ID 与 writable cube。真实的上游 `handle_delete_memories` 处理 `DeleteMemoryRequest`，使用薄适配将树存储的方法名映射至上游独立文本引擎的删除方法。再次查询无结果，重新落盘并另建实例读回后仍为零条。 |
| 拒绝情况 | 写入模式非法、搜索数量为零、删除请求中的会话别名互相矛盾，均被上游正式请求模型拒绝。切换项目后，Anti-FOMO 在发出请求前拒绝读取。 |

模型正常从固定源码导入。复核时先将快照中 383 个 Python 文件与下载的同一提交归档逐项汇总比对，再将整个 Python 源码树摘要固定在复现脚本。独立文本实现由程序按记录显式添加，该前置步骤仅涵盖显式文本。后续对跨进程 HTTP、实际提取与检索的验证已另行归档。真实重排质量与部署成本仍需目标团队评测。写入和检索响应的内部字典由本地测试组成，上游对应的外层响应只要求列表或字典，嵌套业务字段由绑定再校验。[固定源码与请求模型](https://github.com/MemTensor/MemOS/blob/64388b50e2a15528bcdf032e65a1ac792bcf63ee/src/memos/api/product_models.py)

## 首次启动记录及后续实测

在本轮后续工作中，已另建完整原生服务，发现删除成功后向量库仍保留正文，并演练了单条定向清除。[完整 HTTP 与跨存储复测](20261124-memos-product.md)

首次尝试按正常路径初始化 `/product` 路由。在空配置中，`InternetRetrieverConfigFactory` 首先报告缺少 reader 的模型名和 API 地址。使用隔离占位地址补齐后，启动继续到缺失的 `qdrant_client`。上游默认 Compose 同时部署 Neo4j 和 Qdrant。真实检索另需配置可用的嵌入、读入和重排组件。此次尝试未连接这些服务，也未启动用户容器。业务投用仍应在获准实例核对写入、召回质量和撤销后读回。[路由初始化](https://github.com/MemTensor/MemOS/blob/64388b50e2a15528bcdf032e65a1ac792bcf63ee/src/memos/api/handlers/component_init.py) · [默认部署依赖](https://github.com/MemTensor/MemOS/blob/64388b50e2a15528bcdf032e65a1ac792bcf63ee/docker/docker-compose.yml)

上游按 `memory_ids` 删除的处理分支把 ID 列表交给底层存储。这个分支未把 `writable_cube_ids` 交给底层，也未返回各 ID 的影响行数。线上接收一个成功状态，仍需结合本地原始写入回执、受控的实例与项目绑定，以及目标端按登记 ID 的独立读回来确认物理删除。此次在单一合成项目的磁盘文件上完成了删除后读回。[上游删除分支](https://github.com/MemTensor/MemOS/blob/64388b50e2a15528bcdf032e65a1ac792bcf63ee/src/memos/api/handlers/memory_handler.py#L371-L474)

## 复现

使用已有项目后端环境。以下四项补充依赖安装到独立临时目录，版本取自上游锁文件。将源码路径替换成已解压的固定提交，并为新回执选择尚不存在的文件。

```sh
deps_dir="$(mktemp -d)"
uv pip install --python backend/.venv311/bin/python --target "$deps_dir" --no-deps 'concurrent-log-handler==0.9.29' 'portalocker==3.2.0' 'prometheus-client==0.23.1' 'ollama==0.5.0'
env -i PATH=/usr/bin:/bin LANG=en_US.UTF-8 PYTHONPATH="$deps_dir" backend/.venv311/bin/python scripts/r6_memos_contract_review.py --source /path/to/MemOS-64388b50e2a15528bcdf032e65a1ac792bcf63ee --output /tmp/memos-contract-review.json
```

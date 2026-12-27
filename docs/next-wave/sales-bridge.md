# 负责人只读核对商机和冻结预测

3.9 和 3.10 可直接读取已有本机团队服务。无需逐条复制商机编号或手动解压归档。只使用 GET，不登录、建快照、转派、修改商机或联系客户。服务未开启或需要纯文件核对时，使用[离线方法](forecast.md)。

## 操作

在受信任的本机终端运行。下列变量表示仓库绝对路径、已确认归属于该服务的本机端口、本人空间及账号 UUID。脚本不发现端口，只连接 127.0.0.1，不使用代理、不跟随跳转。每次仅在终端隐藏输入已有会话的令牌，不能通过命令参数、文件或环境变量提供令牌。请先核实本机端口归属，HTTP 回环连接不能鉴别服务身份。账号必须具备该空间的 owner 权限。

```sh
sales_review() {
  "$REPO/backend/.venv311/bin/python" -B "$REPO/scripts/next_wave/sales_bridge.py" \
    --port "$PORT" --space "$SPACE_UUID" --actor "$USER_UUID" "$@"
}

sales_review --prepare
sales_review --contacts "$LEDGER"
sales_review --pin "$OPENING_UUID"
sales_review --baseline "$PIN" --closing "$CLOSING_UUID" --contacts "$LEDGER"
```

1. 第一条输出可见快照索引和空台账。在受控目录保存这一份 JSON，自行填入 `ledger.rows` 中已经核验的接触凭证。保留原 `actor_id`、`space_id` 和 `projects`，其中包含当前负责人、客户和项目版本。联系记录采用[接触台账](forecast.md)契约，`customer_id` 须为该商机的 `account_id`。可将完整输出或单独的 `ledger` 对象作为 `$LEDGER`。
2. 第二条返回需回访、缺少核验、尚在窗口和已关闭状态。用 `opportunity_id` 回到商机。可按离线规则加 `--thresholds`。未提供台账时不推断接触时间。原生接口没有同等的双人核验接触记录，仍需获授权的人工台账。
3. 在结果产生前，第三条从现有快照提取本人视图的编号、准确时间、空间、用户与内容摘要。单独保留这份小型 JSON 为 `$PIN`。它不包含预测正文，不会创建新的业务快照，不能证明选择时点或文件真实性。
4. 第四条只用冻结预测，按币种分别对照实际结果。可加 `--reasons` 提供与期末失单证据绑定的原因分类。已有事先记录的时间时，也可用 `--opening "$OPENING_UUID" --cutoff "$AS_AT"` 代替 `--baseline`，但缺少原视图摘要比对。

## 保护范围

- 读取前后复核 `/api/me`、空间商机列表、逐项负责人、客户、版本与组合视图。核对过程中撤权、退出会话、改派、项目变化或旧台账不匹配时，整份结果作废。命令失败退出码为 2，不回显服务响应。已输出的资料不能远程收回。多次读取不等于数据库原子快照。
- 只有提取基线和复盘时才调用原生 `pilot/archive`。接口会返回整个授权空间归档，脚本在内存中读取两次，只解析清单和当前负责人选中的快照，核对清单摘要、视图摘要及两次结果。归档上限 32 MiB，最多 20,000 个条目，单份 JSON 上限 12 MiB，商机上限 10,000。脚本不保存归档、凭据或报告。终端输出含业务标识及汇总金额，勿提交到代码库。

## 定向验证

```sh
PYTHONPATH=backend:backend/tests:scripts:scripts/next_wave \
  DATABASE_URL=sqlite:// WECHAT_AGENT_AUTO_START=false WECHAT_URL_SEARCH_ENABLED=false \
  backend/.venv311/bin/python -B -m pytest -q -p no:cacheprovider scripts/next_wave/test_sales_bridge.py
```

原生集成使用临时迁移的 SQLite、FastAPI 测试客户端、合成账号和两期快照。失单样例的预测减签约为 80.00 CNY，内部编辑不重置接触计时。另测权限不足、会话撤销、改派、旧台账和变化的基线摘要。同一套核对还用独立 Uvicorn 随机回环端口和本机 HTTP 客户端复跑。跳转与代理限制用替身验证。未连接现有团队服务、真实客户或外部渠道。

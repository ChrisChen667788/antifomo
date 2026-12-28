# 4.17 / 4.19 · 扫描件分栏检索与团队复核

此入口只挂载在 [V4 隔离候选服务](../../scripts/next_wave/team_candidate.py) 的 `create_app(4)`，默认工作台仍使用[只读校读](native-scan.md)。开发演练需使用已迁移的独立团队库、原应用签发的有效登录会话，以及有明确项目岗位的已核验组织成员。登录、组织建档、项目授权和原卷入库沿用原服务。

```sh
# 限本机。DATABASE_URL 应事先指向获准的隔离开发库。
PYTHONPATH=backend:scripts/next_wave COMMERCIAL_TEAM_MODE=true \
  WECHAT_AGENT_AUTO_START=false WECHAT_URL_SEARCH_ENABLED=false \
  backend/.venv311/bin/python -c 'import uvicorn; from team_candidate import create_app; uvicorn.run(create_app(4), host="127.0.0.1", port=8394)'
```

## 一次复核的顺序

接口为 `POST /api/commercial/opportunities/{oid}/review-lab/scan-team`，携带原生 Bearer 会话。不得把令牌写进扫描清单。

1. 发送 `{}` 获取本人的 stamp、核验通过并登记该项目的 teams、可见完整 volumes 及可复核 batches。没有有效企业身份时不列出批次。暂不支持外部伙伴评审。
2. 作者提交 submit。需要销售、售前或经理写入岗位。command 完整沿用 [inspect 输入](native-scan.md)。服务端重新校验图片与清单。任何预填 votes 都会被拒绝，包括原离线工具中几何绑定正确的票。组织成员的选择必须通过本人登录提交。
3. 参与人各自用 open 读取当前 revision，按 target 提交 vote。需要组织经理或复核员身份。不得用作者本人、同一人的其他账号或第一位复核员的其他账号代签。第一票对其他人隐藏选择。两票相同进入 agreed，两票不同进入 needs_third，第三名独立人员判定后为 adjudicated。版本冲突请重新读取，网络重试使用原请求键。
4. 检索以批次为界，默认 channel 为 body，含正文与编号。note 使用单独的批注索引，结果标记 commitment=false。按 Unicode 兼容归一、大小写折叠和连续空白归一匹配短语。不将任何复核结论变成正式承诺、签发或通知。

字段示例中的文件、标识与摘要是占位符，调用时使用真实的已获权输入。

```json
{
  "action": "submit",
  "organization": "<teams 中的组织 UUID>",
  "command": {
    "action": "inspect",
    "stamp": "<当前用户的 stamp>",
    "lot": "A",
    "start": 1,
    "manifest": "<scan/1 原始 JSON 字符串>",
    "files": {"page.png": "<PNG 的 Base64>"}
  },
  "idempotency_key": "<本次提交的唯一请求键>"
}
```

```json
{"action":"open","batch":"<批次摘要>"}
```

```json
{"action":"search","batch":"<批次摘要>","channel":"note","term":"现场复验"}
```

```json
{"action":"vote","batch":"<批次摘要>","target":"<区块摘要>","choice":"reject","expected":1,"idempotency_key":"<新的请求键>"}
```

## 记录、回收及边界

- 服务器以当前会话、团队自然人映射、岗位及身份阶段号认定复核人。沿用原生项目、来源、标包授权。读取、检索、投票和幂等重放均重新核对。前端给的账号、代号或离线选择不能代替身份。
- 每批 1 至 160 个文字块，最多 500 个意见事件。保存有序索引、转录文本、页码、旋转、标注坐标、图像与原卷摘要、分轮历史和人员凭据。工作记录含敏感正文，限授权库。图片不写入复核记录。
- 作者失去相应权限后批次停止展示。复核人离岗、授权过期或标包授权清单整体替换后，依赖失效票的轮次需重新复核。已失效意见仍保留在原修订中，业务视图隐藏其人员和选择。经理按原生授权规则可跨当前项目标包。
- 图片和 PDF 的对应关系仍由经办人指定。系统复算图片、清单和区块摘要，不能证明图中内容与原卷完全相同。人员身份依据组织目录，未连接第三方身份核验。
- 复核入口对当前用户可见的批次进行范围筛选。人工手写区由上传者声明。未验证大规模跨节点投票压力、外部身份源或生产级手写识别效果。

## 隔离验收

```sh
PYTHONPATH=backend:backend/tests:scripts/next_wave DATABASE_URL=sqlite:// \
  WECHAT_AGENT_AUTO_START=false WECHAT_URL_SEARCH_ENABLED=false LLM_PROVIDER=mock \
  RESEARCH_JOB_WORKER_ENABLED=false PENDING_ITEM_RECOVERY_ENABLED=false \
  backend/.venv311/bin/python -B -m pytest -q scripts/next_wave/scan_team_acceptance.py
```

测试用进程内 ASGI 请求，登录合成团队、登记组织、导入合成 PDF、校验真实 PNG 字节，验证正文与批注分离、同人多号、作者自审、意见分歧与第三人裁定、旧版本重放、撤权再授予、离线票拒绝和权限到期。

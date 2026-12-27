# 旧引用兼容预演

输入必须来自已授权的、同一时间点导出的项目登记簿。用 `GET …/reference-ledger` 的完整响应作为 ledger，space_id 与 project_id 填原空间和商机的规范 UUID。工具不接收凭据。含原文的登记簿不要加入 Git。

```json
{
  "projects": [{"space_id":"空间 UUID","project_id":"项目 UUID","ledger":{}}],
  "legacy": [{"space_id":"空间 UUID","project_id":"项目 UUID","lot":"A","document":"文档 SHA-256"}]
}
```

- 运行 `backend/.venv311/bin/python scripts/next_wave/references.py plan export.json`。bare_document 为真表示旧记录缺少定位 ID。同一文档有多个定位时转人工，可按原回执补 ref 与 expected_text 限定，禁止按第一条自动选择。索引未完整重建、撤回或文字摘要变化都不出迁移地址。
- 将同一批 projects、某一候选 address 和按 Unicode 码点计算的 start、end 放入一个对象，保存为 check.json。运行 `backend/.venv311/bin/python scripts/next_wave/references.py check check.json`。必须完整提供空间、项目、标包、快照修订、定位与原文摘要。切换用户或重建登记簿后应重新导出。只生成供原生接口再次鉴权的请求体。
- 回退只需丢弃候选清单，原登记簿没有写入。离线工具依赖用户提供的空间归属，无权确认身份或授予读取权限。当前实现为过渡预演。正式的新版服务端协议、强制停用旧 API、存量历史库批量切换和跨节点回滚仍未上线。

单元测试包含同名文档跨空间绑定、缺字段、重复、撤回与正文变化。设置 AF_REFERENCE_EXPORT_TEST=1 后，隔离应用测试重建索引、读取重复句子的第二处并撤回，原请求再读收到 409。

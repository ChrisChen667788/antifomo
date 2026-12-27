# 跨页条款与分包证明复核

两个离线工具都读取登录后 `GET /api/commercial/opportunities/{oid}/bidroom/volumes` 的当前可见 JSON。原有工作流见[长卷与证明](../next/v3-volumes.md)。只处理当前已经获准查看的项目，不需要提供登录令牌。使用受控本地目录保存导出，避免把原始材料放进版本库。

## 逐行核对跨页来源

适用于带明确表号、行号和续接标记的文本型表格。把需要复核的同一行各段在 `volumes[].rows` 中的引用按页顺序列到对照文件。下例为结构示意，尖括号内容替换为实际导出值。

```json
{
  "basis": "<顶层 basis>",
  "revision": 9,
  "groups": [
    {
      "volume": "<卷 UUID>",
      "lot": "A",
      "column": 3,
      "refs": ["<页末行 ref>", "<下一页首行 ref>"]
    }
  ]
}
```

```sh
backend/.venv311/bin/python scripts/next_wave/clauses.py --volumes "$VOLUMES_JSON" --plan "$PLAN_JSON"
```

- 每组选择 2 至 100 页，上限 1200 组。列从 1 起算，前两列固定为表号与业务行号，需接续的正文列由 `column` 指定，其余各列必须一致。只接受明确的半角或全角竖线分隔、各列非空的结构。
- 例如上一页末行为 `T1 | 4.2 | 需提交完整报告，续下页 | 3份`，下一页首行为 `T1 | 4.2 | 接上页：含部署说明 | 3份`。中间页须同时满足承上、启下。英文标记支持 `continued on next page` 与 `continued from previous page`。每页重复表头时，在组内额外给出与正文一一对应的 `headers` 行引用。要求每页首行表头一致，正文紧接其后。
- 不合并页号跳跃、漏页、分册不可读、引用不一致、表头变化、非边界行、缺少承接标记、条件列变化及可识别的否定、例外或多段数字边界。检查失败记作 `manual` 并给出固定原因。字段结构非法或范围不符时整次拒绝。解析器不推断合并单元格、扫描件、任意表格布局或所有自然语言矛盾。
- 候选条款逐段列出整卷页码、分册序号、分册物理页、分册内原始提取行序号、行引用、文件与行文本摘要。行序号不等同于版面行号。默认命令不输出正文，明确需要在授权环境内阅读时才加 `--include-text`。候选不继承批准结果。

## 按标包复核证明与缺口

一份证明标注适用 A、B 两包时，两包仍须分别完成服务端作答、独立复核及本地材料使用确认。先用空的 `entries` 数组看缺口，再填入实际已存在的逐包确认记录。脚本不生成有效授权。

```json
{
  "basis": "<顶层 basis>",
  "revision": 9,
  "entries": [
    {
      "id": "<本次独立确认 UUID>",
      "volume": "<卷 UUID>",
      "lot": "A",
      "ref": "<当前条款 ref>",
      "proof": "<证明 UUID>",
      "digest": "<证明文件 digest>",
      "reviewer": "<本条服务端 review.actor>",
      "expires": "2027-01-31T17:00:00+08:00",
      "decision": "confirm"
    }
  ]
}
```

```sh
backend/.venv311/bin/python scripts/next_wave/clauses_lots.py --volumes "$VOLUMES_JSON" --ledger "$LEDGER_JSON"
```

1. 输入当前状态清单，撤销记录以 `revoke` 替代原确认。每条只对应一卷、一包、一条款和一份证明。确认编号不得重复，同一组合禁止多条冲突记录。旧版本、串包、错误文件摘要和不存在的引用拒绝处理。
2. 只核对服务端本条 `check.match` 选中的证明组合，续发链中各份证明仍须逐一核对。先校验主责、作答人与独立复核、证明可用性，再校验投标主体、出具方、产品、委托、标包范围与撤销状态，最后核对逐包确认和有效期。不能通过本地登记覆盖服务端的拒绝。
3. `volume_index` 为导出卷顺序，`owner_index` 是本次复核按首次出现分配的匿名责任人编号，不跨批沿用。按页码和行引用回到原卷确定经办人。负责人缺失、应补证明、需复审、分包确认缺失、确认过期等分别提示。仅对照通过的条款计入 `matched`，不能当作发布或签发许可。

离线工具只核验导出中的范围、版本与声明，不鉴定本地 JSON、原件或签章的真实性。授权有截止时按当前时间检查，撤权不会自动同步到旧文件。登记更正、换版、岗位调整或授权变化后应重新获取当前授权投影。每个输入文件限 12 MiB，不支持符号链接。

## 验证

```sh
backend/.venv311/bin/python -B -m pytest -q scripts/next_wave/test_clauses.py scripts/next_wave/test_clauses_lots.py
cd backend
AF_CLAUSES_EXPORT_TEST=1 DATABASE_URL=sqlite:///:memory: WECHAT_AGENT_AUTO_START=false WECHAT_URL_SEARCH_ENABLED=false .venv311/bin/python -B -m pytest -q ../scripts/next_wave/test_clauses_export.py
```

单元与命令行测试 39 项。另两项以迁移后的隔离 SQLite 和真实应用接口执行，动态生成两册 PDF，验证整卷第 1、2 页分别来自不同 PDF 的物理第 1 页。第二项在两个包分别提交并复核同一份证明，仅登记 A 包使用确认，B 包仍列为缺口。全部为合成材料，未验证真实采购文件与客户授权。

# 正式响应与证明引用候选

当前提供只读提取器 [commercial_formal_candidates.collect](../../backend/app/services/commercial_formal_candidates.py)。调用签名为 `collect(db, actor, oid) -> list[dict]`。本模块不写入引用表，不改签发、证明、标包或项目状态。调用方必须在使用前以当前登录人重新读取。成功表示能定位引用，不能据此认定整包合格、证明已批准或可对外签发。

## 来源和权限

1. 用 `commercial_business._opportunity(..., "reviewer")` 校验项目和来源。由 `commercial_work_record.documents` 在当前空间和项目下查找已有正式响应书，仅取所属标包 ID。
2. 逐包调用 `commercial_r12_bid.read` 重新检查标包、条款、材料、来源和历史依赖。以这次读取的有效条款为准，跳过已退役条款。未提交过正式响应书的包不生成虚拟条款。
3. 正文来源由 `commercial_intelligence.get_signal` 和 `get_evidence` 双读，复核空间、来源、当前修订、原文摘要、段落编号和字符范围。原始 HTML 与规范正文摘要不同时不推算字符位置。附件用 `commercial_signal_evidence.attachment` 授权取回，并比较 `latest_attachment` 的修订、实际字节摘要和提取文本中的唯一原句落点。
4. 只读取评估实际选择的证明。项目知识条目另经 `commercial_knowledge.pinned` 复核指定修订、当前可用性、项目使用范围和来源。未选证明时保留待核位置，不从其他材料自行补齐。任何现有读取路径的权限拒绝直接向调用方传播，不返回部分候选。

## 输出契约

| 字段 | 含义 |
| --- | --- |
| source_kind | `formal_clause` 为条款原句，`formal_proof` 为已选证明的一项来源或待核位置 |
| legacy_key | 64 位十六进制摘要。域 `antifomo:formal-reference:v1`、来源类型、空间、项目、标包、条款 ID、来源槽序号。评估和复核不改变该槽身份，换源后须重新比较各摘要 |
| document_digest | 可核对的原文 UTF-8 摘要或附件字节摘要 |
| text_digest | 唯一引用原句的 UTF-8 摘要，不调整空格、标点和否定词 |
| locator_digest | 正文按来源、修订、原段、页码和字符起止位置计算。附件按附件 ID、版本、页码及已提取文本中的字符起止位置计算。起点计入、终点不计入 |
| reason | 空串表示可定位。其他原因清空以上三项材料摘要，保留槽位键供待核 |

可能原因包括 `missing_proof`、`proof_stale`、`missing_text`、`missing_location`、`missing_document`、`conflict_location`、`conflict_document`、`source_changed`、`normalized_body_unavailable` 和 `inactive`。重复出现且无法唯一定位的短句按冲突处理。知识来源若仅有旧迁移记录、没有可核对的段落定位，保留待核。

## 隔离测试

在仓库根目录运行下列命令。启动数据库和夹具迁移数据库各自独立，退出后清理临时数据库。

```shell
cd backend
.venv311/bin/python -B - <<'PY'
import os, subprocess, sys, tempfile
with tempfile.TemporaryDirectory(prefix="af-formal-") as folder:
    env = dict(os.environ, DATABASE_URL=f"sqlite:///{folder}/bootstrap.sqlite",
               COMMERCIAL_TEAM_MODE="true", WECHAT_AGENT_AUTO_START="false",
               PYTHONDONTWRITEBYTECODE="1")
    sys.exit(subprocess.call([sys.executable, "-B", "-m", "pytest", "-q",
        "-p", "no:cacheprovider", "tests/test_commercial_formal_candidates.py",
        "--tb=short", "--disable-warnings"], env=env))
PY
```

[测试](../../backend/tests/test_commercial_formal_candidates.py)通过真实团队 HTTP 入口建立合成标包、评估、附件和经审知识证明，再用同一临时库调用提取器。覆盖引用完整性、缺证明、授权撤销、文档摘要或位置变化、附件换版及知识条目引用。不会向生产库迁移数据。

# 交付条件与三卷归档核验

从已授权的应答协作界面保存最新协作返回、原始签发包及同一次包下载的 X-Manifest-Digest。交接人核对原件后，把对应的章节 ID 分为交付范围、排除项、验收条件三组。示例的占位 ID 须替换为当前快照内的真实值。

```json
{"lot":"L","receipt":"r","scope":["scope-section"],"exclusions":[],"acceptance":["acceptance-section"]}
```

```sh
backend/.venv311/bin/python scripts/next_wave/release_archive.py view.json terms.json --manifest "$MANIFEST" --package response-package.zip
backend/.venv311/bin/python scripts/next_wave/release_archive.py view.json terms.json --manifest "$MANIFEST" --package response-package.zip --expected "$SNAPSHOT" --restore-to restored.zip
```

首次运行校对版本、分包、签发回执、双人复核、失效时间、冲突、文件格式、数量、摘要与次序。由交接人留存首次输出的 snapshot 值，第二次用它作为 SNAPSHOT。只允许写入新文件，按固定文件名从归档流重建，不解包到文件系统。无法恢复丢失的原始字节。

摘要绑定签发快照与经办人选定的章节，不等同于签署时对章节分类的批准。离线读取不能得知上次导出后的撤回。每次交接前重新取得授权快照并由人员核对，禁止据此自动发送、接收或执行合同承诺。单包最大 64 MiB。

## 隔离验证

16 项正反例涵盖撤回、到期、审核人相同、标包错误、重复归类、接收人改变、未解差异及追加内容。集成验收复用真实协作接口的下载响应和同一次批准后的清单。

```sh
PYTHONPATH=backend:backend/tests:scripts:scripts/next_wave DATABASE_URL=sqlite:// AF_ARCHIVE_EXPORT_TEST=1 AF_R15_REAL_PDF=1 WECHAT_AGENT_AUTO_START=false PENDING_ITEM_RECOVERY_ENABLED=false RESEARCH_JOB_WORKER_ENABLED=false backend/.venv311/bin/python -B -m pytest -q scripts/next_wave/test_release_archive_export.py
```

本机 LibreOfficeDev 26.8.0.0.alpha0 将合成三卷转成 2、2、1 页 PDF，完整 7 个文件重建后一致。无商业客户资料，未验证其他办公软件。

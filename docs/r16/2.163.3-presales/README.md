# 2.163.3　售前补件与签发核对

2026 年 12 月 16 日。两次隔离浏览器对照都采用同一业务情形。售前在 02 包发现审计报告还缺供应商授权页，须把该子项登记为「尚无证明」，并把要求和补件时间交给负责同事。01 包的材料和签发独立处理。账号与商机由脚本新建。

| 记录 | 从 02 包条款列表到确认派工 | 业务写入 | 出口 |
|---|---:|---:|---|
| [2.163.2 原界面](baseline/report.json) | 10 次 | 2 次 | 1 个缺口、1 条分派、禁止签发 |
| [2.163.3 候选界面](candidate/report.json) | 5 次 | 1 次 | 1 个缺口、1 条分派、禁止签发 |

每次触发按钮、展开区域、选择一个选项或填写一个字段记为一步，不统计登录、选包、滚动或键盘字符数。两次均实测写入并回读责任人、说明、期限和标包。旧路径需要先保存判断，再重复说明并派工。新版一次填写，缺口、补件人和期限在同一响应簿版本入库。这里的 50% 降幅只适用于该任务的控件操作数。真实新人用时、求助率和试用达标率仍需分别测量。

## 如何办理

1. 进入「商机档案 → 售前与投标 → 标包响应编审」。先核对响应标包。原标包已不可用时须重新选择，响应与所选标包身份冲突时停止展示。用「只看阻碍签发的子项」缩小范围，结合「只看变更」查看交集。未登记条款等整包事项另见截标检查。
2. 在未判断、未派工的子项展开「缺材料，直接派工」，核对当前包、子项和本机时间的截标日期，填写补证负责人、补证期限、所缺材料及要求，再选「登记缺口并派工」。原有判断、分派和复核不可通过此入口覆盖。须有编辑权限、接收人有项目访问权、采购原句定位明确，期限须晚于当前时间且早于截标。若无合适期限，回到常规入口核实。[桌面派工](candidate/dispatch.png) · [窄屏派工](candidate/dispatch-mobile.png)
3. 从具体子项、补证队列或截标检查进入「证明与澄清」，核对原句和补证要求。已经分派时由指定责任人提交证明，另一人核验。原文变更先回到原条款重新定位。缺证未处理不得签发。[子项核对](candidate/proof.png)
4. 截标检查保留全文，可跳到指定应答段落或引用目录，再逐段前后核对。对照包号、标包与响应簿版次、独立审阅人及正文哈希，确认后才能签发。版次、身份或正文变化时须重新核对。浏览器用 01 包一份已撤回的响应稿测试，确认页全文重算 SHA-256 匹配，签发人与正文作者不同，重新签发后旧回执仍无效。[签发复核](candidate/review.png) · [窄屏目录定位](candidate/review-mobile.png) · [新旧回执](candidate/publication.png)

## Word 与 PDF 样件

模板第 2 版从签发时确定。条款标题、原句、应答、定位及答疑尽量同页，下一条独立分页。既有回执继续使用原版模板，禁止用错误模板版次覆盖已核读成品。样件来自独立的六条款长文测试，与上述页面的两条款商机分开。

| 交付文件 | 旧版分页情况 | 新版分页情况 |
|---|---|---|
| 业务响应摘要 [Word](artifacts/bid_summary.docx) · [PDF](artifacts/bid_summary.pdf) | 2 页，6 条同页完整 | 2 页，6 条同页完整 |
| 逐条技术应答 [Word](artifacts/bid_technical.docx) · [PDF](artifacts/bid_technical.pdf) | 2 页，第 4 条的定位行单独到第 2 页 | 2 页，第 4 条整体到第 2 页，6 条同页完整 |

[新样件回执](artifacts/receipt.json)和[逐项页码](pages.json)可与[旧样件](../2.161.2-proof/receipt.json)复核。四份新文件按各自回执核对 SHA-256，两种模板指向同一业务签发号。第 2 条重复的长文用于分页压力测试。已检查 LibreOffice 输出的 4 个渲染页、中文字体和 PDF 文本。单条内容超过整页或在其他软件重新排版仍可能换页，实际提交前仍需核读。

## 工程复验

- [浏览器用例](../../../scripts/r16_presales_review.mjs)用无头 Chrome、1440 和 390 CSS 像素视口完成六处画面核对。页面异常和整页横向溢出均为零。未操作桌面或个人账号。
- [后端补件与模板用例](../../../backend/tests/test_r16_presales.py)覆盖过期、截标、不能代他人补证或自审、缺口与分派同次落库、并发与重复提交、原版模板读取和新模板拒绝错误版次。独立执行真实转换与证明测试 5 项均通过。
- 前端标包、签发、证明与影响范围五个测试文件 17 项通过。专项 TypeScript 与 ESLint 通过。试验结果不构成电子签章、正式投标或真人试点记录。

从工程根目录运行。对照旧版需要本机原始 2.163.2 交接 ZIP 放在 `output/r16/Anti-FOMO-commercial-native-2.163.2.zip`。脚本先核对整包 SHA-256，仅将其 src 复制到隔离的旧版浏览器环境。两个实例均使用本版服务、独立数据库和相同夹具，旧界面仍走旧的两次提交。只有新版用例执行签发和两档视口核验。真实转换另需已配置的授权中文字体、LibreOffice 和 Poppler。

```bash
export WECHAT_AGENT_AUTO_START=false NEXT_TELEMETRY_DISABLED=1
node scripts/r16_pipeline_ui.mjs --presales --baseline
node scripts/r16_pipeline_ui.mjs --presales
python3 scripts/r16_presales_pages.py
(
  set -e
  temp="$(mktemp -d)"
  cd backend
  export DATABASE_URL="sqlite:///$temp/isolated.sqlite" LANGSMITH_TRACING=false
  AF_R15_REAL_PDF=1 AF_PUBLICATION_RECEIPT="$temp/samples" \
    .venv311/bin/python -m pytest -q tests/test_commercial_bid_publication.py tests/test_r16_bid_proof.py
  .venv311/bin/python -m pytest -q tests/test_r16_presales.py
  cd ..
  python3 scripts/r16_presales_pages.py "$temp/samples"
)
```

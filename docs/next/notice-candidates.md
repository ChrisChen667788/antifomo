# 历史采购公告与附件引用候选

[候选服务](../../backend/app/services/commercial_notice_candidates.py) 提供只读函数 `collect(db, actor, oid)`。仅提取单个真实项目当前关联的采购信号，以及该信号下获准查看的历史修订与已登记附件。无外部请求，无原件下载，无写入。暂未切换正式接口或替代原投标核对的标包行映射。

## 范围与权限

- 用 `project_list` 取得项目，在退出时复核来源、项目及版本。校验空间所有者身份，调用 `commercial_bidroom.source` 检查实际项目岗位及来源授权。沿用原有 HTTP 拒绝，不把权限失败伪装成空列表。
- 经 `get_signal` 确认项目主信号为采购类。只读该信号的 `signal_revisions`，由原读取器逐版核验来源网址。不按标题、客户名匹配其他公告。非采购信号返回空列表。
- 经 `list_attachments` 重用栏目可读范围、附件历史与当前读者限制和网址范围，仅处理对应公告版本仍可读的附件。只允许正文的来源不返回附件或隐藏数量。无权材料不会生成待核占位。

## 返回值

成功项仅有 `source_kind`、`legacy_key`、`document_digest`、`text_digest`、`locator_digest` 和空的 `reason`。待核项只保留类型、旧键与短原因。旧键以独立命名空间、对象类型、空间、项目、来源、信号、修订和原条目标识共同派生。按稳定旧键排序。输出无标题、网址、姓名、正文、文件名或明文坐标。

- `notice_span` 使用公告规范化文档摘要、原片段精确文本摘要及修订内字符区间，保留已提供的页码。同一句出现在不同位置时标识独立。
- `notice_attachment` 使用登记时的文件摘要、已提取文本摘要与附件版次及页码或段落位置。每个附件版本至多一项，不能据此宣称整份文件识别完整。缺明确定位或解析状态异常时保留待核，不推测页码。
- `missing_document`、`missing_text`、`missing_location` 和 `unverified_extract` 分别表示文档摘要无效、缺正文、缺定位、提取尚未验证。历史资料量大的项目仍应在后续迁移中增加分批处理。

## 隔离验证

在 backend 目录执行 `WECHAT_AGENT_AUTO_START=false .venv311/bin/python -m pytest tests/test_commercial_notice_candidates.py -q --disable-warnings --tb=short`。使用临时 SQLite 迁移库、合成采购公告、已登记的本地文本附件及项目岗位，未访问真实资料库、公共采集端点或微信。

[4 项测试](../../backend/tests/test_commercial_notice_candidates.py)全部通过，覆盖旧版保留、同文不同定位、非关联公告隔离、收回栏目权限、项目岗位失效、仅可读正文时排除附件、附件分页面定位、缺失依据和摘要域隔离。

# 采购更正、标包截止与投标主体复核

销售收到更正公告后，可以将原公告、不同语言版本和更正放在一起核对。售前能看到哪些标包改期，标务能查到需要补件的主体以及哪一天起证据不再覆盖。工具只读本地文件，不访问链接、不下载附件、不改预约、不自动认定资质或投标。

## 在仓库根目录复现

```bash
PY=backend/.venv311/bin/python
CLI=scripts/next_wave/notices.py
D=$(mktemp -d)
"$PY" -B "$CLI" example xml > "$D/demo.xml"
"$PY" -B "$CLI" example plan > "$D/demo.json"
"$PY" -B "$CLI" review --plan "$D/demo.json" --xml "$D/demo.xml" --simulate-at 2026-04-10T10:00:00Z
"$PY" -B "$CLI" review --plan "$D/demo.json" --xml "$D/demo.xml" --simulate-at 2026-04-10T10:00:00Z --json
```

示例是虚构公告，编号、时间及主体均不代表真实商机，不要将示例生成的网址当作项目来源。法语原文和英语译文分列，第一包从 5 月 12 日延至 15 日。5 月 10 日的内部复核预约保留，建议时刻改到上海时间 5 月 13 日 18 时。主体 A 的证明 5 月 14 日到期，不能覆盖新截止。主体 B 缺证明。第二包截止和检查安排保持原状。

## 正式文件如何准备

1. 只处理授权范围内的同一采购。按示例在计划中保留 [TED 搜索](../../backend/app/services/commercial_ted_search.py) 的公告号、发布日期、语种和官方原文入口，补充人工指定的主语言和阶段。根据[离线导入](../../backend/app/services/commercial_v3_radar_imports.py)的来源指针，核对 XML 原始字节 SHA-256 和从 1 起算的公告位置。文件若经过修剪，需使用对应版本重新核对。多文件重复传入 `--xml`。正式核对去掉模拟参数。
2. 每份 XML 使用现有离线 `ContractNotice` 子集，一份公告或批量包装均可。另需明确稳定买方标识、`ContractFolderID`、标包 ID。只接受直接可定位的采购方，不凭机构简称或单份文档内的 ORG 序号跨语言合并。原件和译文的采购方、采购编号、公告标识、版次、发布日期、标包及解析字段须一致。标题只供对照。
3. 参考 [TED 更正字段定义](https://docs.ted.europa.eu/eforms/latest/schema/change-notice.html)，按 `ChangedNoticeIdentifier` 查前一版的 ID 与版次组合或已索引的公告号，根据 `ChangedSectionIdentifier` 定位受影响的包。无引用、同日顺序不明、分叉、更正未列明的变动、撤销、增减标包和多语言冲突均暂停推算。文件摘要校验不能证明来源真实、版本齐全或法律效力。附件变动须另行人工复核。
4. 为选中的包登记当前内部预约、团队 IANA 时区、开标和履约时间。截止时间必须有明确 UTC 偏移。按新旧截止的实际时间差移动未完成检查项的建议时间，再转为团队当地时间。自动保留原预约、已完成项。缺时区、截止已过、历史预约晚于原截止等情况不自动补值。
5. 按所选包当前版次建立 `TenderingCriterion` 编号和证明种类、签发方、产品的人工映射。主体和凭据使用脱敏代号，不输入客户原文。按[现有证明核对规则](../../backend/app/services/commercial_v3_volumes_proofs.py)逐主体、产品、标包、转授权状态和证明链检查。有效期含首尾，递交、开标及履约之间断一天也显示缺口。未复核或撤销的证明单列排除。版次变了或映射不完整，暂停给出覆盖结果。

## 输出与边界

退出码 0 表示已经生成待人工复核的报告，即使存在资质缺口也可能返回 0。退出码 1 表示修订链或语种等全局条件不满足，2 表示输入不合法。按包查看 `issues` 和 `bidders[].criteria`，所有 `eligibility` 均为空。报告含公开标题和内部排期，应保留在授权范围。

当前仅覆盖受限 XML 子集，尚未执行完整的 eForms 规范验证。正式导出如只有组织别名、没有直接买方编号或需要多级资格条件，不应猜测映射。本工具不验证资质真伪、权限或是否满足全部采购条款。最多 40 个来源条目，每份 XML 最多 180,000 字节、4,500 个节点、20 份公告，每份公告最多 20 个标包。

`backend/.venv311/bin/python -B -m pytest -q scripts/next_wave/test_notices_review.py -p no:cacheprovider` 通过 43 项。另以同一份合成 XML 对照原版导入服务，3 份语言版次的来源位置、编号与截止一致。48 组里程碑覆盖结果与原证明模块一致。未核验生产公告、实际供应商证书或投标授权。

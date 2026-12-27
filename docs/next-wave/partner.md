# 合作方迁移与双边审计演练

适用于 4.49.0、5.0.0 至 5.9.0 的离线预览。先用组织管理员可见的项目和标包清单找出旧空间授权多暴露的材料，再分别检查主办方和伙伴能看到的记录。未切换生产身份协议，也没有创建邀请、发放权限或向外发文件。

## 用一份虚构的联合投标走通流程

在仓库根目录执行，输入包含内部数据，以下演示仅使用程序生成的合成样本。

```sh
folder=$(mktemp -d)
partner_tool=scripts/next_wave/partner.py
backend/.venv311/bin/python "$partner_tool" example > "$folder/case.json"
backend/.venv311/bin/python "$partner_tool" exposure "$folder/case.json"
backend/.venv311/bin/python "$partner_tool" binding "$folder/case.json"
backend/.venv311/bin/python "$partner_tool" audit host "$folder/case.json"
backend/.venv311/bin/python "$partner_tool" audit partner "$folder/case.json"
```

这两家示例法人名称相同，登记标识不同。旧空间权限可见 3 条资料，新邀请只显式绑定 A 包中的一条。迁移清单应指出 A 包另一条和 B 包材料。示例中第二版文件替换了对方已签收的第一版，之后经过争议、复核和解决。第二版仍需对方重新确认。将样本中 `view.members` 的伙伴成员改为 `active=false`，伙伴审计应只给出不可用和回收提示，不能再显示文件、历史、标题、审批人或正文。

## 数据从哪里来

- 外层使用 `af.partner.2`，明确提供 `space_id`、`organization`、`project`、`lot`、`invite`、`recipient`、`registration`、`template`、`issued_at`、`as_of`。时间使用包含时区的 ISO 8601 格式。禁止仅凭空间成员身份推断项目权限。
- `view` 采用主办方在指定空间查询 `GET /api/commercial/spaces/{space_id}/organizations?organization={organization}` 的管理或复核视图。按企业、项目来源修订、协议、邀请、人员阶段号、选定状态、冲突及有效期复查。输入视图只留在组织内部。伙伴个人视图缺少完整校验材料，不能用于本工具。
- `registry` 的主办方 `code` 为组织 UUID，伙伴方为协议中的 `partner`。登记标识采用地区前缀和大写标识，例如 `GB:020202`。同名可以区分。登记标识冲突、名称不符或未核验转主办方人工复核。输入的核实结论由业务人员负责，工具不连接工商注册网站。
- `subjects` 由可信身份目录提供，将成员 UUID 映射到稳定的人员代号摘要，供同人多账号去重。禁止填入身份证件号码或真实姓名。没有自然人映射时不能把两个账号视为两名复核人。
- `inventory` 为旧空间授权可见资料导出，`allowed` 为明确指定的项目和标包子集。统一使用 [af.ref.2 地址](references.md)。`current_sources` 为同一项目最新获授权登记簿导出，采用 `projects` 数组的格式，若无任何共享资料则填空数组。任何原件撤回、正文变化、修订变化、消失或重复都使旧分享失效。先修正清单，再重新确认。迁移预览仅覆盖提供的清单，不推测未导出的资产。
- `binding` 返回本次确认范围的内容摘要。把受邀人实际确认结果填入 `acceptance`，包含成员、人员阶段号、登记标识、确认时间与该摘要。空值表示尚未确认。转发给他人、换人、模板变化或变更标包均不能沿用确认。摘要可检查内容变化，无法证明对方身份，禁止据此签发令牌。
- 联合投标模板 `joint_bid` 默认取读取、认领与补件，分包模板 `subcontract` 默认取读取与交付反馈。始终与原邀请动作取交集。选定前最多保留读取和认领候选。超出模板但在原邀请内的单项动作放到 `extension`，写明起止时间。两位在职且已核验的独立负责人或复核人必须在生效前分别核对相同的 `temporary_binding`。变更范围、审批人员失效或到期立即取消该候选。
- `events` 按业务顺序输入，事件 UUID、链接 UUID、版本、文件 SHA-256、绑定摘要、操作人员及阶段号、时间必须一致。主办方首次交付 `attach` 从版本 1 开始，替换时严格加一。伙伴 `ack` 仅确认当前版本。任一方可用 `dispute` 冻结争议件。独立内部人员 `review` 后另一名内部人员用 `resolve` 解决，均须提交依据摘要。决定可为 `uphold` 或 `withdraw`。主办方还可直接 `withdraw`，被收回的历史链接不能再用于预览。附件摘要由导出方提供，工具不读取或分发附件。

## 输出和回退

`exposure` 和 `binding` 只给主办方内部使用。`audit host` 和 `audit partner` 分别生成白名单 JSON 记录，均去掉内部批注、原文和文件摘要。伙伴版本额外去掉内部事件编号、处理人及审查依据。不要把案例输入文件作为对外包发送。

退出码 2 表示输入有误。退出码 0 只表示完成运算，业务状态仍须检查 `decision`。任何错误都应暂停预览和交付。`unavailable` 要求停止复用会话、文件、链接和临时授权。`recheck_native` 仅供原生服务重新鉴权。离线工具不会改变数据库或实际回收线上权限。丢弃案例和报告即可结束演练，原服务保持原状。

## 验证

```sh
PYTHONPATH=backend:backend/tests:scripts:scripts/next_wave DATABASE_URL=sqlite:// WECHAT_AGENT_AUTO_START=false \
  AF_PARTNER_EXPORT_TEST=1 backend/.venv311/bin/python -B -m pytest -q scripts/next_wave/test_partner*.py
```

隔离集成测试在临时迁移数据库通过真实应用 HTTP 接口建组织、合作协议和邀请，验证管理视图可用于检查，并在原接口撤回邀请后确认旧案例失效。其余材料、法人登记、签收、争议、人员别名与临时授权为合成数据。实际企业身份源、令牌与缓存回收、跨租户交付、线上审计归档及争议工单仍待集成验证。

# 5.10–5.19 · 客户主档与 CRM 复核

适用候选服务的 CRM 页。先在隔离项目用演练值走通，再由获得授权的项目人员处理脱敏导出。选定系统和数据来源后，复核记录绑定当前空间及项目。第一次预检前请确认项目，因为后续不能改写这个绑定。该入口保存项目内的核对和交接记录，既不会修改原始 CRM，也不会执行外发、重发、审批或签发。真实客户工作区不要录入演练行。

## 从一次业务交接开始

1. 销售运营点「预检演练样本」。演练样本会指出负责人从单值变为多值、金额从数字变为文本、结案日期缺失。查看风险后按导出结构修改映射。保留字段形状与风险，样本值不写入 CRM 状态。系统代号、字段名、变更记录和合同数据仍可被本项目授权编辑查看，请勿放入个人联系方式或密钥。
2. 「登记客户与合同」建立三个示例主档。前两份疑似同一法人，第三份是独立关联企业。旧档收到的钱仍归原合同。点「核对疑似重复客户」记录保留独立或申请合并，源档案更新后再核。只有上游明确给出符合条件的合并路径，才把旧外部编号归到同一主档。
3. 「导入下一页商机」接续上一游标。中断后先刷新核对当前进度。重复提交同一页不会再产生商机。外部删除进入隔离，签发编号保留。删除后的商机不能继续提案。
4. 项目管理员在「分配双边责任人」选择两个不同的活跃项目编辑，分别代表项目和 CRM 资料归属方。责任人在「比较两端变更」核对基线、项目副本、CRM 副本。由另一位责任人查看方向与实际变更后确认。授权版本绑定双方当前的成员关系和岗位记录。任一方撤权、移出再加入或岗位授权发生变化后，即使用户编号相同，也要由管理员重新分配，再提交新提案。双方不一致时先协商，获取新修订后重新比较。确认仅说明双方核过该版本。
5. 用「分阶段核对管道」查漏同步、同号异值和各阶段差额。均为输入快照，换批后重新核对。若原服务回写工单状态时丢失回执，用原号查询，未确认的请求不要重复提交。

## 可核对的版本与命令

以下为高级编辑器中 `cmd` 的字段。空间、项目、账号、实际权限、当前时间与版本由服务提供，不能用命令夹带。各类资料的详细格式沿用[CRM 导出约定](../next-wave/crm.md)。可从界面中的例子开始，先替换演练值。

|版本|操作|执行与失败边界|
|---|---|---|
|5.10.0|`map` + `accounts`|按外部 ID 增量登记，保留旧名、路径与已存合同。拒绝同版改写、倒退、合并环、改变法人或分支属性、遗漏旧合同。项目至多 500 个外部客户。|
|5.11.0|`inspect` + `system/environment/profile`|对每一行的 expected 字段核对缺失、类型漂移及多值覆盖风险。预检不自动改值。|
|5.12.0|`inspect`，本地文件或只读镜像|权限仅能是 account_lookup 和 opportunity_lookup 的非空子集。拒绝写权限探测、凭据参数和客户端指定地址。|
|5.13.0|`pull` + `cursor/after/changes/issued`|首游标 start。持久化下一游标、商机修订及整页摘要。完全重放无新增事件，改变材料、跳页、改客户或改标包均拒绝。|
|5.14.0|`pull` 中的 `delete`|保留旧材料编号与商机身份，撤销待复核资格。不接触实际已签文件。|
|5.15.0|`propose` + `baseline/local/remote/local_revision/external_revision`，随后 `confirm` + `external_id/confirmation`|阶段单独比较，金额和币种共同核对。同字段冲突不发确认码。关联客户、责任人或商机修订变化后旧确认无效。|
|5.16.0|`owners` + `account_ref/local/remote`|按归并后的主档分配双边责任人，只有管理员可改派。复核时重新检查两人的项目编辑权限，禁止自审。|
|5.17.0|`lost` + `request` 与可选 `receipt_id`，随后 `lookup` + `request_id`|只核对原 case_status 工单请求。人工文件可附 receipt，一致也仅标记 unverified_file。只读镜像中匹配生效回执才标 settled，拒绝时提示取新修订重审。全部分支禁止自动重试。|
|5.18.0|`dedupe` + `a/b/decision`|保存两个主档编号、各自修订、当前人员、时间。independent 表示独立，request_merge 表示建议合并。历史到账按编号和币种分列。|
|5.19.0|`balance` + `local/remote`|分阶段、币种分别核对笔数和金额，同时列出双方独有记录与字段差异。金额最多两位小数，用字符串提交。|

## 可选本地只读镜像

默认 `environment=sandbox`，仅接收人工文件。若另有经过授权的本地只读导出，服务端设置 `AF_ENTERPRISE_CRM_MIRROR` 为**已关闭并完成检查点的 SQLite 快照绝对路径**，使用 `environment=loopback`。不要指向在线业务库、未合并 WAL 的副本、链接文件或不可信文件。运行时按只读模式打开，无表结构改动。替换镜像时先完成导出，再原子切换文件。快照的可信来源、业务权限与时效由提供方保证。

```sql
CREATE TABLE crm_exports (
    space TEXT, project TEXT, system TEXT, kind TEXT, ref TEXT, payload TEXT NOT NULL,
    PRIMARY KEY(space, project, system, kind, ref)
);
```

区域服务必须各自配置单独的文件。服务端设置 `AF_ENTERPRISE_CRM_MIRROR_REGION` 与 `AF_ENTERPRISE_REGION` 完全相同，例如均为 `SG`。未设置镜像区域时仅允许 `LOCAL`。每次预检、读取分页或回执都核对配置，配置不符会拒绝读取。区域名由部署者为文件声明，程序无法核实上游是否把其他地区数据混入其中。

每行限定到当前空间、项目和系统。payload 为 JSON 对象，不带 scope。每行不超过 512 KiB，建议分小页。镜像预检命令只传 action、system、environment。拉页及回执查询前重新检查镜像声明的只读权限。

|kind|ref|payload|
|---|---|---|
|profile|current|permissions、object_type、expected、samples|
|page|当前游标|cursor、after、changes，按需带 issued。镜像模式只需提交 action 和 cursor。|
|receipt|原始请求号|request 六字段、receipt_id、status。镜像模式只需提交 action 和 request_id。|

客户映射、提案与管道快照仍使用人工授权输入。镜像只读结果证明的是本地导出中的记录。真实 SaaS 认证、分页限流、时间一致性、跨企业身份与正式回写链路尚待客户环境核验。

## 独立回归

从仓库根目录执行。测试包括断点恢复、删档隔离、同意后改派、同名义账户跨项目读拒绝、镜像字节不变及真实 SQLite 只读查询。

```sh
export WECHAT_AGENT_AUTO_START=false WECHAT_URL_SEARCH_ENABLED=false
export PYTHONPATH=backend:scripts:scripts/next_wave
backend/.venv311/bin/python -m pytest -q scripts/next_wave/test_enterprise_crm.py scripts/next_wave/test_crm.py
```

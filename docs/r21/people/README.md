# 2.247–2.248 · 组织、授权和售前排班

## 一次可复现的协作

1. 空间所有者在「组织与岗位 / Teams and roles」建立事业部和下级团队，调入已加入空间的成员。可在没有商机时先建组织。岗位和部门独立，同一人可以兼任销售、售前、产品、交付、服务、法务、财务、渠道或负责人。
2. 在商机的「项目分工 / Project team」设置项目范围。例如将售前设为「仅项目明确授权」，再给本项目的两名售前增加该岗位。检查「生效岗位」列。该设置不改变其他项目。
3. 在「售前班次与升级 / Presales shifts and escalation」选择成员，填写 Asia/Singapore、工作日 1,2,3,4,5、09:00 至 18:00、技能 AI、语言 en,zh 和负荷上限 4。按浏览器本地时间登记休假。选择「无人接单升级」设置候补负责人和最长等待。该负责人须在空间具备售前或负责人岗位。
4. 项目的商机及客户来源需共同可见。在「售前与分工 / Staffing」展开「首访与需求核实 / First visit and discovery」，用会谈原文核实业务影响和一项成功指标或约束。在项目分工点击「查看售前排班 / Check availability」，选下一工作日的时段、技能和语言，先看忙闲与不匹配原因。填写预期产出后，指定一人或提交值班池。
5. 用另一位成员的账号打开项目分工，点击查看排班，填写办理说明并「本人接单」。遇到冲突可退回具名预约或转池。申请人确认后在原探索流程发起联合行动。申请、转派和接单均为内部操作，不自动发送外部邀请。
6. 模拟无人接单时，可改用 10 分钟后开始的可用时段。候补负责人刷新值班收件箱或排班页，查看升级提示，选择合格人员转派。转派后仍需新接单者本人确认。若无人可用，申请人可撤回、调整时间再发起。

### 从空商机核实需求

- 打开「会谈记录 / Visit record」选择已有会谈，或新建记录。将客户确认事实和待核项分开，填写跟进行动、经办人，可选未来期限（浏览器本地时间）。明确勾选确认后保存。保存会谈会在现有待办中分派行动。
- 在客户已确认事实中划选连续原文，或粘贴 4 至 600 个字符到「原文摘录 / Exact excerpt」。核对当前事项，勾选并提交。先核实业务影响，再核实成功指标或实施约束。待核项、系统建议和未出现在会谈里的文字不能直接进入已确认事实。
- 每项单独确认并带上探索记录、情报版本及会谈 ID。修改已有事实会使旧预约依据过期，并重置排班表单。下一步仍受开放商机、双方来源权限、岗位、排班和负荷约束。
- To record a first visit in English, open Staffing → First visit and discovery. Choose a visit or record confirmed customer facts and a follow-up. Review the assignment before saving. Select a verbatim excerpt for Business impact, check the topic and confirm. Repeat for Success metric or Implementation constraint. Use Check availability to review the booking conditions.

## 2.247 的授权规则

- 现有空间角色和来源授权继续生效。只有有效账号、至少 reviewer 权限的成员进入候选范围。部门支持改名、移动，不能形成循环，删除前需先迁出成员和子部门。
- 原登录岗位默认继承，可叠加空间岗位与项目岗位。项目范围按岗位设置。设为仅项目成员时，只有项目明确授权及有效项目代岗可用。空间或项目任何一处禁止该岗位均优先。
- 「撤销本级设置」删除当地规则，可能恢复继承岗位。若需阻止原有岗位，使用「禁止该岗位」。成员退出再加入不能恢复此前额外授权。
- 代岗写清原负责人、代岗人、岗位、作用范围、起止时间。使用带时区时间，开始生效，结束即失效，最长 90 天，原负责人仍可办理。不可代岗转授。依赖原岗的代岗在其撤销后立即失效，重新授权不恢复原代岗。
- 仅所有者维护和查看最近 40 次变更摘要。成员可看当前有效分工和自己的本级规则。岗位检查在后端执行。接入其他操作时，先做该操作原有的来源和对象授权，再使用 commercial_people.project_roles、can_act 或 require_project_role，不能仅检查浏览器显示的岗位。既有独立模块的资料读取仍按各自来源策略执行。

## 2.248 的计算和边界

- 班次使用 IANA 时区及当地 ISO 工作日（1 为周一）。每人一组每日起止时间，支持多段休假，暂不跨午夜；跨夏令时切换的时段需要重选。完整预约须被班次和岗位授权覆盖。技能和语言按 Unicode 规范化、合并空格、忽略大小写后精确匹配，不推测技能别名。
- 有资格且符合时段的人员排在前面，优先已有排班者，按负荷比例、预约数及稳定标识排序。负荷指同一空间其他开放商机中未结束的已接受预约数。相邻时段可衔接，交叠阻断。仅显示负荷数字与原因，不返回其他商机名称或具体占用时段。
- 为兼容旧值班池，没有排班档案的售前可接未指定技能和语言的预约。旧入口允许无档案人员收到时间冲突的提议，正式接单前仍会阻断冲突。新入口的提议、转派、本人接单和发起行动都会复核。并发接单沿用版本和锁控制，只能产生一次有效接单。
- 新申请在最长等待（默认 30 分钟）或开始前 15 分钟先到时升级；连续两次退回则立即回池并升级。候补负责人当前不具备项目资格时由申请人兜底。升级由访问值班收件箱或排班页时计算，不运行后台定时器，不发站外通知。转派写入原预约版本，刷新不重复转派。过期申请需要重约。
- 无需外部日历、模型或 MemOS。未连接跨公司人事、休假或日历系统。不同空间独立管理，不跨空间推断忙闲。

## 接口与验收

| 路径 | 用法 |
| --- | --- |
| /api/commercial/spaces/{sid}/people | GET 查看组织与岗位。POST 支持 unit、move、delete_unit、grant、delegate、deny、revoke、shift、escalation |
| /api/commercial/opportunities/{oid}/staffing | GET 查看项目生效分工。POST 支持 scope、grant、delegate、deny、revoke |
| /api/commercial/opportunities/{oid}/staffing/matches | GET 查询当前预约或传入 start、minutes（15–240）、skill、language 预览候选 |
| /api/commercial/opportunities/{oid}/meetings | POST 保存首访和跟进行动。只需幂等键及会谈字段，新记录自动建立初始版本。 |
| /api/commercial/opportunities/{oid}/sales-development/pursuit | GET 查看可用会谈、已核实事项和版本。POST 使用 fact、offer、dispatch 以及原有 request、pool、accept、return、release、withdraw、launch |
| /api/commercial/spaces/{sid}/pursuit-requests | GET 值班收件箱，新增 escalated 类型 |

除新建会谈外，写操作携带 expected_revision 和 idempotency_key。事实核实与预约操作另需传 signal_revision。排班 GET 返回预约版本，不能用项目分工版本替代。复用 WorkRecord 的 r21_organization、r21_staffing 和 r19_discovery，不新增表。

仓库根目录执行前端定向测试；在 backend 目录使用已配置依赖的 Python 3.11 执行后端隔离测试。

```sh
npx --no-install vitest run src/components/commercial/{r21-people,r19-pursuit,r20-duty-inbox}.test.tsx
cd backend
export WECHAT_AGENT_AUTO_START=false
export DATABASE_URL="sqlite:///$(mktemp -d)/people.sqlite"
python -m pytest -q tests/test_r21_people.py tests/test_r20_pursuit_duty.py tests/test_commercial_r19_sales.py
```

以上用例使用合成身份、临时数据库与模拟前端请求，不代表真人团队或生产环境验收。

## 同版并发修改

[独立并发演练](contention.py)使用新建 SQLite 库和仅本地套接字的临时 PostgreSQL 实例。每种数据库建立一条合成商机，使用同一名有权管理的账号并发发起 8 个不同幂等键、相同预期版本的财务岗修改。6 轮交替授权和禁止。另一个空间的账号读取被拒。

[结果记录](contention.json)每轮均为一次写入成功、七次版本冲突。两个数据库合计 96 次并发提交，12 次生效，84 次 HTTP 409。另 12 次对成功请求的原样重放没有新增修订。每轮使用成员本人的账号重新读取实际岗位，最终只剩其原售前岗。这项测试仅验证同版保护和重试，未测 8 个不同成员或持续吞吐。

复跑需设置 `PG_BIN` 指向本机含 initdb 和 pg_ctl 的目录。脚本创建独立实例，只监听新建临时目录的 Unix 套接字，退出后停止。不会接入现有服务数据库。

```sh
bash docs/r21/people/contention.sh | diff -u docs/r21/people/contention.json -
```

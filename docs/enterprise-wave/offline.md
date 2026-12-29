# 5.47.0 离线安装与业务验收

从空 Python 虚拟环境安装原生业务依赖。使用新的团队数据库、登录会话和合成标包。实际签发 Word 与 PDF，撤销一名合成成员的权限，再由交付接收、服务核对签发来源。

[安装程序](../../scripts/next_wave/enterprise_offline.py) · [四岗业务检查](../../scripts/next_wave/check_offline.py) · [离线安装边界测试](../../scripts/next_wave/test_enterprise_offline.py) · [原有七步检查](../next-wave/offline.md)

## 准备介质

适用 macOS、CPython 3.11、uv 和可用的 sandbox-exec。需已安装与本机匹配的 LibreOffice 无界面转换器、Poppler、fontconfig 和中文字体。确认 PATH 中的 soffice 能在禁止联网、仅允许写入临时工作目录的沙箱中转换文件。不得因转换失败关闭隔离。演练无需外部模型、组织记忆服务或微信客户端。

1. 在控制范围内为 [R15 原生依赖锁](../../backend/requirements-r15.lock) 准备 79 个与平台相符的 wheel。每包一个精确版本，放入只读介质目录。先独立核验来自授权渠道的原始包或本地已核验缓存及其来源。程序不会联网获取缺失包。此原生路径省略了可选的大模型依赖。
2. 在仓库根目录设置 WHEELS 为上述目录，OUT 为全新的本地输出目录，AF_OFFLINE_TMP 为已存在的可写暂存目录。路径使用绝对路径。取清单并留存命令输出的 SHA-256。

```bash
set -eu
mkdir -p "$OUT" "$AF_OFFLINE_TMP"
export AF_OFFLINE_TMP WECHAT_AGENT_AUTO_START=false WECHAT_URL_SEARCH_ENABLED=false
python3.11 -IB scripts/next_wave/enterprise_offline.py catalog "$WHEELS" --output "$OUT/media.json"
```

3. 核准清单并独立保存摘要。验收端将 APPROVED_SHA256 指向核准值。不得在验收端临时信任未经核对的包或用新的摘要掩盖介质变化。

```bash
python3.11 -IB scripts/next_wave/enterprise_offline.py accept "$WHEELS" \
  --sha256 "$APPROVED_SHA256" --output "$OUT/acceptance.json"
```

输出只能写入新文件。安装程序逐包核对名称、版本和本地介质摘要，再复制进独立临时目录，安装前再核摘要。清单锁定的是本地实际字节。仅比较版本号或本地摘要不能证明供应链来源，也不能替代上游归档签名校验。受控复现使用本机已缓存分发包，按 RECORD 文件摘要核对内容后在外置盘重新封装，仅供本机验收，未把重封包作为上游原件分发。

## 通过条件

- **安装隔离**。安装和业务两阶段均使用拒绝联网、限制文件写入范围的 macOS 沙箱。回环连接探针必须被系统拒绝。新建 HOME、缓存和空虚拟环境，uv 只安装显式给定的本地二进制包，禁止解析网络索引、下载 Python 或从源码构建。安装后重新列出分发包并与全部锁定名称、版本逐一比对，另执行依赖一致性检查。
- **首访**。在原有七步流程的同一商机上，销售通过首访接口获取 A 包具体条款的提问，登记首访并分配给售前。原样重试，核对只产生一条首访和一个任务。检查责任人、标包、条款和修订号。保留原标包创建流程与真实 HTTP 操作，首访的核对结果单列在 journey.first_visit。
- **签发和交付**。沿用 [原生岗位验收口径](../next-wave/offline.md)，检查重复认领、自审拦截、两份导出、撤权、交接和工单首响。数据库须从空库升级，结束后另开只读连接核对。网络连接、模型、外部记忆调用均须为零，微信保持停用。
- **时间与失败**。安装与业务耗时独立计时。可移动介质冷启动较慢，整体验收为工作进程提供 1200 秒预算。独立运行七步脚本仍默认 300 秒，可通过 AF_OFFLINE_TIMEOUT 在 300 至 1800 秒内设置。签发任务及各转换步骤保留原等待上限。复现中，一个应用自带的 soffice 在两个不同长度的沙箱路径都退出 1 且未生成 PDF。换成另一套已安装的无界面 LibreOffice 通过了两次 PDF 探针。复测前先检查转换器来源及受限环境兼容性。
- **结果解释**。顶层回执记录本次新环境依赖安装。内层七步运行器继续只声明其自身的业务检查。该路径使用预装 Python 解释器和本地办公工具，未在裸机安装操作系统、Office、字体或前端运行时。合成流转不代表真实客户验收、原生 Office 兼容认证、真人效率或生产可用性。

只跑保护性用例可执行以下命令。它们不启动端到端安装。

```bash
PYTHONPATH=scripts/next_wave python3.11 -B -m pytest -q -p no:cacheprovider \
  scripts/next_wave/test_check_offline.py scripts/next_wave/test_enterprise_offline.py
```

## 本地隔离实测 · 2026-12-30

同一份 734 个文件的业务源码快照上，新虚拟环境安装与核验 79 项依赖用时 33.366 秒。首访及原有七步流程用时 139.822 秒，包含空库迁移和文档转换。首访重试后仅留一份首访和一个售前任务，受权下载 2 次，撤销后 2 次下载均返回 403。技术卷 PDF 为 1 页，检测到 13 个可见中文词框。交付接收 1 项，服务首响 1 次。SQLite 只读复开与完整性检查通过，迁移版本为 20261227_0055。网络、模型及外部记忆调用均为 0。

这些是自动化合成任务的一次测量。空虚拟环境安装仅涉及 Python 依赖，两个阶段的用时都不能作为真实用户耗时、服务承诺或商业收益。独立保留的本地验收回执 SHA-256 为 `0835471eae8f624d5e68c1e24896cf9e5edd0b74aa6dae1684af90ac24696a0d`。

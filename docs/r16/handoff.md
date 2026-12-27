# 原生工作台离线安装与恢复

适用 2.157.1 起的本地候选。先由交付人通过独立渠道给出可信 ZIP 摘要和已审核的 scripts/r16_native.py、r15_handoff{,_package,_store}.py。用可信脚本启动，不能从未经验证的 ZIP 执行脚本。保留旧包、原始业务备份和撤权清单，演练不接触现网。

1. 准备 Python 3.11、Node 22、npm 的离线缓存、与目标平台一致的完整 wheelhouse、两种字重的中文字体、soffice 和 Poppler 的 pdftotext/pdffonts/pdftoppm。无需外部记忆、模型或供应商凭据。当前已有的 wheelhouse 仅适配 macOS ARM64 CPython 3.11。ZIP 不含这些依赖。
2. 在 Bash 或 zsh 中设置 BUNDLE、HASH、FONTS、WHEELS，均指向可信材料。输出位置用全新目录。以下各步只有退出码零且 JSON 的 ok 为真才能继续。

```bash
set -e
mkdir -m 700 r16-check
verify_native() {
  python3.11 scripts/r16_native.py "$1" "$BUNDLE" --sha256 "$HASH" \
    --fonts "$FONTS" --wheels "$WHEELS" --output "r16-check/$1.json" "${@:2}"
}
verify_native doctor
verify_native install --destination "$PWD/r16-check/application"
verify_native empty
verify_native recover
```

3. doctor 先验外部摘要、逐文件清单、唯一迁移头、原生配置、npm 锁及 Python 哈希。missing_wheels 逐项补齐后在新目录复跑。install 写入 source、empty-env，完成才有 INSTALL_COMPLETE。失败目录不得投入使用。安装走 npm ci --offline --ignore-scripts，缓存缺项需要在受控准备机补齐。实际首启设置、会话、备份、只读包与可写库边界见 docs/r15/handoff.md。
4. empty 和 recover 独立解包、建虚拟环境、建临时库、强制断开业务网络。逐步 elapsed_ms 为相邻成功标记间的墙钟耗时（含夹具准备），不代表人工作业时间。对比版本、迁移头、构建摘要、签发回执、Word/PDF 摘要及下载权限。备份后撤权必须在开放前补回。附件损坏、中断升级的目标直接隔离，回退到原包和原备份，不在失败目录续跑。2.157.2 起另核对未知外写的数量、状态摘要、外呼和重试，任何差异须离线对账，不能尝试重发。
5. JSON 仅是合成演练证据，independent_operator 和 release_approved 始终为 false。独立部署人需分别记录空库和恢复七步、本人身份与版本、求助次数、人工修补、撤权后下载、外部请求和结论。两条路径分别签收。注入故障后的模拟协助单列，不能自动签收。

# 6.42.0 · 真机证据入库前核对

[独立核对器](../../scripts/next_wave/enterprise_devices.py)读取[现场工具](../next-wave/device-trial.md)的原始导出，核对构建号、设备、系统版本和单项证明。检查过程离线只读，不调用浏览器、桌面、读屏或采集工具。另需在实际工作台完成 R48 流程并由独立人员核实真机、系统字号来源、语音和操作表现。

## 准备证据目录

在获准测试设备上填完整候选提交和系统版本，选择本人实际操作，各设备一次性完成全部动作并确认。把三份原始 JSON 依次命名为 ios.json、android.json、mac.json。每项另存独立的脱敏证明原件，文件名固定为设备、连字符、动作和 .proof，例如 ios-large_text.proof。更名时保留字节。每个原件非空且不超过 64 MiB，清单与回执各不超过 64 KiB。拒绝符号链接、重复字段和跨文件复用同一摘要。

由保管人另存 UTF-8 的 manifest.json。下例中的尖括号和值都要按实替换，摘要取原文件全部字节的 64 位小写 SHA-256，版本填写设备上的实际点分数字。

```json
{
  "schema": "af.device-bindings.1",
  "candidate": "<40位小写提交号>",
  "devices": {
    "ios": {"system_version":"<版本>","trial":"<ios.json摘要>","proofs":{"large_text":"<摘要>","touch":"<摘要>","ime":"<摘要>"}},
    "android": {"system_version":"<版本>","trial":"<android.json摘要>","proofs":{"large_text":"<摘要>","touch":"<摘要>","ime":"<摘要>"}},
    "mac": {"system_version":"<版本>","trial":"<mac.json摘要>","proofs":{"safari":"<摘要>","voiceover":"<摘要>"}}
  }
}
```

候选提交号从部署记录取得，清单摘要通过可信的独立交接记录取得。在仓库根目录执行以下命令。不要用收件目录中的清单现算摘要充当独立来源。

```sh
backend/.venv311/bin/python -B scripts/next_wave/enterprise_devices.py "$DIR" \
  --candidate "$BUILD" --manifest-sha256 "$EXPECTED"
backend/.venv311/bin/python -B -m pytest -q scripts/next_wave/test_enterprise_devices.py
```

## 判读

- 只接受 af-device-trial/1 的 declared 记录。模拟、自动化、缺测、疑点、未确认、伪造通过标志、时间倒置或缺失任何一项都会中止整批。失败时返回错误和非零退出码，不回显原始数据。
- 复算同宽字号增加与溢出、三次命中次序和 44 像素下限、完整输入法组词及命中、Safari 展开与返回焦点、VoiceOver 四站焦点顺序。即使手动改为确认，事件不符仍拒绝。
- 所有字节和事件符合时只输出 manual_review_required 及八项摘要。physical、passed、proof_authenticity_verified 和 production_approved 仍为 false。摘要核对检测字节变化与同批完全相同的证明，无法鉴别改写后重建的记录、证明内容真伪或跨批复用。不写入发布矩阵。
- 本轮仅使用合成文件复测核对器。实体 iOS、Android、Safari 和 VoiceOver 的现场结果均待提供。

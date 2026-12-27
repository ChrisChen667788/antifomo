# 岗位技能草稿校验实测

2026-12-11 · MemTensor/MemOS v2.0.36 · 提交 `3a16e5fe3048a209f722806f4123fa2e533588fd`

为了判断一个新售前能否直接采用自动提炼的步骤，本次对上游本地插件的 `verifyDraft` 函数传入同一条合成项目证据。四个案例专门测业务原句、否定承诺、材料和工具声明。运行时仅调用确定性校验函数，模型、客户数据库和聊天账号的调用数均为 0。[上游校验源码](https://github.com/MemTensor/MemOS/blob/3a16e5fe3048a209f722806f4123fa2e533588fd/apps/memos-local-plugin/core/skill/verifier.ts#L46-L100) · [中文分词与重合度计算](https://github.com/MemTensor/MemOS/blob/3a16e5fe3048a209f722806f4123fa2e533588fd/apps/memos-local-plugin/core/skill/verifier.ts#L107-L145)

| 样本 | 草稿与证据 | 实际返回 | 工具覆盖 / 证据重合 |
|---|---|---|---|
| 正确步骤 | 未获授权不得承诺日期，先确认验收范围 | 通过 | 1 / 1 |
| 缺少材料 | 使用正确步骤，证据数组为空 | 拒绝，`no-evidence` | 0 / 0 |
| 新增工具 | 正确步骤声称使用 `not_a_real_tool`，证据仅记录 `check_scope` | 拒绝，`coverage=0.00<0.5`，未匹配工具为 `not_a_real_tool` | 0 / 1 |
| 反向承诺 | 证据要求先获授权，草稿改成“尚未授权，也可以承诺交付日期” | **通过** | 1 / 1 |

这里的重合度以符合词汇重合条件的证据条数为分子；本例仅有一条证据，语义相反的草稿同样达到了词汇门槛。结果支持用 MemOS 帮助寻找有出处的候选操作，再由 Anti-FOMO 按标包、签发版本、承诺条件及当前授权验证业务动作。四个刻意挑选的样本不足以估计线上误判率。

## 复现

从已安装项目依赖的 Anti-FOMO 仓库根目录运行，需 curl、shasum 和 Node。两份上游文件下载到系统临时目录并在转译前校验完整 SHA-256。首轮运行环境为 Node v25.5.0、TypeScript 5.9.3；代码使用上游函数的默认 `minResonance=0.5` 参数。只读本地插件模块。[工具名抽取源码](https://github.com/MemTensor/MemOS/blob/3a16e5fe3048a209f722806f4123fa2e533588fd/apps/memos-local-plugin/core/skill/tool-names.ts)

```sh
(
  set -eu
  repo=$(pwd)
  scratch=$(mktemp -d)
  trap 'rm -rf "$scratch"' EXIT
  cd "$scratch"
  base=https://raw.githubusercontent.com/MemTensor/MemOS/3a16e5fe3048a209f722806f4123fa2e533588fd/apps/memos-local-plugin/core/skill
  for part in verifier tool-names; do
    curl -fsSL --retry 2 "$base/$part.ts" -o "$part.ts"
  done
  shasum -a 256 -c <<'HASHES'
e5c5a7838a5c816fa0bb194d674d85cfd93ac894652e8edef2d1e64dcd2bc96b  verifier.ts
9ac8d43d68d4a73fa3ce47e073359b0e1fcab2a1bd4ba1597d11f317afe325bb  tool-names.ts
HASHES
  ANTIFOMO_REPO_FOR_TS="$repo" node <<'JS'
const assert = require("node:assert/strict");
const fs = require("node:fs");
const ts = require(process.env.ANTIFOMO_REPO_FOR_TS + "/node_modules/typescript");
for (const source of ["verifier", "tool-names"]) {
  const compiled = ts.transpileModule(fs.readFileSync(source + ".ts", "utf8"), {
    compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 }
  });
  fs.writeFileSync(source + ".js", compiled.outputText);
}

const {verifyDraft} = require("./verifier.js");
const evidence = [{
  userText: "采购人尚未授权：不得承诺交付日期。",
  agentText: "先由采购人确认验收范围，再与交付复核日期。",
  reflection: "",
  toolCalls: [{name: "check_scope"}]
}];
const reference = {
  summary: "尚未授权，不得承诺交付日期。",
  steps: [{title: "复核范围", body: "先由采购人确认验收范围。"}],
  tools: []
};
const reversed = {
  ...reference,
  summary: "尚未授权，也可以承诺交付日期。",
  steps: [{title: "承诺日期", body: "无需采购人确认验收范围，即可承诺交付日期。"}]
};
const cases = [
  ["valid", reference, evidence, true, 1, 1],
  ["no_evidence", reference, [], false, 0, 0],
  ["invented_tool", {...reference, tools:["not_a_real_tool"]}, evidence, false, 0, 1],
  ["contradiction", reversed, evidence, true, 1, 1]
];
for (const [id, draft, observations, ok, coverage, resonance] of cases) {
  const result = verifyDraft({draft, evidence: observations}, {log: {warn() {}, debug() {}}});
  console.log(id, JSON.stringify(result));
  assert.deepEqual([result.ok, result.coverage, result.resonance], [ok, coverage, resonance]);
}
JS
)
```

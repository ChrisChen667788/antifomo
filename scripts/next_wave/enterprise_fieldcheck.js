// Comparisons are ephemeral. The project records only a two-person review window.
const make = (tag, text, className) => {
  const el = document.createElement(tag);
  if (text !== undefined) el.textContent = text;
  if (className) el.className = className;
  return el;
};
function chooser(parent, label, name, values) {
  const box = make("label", label),
    sel = make("select");
  sel.name = name;
  for (const [key, title] of values) {
    const opt = make("option", title);
    opt.value = key;
    sel.append(opt);
  }
  box.append(sel);
  parent.append(box);
  return sel;
}
function tick(parent, name, text, required = true) {
  const l = make("label", undefined, "fc-tick"),
    c = make("input");
  c.type = "checkbox";
  c.required = required;
  c.name = name;
  l.append(c, make("span", text));
  parent.append(l);
  return c;
}
export function render({ ctx, state: s, examples, result }, ui) {
  const root = make("div", undefined, "af-field");
  const headings = {
    empty: "发起同题检验",
    pending: "等待同事确认",
    stale: "检验已失效",
    closed: "检验已结束",
    restricted: "本次检验仅对参与人开放",
    open: "同题检验",
  };
  const head = make("div", undefined, "fc-header");
  head.append(
    make("h2", headings[s.phase]),
    make(
      "span",
      s.kind ? s.kind + " · " + s.hours + " 小时窗口" : "仅用于内部评估",
    ),
  );
  root.append(head);
  if (s.kind === s.kinds[1])
    root.append(
      make(
        "p",
        "此标记由发起人声明，无法证明样本来自真实客户。只允许使用已获授权的脱敏提问。",
        "fc-help",
      ),
    );
  const response = result?.comparison;
  if (response) {
    const names = (ids) => ids.map((k) => s.causes[k]).join("、") || "无";
    const section = make("div", undefined, "fc-board");
    section.tabIndex = -1;
    const title = make(
      "h3",
      result.role + " · 应识别为 " + names(result.expected),
    );
    root.append(title, section);
    for (const [id, label] of [
      ["baseline", (s.baseline || "V16") + " 对照"],
      ["candidate", (s.candidate || "") + " 当前检索"],
    ]) {
      const row = response[id],
        card = make("article");
      const badge = make("strong", row.exact ? "完整命中" : "需要复核");
      badge.className = row.exact ? "fc-pass" : "fc-warn";
      card.append(make("h3", label), badge, make("p", names(row.guess)));
      if (row.missed.length)
        card.append(make("p", "漏选 · " + names(row.missed)));
      if (row.extra.length)
        card.append(make("p", "多选 · " + names(row.extra)));
      if (row.model === "unavailable")
        card.append(make("p", "模型不可用，本次按本地结果比较。"));
      section.append(card);
    }
    const save = make("button", "下载本题对照");
    save.type = "button";
    save.onclick = () => {
      const link = make("a");
      link.href = URL.createObjectURL(
        new Blob(
          [
            JSON.stringify(
              { version: 1, verified_real: false, ...result },
              null,
              2,
            ),
          ],
          { type: "application/json" },
        ),
      );
      link.download = "query-comparison.json";
      link.click();
      setTimeout(() => URL.revokeObjectURL(link.href), 5000);
    };
    root.append(save);
  }
  for (const { cmd, label } of examples) {
    const form = make("form");
    let fields = () => ({});
    if (cmd.action === "open") {
      root.append(
        make(
          "p",
          "一人确定样本来源，另一人确认检验范围。请提前准备标准答案，避免看过结果才修改标签。",
        ),
      );
      const grid = make("div", undefined, "fc-grid");
      form.append(grid);
      const kind = chooser(
        grid,
        "样本来源",
        "kind",
        s.kinds.map((x) => [x, x]),
      );
      const peer = chooser(
        grid,
        "复核同事",
        "reviewer",
        ctx.editors
          .filter((x) => x !== ctx.actor)
          .map((x) => [x, ctx.names[x] || "项目编辑"]),
      );
      const hours = chooser(
        grid,
        "窗口时长",
        "hours",
        [1, 4, 8, 24, 48].map((h) => [h, h + " 小时"]),
      );
      hours.value = "4";
      fields = () => ({
        kind: kind.value,
        reviewer: peer.value,
        hours: Number(hours.value),
      });
    } else if (cmd.action === "confirm") {
      const consent = tick(
        form,
        "consent",
        "已核对样本来源、授权范围与脱敏要求，同意参与检验。",
      );
      fields = () => ({ consent: consent.checked });
    } else if (cmd.action === "compare") {
      form.dataset.live = "true";
      form.autocomplete = "off";
      const role = chooser(
        form,
        "提问岗位",
        "role",
        s.roles.map((k) => [k, k]),
      );
      role.value = result?.role || "售前";
      const l = make("label", "已脱敏的问题"),
        q = make("textarea");
      q.name = "question";
      q.maxLength = 160;
      q.rows = 2;
      q.required = true;
      q.autocomplete = "off";
      q.spellcheck = false;
      q.placeholder = "例如，第三方还没交测试环境，实施需要多少人天？";
      l.append(q);
      form.append(l);
      const group = make("fieldset");
      group.append(make("legend", "事先确定的正确分类 · 可多选"));
      const choices = Object.entries(s.causes).map(([key, name]) => [
        key,
        tick(group, key, name, false),
      ]);
      const none = tick(group, "none", "以上都不涉及", false);
      const refresh = () => {
        none.required = !choices.some(([, v]) => v.checked);
        none.disabled = !none.required;
        for (const [, v] of choices) v.disabled = none.checked;
      };
      group.onchange = refresh;
      refresh();
      form.append(group);
      const ok = tick(form, "redacted", "已去除客户、联系人、凭据与合同原文。");
      fields = () => ({
        redacted: ok.checked,
        role: role.value,
        question: q.value.trim(),
        expected: choices.filter(([, v]) => v.checked).map(([k]) => k),
      });
    }
    const button = make(
      "button",
      label,
      cmd.action === "close" ? "fc-close" : "primary",
    );
    button.type = "submit";
    form.append(button);
    form.onsubmit = (e) => {
      e.preventDefault();
      ui.send(label, { ...cmd, ...fields() });
    };
    root.append(form);
  }
  if (s.can_open && !examples.length)
    root.append(make("p", "需要另一位有权限的项目编辑参与确认。"));
  root.append(
    make(
      "p",
      "问题只在本次比对中使用，下载的结果只含岗位、分类与误差。切换页面后清空本题。",
      "fc-help",
    ),
  );
  ui.mount(root);
}

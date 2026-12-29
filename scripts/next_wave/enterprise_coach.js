/** Only the server chooses the scored paper and exposes feedback after submission. */
const skills = {
  screen: "商机筛选",
  bid: "标书核查",
  meeting: "客户会议",
  return: "拒收退件",
  shift: "换班交接",
};
const names = {
  missed_lead: "漏选商机",
  false_positive: "错选商机",
  missing_mandatory: "遗漏强制项",
  incorrect_commitment: "不当承诺",
  missed_clarification: "遗漏澄清项",
  unsupported_commitment: "无证据承诺",
  missing_return: "遗漏缺件",
  wrong_route: "退回路径有误",
  handoff_gap: "漏项",
  handoff_error: "交班失实",
};
const summaries = {
  销售: "筛选有效商机，开会先澄清再承诺",
  售前: "核对强制条款、证明和承诺边界",
  交付: "逐项退回缺件，找回原责任人",
  服务: "复述影响、已承诺事项和更新时间",
};
const status = {
  waiting: "等待导师",
  pending: "等待新题",
  corrected: "新题未再出现",
  repeated: "新题再次出现",
  expired: "邀请已过期",
};
const src = {
  simulated: "模拟对照",
  observed_unverified: "现场自愿观察 · 未核验",
};
function el(tag, text) {
  const x = document.createElement(tag);
  if (text !== undefined) x.textContent = text;
  return x;
}
function btn(label, fn) {
  const b = el("button", label);
  b.type = "button";
  b.onclick = fn;
  return b;
}
function flag(title) {
  const line = el("label"),
    input = el("input");
  input.type = "checkbox";
  line.append(input, el("span", title));
  return [line, input];
}
let pendingHint;
function question({ question: q, round }, ui) {
  ui.heading(
    round
      ? src[round.origin] +
          " · 第 " +
          round.position +
          " / " +
          round.total +
          " 题"
      : "独立作答 · " + q.role,
  );
  ui.note(
    "合成项目 · 多选。计时从服务端出题开始，刷新不会重置。题目将在 24 小时后失效。",
  );
  const form = el("form");
  form.id = "coach-answer";
  form.autocomplete = "off";
  if (q.arm === "B") {
    if (q.guidance) form.append(el("p", "提示 · " + q.guidance));
    else
      form.append(
        btn("查看提示并记为获助", () => {
          pendingHint = {
            nonce: q.nonce,
            picked: controls.map((c) => c.checked),
            assisted: outside.checked,
          };
          ui.send("查看提示", { action: "hint", nonce: q.nonce });
        }),
      );
  }
  const set = el("fieldset");
  set.append(el("legend", q.prompt));
  const controls = q.choices.map((choice, i) => {
    const [label, control] = flag(i + 1 + "　" + choice);
    set.append(label);
    return control;
  });
  const [label, outside] = flag("本题获得过他人或外部工具的帮助");
  if (q.guidance && pendingHint?.nonce === q.nonce) {
    controls.forEach((c, i) => (c.checked = pendingHint.picked[i]));
    outside.checked = pendingHint.assisted;
  }
  pendingHint = undefined;
  const send = el("button", "交卷");
  send.type = "submit";
  send.className = "primary";
  form.append(set, label, send);
  if (q.arm !== "practice")
    form.append(
      el("small", "全部题目提交后才会显示成绩。中途退出将结束本次对照。"),
    );
  form.onsubmit = (e) => {
    e.preventDefault();
    const answers = controls.flatMap((c, i) => (c.checked ? [i + 1] : []));
    ui.send(answers.length ? "交卷" : "确认交白卷", {
      action: "submit",
      nonce: q.nonce,
      paper: q.paper,
      answers,
      assisted: outside.checked,
    });
  };
  ui.mount(form);
  ui.action(q.arm === "practice" ? "放弃本题" : "退出本次对照", {
    action: "cancel",
  });
}
const seconds = (t) => (t / 1000).toFixed(1) + " 秒";
function score(row) {
  return row.passed ? (row.assisted ? "获助通过" : "独立通过") : "需要复核";
}
function errors(row) {
  return Object.entries(row.errors)
    .map(([key, value]) => names[key] + " " + value)
    .join("　");
}
function history({ last, curves, seek, peers, feedback }, ctx, ui) {
  ui.heading(last.task.toUpperCase() + " · " + score(last));
  ui.note(last.standard);
  ui.metrics([
    ...Object.entries(last.errors).map(([k, n]) => [names[k], n]),
    ["作答用时", seconds(last.elapsed_ms)],
  ]);
  if (seek.length && peers.length) {
    const box = el("details");
    box.append(el("summary", "向一位同事请教"));
    box.append(
      el(
        "p",
        "只分享所选错误类型。不会发出姓名、答题选项或耗时。邀请可撤回，30 天后失效。",
      ),
    );
    const label = el("label", "导师"),
      select = el("select");
    select.append(new Option("选择同事", ""));
    for (const uid of peers)
      select.append(new Option(ctx.names[uid] + " · " + uid.slice(0, 8), uid));
    label.append(select);
    box.append(label);
    const buttons = seek.map((issue) => {
      const b = btn("请教 · " + names[issue], () =>
        ui.send(b.textContent, {
          action: "ask",
          issue,
          reviewer: select.value,
        }),
      );
      b.disabled = true;
      box.append(b);
      return b;
    });
    select.onchange = () =>
      buttons.forEach((b) => (b.disabled = !select.value));
    ui.mount(box);
  }
  if (feedback.length) {
    ui.heading("导师纠偏");
    for (const f of feedback) {
      ui.note(
        f.task.toUpperCase() +
          " · " +
          names[f.issue] +
          " · " +
          status[f.status],
      );
      if (f.advice)
        ui.note(
          (f.mode === "check" ? "先独立核对　" : "交接前复述　") + f.advice,
        );
      else
        ui.action(f.status === "expired" ? "清除过期邀请" : "撤回请教", {
          action: "retract",
          ref: f.ref,
        });
    }
    ui.note("只跟踪反馈后第一次独立遇到的同类新题。恢复旧题不计入纠偏结果。");
  }
  ui.heading("我的练习记录");
  ui.table(
    [
      "任务",
      "接触",
      "独立通过 / 作答",
      "获助",
      "错误数 · 首次 → 最近",
      "用时 · 首次 → 最近",
    ],
    curves.map((x) => [
      skills[x.skill],
      x.group === "first" ? "新题" : "重做",
      x.independent + " / " + x.attempts,
      x.assisted,
      x.first_errors + " → " + x.latest_errors,
      seconds(x.first_ms) + " → " + seconds(x.latest_ms),
    ]),
  );
}
function pilot({ pilot: p, role, available, observing }, ui) {
  if (!p && !available.length) return;
  ui.heading("两轮同题对照");
  if (!p) {
    ui.note(
      "同类任务使用不同项目，先后顺序交叉分配。A 轮无题内提示，B 轮可申请提示。计时包含确认与等待。每人每项目只能参加一次。",
    );
    ui.note(
      "自愿参加。服务端留存题号、评分、获助状态和耗时。默认不进入团队汇总，完成后另行选择。",
    );
    if (available.includes("observed_unverified"))
      ui.action("自愿参加现场观察 · " + role, {
        action: "enroll",
        origin: "observed_unverified",
        voluntary: true,
      });
    else if (observing)
      ui.note("本岗位首测不可用。已查看练习材料或已封存的批次不能补录。");
    if (available.includes("simulated"))
      ui.action("参加模拟对照 · " + role, {
        action: "enroll",
        origin: "simulated",
        voluntary: true,
      });
    return;
  }
  ui.note(p.role + " · " + src[p.origin]);
  if (p.status === "withdrawn") {
    ui.note("已退出，中止记录不参与汇总。");
    return;
  }
  ui.table(
    ["轮次", "题号", "结果", "分项", "用时"],
    p.rounds.map((r) => [
      r.arm,
      r.task.toUpperCase(),
      score(r),
      errors(r),
      seconds(r.elapsed_ms),
    ]),
  );
  if (p.consenting) {
    ui.note(
      "汇总授权到期日 " +
        p.until.slice(0, 10) +
        " UTC。撤回仅影响后续导出，已下载的文件需要通知保管人处理。",
    );
    ui.action("撤回汇总授权", { action: "consent", allow: false });
  } else if (p.may_allow) {
    ui.note(
      "仅当同岗至少五位授权账号且两种顺序都有才可汇总。有效期从交卷起算 30 天。撤回后不可重新授权。",
    );
    ui.action("同意纳入岗位汇总", { action: "consent", allow: true });
  } else ui.note("授权已撤回、已过期或本批已经封存，不再接受补录。");
}
function management(s, r, ui) {
  ui.heading("主持人 · 试点管理");
  ui.note(
    "仅在获准的隔离项目内开放现场观察。测试使用合成材料，系统无法核验参与者身份。请先核对授权与去重。",
  );
  ui.action(s.observing ? "停止现场报名" : "已获授权，开放现场报名", {
    action: "host",
    enabled: !s.observing,
    authorized: true,
  });
  ui.note(
    "报告首次生成即锁定相应岗位成员。撤回或到期后整组停止输出，避免通过两份近似报告推断个人数据。",
  );
  for (const origin of Object.keys(src))
    ui.action("核准汇总 · " + src[origin], {
      action: "report",
      origin,
      authorized: true,
    });
  if (!r?.groups) return;
  ui.heading(src[r.origin] + " · 岗位汇总");
  if (!r.groups.length) {
    ui.note("没有符合授权、人数、顺序及封存条件的岗位。");
    return;
  }
  for (const group of r.groups) {
    ui.note(
      group.role +
        " · " +
        group.participants +
        " 个授权账号。配对用时中位差（B 减 A） " +
        seconds(group.median_paired_B_minus_A_ms),
    );
    const pct = (n) => (n * 100).toFixed(1) + "%";
    ui.table(
      [
        "轮次",
        "独立完成率",
        "有误题占比",
        "遗漏",
        "误选",
        "用时中位数",
        "获助题",
        "提示后累计用时",
      ],
      Object.entries(group.arms).map(([arm, x]) => [
        arm,
        pct(x.independent_rate),
        pct(x.errors_per_task),
        x.omissions,
        x.wrong,
        seconds(x.median_ms),
        x.helped_tasks,
        seconds(x.after_hint_ms),
      ]),
    );
  }
  ui.note(
    "耗时含等待。误操作按有遗漏或误选的题数计。只作学习观察，不代表真实生产率。",
  );
  ui.download("保存授权汇总", "coach-" + r.origin + ".json", r);
}
export function render({ state: s, ctx, result }, ui) {
  if (s.expired) {
    ui.heading("题面变更或已超时");
    ui.action("结束本次作答", { action: "cancel" });
    return;
  }
  if (s.question) {
    question(s, ui);
    return;
  }
  pendingHint = undefined;
  ui.heading("首周路径");
  if (!s.role) ui.note("选择要练习的岗位。使用合成项目，成绩仅本人可见。");
  const roles = el("div");
  roles.className = "coach-paths";
  for (const role of s.roles) {
    const label = role + "首周";
    const b = btn("", () => ui.send(label, { action: "choose", role }));
    b.setAttribute("aria-label", label);
    b.setAttribute("aria-pressed", String(role === s.role));
    b.append(el("b", label), el("small", summaries[role]));
    roles.append(b);
  }
  ui.mount(roles);
  if (s.role) {
    if (s.last && !s.demo) history(s, ctx, ui);
    if (s.demo) {
      ui.heading(s.demo.topic + " · 示范");
      ui.note(s.demo.walkthrough);
      ui.note("停止条件　" + s.demo.stop);
      ui.note("交接材料　" + s.demo.handoff);
    }
    ui.heading(s.role + " · 练习与复测");
    ui.note(
      "示范取自另一份公开经验卡。独立作答时将收起示范及历史反馈。查看练习材料后不能再参加本岗位现场首测。",
    );
    const seen = new Set();
    for (const task of s.tasks) {
      if (!seen.has(task[0])) {
        ui.action(task[0] === "m" ? "查看会议示范" : "查看示范", {
          action: "demo",
          task,
        });
        seen.add(task[0]);
      }
      ui.action("独立作答 · " + task.toUpperCase(), { action: "start", task });
    }
    ui.table(
      ["天数", "任务", "关注点", "材料"],
      s.plan.map((p) => [
        p.day,
        p.lesson,
        p.topic,
        [p.task, p.repeat].filter(Boolean).join(" / ").toUpperCase(),
      ]),
    );
    pilot(s, ui);
  }
  if (s.requests.length) {
    ui.heading("受邀指导");
    for (const req of s.requests) {
      ui.note(names[req.issue] + " · " + req.advice);
      ui.action("建议独立核对", {
        action: "advise",
        mode: "check",
        ref: req.ref,
      });
      ui.action("建议交接前复述", {
        action: "advise",
        mode: "handoff",
        ref: req.ref,
      });
    }
  }
  if (s.owner) management(s, result, ui);
}

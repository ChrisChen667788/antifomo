// Reuse the original pixels and name each side of a task explicitly.
export function reviewScenes(pages, image, summary) {
  const result = [];
  const add = (title, desc, labels, before, after, g = "流程实拍") =>
    result.push({
      g,
      title,
      desc,
      labels,
      before: image(before),
      after: image(after),
    });
  for (const [width, label, viewport] of [
    [390, "手机", "mobile"],
    [1440, "桌面", "desktop"],
  ]) {
    const prefix = "r40/chromium-" + width + "-";
    const read = summary.review.reading.find(
      (r) => r.engine === "chromium" && r.width === width,
    );
    add(
      label + "客户推进",
      "从关键引荐人找到受影响的角色，再切到未结行动。两张均为 R40 操作画面。",
      ["引荐依赖", "行动计划"],
      prefix + "plan-routes.png",
      prefix + "plan-actions.png",
      "本轮重点",
    );
    add(
      label + "跨流程返回",
      "从投标核对返回客户推进。保留行动分区和搜索词。完整项目 " +
        read.all +
        " px，筛选后的行动视图 " +
        read.actions +
        " px。",
      ["最近访问", "恢复原位置"],
      prefix + "plan-recent.png",
      prefix + "plan-actions.png",
      "本轮重点",
    );
    add(
      label + "原文与会签",
      "80 条标书要求中唯一命中第 74 项。另一项目仅保留退改、待审部门，已通过的意见仍可查看。",
      ["原文定位", "待处理会签"],
      prefix + "tender-hits.png",
      "long-ui-outstanding-" + viewport + ".png",
      "本轮重点",
    );
    add(
      label + "承诺与预测",
      "预测档位依赖当前依据和复核条件。查看风险后返回承诺前的待办，不能自动签发。",
      ["预测档位", "引荐依赖"],
      prefix + "plan-forecast.png",
      prefix + "plan-routes.png",
    );
    add(
      label + "恢复与重试",
      "无匹配可仅清关键词并撤销。读取失败后保留条件并原位重试，未知数量不显示为零。",
      ["没有匹配", "读取失败"],
      prefix + "queue-empty.png",
      prefix + "queue-retry.png",
    );
    const page = pages.find(
      (d) =>
        d.g === (width === 390 ? "手机深色" : "桌面") && d.title === "客户推进",
    );
    if (page?.before)
      result.push({
        ...page,
        title: label + "客户推进首屏",
        g: "版本对比",
        labels: ["R34", "R40"],
      });
  }
  for (const width of [320, 844]) {
    add(
      (width === 320 ? "手机窄屏" : "手机横屏") + "英文大字",
      "英文操作控件，中文项目数据。浏览器字号与触摸模拟，未接入实体设备。",
      ["Chromium", "WebKit"],
      ...["chromium", "webkit"].map(
        (engine) => "r40/" + engine + "-" + width + "-language-bilingual.png",
      ),
    );
  }
  return result;
}

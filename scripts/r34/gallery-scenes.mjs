// Compose workflow pairs without altering any of the original screenshots.
export function reviewScenes(pages, image, summary) {
  const result = [];
  const workflow = (title, prefix, parts, labels, desc, group = "办理过程") => {
    result.push({
      g: group,
      title,
      desc,
      before: image("r34/" + prefix + "-" + parts[0] + ".png"),
      after: image("r34/" + prefix + "-" + parts[1] + ".png"),
      labels,
    });
  };
  const queue = pages.find((s) => s.g === "手机深色" && s.title === "工作队列");
  if (queue?.before) {
    result.push({
      ...queue,
      g: "本轮重点",
      title: "手机工作队列",
      desc: queue.desc + " · 项目与主责同屏，演示日期可能不同。",
    });
  }
  for (const width of [390, 1440]) {
    const prefix = "chromium-" + width;
    const screen = width === 390 ? "手机" : "桌面";
    const measurement = summary.queue.find(
      (r) => r.engine === "chromium" && r.width === width,
    );
    const { rows, standard, compact } = measurement;
    workflow(
      screen + "行距",
      prefix,
      ["standard", "compact"],
      ["标准行距", "紧凑行距"],
      "同一批 " +
        rows +
        " 条记录从 " +
        standard +
        " 缩至 " +
        compact +
        " CSS 像素。切换后复核记录顺序与展开依据。",
      "本轮重点",
    );
    workflow(
      screen + "联系路径",
      prefix,
      ["coverage", "introduction"],
      ["联系路径概览", "定位引荐人"],
      "查看哪些人依赖引荐，再跟到介绍人。返回时检查焦点。",
    );
    workflow(
      screen + "部门会签",
      prefix,
      ["terms", "clause"],
      ["部门意见", "对应条款"],
      "由法务意见查看非标条款，再返回原部门。已展开的区域保持展开。",
    );
    workflow(
      screen + "长标书",
      prefix,
      ["sources", "reader"],
      ["原件分布", "第 74 项"],
      "在 80 项要求中按原件筛选，再用“断网 复核”定位。返回后保留原件与搜索词。",
    );
    result.push({
      g: "本轮重点",
      title: screen + "价值对照",
      desc: "用同一标尺阅读三组时间。对照值、样本量和限制条件与复核结论同时展示。",
      after: image("r34/" + prefix + "-outlook.png"),
      labels: ["", "价值与预测"],
    });
  }
  for (const [width, label] of [
    [820, "平板"],
    [320, "窄屏"],
  ]) {
    workflow(
      label + "工作队列",
      "webkit-" + width,
      ["standard", "compact"],
      ["标准行距", "紧凑行距"],
      "WebKit 触摸模拟，视口宽 " +
        width +
        " CSS 像素。检查操作范围、侧栏和字段换行。",
      "本轮重点",
    );
  }
  return result;
}

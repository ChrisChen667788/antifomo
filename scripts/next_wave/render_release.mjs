// Node 22, Playwright Chromium, ffmpeg (libx264). Run from the project root.
// node scripts/next_wave/render_release.mjs <capture-directory> <output-directory> [preview]
import { createRequire } from "node:module";
import { resolve, join } from "node:path";
import { readFileSync, writeFileSync, mkdirSync } from "node:fs";
import { spawn, execFileSync } from "node:child_process";
import { once } from "node:events";
import assert from "node:assert/strict";
const [dir, out, preview] = process.argv.slice(2);
const { chromium } = createRequire(resolve("package.json"))(
  process.env.R26_PLAYWRIGHT || "playwright",
);
const fps = 24;
const maps = {};
for (const clip of [
  "proof",
  "proof-intro",
  "handoff",
  "handoff-intro",
  "bank-query",
  "bank-result",
]) {
  const take = join(dir, clip);
  const data = JSON.parse(readFileSync(join(take, "timeline.json")));
  assert.equal(data.version, "24.49.0-alpha.5");
  for (const f of data.frames)
    f.src =
      "data:image/png;base64," +
      readFileSync(join(take, f.file)).toString("base64");
  maps[clip] = data;
}
mkdirSync(out, { recursive: true });
const logo =
  "data:image/svg+xml;base64," +
  Buffer.from(
    readFileSync("src/app/icon.svg", "utf8").replaceAll('="32"', '="192"'),
  ).toString("base64");
const browser = await chromium.launch({ headless: true });
try {
  const page = await browser.newPage();
  await page.evaluate(
    async ({ maps, logo }) => {
      const canvas = document.createElement("canvas");
      canvas.width = 1920;
      canvas.height = 1080;
      const ctx = canvas.getContext("2d", { alpha: false });
      const get = async (src) => {
        const img = new Image();
        img.src = src;
        await img.decode();
        return img;
      };
      const mark = await get(logo);
      for (const seq of Object.values(maps))
        for (const f of seq.frames) f.img = await get(f.src);
      const clamp = (x) => Math.min(1, Math.max(0, x)),
        ease = (x) => 1 - Math.pow(1 - clamp(x), 3);
      const navy = "#0b1937",
        ice = "#9abaf7",
        white = "#fcfdff",
        mint = "#6ff4d1",
        dim = "#b5c6e4";
      function text(
        s,
        x,
        y,
        size,
        color = white,
        weight = 500,
        align = "left",
        width = 2000,
      ) {
        ctx.font =
          weight +
          " " +
          size +
          'px "Helvetica Neue","PingFang SC","Noto Sans CJK SC",sans-serif';
        ctx.textAlign = align;
        ctx.fillStyle = color;
        if (ctx.measureText(s).width > width)
          throw new Error("Text overflow: " + s);
        ctx.fillText(s, x, y);
      }
      function rect(x, y, w, h, c, r = 0) {
        ctx.beginPath();
        ctx.roundRect(x, y, w, h, r);
        ctx.fillStyle = c;
        ctx.fill();
      }
      function circle(x, y, r, c) {
        ctx.beginPath();
        ctx.arc(x, y, r, 0, Math.PI * 2);
        ctx.fillStyle = c;
        ctx.fill();
      }
      function lines(x, y, content, size, gap, color, weight, width) {
        content.forEach((s, i) =>
          text(s, x, y + i * gap, size, color, weight, "left", width),
        );
      }
      function frame(clip, t) {
        const seq = maps[clip],
          f = seq.frames.filter((f) => f.t <= t).at(-1) || seq.frames[0];
        const q = clip.endsWith("query") || clip === "handoff-intro";
        const scale =
          (clip === "handoff" ? 1128 : clip === "proof" ? 1100 : 1140) /
          seq.width;
        const x = Math.round(1280 - (seq.width * scale) / 2);
        const y = Math.round(
          q
            ? 374
            : clip === "handoff"
              ? 220
              : clip === "bank-result"
                ? 170 - 340 * ease((t - 3650) / 750)
                : clip === "proof"
                  ? 123
                  : 129,
        );
        ctx.save();
        ctx.beginPath();
        ctx.roundRect(668, 96, 1224, 888, 23);
        ctx.clip();
        const w = seq.width * scale,
          h = f.height * scale;
        ctx.shadowColor = "#12468520";
        ctx.shadowBlur = 25;
        ctx.shadowOffsetY = 12;
        rect(x, y, w, h, "white", 10);
        ctx.shadowColor = "transparent";
        ctx.drawImage(f.img, x, y, w, h);
        const next = seq.frames.find((f) => f.t > t && f.click);
        if (
          f.click &&
          f.cursor &&
          t - f.t < 260 &&
          t - f.t >= 0 &&
          f.cursor[1] < f.height
        ) {
          const k = (t - f.t) / 260;
          const a = x + scale * f.cursor[0],
            b = y + scale * f.cursor[1];
          ctx.globalAlpha = (1 - k) * 0.9;
          circle(a, b, 10 + 28 * k, "#2775f855");
          circle(a, b, 7, "#1c61ee");
        }
        if (
          next &&
          next.cursor &&
          next.t - t < 350 &&
          next.cursor[1] < f.height
        ) {
          const k = ease(1 - (next.t - t) / 350);
          const a = x + next.cursor[0] * scale + 18 * (1 - k),
            b = y + next.cursor[1] * scale + 9 * (1 - k);
          ctx.globalAlpha = k;
          circle(a, b, 17, "#2879ff41");
          circle(a, b, 8, "white");
          circle(a, b, 6, "#205df4");
        }
        ctx.restore();
      }
      const titles = [
        [
          "DELIVERY",
          "签收了 80 台，",
          "能签验收吗？",
          "80 received. How many passed?",
        ],
        [
          "COLLECTIONS",
          "第二笔还没确认，",
          "回款达标了吗？",
          "Can we count a pending payment?",
        ],
        ["HANDOFF", "一句交接，", "三岗怎么分？", "One note. Three owners."],
      ];
      window.render = (id, t, d, still) => {
        ctx.globalAlpha = 1;
        const grad = ctx.createLinearGradient(0, 0, 1770, 1080);
        grad.addColorStop(0, "#122d64");
        grad.addColorStop(0.39, navy);
        grad.addColorStop(1, "#102853");
        rect(0, 0, 1920, 1080, grad);
        for (let y = 0; y < 1080; y += 36)
          for (let x = 0; x < 1920; x += 36)
            circle(x + 8, y + 8, 1.05, "#aac7ff1c");
        ctx.drawImage(mark, 68, 46, 48, 48);
        text("Anti-FOMO", 132, 84, 38, white, 700);
        text(
          "24.49.0-alpha.5      /      CONSOLE",
          1842,
          67,
          22,
          dim,
          600,
          "right",
        );
        text(
          "隔离工作台    ·    合成数据    /    Synthetic inputs",
          68,
          1030,
          23,
          dim,
        );
        if (id < 3) {
          rect(668, 96, 1224, 888, "#eaf1fc", 23);
          const [chapter, a, b, en] = titles[id];
          text("0" + (id + 1) + "    /    " + chapter, 68, 213, 26, mint, 700);
          lines(66, 323, [a, b], 67, 90, white, 700, 585);
          text(en, 70, 477, 28, ice, 500, "left", 574);
          let clip, ms, steps, legend, tick;
          if (id === 0) {
            clip = t < 2200 ? "proof-intro" : "proof";
            ms = t < 2200 ? t : t - 2200;
            steps =
              t < 3830
                ? ["先查验收通过记录", "签收单只能证明收货。"]
                : t < 8490
                  ? ["逐笔录入已核实的凭证", "核对对象、时段、环节和单位。"]
                  : [
                      "验收通过 78 台，还差 2 台",
                      "交付继续查这两台的验收记录。",
                    ];
            legend =
              t < 3830
                ? "签收    /    RECEIVED"
                : t < 8490
                  ? "复算    /    RECOUNT"
                  : "缺口    /    SHORTFALL";
            tick =
              t < 3830
                ? 80
                : t < 8490
                  ? t < 5580
                    ? 0
                    : t < 7350
                      ? 75
                      : 78
                  : 78;
            for (let i = 0; i < 80; i++) {
              const c =
                i >= tick
                  ? t >= 8490
                    ? "#ffba73"
                    : "#405577"
                  : t < 3830
                    ? "#679aff"
                    : i >= 75
                      ? mint
                      : "#709fff";
              rect(
                70 + (i % 16) * 32,
                576 + Math.floor(i / 16) * 30,
                24,
                22,
                c,
                4,
              );
            }
            text(
              t < 3830
                ? "80 / 80"
                : t < 5580
                  ? "— / 80"
                  : t < 7350
                    ? "75 / 80"
                    : "78 / 80",
              70,
              779,
              44,
              white,
              700,
            );
          } else if (id === 1) {
            clip = t < 3750 ? "bank-query" : "bank-result";
            ms = t < 3750 ? t : t - 3750;
            legend =
              t < 3750 ? "应收    /    DUE" : "待核实    /    UNCONFIRMED";
            steps =
              t < 3750
                ? ["先看应收，再看实际到账", "第二笔到账金额仍待确认。"]
                : t < 7200
                  ? ["暂不判断是否达标", "请同事补充第二笔的到账金额。"]
                  : ["展开依据，复查计入范围", "核对同一应收项，扣除退款。"];
            text("¥ 8,000", 70, 639, 85, white, 700);
            rect(70, 685, 490, 20, "#41557c", 8);
            rect(70, 685, 367.5 * ease(t / 1450), 20, mint, 8);
            text("已到账  ¥ 6,000", 70, 765, 33, mint, 600);
          } else {
            clip = t < 2100 ? "handoff-intro" : "handoff";
            ms = t < 2100 ? t : t - 2100;
            legend = "本次核对    /    CHECKLIST";
            steps =
              t < 3700
                ? ["先定位角色和原话", "每件事都能对照原始分句。"]
                : t < 6650
                  ? ["只看还没核对的事项", "切回全部，仍能看到勾选进度。"]
                  : ["还需交付确认复验条件", "勾选只做阅读标记，不会关单。"];
            for (const [i, [owner, task]] of [
              ["售前", "原厂账号"],
              ["销售", "额外培训"],
              ["交付", "返工复验"],
            ].entries()) {
              const done = t >= [3700, 6650, Infinity][i],
                y = 610 + i * 78;
              circle(89, y - 12, 18, done ? mint : "#49628e");
              if (done) {
                ctx.strokeStyle = navy;
                ctx.lineWidth = 4;
                ctx.beginPath();
                ctx.moveTo(80, y - 12);
                ctx.lineTo(86, y - 5);
                ctx.lineTo(98, y - 19);
                ctx.stroke();
              }
              text(owner, 132, y, 35, white, 600);
              text(task, 275, y, 35, done ? mint : dim, 500);
            }
          }
          if (id !== 2) text(legend, 330, 775, 20, ice, 600, "left", 323);
          text(steps[0], 68, 874, 39, mint, 600, "left", 582);
          text(steps[1], 68, 933, 32, white, 500, "left", 578);
          frame(clip, ms);
          text(
            "Chromium     /     实机操作节选",
            1840,
            1030,
            23,
            dim,
            500,
            "right",
          );
        } else {
          text("04    /    QUALITY CHECK", 70, 203, 25, mint, 700);
          text("同一批题，哪些判断更可靠了？", 68, 321, 77, white, 700);
          text(
            "V20.13    →    V24 α5      ·      历史合成题回放    /    Replay",
            70,
            405,
            33,
            ice,
          );
          for (const [i, [desc, old, v, n]] of [
            ["严格命中", "412", "463", "492"],
            ["明确题被追问", "40", "17", "168"],
            ["交接事项全命中", "140", "160", "160"],
          ].entries()) {
            const x = 70 + i * 603;
            rect(x, 485, 558, 2, "#506891");
            text(desc, x, 562, 38, white, 600);
            text(old, x, 705, 80, dim, 600);
            text("→", x + 167, 704, 58, ice);
            text(v, x + 256, 705, 86, mint, 700);
            text("/ " + n, x + 430, 703, 37, dim);
            rect(x, 762, 535, 8, "#2c4879", 4);
            rect(
              x,
              762,
              (535 * (Number(old) + (v - old) * ease(t / 1000))) / n,
              8,
              mint,
              4,
            );
          }
          text(
            "第三批独立首测基线和 α4 均为 54 / 96，α5 回放为 56 / 96。重要结论仍需人工核实。",
            70,
            912,
            39,
            white,
            500,
            "left",
            1790,
          );
          text(
            "github.com/ChrisChen667788/antifomo",
            1842,
            1030,
            25,
            dim,
            600,
            "right",
          );
        }
        rect(0, 1074, 1920 * clamp(t / d), 6, mint);
        return still
          ? canvas.toDataURL("image/png")
          : canvas.toDataURL("image/jpeg", 0.96);
      };
    },
    { maps, logo },
  );
  const scenes = [
    ["acceptance", 12, [0, 4.5, 9.6]],
    ["payment", 10, [2.8, 6, 9]],
    ["handoff", 11, [1, 4.9, 7.4, 10]],
    ["scores", 6, [2]],
  ];
  const grab = async (id, t, d, still) =>
    Buffer.from(
      (
        await page.evaluate(
          (args) => window.render(...args),
          [id, t * 1000, d * 1000, still],
        )
      ).split(",")[1],
      "base64",
    );
  for (const [id, [name, d, keys]] of scenes.entries()) {
    if (preview) {
      for (const t of keys)
        writeFileSync(
          join(out, name + "-" + t + ".png"),
          await grab(id, t, d, true),
        );
      continue;
    }
    const enc = spawn(
      "ffmpeg",
      [
        "-loglevel",
        "error",
        "-y",
        "-framerate",
        String(fps),
        "-f",
        "image2pipe",
        "-vcodec",
        "mjpeg",
        "-i",
        "-",
        "-an",
        "-vf",
        "scale=in_range=pc:out_range=tv:out_color_matrix=bt709,format=yuv420p",
        "-colorspace",
        "bt709",
        "-color_primaries",
        "bt709",
        "-color_trc",
        "bt709",
        "-c:v",
        "libx264",
        "-threads",
        "4",
        "-crf",
        "16",
        "-preset",
        "fast",
        "-movflags",
        "+faststart",
        join(out, name + ".mp4"),
      ],
      { stdio: ["pipe", "ignore", "inherit"] },
    );
    const done = once(enc, "close");
    for (let k = 0; k < d * fps; k++)
      if (!enc.stdin.write(await grab(id, k / fps, d, false)))
        await once(enc.stdin, "drain");
    enc.stdin.end();
    assert.equal((await done)[0], 0);
    console.log(name);
  }
  if (!preview) {
    writeFileSync(
      join(out, "sequence.txt"),
      scenes.map(([n]) => "file '" + n + ".mp4'\n").join(""),
    );
    const ff = (...args) =>
      execFileSync("ffmpeg", ["-loglevel", "error", "-y", ...args], {
        cwd: out,
      });
    ff(
      "-f",
      "concat",
      "-i",
      "sequence.txt",
      "-c",
      "copy",
      "-movflags",
      "+faststart",
      "review.mp4",
    );
    for (const [name] of scenes.slice(0, 3))
      ff(
        "-i",
        name + ".mp4",
        "-filter_complex",
        "fps=8,scale=1008:-2:flags=lanczos,split[a][b];[a]palettegen=max_colors=220:stats_mode=full[p];[b][p]paletteuse=dither=bayer:bayer_scale=4:diff_mode=rectangle",
        "-loop",
        "0",
        name + ".gif",
      );
    writeFileSync(join(out, "poster.png"), await grab(0, 10, 12, true));
  }
} finally {
  await browser.close();
}

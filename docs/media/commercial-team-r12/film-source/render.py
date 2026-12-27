"""Offline editorial cut of a real, isolated Anti-FOMO team run. Requires Pillow, FFmpeg and prepared recordings/narration."""

from pathlib import Path
from functools import lru_cache
from PIL import Image, ImageDraw, ImageFont
import json, math, subprocess, wave
import argparse
import os
import tempfile

BASE = Path(__file__).resolve().parent
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--output", type=Path, default=BASE.parent)
parser.add_argument("--poster-only", action="store_true")
args = parser.parse_args()
cache = tempfile.TemporaryDirectory(prefix="anti-fomo-film-")
E = Path(cache.name)
RAW = BASE / "captures"
V = BASE
OUT = args.output.resolve()
OUT.mkdir(parents=True, exist_ok=True)
W, H = 1920, 1080
FPS = 30


def locate_font():
    override = os.environ.get("AF_ZH_FONT")
    locations = [
        override,
        "/System/Library/Fonts/Hiragino Sans GB.ttc",
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    ]
    return next((str(p) for p in locations if p and Path(p).is_file()), None)


FONT = locate_font()
if not FONT:
    raise SystemExit("Set AF_ZH_FONT and AF_ZH_BOLD_FONT to installed CJK sans fonts.")
DEFAULT_BOLD_INDEX = "2" if "Hiragino Sans GB" in FONT else "0"
BOLD_FONT = os.environ.get("AF_ZH_BOLD_FONT", FONT)
BOLD_INDEX = int(os.environ.get("AF_ZH_BOLD_INDEX", DEFAULT_BOLD_INDEX))
FP = BASE / "fonts"
navy = "#101f35"
muted = "#9cb3cb"
white = "#f5f8fc"
sky = "#81ddff"
blue = "#1656d4"
border = "#30445d"
paper = "#edf2f6"


@lru_cache(None)
def font(size, fam="zh"):
    if fam in ["zh", "bold"]:
        return ImageFont.truetype(
            BOLD_FONT if fam == "bold" else FONT,
            size,
            index=BOLD_INDEX if fam == "bold" else 0,
        )
    return ImageFont.truetype(
        str(
            FP
            / (
                {
                    "mono": "IBMPlexMono-Regular.ttf",
                    "mb": "IBMPlexMono-Bold.ttf",
                    "latin": "Montserrat-Black.ttf",
                }[fam]
            )
        ),
        size,
    )


def txt(d, x, y, s, size=30, color=white, fam="zh"):
    d.text((x, y), s, font=font(size, fam), fill=color, anchor="lt", stroke_width=0)


def line(d, x, y, X, Y, c, w=1):
    d.line((x, y, X, Y), fill=c, width=w)


def ease(x):
    x = min(1, max(x, 0))
    return x * x * (3 - 2 * x)


def poly(d, pts, c):
    d.polygon(pts, fill=c)


def logo(d, x, y, sz=56, flip=False):
    c = blue if flip else sky
    d.rounded_rectangle((x, y, x + sz, y + sz), radius=sz * 0.23, fill=c)
    fg = white if flip else navy
    p = lambda k: round(sz * k)
    for off in [0.2, 0.32]:
        d.arc(
            (x + p(off), y + p(off), x + sz - p(off), y + sz - p(off)),
            306,
            615,
            fill=fg,
            width=max(2, p(0.04)),
        )
    line(d, x + p(0.50), y + p(0.50), x + p(0.83), y + p(0.18), fg, p(0.045))


def header(d, scope, index, light=False):
    fg = navy if light else white
    sub = "#4d657e" if light else muted
    logo(d, 72, 50, 53, light)
    txt(d, 141, 58, "Anti-FOMO", 36, fg, "latin")
    line(d, 389, 56, 389, 96, sub)
    txt(d, 408, 65, "商业工作台", 24, sub, "bold")
    txt(d, 1455, 65, scope, 22, sub, "zh")
    txt(d, 1758, 65, f"{index + 1:02d} / 07", 21, sub, "mono")
    line(d, 72, 137, 1848, 137, "#b7c6d0" if light else border)


def bottom(d, idx, local, dur, cap, light=False):
    fg = navy if light else white
    sub = "#587086" if light else muted
    rule = "#bac8d3" if light else border
    line(d, 72, 935, 1848, 935, rule)
    txt(d, 74, 967, "旁白", 20, sub, "bold")
    line(d, 152, 964, 152, 1005, rule, 2)
    if cap:
        txt(d, 178, 965, cap, 35 if len(cap) < 35 else 32, fg, "zh")
    for n in range(7):
        x = 72 + n * 254
        line(d, x, 1040, x + 240, 1040, rule, 3)
        if n < idx or n == idx and local > 0:
            prog = 1 if n < idx else local / dur
            line(d, x, 1040, x + 240 * min(1, prog), 1040, blue if light else sky, 4)


def heading(d, kicker, title, parts, hint, light=False):
    fg = navy if light else white
    sub = "#49627b" if light else muted
    ac = blue if light else sky
    txt(d, 76, 224, kicker, 26, ac, "bold")
    for j, a in enumerate(title):
        txt(d, 71, 300 + j * 99, a, 81, fg, "bold")
    line(d, 75, 586, 148, 586, ac, 4)
    for j, a in enumerate(parts):
        txt(d, 76, 625 + j * 49, a, 32, fg, "zh")
    txt(d, 76, 852, hint, 21, sub, "zh")


def intro(d, poster=False):
    txt(d, 76, 208, "销售  /  售前  /  交付  /  服务", 28, sky, "bold")
    txt(d, 68, 300, "从招采线索", 119, white, "bold")
    txt(d, 68, 454, "到续约交接", 119, white, "bold")
    line(d, 78, 653, 174, 653, sky, 5)
    txt(d, 77, 697, "用同一套项目证据，接好下一棒。", 38, white)
    txt(d, 77, 812, "2.126", 29, sky, "mono")
    txt(d, 209, 809, "商业团队工作流实机讲解", 29, muted)
    # Procurement dossier art, explicitly typeset as editorial wayfinding, outside the UI.
    ox, oy = 1055, 171
    poly(
        d,
        [(ox, oy + 98), (ox + 566, oy + 18), (ox + 766, oy + 76), (ox + 230, oy + 165)],
        "#244b72",
    )
    poly(
        d,
        [
            (ox + 7, oy + 128),
            (ox + 573, oy + 48),
            (ox + 772, oy + 105),
            (ox + 232, oy + 196),
        ],
        "#32638e",
    )
    poly(
        d,
        [
            (ox + 14, oy + 158),
            (ox + 580, oy + 78),
            (ox + 786, oy + 135),
            (ox + 236, oy + 227),
        ],
        "#4482b0",
    )
    for j, (no, role, action) in enumerate(
        [
            ("01", "销售", "找到值得跟的公告"),
            ("02", "售前", "逐条核对投标要求"),
            ("03", "交付与服务", "回查承诺和履行依据"),
        ]
    ):
        y = 405 + j * 137
        line(d, 1071, y, 1798, y, "#416281", 2)
        txt(d, 1074, y + 20, no, 27, sky, "mono")
        txt(d, 1152, y + 18, role, 35, white, "bold")
        txt(d, 1152, y + 67, action, 24, muted)
    line(d, 1071, 811, 1798, 811, "#416281", 2)


def data_scene(d):
    heading(
        d,
        "公开来源试搜",
        ["什么值得", "跟进？"],
        ["只看这一轮公开采购样本。", "销售仍要回到原文作判断。"],
        "来源  深圳市医疗保障局公开采购栏目",
        True,
    )
    x = 790
    txt(d, x, 200, "两次实际采集", 40, navy, "bold")
    txt(d, x, 267, "04", 155, navy, "latin")
    txt(d, 1094, 376, "份不同公告", 36, navy, "bold")
    txt(d, 1370, 278, "01", 116, blue, "latin")
    txt(d, 1563, 366, "项待人工复核", 32, blue, "bold")
    line(d, x, 483, 1840, 483, "#9cb1c0", 2)
    rows = [
        ("01", "数智化平台开发项目 · 监理服务", "标题排除"),
        ("02", "数智化平台开发项目 · 设计咨询服务", "待人工复核"),
        ("03", "医保历史缴费年限核查处理服务", "未入候选"),
        ("04", "医保政策宣传印刷品项目", "未入候选"),
    ]
    for j, (n, title, tag) in enumerate(rows):
        y = 510 + j * 80
        if j == 1:
            d.rounded_rectangle(
                (x - 10, y - 9, 1842, y + 60), radius=10, fill="#d7e9fd"
            )
        txt(d, x + 7, y + 9, n, 24, blue if j == 1 else "#648095", "mono")
        txt(d, x + 78, y + 7, title, 31, navy, "bold" if j == 1 else "zh")
        txt(d, 1668, y + 10, tag, 23, blue if j == 1 else "#516e84", "bold")
    txt(d, x, 858, "2026.12.02   /   标题为简写   /   小样本试搜", 22, "#49627b", "zh")


chapters = [
    None,
    (
        "销售运营  /  赛道订阅",
        ["先圈定", "想跟的赛道"],
        ["选定来源、轮数和有效期。", "每轮任务都有可回查的状态。"],
        "工作台  /  情报雷达",
        "连续采集",
        "创建、暂停与恢复采集计划",
        "radar",
    ),
    None,
    (
        "售前  /  标包响应",
        ["把条款拆成", "验收检查项"],
        ["要求什么？用什么证明？", "先让每行响应都有原文可查。"],
        "工作台  /  售前与投标",
        "标包响应编审",
        "供应商授权书 · 签发主体与有效期",
        "bid",
    ),
    (
        "售前  /  证据更正",
        ["证明撤回后，", "先封存旧稿"],
        ["团队记录重建原因。", "另一位成员复核当前响应。"],
        "工作台  /  售前与投标",
        "标包响应编审",
        "旧稿依据已不可读取",
        "recovery",
    ),
    (
        "交付与服务  /  项目工单",
        ["把承诺带到", "交付现场"],
        ["用同一项目的工单建计划。", "交付人与接收人看同一项承诺。"],
        "工作台  /  交付与服务",
        "客户成功计划",
        "服务承诺、健康诊断与合同通知窗口",
        "service",
    ),
    None,
]


@lru_cache(None)
def base(i):
    im = Image.new("RGB", (W, H), paper if i == 2 else navy)
    d = ImageDraw.Draw(im)
    header(
        d,
        "公开来源 · 样本记录"
        if i == 2
        else ("商业团队 · 工作流" if i in [0, 6] else "实机 · 合成团队演练"),
        i,
        i == 2,
    )
    if i == 0:
        intro(d)
    elif i == 2:
        data_scene(d)
    elif i == 6:
        heading(
            d,
            "销售  /  续约准备",
            ["下次见客户，", "带上什么？"],
            ["带上已履行的服务承诺。", "把待跟进的风险交给具体的人。"],
            "内部决议与交接  /  客户成功计划",
        )
        x = 918
        line(d, x, 219, x, 841, border, 2)
        for j, (n, title, detail) in enumerate(
            [
                ("01", "服务承诺", "查看来源工单和逐项履行情况"),
                ("02", "客户健康", "用采用与可靠性的分子、分母解释判断"),
                ("03", "续约交接", "登记提醒，由接收人逐项确认"),
            ]
        ):
            y = 242 + j * 204
            txt(d, x + 60, y, n, 31, sky, "mono")
            txt(d, x + 157, y - 5, title, 57, white, "bold")
            txt(d, x + 157, y + 83, detail, 30, muted)
            line(d, x + 57, y + 155, 1828, y + 155, border, 2)
    else:
        k, title, parts, hint, tab, cap, key = chapters[i]
        heading(d, k, title, parts, hint)
        d.rounded_rectangle((710, 205, 1846, 850), radius=14, fill="#233a54")
        txt(d, 743, 228, tab, 29, white, "bold")
        txt(d, 1697, 230, "工作台", 22, muted)
        line(d, 743, 775, 1816, 775, "#49617d")
        txt(d, 743, 800, cap, 25, "#c8dced")
    return im


def source_frame(i, t, duration):
    key = chapters[i][-1]
    p = t / duration
    if key == "recovery":
        im = Image.open(RAW / "response-recovery.png")
        y = 196 + int(156 * ease(p))
        x = 220
    else:
        files = sorted((E / key).glob("*.jpg"))
        low = {"radar": 2, "bid": 15, "service": 14}[key]
        high = len(files) - 1
        idx = round(low + (high - low) * ease((p - 0.05) / 0.73))
        im = Image.open(files[idx])
        x = 225
        a, b = {"radar": (125, 447), "bid": (350, 442), "service": (195, 327)}[key]
        y = round(a + (b - a) * ease((p - 0.28) / 0.51))
    width = 913
    height = 398
    return im.crop((x, y, x + width, y + height)).resize(
        (1102, 480), Image.Resampling.LANCZOS
    )


def frame(i, s, dur, cap):
    im = base(i).copy()
    d = ImageDraw.Draw(im)
    if chapters[i]:
        im.paste(source_frame(i, s, dur), (727, 280))
    if i == 0:
        # Follow the hand-off from one role to the next on the chapter rail.
        f = ease(s / max(dur * 0.80, 1))
        node = 409 + int(274 * f)
        line(d, 1049, 409, 1049, node, sky, 3)
        d.ellipse((1044, node - 5, 1054, node + 5), fill=sky)
    if i == 6:
        f = ease(s / max(dur * 0.78, 1))
        node = 263 + int(408 * f)
        line(d, 918, 263, 918, node, sky, 3)
        d.ellipse((912, node - 6, 924, node + 6), fill=sky)
    if i == 2:
        line(d, 780, 656, 780, 656 - 78 * ease(s / 1.45), blue, 5)
    bottom(d, i, s, dur, cap, i == 2)
    return im


def format_ts(s):
    ms = round(s * 1000)
    return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d}.{ms % 1000:03d}"


def poster():
    im = base(0).copy()
    d = ImageDraw.Draw(im)
    line(d, 72, 931, 1848, 931, border)
    d.ellipse((78, 961, 132, 1015), fill=sky)
    poly(d, [(99, 976), (99, 1001), (118, 988)], navy)
    txt(d, 158, 972, "观看实机讲解", 29, white, "bold")
    txt(d, 1432, 977, "中文旁白   ·   中文字幕", 23, muted)
    im.save(OUT / "poster.jpg", quality=94, subsampling=0, optimize=True)


def render():
    cues = json.loads((V / "lines.json").read_text())
    lines = [["".join(row), *row] for row in cues]
    cue_breaks = json.loads((V / "cue-breaks.json").read_text())
    timing = []
    wavpaths = []
    total = 0
    for i, x in enumerate(lines):
        wav = V / "audio" / f"{i:02d}.flac"
        p = str(E / f"n{i}.wav")
        subprocess.run(
            [
                "ffmpeg",
                "-loglevel",
                "error",
                "-y",
                "-i",
                str(wav),
                "-af",
                "highpass=f=65,loudnorm=I=-16:LRA=7:TP=-1.5",
                "-ar",
                "48000",
                "-ac",
                "1",
                p,
            ],
            check=True,
        )
        with wave.open(p) as w:
            samples = w.readframes(w.getnframes())
            n = w.getnframes()
            rate = w.getframerate()
        lead = 0.24
        tail = 0.6 if i != 6 else 1.1
        sf = n / rate
        frames = math.ceil((lead + sf + tail) * FPS)
        duration = frames / FPS
        # The narrator records the clauses separately. Preserve the measured splice time.
        split = cue_breaks[i]
        assert 0 < split < sf, f"Invalid caption break for chapter {i + 1}"
        timing.append((lead, split, sf, duration, frames))
        wavpaths.append(p)
        total += duration
    with wave.open(str(E / "mix.wav"), "wb") as w:
        w.setparams((1, 2, 48000, 0, "NONE", "not compressed"))
        for p, (lead, split, sf, dur, frames) in zip(wavpaths, timing):
            with wave.open(p) as a:
                s = a.readframes(a.getnframes())
            before = round(lead * 48000)
            remaining = round(dur * 48000) - before - len(s) // 2
            w.writeframes(b"\x00\x00" * before + s + b"\x00\x00" * remaining)
    off = 0
    vtt = ["WEBVTT", ""]
    for ln, (lead, sp, sf, du, _) in zip(lines, timing):
        for a, b, st in [
            (lead, lead + sp, ln[1]),
            (lead + sp, lead + sf + 0.12, ln[2]),
        ]:
            vtt.extend([format_ts(a + off) + " --> " + format_ts(b + off), st, ""])
        off += du
    (OUT / "subtitles.vtt").write_text("\n".join(vtt))
    (E / "timing.json").write_text(json.dumps(timing))
    print("duration", total, timing, flush=True)
    process = subprocess.Popen(
        [
            "ffmpeg",
            "-y",
            "-loglevel",
            "error",
            "-f",
            "rawvideo",
            "-pix_fmt",
            "rgb24",
            "-s",
            "1920x1080",
            "-r",
            str(FPS),
            "-i",
            "-",
            "-i",
            str(E / "mix.wav"),
            "-map",
            "0:v",
            "-map",
            "1:a",
            "-c:v",
            "libx264",
            "-threads",
            "5",
            "-preset",
            "veryfast",
            "-crf",
            "19",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-b:a",
            "160k",
            "-movflags",
            "+faststart",
            str(OUT / "walkthrough.mp4"),
        ],
        stdin=subprocess.PIPE,
    )
    try:
        for i, (ln, (lead, sp, sf, du, cnt)) in enumerate(zip(lines, timing)):
            for j in range(cnt):
                s = j / FPS
                cap = ln[1] if s < lead + sp else ln[2]
                im = frame(
                    i, s, du, cap if lead - 0.08 <= s <= lead + sf + 0.18 else ""
                )
                process.stdin.write(im.tobytes())
            print("chapter", i, flush=True)
    finally:
        process.stdin.close()
        assert process.wait() == 0


if __name__ == "__main__":
    for family in ["radar", "bid", "service"]:
        folder = E / family
        folder.mkdir()
        subprocess.run(
            [
                "ffmpeg",
                "-hide_banner",
                "-loglevel",
                "error",
                "-y",
                "-i",
                str(RAW / (family + ".webm")),
                "-vf",
                "fps=12",
                "-q:v",
                "2",
                str(folder / "%03d.jpg"),
            ],
            check=True,
        )
    poster()
    if not args.poster_only:
        render()

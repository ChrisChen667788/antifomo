"""Native diagrams. One editable object group per symbol, no embedded art."""

if __package__:
    from .commercial_slides_priors import DESIGN as P
else:
    from commercial_slides_priors import DESIGN as P


def draw(name, n, top, h, box, dot, path, text, op):
    left = P["grid_edge"]
    gap = P["grid_gap"]
    stem = P["stem"]
    font = P["body"]

    def begin(label):
        op("symbol", label, 0, 0, 0, 0)

    def end():
        op("end", "", 0, 0, 0, 0)

    if name == "planes":
        # The planes share a vertical axis. There is no implied network hop.
        for i in range(4):
            cy = top + (i + 0.5) * h / 4
            x = left + 94
            begin(("gateway", "distribution", "processor", "storage")[i])
            z = min(21, h / 14)
            path(
                "ink",
                x - 83,
                cy,
                x,
                cy + z,
                x + 83,
                cy,
                x + 83,
                cy + 9,
                x,
                cy + z + 9,
                x - 83,
                cy + 9,
            )
            path("accent", x - 83, cy, x, cy - z, x + 83, cy, x, cy + z)
            path("tint", x - 66, cy, x, cy - z + 4, x + 66, cy, x, cy + z - 4)
            if i == 0:
                box(x - 19, cy - 8, 38, 15, "ink")
                box(x - 16, cy - 5, 32, 9, "bg")
                for j in range(3):
                    dot(x + (j - 1) * 8, cy, 2, "accent")
            elif i == 1:
                box(x - 25, cy - 1, 50, 2, "ink")
                for j in (-1, 0, 1):
                    dot(x + j * 25, cy, 6, "ink")
                    dot(x + j * 25, cy, 3, "bg")
            elif i == 2:
                for j in range(5):
                    box(x - 16 + 7 * j, cy - 10, 4, 20, "ink")
                box(x - 21, cy - 7, 42, 14, "ink")
                box(x - 15, cy - 4, 30, 8, "bg")
            else:
                for j in (-1, 0, 1):
                    box(x - 17, cy + j * 6 - 2, 34, 4, "ink")
                    box(x + 10, cy + j * 6 - 1, 4, 2, "bg")
            end()
            box(x + 92, cy, 47, 1, "rule")
            dot(x + 139, cy, 3, "accent")
            if i:
                box(left + 253, cy - h / 8, 960 - 2 * left - 253, 1, "rule")
            text(
                f"head{i}", left + 255, cy - h / 8 + 2, 178, h / 4 - 4, 19, "ink", True
            )
            text(
                f"text{i}",
                left + 447,
                cy - h / 8 + 2,
                960 - 2 * left - 447,
                h / 4 - 4,
                16,
                "ink",
            )
    elif name == "conditionList":
        # No arrow or invented stage number for the exception.
        row = h / 4
        for i in range(4):
            y = top + (i + 0.5) * row
            if i == 3:
                box(36, y - row / 2 + 2, 888, row - 4, "tint")
                box(36, y - row / 2 + 2, 4, row - 4, "accent")
                begin("condition")
                path("accent", 69, y, 87, y - 18, 105, y, 87, y + 18)
                box(85, y - 9, 4, 11, "bg")
                dot(87, y + 7, 2.3, "bg")
                end()
            else:
                if i:
                    box(52, y - row / 2, 862, 1, "rule")
                dot(87, y, 18, "accent")
                text(f"num{i}", 69, y - 14, 36, 28, 14, "bg", True, True)
            text(f"head{i}", 134, y - row / 2 + 5, 178, row - 10, 19, "ink", True)
            text(f"text{i}", 329, y - row / 2 + 5, 575, row - 10, 17, "ink")
    elif name in ("returnBranch", "exceptionRow"):
        # Three neutral pictograms, one independent condition. The return
        # points at intake only when the user supplied that target.
        rh = h - 82
        for i in range(3):
            x = 36 + i * 306
            cx = x + 138
            y = top + rh * 0.20
            begin(("intake", "document", "verification")[i])
            dot(cx, y, 31, "tint")
            if i == 0:
                box(cx - 19, y - 13, 38, 24, "accent")
                path("accent", cx - 12, y + 9, cx - 12, y + 18, cx - 2, y + 9)
                for j in (-1, 0, 1):
                    dot(cx + 9 * j, y - 1, 2, "bg")
            elif i == 1:
                box(cx - 14, y - 18, 28, 36, "accent")
                box(cx - 12, y - 16, 24, 32, "bg")
                for j in (-1, 0, 1):
                    box(cx - 8, y + 8 * j - 1, 16 if j != 1 else 10, 2, "accent")
            else:
                dot(cx - 4, y - 4, 14, "accent")
                dot(cx - 4, y - 4, 10, "bg")
                path(
                    "accent",
                    cx + 4,
                    y + 8,
                    cx + 8,
                    y + 4,
                    cx + 20,
                    y + 16,
                    cx + 16,
                    y + 20,
                )
            end()
            if i < 2 and name == "returnBranch":
                box(cx + 44, y - 1, 205, 2, "rule")
                path("accent", cx + 249, y - 5, cx + 259, y, cx + 249, y + 5)
            text(f"head{i}", x, top + rh * 0.4, 276, 36, 20, "ink", True, True)
            text(
                f"text{i}",
                # Leave room for a 19-glyph caption even when desktop
                # PowerPoint substitutes its CJK font. Keep the 28 pt gutters.
                x - 1,
                top + rh * 0.4 + 38,
                278,
                rh * 0.6 - 43,
                16,
                "ink",
                False,
                True,
            )
        y = top + rh + 39
        box(36, y - 37, 888, 74, "tint")
        box(36, y - 37, 4, 74, "accent")
        if name == "returnBranch":
            path(
                "accent",
                112,
                y - 6,
                128,
                y - 22,
                144,
                y - 6,
                131,
                y - 6,
                131,
                y + 10,
                165,
                y + 10,
                165,
                y + 15,
                126,
                y + 15,
                126,
                y - 6,
            )
        text("head3", 179, y - 34, 160, 68, 19, "ink", True)
        text("text3", 348, y - 34, 559, 68, 16, "ink")
    elif name == "indicators":
        # Do not equate the magnitude of independent units with area, colour
        # or rank. The number and unit come verbatim from a single field.
        left = P["metric_edge"]
        pitch = (960 - 2 * left) / n
        y = top + h / 2
        box(left, y - 82, pitch * n, 1, "rule")
        box(left, y + 82, pitch * n, 1, "rule")
        for i in range(n):
            x = left + pitch * i
            box(x, y - 84, 36, 4, "accent")
            if i:
                box(x, y - 54, 1, 108, "rule")
            text(f"head{i}", x + 12, y - 57, pitch - 24, 39, 18, "dim", False, True)
            text(
                f"text{i}",
                x + 8,
                y - 14,
                pitch - 16,
                82,
                P["metric"],
                "ink",
                True,
                True,
            )
    elif name == "change":
        w = (960 - left * 2 - gap) / 2
        top += h * 0.08
        for i in range(2):
            x = left + i * (w + gap)
            box(x, top, w, 4, "accent")
            box(x, top + 5, w, h * 0.24, "tint")
            text(
                f"head{i}",
                x + 18,
                top + 6,
                w - 36,
                h * 0.24 - 2,
                P["heading"],
                "ink",
                True,
            )
            text(f"text{i}", x + 18, top + 0.26 * h, w - 36, h * 0.51, 20)
            box(x, top + h * 0.80, w, 1, "rule")
    elif name == "diagnosis":
        row = h / 3
        for i in range(3):
            y = top + (i + 0.5) * row
            if i:
                box(left, y - row / 2, 960 - 2 * left, 1, "rule")
            x = left + 36
            begin(("signal", "investigation", "adjustment")[i])
            dot(x, y, 29, "tint")
            if i == 0:
                for j, height in enumerate([9, 18, 29, 13]):
                    box(
                        x - 13 + j * 8,
                        y - height / 2,
                        4,
                        height,
                        "accent" if j == 2 else "ink",
                    )
            elif i == 1:
                dot(x - 3, y - 3, 13, "ink")
                dot(x - 3, y - 3, 10, "tint")
                dot(x - 3, y - 3, 4, "accent")
                path("ink", x + 4, y + 7, x + 7, y + 4, x + 17, y + 14, x + 14, y + 17)
            else:
                for j, b in enumerate((7, -6, 3)):
                    cy = y + (j - 1) * 10
                    box(x - 15, cy - stem / 2, 30, stem, "ink")
                    dot(x + b, cy, 4.5, "tint")
                    dot(x + b, cy, 3.6, "accent")
            end()
            text(
                f"head{i}", left + 85, y - row * 0.39, 166, row * 0.78, 21, "ink", True
            )
            box(left + 258, y - 14, stem, 28, "rule")
            text(
                f"text{i}",
                left + 258 + gap,
                y - row * 0.43,
                960 - 2 * left - 258 - gap,
                row * 0.86,
                font + 1,
            )
    elif name == "inference":
        # A tray, a processor and a returned document. The cue stays
        # attached to its own caption when the user changes the wording.
        pitch = (960 - left * 2) / 3
        y = top + P["art_top"] + (h - 278) * 0.21
        radius = P["art_size"]
        r = P["rim"]
        d = P["depth"]

        def plate(cx, cy, w, v, face):
            path("dim", cx - w, cy, cx, cy + v, cx, cy + v + d, cx - w, cy + d)
            path("ink", cx, cy + v, cx + w, cy, cx + w, cy + d, cx, cy + v + d)
            path(face, cx - w, cy, cx, cy - v, cx + w, cy, cx, cy + v)

        for i in range(2):
            x = left + pitch * (i + 0.5) + radius + 22
            w = pitch - 2 * (radius + 22)
            box(x, y - stem / 2, w - 8, stem, "rule")
            path("accent", x + w - 11, y - 5, x + w, y, x + w - 11, y + 5)
        for i in range(3):
            x = left + pitch * (i + 0.5)
            begin(("intake", "processor", "response")[i])
            plate(x, y + 15, radius + 8, 22, "rule")
            if i == 0:
                plate(x, y + 3, radius, 18, "tint")
                # Input port and vertical stream. Its silhouette differs
                # from the two solid planes of the processor.
                path("ink", x - 22, y + 3, x, y - 5, x + 22, y + 3, x, y + 12)
                for col in (-1, 0, 1):
                    left_x = x + col * 19
                    for b in (0, 1):
                        box(
                            left_x - 2,
                            y - 40 + b * 11,
                            4,
                            7,
                            "accent" if not col else "dim",
                        )
                path(
                    "accent",
                    x - 5,
                    y - 21,
                    x + 5,
                    y - 21,
                    x + 5,
                    y - 11,
                    x + 13,
                    y - 11,
                    x,
                    y + 4,
                    x - 13,
                    y - 11,
                    x - 5,
                    y - 11,
                )
                for b in (12, 20, 28):
                    dot(x + b, y + 21 - 18 * b / radius + d / 2, 1.45, "bg")
            elif i == 1:
                plate(x, y - 2, radius, 19, "accent")
                for k in (-1, 1):
                    for b in (10, 18, 26):
                        z = y + 17 - 19 * b / radius
                        dot(x + k * b, z + d / 2, 1.6, "bg")
                plate(x, y - 16, radius - 13, 13, "tint")
                w = radius - 13 - r * 2.3
                path("accent", x - w, y - 16, x, y - 24, x + w, y - 16, x, y - 8)
                dot(x, y - 16, r * 0.85, "bg")
            else:
                box(x - 26, y - 35, 54, 58, "ink")
                box(x - 23, y - 32, 48, 52, "bg")
                box(x - 16, y - 22, 21, 4, "accent")
                for j in range(3):
                    box(x - 16, y - 10 + 7 * j, 33 - j * 4, stem, "dim")
                path(
                    "accent",
                    x + 6,
                    y + 8,
                    x + 37,
                    y + 8,
                    x + 37,
                    y + 26,
                    x + 26,
                    y + 26,
                    x + 19,
                    y + 33,
                    x + 19,
                    y + 26,
                    x + 6,
                    y + 26,
                )
                for b in (15, 22, 29):
                    dot(x + b, y + 17, 1.65, "bg")
            end()
            cy = y + radius + 14
            text(
                f"head{i}", x - pitch / 2 + 9, cy, pitch - 18, 44, 22, "ink", True, True
            )
            text(
                f"text{i}",
                x - pitch / 2 + gap,
                cy + 45,
                pitch - gap * 2,
                min(90, top + h - cy - 47),
                font + 2,
                "ink",
                False,
                True,
            )

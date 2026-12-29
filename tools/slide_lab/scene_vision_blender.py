"""Fresh Cycles views and independently constructed probe shapes. Background only."""

from __future__ import annotations

import json
import sys
from math import radians
from pathlib import Path
from types import SimpleNamespace

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parent))
import field_icons_blender as studio
from layers_blender import _part, _plate, _ring, _tube


def alternate_headset(root, m):
    studio.arch("Band", root, m["Ink"], 1.65, 1.55, 0.1, 0.17, 0.06)
    for d in (-1, 1):
        for x, material in ((1.34, "Ink"), (1.68, "Cobalt"), (1.85, "Ice")):
            _tube(
                "Cup",
                root,
                m[material],
                (x * d, 0, -0.48),
                ((x + 0.21) * d, 0, -0.48),
                0.7,
                0.09,
            )
    studio.hose(
        "Boom",
        root,
        m["Ink"],
        [(-1.9, 0, -0.6), (-1.5, -1, -1), (-0.2, -1.2, -1.1)],
        0.07,
    )
    _tube("Mic", root, m["Cobalt"], (-0.4, -1.2, -1.1), (0.24, -1.2, -1.1), 0.2, 0.09)


def alternate_key(root, m):
    root.rotation_euler.y = radians(19)
    _ring("Loop", root, m["Cobalt"], (-1.35, 0, 0), 0.75, 0.26)
    _plate("Arm", root, m["Silver"], 0.7, 0, 0, 2.96, 0.46, 0.32, 0.1, 0.06)
    for x in (1.23, 1.94):
        _plate("Tooth", root, m["Silver"], x, 0, -0.36, 0.33, 0.68, 0.32, 0.06, 0.04)


def alternate_archive(root, m):
    for i in range(3):
        _plate(
            "Card",
            root,
            m["Porcelain"],
            0,
            0.45 - i * 0.47,
            0.43 - i * 0.25,
            2.83,
            2.27,
            0.24,
            0.08,
            0.04,
        )
        _plate(
            "Tab",
            root,
            m["Ice"],
            i - 1,
            0.45 - i * 0.47,
            1.55 - i * 0.25,
            0.8,
            0.34,
            0.24,
            0.08,
            0.04,
        )
    _plate("Box", root, m["Cobalt"], 0, 0, -0.7, 3.35, 1.72, 1.86, 0.16, 0.12)
    _plate("Handle", root, m["Silver"], 0, -0.95, -0.41, 1, 0.3, 0.14, 0.14, 0.05)


def alternate_chip(root, m):
    root.rotation_euler.x = radians(-38)
    _plate("Chip", root, m["Ink"], 0, 0, 0, 3, 3, 0.4, 0.15, 0.08)
    _plate("Die", root, m["Silver"], 0, -0.2, 0, 2.2, 2.2, 0.18, 0.15, 0.08)
    for i in range(4):
        row = studio.group(root, "Pins")
        row.rotation_euler.y = radians(i * 90)
        for j in range(-3, 4):
            _tube(
                "Pin", row, m["Cobalt"], (j * 0.4, 0, 1.45), (j * 0.4, 0, 2), 0.11, 0.04
            )


def ball(root, m):
    bpy.ops.mesh.primitive_uv_sphere_add(segments=64, ring_count=32)
    _part(bpy.context.object, "Ball", m["Cobalt"], root)


def dumbbell(root, m):
    _tube("Bar", root, m["Silver"], (-2, 0, 0), (2, 0, 0), 0.2, 0.06)
    for d in (-1, 1):
        _tube("Bell", root, m["Cobalt"], (1.2 * d, 0, 0), (1.8 * d, 0, 0), 1.1, 0.15)


def display(root, m):
    _plate("Display", root, m["Ink"], 0, 0, 0, 4, 2.4, 0.32, 0.17, 0.12)
    _plate("Screen", root, m["Ice"], 0, -0.16, 0, 3.76, 2.16, 0.08, 0.1)
    _tube("Arm", root, m["Silver"], (0, 0, -1), (0, 0, -2), 0.2, 0.08)
    _tube("Stand", root, m["Cobalt"], (0, 0, -2), (0, 0, -2.2), 1, 0.08)


def disks(root, m):
    for i in range(3):
        _tube("Disk", root, m["Cobalt"], (0, 0, i), (0, 0, i + 0.85), 1.5, 0.08)
        _tube(
            "Light",
            root,
            m["Ice"],
            (0, -1.4, i + 0.42),
            (0, -1.54, i + 0.42),
            0.13,
            0.02,
        )


def bottle(root, m):
    _tube("Body", root, m["Ice"], (0, 0, -2), (0, 0, 1), 1, 0.34)
    _tube("Cap", root, m["Cobalt"], (0, 0, 0.97), (0, 0, 1.63), 0.58, 0.12)


def gift(root, m):
    _plate("Gift", root, m["Cobalt"], 0, 0, 0, 3, 3, 3, 0.17, 0.1)
    _plate("Band", root, m["Silver"], 0, 0, 0, 0.5, 3.04, 3.04, 0.06, 0.03)
    for d in (-1, 1):
        _ring("Bow", root, m["Ice"], (d * 0.42, 0, 1.91), 0.45, 0.12)


def flat(label, color, *args):
    mat = solid(label, color, *args)
    tree = mat.node_tree
    shader = tree.nodes.new("ShaderNodeEmission")
    shader.inputs["Color"].default_value = mat.diffuse_color
    tree.links.new(shader.outputs[0], tree.nodes["Material Output"].inputs["Surface"])
    return mat


solid = studio._solid
palette = studio.PALETTE.copy()
subjects = {name: row[0] for name, row in studio.VIEWS.items()}


def main(out):
    if not bpy.app.background or bpy.data.filepath:
        raise ValueError("fresh background Blender only")
    out.mkdir(exist_ok=False)
    recipe = {}
    for group, builders, camera in (
        (
            "calibration",
            {**subjects, "sphere": ball, "dumbbell": dumbbell},
            (1, -14, 6),
        ),
        ("calibration_unlit", subjects, (1, -14, 6)),
        ("reverse", subjects, (-6, -12, 4)),
        ("high", subjects, (7, -10, 8)),
        ("warm", subjects, (-6, -12, 4)),
        ("matte", subjects, (-6, -12, 4)),
        ("unlit", subjects, (-6, -12, 4)),
        (
            "alternate",
            {
                "gate": alternate_key,
                "vault": alternate_archive,
                "chip": alternate_chip,
                "headset": alternate_headset,
            },
            (5, -13, 5),
        ),
        (
            "unknown",
            {"display": display, "disks": disks, "bottle": bottle, "gift": gift},
            (5, -13, 5),
        ),
    ):
        dest = out / group
        dest.mkdir()
        args = SimpleNamespace(out=dest, size=288, samples=8, rim=4, source=False)
        studio._solid = flat if group.endswith("unlit") else solid
        studio.PALETTE = (
            palette
            if group not in ("matte", "warm")
            else {
                key: (
                    color[4:] + color[2:4] + color[:2] if group == "warm" else color,
                    0,
                    0.96,
                )
                for key, (color, _, _) in palette.items()
            }
        )
        results = []
        for label, builder in builders.items():
            studio.VIEWS[label] = (builder, 0.84, camera)
            results.append(studio.render(args, label))
        recipe[group] = {"renders": results, "palette": studio.PALETTE}
    (out / "recipe.json").write_text(json.dumps(recipe, indent=2))


if __name__ == "__main__":
    main(Path(sys.argv[sys.argv.index("--") + 1]).resolve())

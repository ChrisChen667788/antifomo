"""Create original field-deck geometry inside a fresh, headless Blender worker."""

from __future__ import annotations

import argparse
import json
import sys
from math import cos, pi, radians, sin
from pathlib import Path

import bpy
from mathutils import Vector

# Blender launches this file outside the package. Keep one set of bevel and
# shader primitives across the previous search icon and the new models.
sys.path.insert(0, str(Path(__file__).resolve().parent))
from layers_blender import (
    _light,
    _mesh,
    _part,
    _plate,
    _root,
    _solid,
    _tube,
)

# Values are linked to this studio and the AgX view transform.
PALETTE = {
    "Cobalt": ("1556EB", 0.21, 0.23),
    "Ink": ("0B286D", 0.43, 0.24),
    "Silver": ("C0D3EC", 0.82, 0.44),
    "Porcelain": ("F8FBFF", 0.04, 0.30),
    "Ice": ("9FCAFF", 0.14, 0.27),
    "Cushion": ("122952", 0.03, 0.58),
    "Signal": ("44E6E2", 0.13, 0.29),
}


def group(parent, name, origin=(0, 0, 0)):
    obj = _root(name)
    obj.parent = parent
    obj.location = origin
    return obj


def sweep(label, parent, mat, loops, edge, closed=False):
    """Join successive cross sections and close the ends or return to the first."""
    n, m = len(loops[0]), len(loops)
    faces = []
    for j in range(m if closed else m - 1):
        a, b = j * n, ((j + 1) % m) * n
        for k in range(n):
            p = (k + 1) % n
            faces.append((a + k, a + p, b + p, b + k))
    if not closed:
        faces.extend([tuple(reversed(range(n))), tuple(range((m - 1) * n, m * n))])
    mesh = _mesh(label, [v for loop in loops for v in loop], faces)
    for f in mesh.data.polygons:
        f.use_smooth = True
    return _part(mesh, label, mat, parent, edge)


def arch(label, parent, mat, rx, rz, thickness, depth, bevel, pad=0):
    loops = []
    for i in range(97):
        a = pad + (pi - 2 * pad) * i / 96
        loops.append(
            [
                ((rx + d) * cos(a), y, 0.02 + (rz + d) * sin(a))
                for d, y in (
                    (thickness, -depth),
                    (thickness, depth),
                    (-thickness, depth),
                    (-thickness, -depth),
                )
            ]
        )
    return sweep(label, parent, mat, loops, bevel)


def hose(name, parent, mat, points, radius):
    data = bpy.data.curves.new(name, "CURVE")
    data.dimensions = "3D"
    data.resolution_u = 24
    data.bevel_depth = radius
    data.bevel_resolution = 6
    data.use_fill_caps = True
    path = data.splines.new("BEZIER")
    path.bezier_points.add(len(points) - 1)
    for pt, co in zip(path.bezier_points, points, strict=True):
        pt.co = co
        pt.handle_left_type = pt.handle_right_type = "AUTO"
    obj = bpy.data.objects.new(name, data)
    bpy.context.scene.collection.objects.link(obj)
    return _part(obj, name, mat, parent)


def headset(root, m):
    band = group(root, "01 Headband")
    arch("Outer shell", band, m["Cobalt"], 1.48, 1.72, 0.123, 0.24, 0.085)
    arch("Steel rail", band, m["Silver"], 1.39, 1.63, 0.064, 0.235, 0.042)
    arch("Lining", band, m["Cushion"], 1.27, 1.51, 0.113, 0.224, 0.096, 0.16)
    for side, name in ((-1, "Left"), (1, "Right")):
        cup = group(root, "02 " + name + " cup", (1.38 * side, 0, -0.43))
        cup.rotation_euler.z = radians(-8 * side)
        _plate(
            "Hinge " + name,
            cup,
            m["Silver"],
            0.070 * side,
            0,
            0.49,
            0.19,
            0.46,
            0.31,
            0.09,
            0.05,
        )
        for part, shade, a, b, r, edge in (
            ("Body", "Cobalt", -0.17, 0.29, 0.666, 0.146),
            ("Bezel", "Silver", 0.22, 0.342, 0.563, 0.043),
            ("Cap", "Cobalt", 0.32, 0.423, 0.483, 0.049),
            ("Pad mount", "Silver", -0.23, -0.122, 0.593, 0.045),
            ("Pad", "Cushion", -0.568, -0.198, 0.605, 0.172),
            ("Driver", "Ink", -0.582, -0.548, 0.300, 0.014),
        ):
            _tube(
                name + " " + part,
                cup,
                m[shade],
                (a * side, 0, 0),
                (b * side, 0, 0),
                r,
                edge,
            )
        if side > 0:
            for part, shade, a, b, r, edge in (
                ("Pivot", "Ink", 0.398, 0.51, 0.179, 0.045),
                ("Pivot trim", "Ice", 0.497, 0.533, 0.121, 0.012),
            ):
                _tube(
                    part, cup, m[shade], (a, -0.12, -0.082), (b, -0.12, -0.082), r, edge
                )
    boom = group(root, "03 Microphone")
    hose(
        "Boom",
        boom,
        m["Silver"],
        [
            (1.82, -0.20, -0.51),
            (1.84, -0.55, -0.94),
            (1.45, -0.95, -1.31),
            (0.89, -1.10, -1.44),
            (0.23, -1.13, -1.46),
        ],
        0.087,
    )
    _tube(
        "Sleeve",
        boom,
        m["Silver"],
        (0.26, -1.13, -1.46),
        (0.57, -1.13, -1.46),
        0.131,
        0.044,
    )
    _tube(
        "Windshield",
        boom,
        m["Cobalt"],
        (-0.39, -1.13, -1.46),
        (0.407, -1.13, -1.46),
        0.222,
        0.148,
    )
    _tube(
        "Mic status",
        boom,
        m["Ice"],
        (0.174, -1.13, -1.46),
        (0.236, -1.13, -1.46),
        0.225,
        0.015,
    )


def plate(name, parent, mat, profile, y, depth, bevel):
    # XY is represented by XZ facing -Y.
    if (
        sum(
            x * q - z * p
            for (x, z), (p, q) in zip(profile, profile[1:] + profile[:1], strict=True)
        )
        < 0
    ):
        profile = profile[::-1]
    loops = [
        [(x, level, z) for x, z in profile] for level in (y + depth / 2, y - depth / 2)
    ]
    return sweep(name, parent, mat, loops, bevel)


def collar(name, parent, mat, outer, inner, y, depth, bevel):
    loops = []
    for i in range(112):
        a = i * 2 * pi / 112
        loops.append(
            [
                (r * cos(a), y + d, r * sin(a))
                for r, d in (
                    (outer, -depth / 2),
                    (outer, depth / 2),
                    (inner, depth / 2),
                    (inner, -depth / 2),
                )
            ]
        )
    return sweep(name, parent, mat, loops, bevel, True)


def gate(root, m):
    tilt = group(root, "Key axis", (-0.94, 0, 0.858))
    tilt.rotation_euler.y = radians(42)
    bow = group(tilt, "01 Bow")
    collar("Bow shell", bow, m["Cobalt"], 1.03, 0.493, 0, 0.51, 0.135)
    collar("Rear trim", bow, m["Silver"], 1.038, 0.967, 0.064, 0.105, 0.028)
    collar("Brushed eyelet", bow, m["Silver"], 0.617, 0.405, -0.101, 0.38, 0.061)
    collar("Recess", bow, m["Ink"], 0.466, 0.395, 0.106, 0.268, 0.031)
    shank = group(tilt, "02 Blade")
    plate(
        "Cut blade",
        shank,
        m["Cobalt"],
        [
            (0.78, 0.32),
            (3.41, 0.32),
            (3.63, 0.094),
            (3.63, -0.65),
            (3.19, -0.65),
            (3.19, -0.318),
            (2.88, -0.318),
            (2.88, -0.82),
            (2.40, -0.82),
            (2.40, -0.32),
            (0.78, -0.32),
        ],
        0,
        0.396,
        0.082,
    )
    _plate("Neck", shank, m["Silver"], 1.119, 0, 0, 0.293, 0.864, 0.537, 0.083, 0.073)
    _plate(
        "Blade recess",
        shank,
        m["Ink"],
        2.322,
        -0.199,
        0.054,
        1.86,
        0.165,
        0.039,
        0.075,
        0.017,
    )
    _plate(
        "Inlay", shank, m["Ice"], 2.314, -0.221, 0.054, 1.778, 0.088, 0.027, 0.039, 0.01
    )


def vault(root, m):
    box = group(root, "01 Archive")
    _plate("Back", box, m["Cobalt"], 0, 0.674, -0.336, 3.27, 2.096, 0.214, 0.182, 0.074)
    _plate("Base", box, m["Ink"], 0, 0, -1.278, 3.214, 0.228, 1.491, 0.091, 0.075)
    for side in (-1, 1):
        _plate(
            "Side wall " + str(side),
            box,
            m["Cobalt"],
            1.506 * side,
            0,
            -0.338,
            0.248,
            2.06,
            1.412,
            0.115,
            0.107,
        )
    docs = group(root, "02 Folders")
    for i, (y, top, tone, x) in enumerate(
        [
            (0.431, 1.466, "Ice", -0.776),
            (0.061, 1.23, "Porcelain", 0.038),
            (-0.343, 0.962, "Porcelain", 0.813),
        ]
    ):
        _plate(
            f"File {i}",
            docs,
            m[tone],
            0,
            y,
            top - 1.08,
            2.696,
            2.16,
            0.18,
            0.137,
            0.043,
        )
        _plate(
            f"Tab {i}",
            docs,
            m["Cobalt" if i == 2 else "Ice"],
            x,
            y,
            top + 0.034,
            0.804,
            0.358,
            0.17,
            0.107,
            0.041,
        )
    _plate(
        "Subject line",
        docs,
        m["Ink"],
        -0.45,
        -0.444,
        0.74,
        1.273,
        0.113,
        0.036,
        0.052,
        0.015,
    )
    _plate(
        "Text", docs, m["Ice"], -0.14, -0.444, 0.475, 1.893, 0.107, 0.036, 0.052, 0.015
    )
    fascia = group(root, "03 Index")
    plate(
        "Cutaway",
        fascia,
        m["Cobalt"],
        [
            (-1.636, 0.678),
            (-1.11, 0.678),
            (-0.799, 0.301),
            (0.799, 0.301),
            (1.11, 0.678),
            (1.636, 0.678),
            (1.636, -1.278),
            (1.502, -1.419),
            (-1.502, -1.419),
            (-1.636, -1.278),
        ],
        -0.721,
        0.259,
        0.099,
    )
    _plate(
        "Label trim",
        fascia,
        m["Silver"],
        0,
        -0.892,
        -0.527,
        1.616,
        0.736,
        0.159,
        0.137,
        0.063,
    )
    _plate(
        "Inset", fascia, m["Ink"], 0, -0.966, -0.527, 1.415, 0.546, 0.085, 0.073, 0.036
    )
    _plate(
        "Label",
        fascia,
        m["Porcelain"],
        0,
        -1.003,
        -0.527,
        1.253,
        0.372,
        0.048,
        0.05,
        0.018,
    )
    _plate(
        "Index line",
        fascia,
        m["Ink"],
        0,
        -1.029,
        -0.527,
        0.783,
        0.091,
        0.023,
        0.039,
        0.009,
    )


def chip(root, m):
    root.rotation_euler.x = radians(-50)
    root.rotation_euler.z = radians(-14)
    pkg = group(root, "01 Package")
    _plate("Carrier", pkg, m["Ink"], 0, 0.112, 0, 2.978, 2.978, 0.351, 0.284, 0.116)
    _plate("Frame", pkg, m["Silver"], 0, -0.091, 0, 2.906, 2.906, 0.218, 0.268, 0.087)
    _plate("Package", pkg, m["Cobalt"], 0, -0.221, 0, 2.763, 2.763, 0.344, 0.227, 0.109)
    die = group(root, "02 Inference")
    _plate("Seat", die, m["Ink"], 0, -0.376, 0, 2.152, 2.152, 0.137, 0.194, 0.056)
    _plate("Bond", die, m["Silver"], 0, -0.431, 0, 2.023, 2.023, 0.119, 0.176, 0.048)
    _plate(
        "Compute die", die, m["Cobalt"], 0, -0.513, 0, 1.872, 1.872, 0.183, 0.156, 0.071
    )
    for sign in (-1, 1):
        for end in (-1, 1):
            _tube(
                f"Link {sign} {end}",
                die,
                m["Ice"],
                (0.513 * sign, -0.609, 0.495 * end),
                (0, -0.609, 0),
                0.073,
                0.027,
            )
            _tube(
                f"Node {sign} {end}",
                die,
                m["Porcelain"],
                (0.513 * sign, -0.592, 0.495 * end),
                (0.513 * sign, -0.705, 0.495 * end),
                0.159,
                0.038,
            )
    _tube("Hub", die, m["Porcelain"], (0, -0.59, 0), (0, -0.769, 0), 0.273, 0.062)
    for i in range(4):
        row = group(root, f"03 Pins {i}")
        row.rotation_euler.y = pi / 2 * i
        for j in range(5):
            x = (j - 2) * 0.494
            _plate(
                f"Contact {i}.{j}",
                row,
                m["Silver"],
                x,
                0.084,
                1.689,
                0.238,
                0.624,
                0.282,
                0.082,
                0.062,
            )
            _plate(
                f"Contact foot {i}.{j}",
                row,
                m["Ice"],
                x,
                0.204,
                1.933,
                0.246,
                0.224,
                0.358,
                0.073,
                0.064,
            )


# target span, camera position
VIEWS = {
    "vault": (vault, 0.754, (5.4, -12.5, 5.5)),
    "gate": (gate, 0.924, (3.18, -12.5, 3.52)),
    "chip": (chip, 0.912, (5.06, -12.5, 4.46)),
    "headset": (headset, 0.902, (6.35, -12.5, 3.25)),
}


def studio(scene, rim):
    scene.world = bpy.data.worlds.new("Studio")
    scene.world.color = (0.28, 0.34, 0.45)
    target = Vector((0, 0, 0))
    _light("Key", (-4, -5, 7), 590, 4, (1, 0.98, 0.95), target)
    _light("Fill", (5, -4, 4), 255, 4, (0.72, 0.87, 1), target)
    _light("Rim", (1, 4, 6), 740, rim, (0.56, 0.81, 1), target)
    _light("Strip", (-5, 0, 2), 145, 2.2, (0.98, 1, 1), target)
    strip = bpy.data.lights["Strip"]
    strip.shape = "RECTANGLE"
    strip.size_y = 0.48


def frame(scene, pos, span):
    camera = bpy.data.cameras.new("Orthographic")
    camera.type = "ORTHO"
    cam = scene.camera = bpy.data.objects.new("Camera", camera)
    scene.collection.objects.link(cam)
    cam.location = pos
    cam.rotation_euler = (-Vector(pos)).to_track_quat("-Z", "Y").to_euler()
    bpy.context.view_layer.update()
    graph = bpy.context.evaluated_depsgraph_get()
    inverse = cam.matrix_world.inverted()
    bounds = []
    for obj in scene.objects:
        if obj.type not in ("MESH", "CURVE"):
            continue
        full = obj.evaluated_get(graph)
        transform = inverse @ full.matrix_world
        geom = full.to_mesh()
        bounds.extend(transform @ p.co for p in geom.vertices)
        full.to_mesh_clear()
    x, y, _ = zip(*bounds, strict=True)
    camera.ortho_scale = max(max(x) - min(x), max(y) - min(y)) / span
    cam.location += cam.rotation_euler.to_matrix() @ Vector(
        ((max(x) + min(x)) / 2, (max(y) + min(y)) / 2, 0)
    )


def render(args, subject):
    builder, span, pos = VIEWS[subject]
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.render.threads_mode = "FIXED"
    scene.render.threads = 4
    scene.cycles.samples = args.samples
    scene.cycles.use_denoising = True
    scene.cycles.max_bounces = 5
    scene.cycles.seed = 312
    scene.render.film_transparent = True
    scene.render.use_stamp_filename = False
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGBA"
    scene.render.resolution_x = scene.render.resolution_y = args.size
    scene.render.resolution_percentage = 100
    scene.view_settings.view_transform = "AgX"
    scene.view_settings.look = "AgX - Medium High Contrast"
    studio(scene, args.rim)
    materials = {key: _solid(key, *v) for key, v in PALETTE.items()}
    root = _root("Pose")
    builder(root, materials)
    frame(scene, pos, span)
    scene.render.filepath = "//" + subject + "-edit.png"
    if args.source:
        bpy.ops.wm.save_as_mainfile(
            filepath=str(args.out / (subject + ".blend")), check_existing=False
        )
    scene.render.filepath = str(args.out / (subject + ".png"))
    bpy.ops.render.render(write_still=True)
    return {
        "subject": subject,
        "lights": {
            ob.name: {"watts": ob.data.energy, "size": ob.data.size}
            for ob in scene.objects
            if ob.type == "LIGHT"
        },
        "parts": [ob.name for ob in scene.objects if ob.type in ("MESH", "CURVE")],
        "camera": list(scene.camera.location),
        "scale": scene.camera.data.ortho_scale,
    }


def verify_source(source, out, subject):
    """Reopen a generated source and test a reversible visibility edit in memory."""
    path = source / (subject + ".blend")
    if path.is_symlink() or not path.is_file():
        raise ValueError("Invalid Blender source")
    bpy.ops.wm.open_mainfile(filepath=str(path), load_ui=False, use_scripts=False)
    scene = bpy.context.scene
    parts = [o for o in scene.objects if o.type in ("MESH", "CURVE")]
    lights = [o for o in scene.objects if o.type == "LIGHT"]
    roughness = {}
    for o in parts:
        mat = o.active_material
        shader = mat.node_tree.nodes.get("Principled BSDF")
        roughness[mat.name] = round(shader.inputs["Roughness"].default_value, 3)
    modifiers = sum(
        m.type == "BEVEL" and m.show_render for o in parts for m in o.modifiers
    )
    if not (
        len(lights) == 4
        and all(o.data.type == "AREA" for o in lights)
        and scene.render.engine == "CYCLES"
        and scene.render.film_transparent
        and scene.camera.data.type == "ORTHO"
        and scene.render.filepath == "//" + subject + "-edit.png"
        and all(o.parent and o.visible_camera for o in parts)
        and modifiers > 0
        and roughness["Silver"] == 0.44
        and roughness["Cobalt"] == 0.23
        and not bpy.data.libraries
        and not bpy.data.texts
        and not any(im.filepath for im in bpy.data.images)
    ):
        raise ValueError(
            "Source lost geometry, portability, lighting or shader settings"
        )
    changed = {
        "vault": "03 Index",
        "gate": "02 Blade",
        "headset": "03 Microphone",
        "chip": "02 Inference",
    }[subject]
    edit = bpy.data.objects[changed]
    report = {
        "parts": len(parts),
        "bevels": modifiers,
        "lights": len(lights),
        "roughness": roughness,
        "changed_group": changed,
        "hidden_parts": len(edit.children_recursive),
        "samples": scene.cycles.samples,
        "size": scene.render.resolution_x,
    }
    scene.render.resolution_x = scene.render.resolution_y = 160
    scene.cycles.samples = 4
    for state in ("base", "hidden"):
        for component in edit.children_recursive:
            component.hide_render = state == "hidden"
        scene.render.filepath = str(out / (subject + "-" + state + ".png"))
        bpy.ops.render.render(write_still=True)
    return report


def main():
    if not bpy.app.background or bpy.data.filepath:
        raise SystemExit("Use a clean, headless Blender session")
    cli = argparse.ArgumentParser()
    cli.add_argument("--verify", type=Path)
    cli.add_argument("--out", type=Path, required=True)
    cli.add_argument("--subjects", choices=list(VIEWS), nargs="+", default=list(VIEWS))
    cli.add_argument("--samples", type=int, default=24)
    cli.add_argument("--size", type=int, default=1024)
    cli.add_argument("--source", action="store_true")
    cli.add_argument("--rim", type=float, default=5.2)
    args = cli.parse_args(sys.argv[sys.argv.index("--") + 1 :])
    if not (
        96 <= args.size <= 2048 and 1 <= args.samples <= 256 and 0.1 <= args.rim <= 10
    ):
        cli.error("Invalid size, samples or rim")
    args.out = args.out.resolve()
    args.out.mkdir(parents=True, exist_ok=False)
    if args.verify:
        checks = {
            subject: verify_source(args.verify.resolve(), args.out, subject)
            for subject in VIEWS
        }
        (args.out / "checks.json").write_text(json.dumps(checks, indent=2))
        return
    results = [render(args, subject) for subject in dict.fromkeys(args.subjects)]
    (args.out / "recipe.json").write_text(
        json.dumps(
            {
                "blender": bpy.app.version_string,
                "materials": PALETTE,
                "size": args.size,
                "samples": args.samples,
                "renders": results,
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()

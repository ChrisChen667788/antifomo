"""Original document search asset. Run only via layers.py in a clean Blender worker."""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

import bpy
from mathutils import Vector


def _solid(label, color, metallic, roughness, alpha=1.0):
    m = bpy.data.materials.new(label)
    if bpy.app.version < (5, 0, 0):
        m.use_nodes = True
    shader = m.node_tree.nodes.get("Principled BSDF")
    rgb = tuple((int(color[i : i + 2], 16) / 255) ** 2.2 for i in (0, 2, 4))
    shader.inputs["Base Color"].default_value = (*rgb, 1.0)
    shader.inputs["Metallic"].default_value = metallic
    shader.inputs["Roughness"].default_value = roughness
    shader.inputs["Alpha"].default_value = alpha
    m.diffuse_color = (*rgb, alpha)
    return m


def _part(obj, label, mat, root, edge=0):
    obj.name = label
    obj.parent = root
    obj.data.materials.append(mat)
    if edge:
        bevel = obj.modifiers.new("Soft chamfer", "BEVEL")
        bevel.width = edge
        bevel.segments = 5
        bevel.harden_normals = True
        obj.modifiers.new("Weighted normals", "WEIGHTED_NORMAL")
    return obj


def _mesh(name, points, faces):
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(points, [], faces)
    mesh.update()
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.scene.collection.objects.link(obj)
    return obj


def _plate(label, root, m, x, y, z, width, height, depth, radius, edge=0.012):
    # Extrude the rounded front profile instead of using a fragile boolean.
    loop = []
    for j, (sx, sz) in enumerate(((1, 1), (-1, 1), (-1, -1), (1, -1))):
        for k in range(11):
            theta = math.pi / 2 * (j + k / 10)
            loop.append(
                (
                    sx * (width / 2 - radius) + radius * math.cos(theta),
                    sz * (height / 2 - radius) + radius * math.sin(theta),
                )
            )
    n = len(loop)
    vertices = [(a, b, c) for b in (-depth / 2, depth / 2) for a, c in loop]
    faces = [tuple(range(n)), tuple(reversed(range(n, 2 * n)))]
    faces.extend((i, i + n, (i + 1) % n + n, (i + 1) % n) for i in range(n))
    obj = _mesh(label, vertices, faces)
    obj.location = (x, y, z)
    return _part(obj, label, m, root, edge)


def _tube(label, root, m, start, end, r, edge):
    a, b = Vector(start), Vector(end)
    axis = b - a
    bpy.ops.mesh.primitive_cylinder_add(
        vertices=96, radius=r, depth=axis.length, location=(a + b) / 2
    )
    obj = bpy.context.object
    obj.rotation_euler = axis.to_track_quat("Z", "Y").to_euler()
    return _part(obj, label, m, root, edge)


def _ring(label, root, m, center, r, t):
    bpy.ops.mesh.primitive_torus_add(
        major_radius=r,
        minor_radius=t,
        major_segments=112,
        minor_segments=24,
        location=center,
        rotation=(math.pi / 2, 0, 0),
    )
    obj = bpy.context.object
    for f in obj.data.polygons:
        f.use_smooth = True
    return _part(obj, label, m, root)


def _root(name):
    obj = bpy.data.objects.new(name, None)
    bpy.context.scene.collection.objects.link(obj)
    return obj


def _subject(cool):
    platform, document, lens = map(_root, ("01-Plinth", "02-Clause", "03-Search"))
    primary = _solid(
        "Cobalt",
        "1556EB" if cool else "1E87BC",
        0.21 if cool else 0.08,
        0.23 if cool else 0.37,
    )
    deep = _solid("Ink", "0B286D" if cool else "12365B", 0.43, 0.24)
    steel = _solid(
        "Silver",
        "C0D3EC" if cool else "AAC2D7",
        0.82 if cool else 0.52,
        0.22 if cool else 0.37,
    )
    paper = _solid("Porcelain", "F8FBFF", 0.04, 0.30)
    frost = _solid("Ice", "9FCAFF" if cool else "ACDDEA", 0.14, 0.27)
    ink = _solid("Graphite", "325C98", 0.17, 0.34)
    glass = _solid("Coated optic", "58CAFF" if cool else "83DBF8", 0.16, 0.17, 0.30)
    for name, m, z0, z1, r, e in (
        ("Foot", deep, 0.03, 0.17, 1.76, 0.055),
        ("Edge", steel, 0.13, 0.25, 1.89, 0.05),
        ("Cobalt stripe", primary, 0.21, 0.34, 1.87, 0.045),
        ("Frosted deck", frost, 0.31, 0.407, 1.84, 0.043),
        ("Inlay", paper, 0.396, 0.417, 1.67, 0.009),
    ):
        _tube(name, platform, m, (0, 0, z0), (0, 0, z1), r, e)
    _plate(
        "Rear folio", document, primary, -0.43, 0.30, 1.93, 2.31, 3.0, 0.19, 0.21, 0.041
    )
    _plate(
        "Aluminium trim",
        document,
        steel,
        -0.38,
        0.165,
        1.91,
        2.30,
        2.96,
        0.12,
        0.19,
        0.031,
    )
    _plate(
        "Original document",
        document,
        paper,
        -0.33,
        0.038,
        1.89,
        2.27,
        2.94,
        0.17,
        0.18,
        0.041,
    )
    _plate("Heading", document, primary, -0.71, -0.065, 2.98, 1.0, 0.155, 0.047, 0.065)
    for i, w in enumerate((1.72, 1.44, 1.80, 1.28, 1.58, 1.03)):
        _plate(
            "Clause " + str(i + 1),
            document,
            ink if i < 2 else frost,
            -1.18 + w / 2,
            -0.061,
            2.56 - i * 0.277,
            w,
            0.097,
            0.041,
            0.041,
            0.009,
        )
    _plate(
        "Locator",
        document,
        primary,
        -0.75,
        -0.06,
        0.777,
        0.85,
        0.105,
        0.044,
        0.037,
        0.011,
    )
    _plate(
        "Tab", document, primary, 0.375, -0.06, 3.025, 0.331, 0.62, 0.07, 0.049, 0.014
    )
    center = Vector((0.45, -0.43, 1.78))
    _ring("Steel bezel", lens, steel, center, 0.735, 0.134)
    _ring("Cobalt face", lens, primary, center + Vector((0, -0.082, 0)), 0.733, 0.102)
    _ring("Inner silver", lens, steel, center + Vector((0, -0.119, 0)), 0.621, 0.028)
    _tube(
        "Tinted glass",
        lens,
        glass,
        center + Vector((0, -0.057, 0)),
        center + Vector((0, 0.014, 0)),
        0.635,
        0.03,
    )
    v = Vector((0.742, 0, -0.67)).normalized()
    for name, m, a, b, r, e in (
        ("Shank", steel, 0.75, 1.12, 0.123, 0.024),
        ("Collar", deep, 0.965, 1.147, 0.172, 0.024),
        ("Grip", primary, 1.097, 1.744, 0.188, 0.069),
        ("Ferrule", steel, 1.682, 1.765, 0.170, 0.028),
    ):
        _tube(name, lens, m, center + v * a, center + v * b, r, e)
    return platform, document, lens


def _light(name, pos, energy, size, color, target):
    lamp = bpy.data.lights.new(name, "AREA")
    lamp.energy = energy
    lamp.shape = "DISK"
    lamp.size = size
    lamp.color = color
    obj = bpy.data.objects.new(name, lamp)
    bpy.context.scene.collection.objects.link(obj)
    obj.location = pos
    obj.rotation_euler = (target - obj.location).to_track_quat("-Z", "Y").to_euler()


def build(args):
    folder = args.out.resolve()
    folder.mkdir(parents=True, exist_ok=False)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.render.threads_mode = "FIXED"
    scene.render.threads = (
        2 if args.finish in ("diffuse", "edge", "satin", "polish") else 4
    )
    scene.cycles.samples = args.samples
    scene.cycles.use_denoising = True
    scene.cycles.max_bounces = 4
    scene.cycles.seed = 312
    scene.render.film_transparent = True
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGBA"
    scene.render.resolution_x = scene.render.resolution_y = args.size
    scene.render.resolution_percentage = 100
    scene.view_settings.view_transform = "AgX"
    scene.view_settings.look = "AgX - Medium High Contrast"
    scene.world = bpy.data.worlds.new("Studio")
    scene.world.color = (0.51, 0.60, 0.76)
    cool = args.finish != "porcelain"
    roots = _subject(cool)
    # Duplicate shared materials before changing roughness: the same silver
    # shader is also assigned to the grip, which must stay fixed in this study.
    overrides = {}
    if args.finish in ("satin", "polish"):
        roughness = 0.44 if args.finish == "satin" else 0.14
        for part in (
            "Steel bezel",
            "Cobalt face",
            "Inner silver",
            "Aluminium trim",
            "Edge",
        ):
            mesh = bpy.data.objects[part].data
            mat = mesh.materials[0].copy()
            mesh.materials[0] = mat
            shader = mat.node_tree.nodes.get("Principled BSDF")
            shader.inputs["Roughness"].default_value = roughness
            overrides[part] = roughness
    target = Vector((0, -0.02, 1.58))
    bpy.ops.object.camera_add(location=(4.85, -12.5, 6.65))
    camera = scene.camera = bpy.context.object
    camera.data.type = "ORTHO"
    camera.data.ortho_scale = 5.07
    camera.rotation_euler = (
        (target - camera.location).to_track_quat("-Z", "Y").to_euler()
    )
    # Lighting isolation: identical materials, meshes, view, tone curve and seed.
    # Vary the angular size, ratio and direction of key/fill/rim only.
    if args.finish == "edge":
        scene.world.color = (0.11, 0.16, 0.25)
        _light("Main", (-5, -4, 7), 420, 3, (0.96, 0.97, 1), target)
        _light("Fill", (5, -6, 2), 130, 6, (0.73, 0.85, 1), target)
        _light("Rim", (2, 3, 5), 970, 1.6, (0.48, 0.78, 1), target)
        _light("Strip", (-5, 0, 2), 185, 1.2, (0.98, 1, 1), target)
    elif args.finish == "diffuse":
        scene.world.color = (0.62, 0.66, 0.73)
        _light("Main", (-2, -5, 8), 690, 7, (1, 0.975, 0.95), target)
        _light("Fill", (5, -4, 4), 430, 6, (0.85, 0.93, 1), target)
        _light("Rim", (1, 4, 6), 355, 6, (0.65, 0.85, 1), target)
        _light("Strip", (-5, 0, 2), 105, 3, (0.98, 1, 1), target)
    else:
        _light(
            "Main",
            (-4, -5, 8),
            630 if cool else 640,
            4 if cool else 6,
            (1, 0.975, 0.95),
            target,
        )
        _light(
            "Fill",
            (5, -4, 4),
            235 if cool else 360,
            3 if cool else 5,
            (0.72, 0.87, 1),
            target,
        )
        _light(
            "Rim",
            (1, 4, 6),
            740 if cool else 425,
            2.6 if cool else 5,
            (0.56, 0.81, 1),
            target,
        )
        _light("Strip", (-5, 0, 2), 145, 2.2, (0.98, 1, 1), target)
    scene.render.filepath = "//" + args.finish + "-edit.png"
    if not args.preview:
        bpy.ops.wm.save_as_mainfile(
            filepath=str(folder / (args.finish + ".blend")), check_existing=False
        )
    for root in [None] if args.preview else [None, *roots]:
        # Camera visibility only: other groups continue to cast indirect light
        # and shadows. Do not replace faces with a flat PNG in the .blend.
        for parent in roots:
            for obj in parent.children:
                obj.visible_camera = root is None or parent == root
        target_file = "full.png" if root is None else root.name + ".png"
        scene.render.filepath = str(folder / target_file)
        bpy.ops.render.render(write_still=True)
    (folder / "render.json").write_text(
        json.dumps(
            {
                "finish": args.finish,
                "material": "sapphire" if cool else "porcelain",
                "roughness_overrides": overrides,
                "rig": {
                    lamp.name: {
                        "watts": lamp.data.energy,
                        "size": lamp.data.size,
                        "position": list(lamp.location),
                        "color": list(lamp.data.color),
                    }
                    for lamp in scene.objects
                    if lamp.type == "LIGHT"
                },
                "world": list(scene.world.color),
                "size": args.size,
                "samples": args.samples,
                "blender": bpy.app.version_string,
                "groups": [r.name for r in roots],
            }
        )
    )


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("--out", type=Path, required=True)
    cli.add_argument("--size", type=int, default=768)
    cli.add_argument("--samples", type=int, default=16)
    cli.add_argument(
        "--finish",
        choices=("sapphire", "porcelain", "diffuse", "edge", "satin", "polish"),
        required=True,
    )
    cli.add_argument("--preview", action="store_true")
    build(cli.parse_args(sys.argv[sys.argv.index("--") + 1 :]))

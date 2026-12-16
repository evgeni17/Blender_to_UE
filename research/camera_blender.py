"""Run one stage in a fresh Blender process. See camera_comparison.md."""
import argparse
from fractions import Fraction
from importlib import import_module
import json
from pathlib import Path
import sys

import bpy
from bpy_extras.object_utils import world_to_camera_view
from mathutils import Vector

sys.path.insert(0, str(Path(__file__).resolve().parent))
from camera_fixture import LANDMARKS, build_camera_rig


def write_json(path, value):
    path.write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")


def create_fixture(args):
    a, b = args.cuts
    if not args.first < a < b <= args.last:
        raise ValueError("Both cuts must follow the first frame and leave a final shot")
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.frame_start, scene.frame_end = args.first, args.last
    scene.render.fps, scene.render.fps_base = args.fps, args.fps_base
    scene.render.resolution_x, scene.render.resolution_y = 1920, 1080
    scene.render.resolution_percentage = 100
    build_camera_rig(scene, (args.first, a, b))
    bpy.ops.wm.save_as_mainfile(filepath=str(args.folder / "camera.blend"))


def reference(scene):
    width, height = scene.render.resolution_x, scene.render.resolution_y
    frames = []
    for frame in range(scene.frame_start, scene.frame_end + 1):
        scene.frame_set(frame)
        camera = scene.camera.evaluated_get(bpy.context.evaluated_depsgraph_get())
        pixels = []
        for point in LANDMARKS:
            p = world_to_camera_view(scene, camera, Vector(point))
            if p.z <= 0:
                raise ValueError(f"Landmark behind camera at frame {frame}")
            pixels.append([p.x * width, (1 - p.y) * height])
        frames.append(dict(frame=frame, name=scene.camera.name, pixels=pixels,
                           matrix_world=[list(row) for row in camera.matrix_world],
                           lens=camera.data.lens, sensor_width=camera.data.sensor_width,
                           sensor_height=camera.data.sensor_height, sensor_fit=camera.data.sensor_fit,
                           shift=[camera.data.shift_x, camera.data.shift_y]))
    return dict(size=[width, height], landmarks=LANDMARKS, frames=frames,
                fps=scene.render.fps, fps_base=scene.render.fps_base)


def export_cameras(scene):
    # fps_base is an RNA float32. Restore the decimal precision of the fixture settings.
    rate = Fraction(scene.render.fps) / Fraction(f"{scene.render.fps_base:.7g}")
    frames = []
    for frame in range(scene.frame_start, scene.frame_end + 1):
        scene.frame_set(frame)
        camera = scene.camera.evaluated_get(bpy.context.evaluated_depsgraph_get())
        matrix = camera.matrix_world
        right, up, back = matrix.to_quaternion().to_matrix().col
        frames.append(dict(frame=frame, name=scene.camera.name, origin=ue(matrix.translation, 100),
                           forward=ue(-back), right=ue(right), up=ue(up),
                           lens=camera.data.lens, sensor=camera.data.sensor_width,
                           shift=[camera.data.shift_x, camera.data.shift_y]))
    return dict(rate=[rate.numerator, rate.denominator], frames=frames,
                size=[scene.render.resolution_x, scene.render.resolution_y])


def ue(vector, scale=1):
    return [vector.x * scale, -vector.y * scale, vector.z * scale]


def export_bfu(scene, args):
    import addon_utils

    # Load the official 5.x extension in an isolated Blender profile.
    addon_utils.enable(args.extension, default_set=True)
    export_types = import_module(args.extension + ".bfu_export_control.bfu_export_control_type")
    for camera in scene.objects:
        if camera.type == "CAMERA":
            camera.bfu_export_type = export_types.BFU_ExportTypeEnum.EXPORT_SELF_ONLY.value
    out = args.folder / "bfu"
    scene.bfu_export_camera_file_path = str(out / "Cameras")
    scene.bfu_export_other_file_path = str(out)
    scene.bfu_use_text_import_asset_script = False
    scene.bfu_use_text_export_log = False
    result = bpy.ops.object.exportforunreal()
    sequence = out / "ImportSequencerData.json"
    if result != {"FINISHED"} or not sequence.exists():
        raise RuntimeError(f"BFU export incomplete: {result}")
    data = json.loads(sequence.read_text())
    if len(data["cameras"]) != 2:
        raise RuntimeError("BFU did not export both cameras")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("stage", choices=("build", "reference", "control", "bfu"))
    parser.add_argument("folder", type=lambda p: Path(p).resolve())
    parser.add_argument("--fps", type=int, default=24)
    parser.add_argument("--fps-base", type=float, default=1.001)
    parser.add_argument("--first", type=int, default=101)
    parser.add_argument("--last", type=int, default=112)
    parser.add_argument("--cuts", type=int, nargs=2, default=(106, 110))
    parser.add_argument("--extension", default="bl_ext.user_default.unrealengine_assets_exporter")
    args = parser.parse_args(sys.argv[sys.argv.index("--") + 1:])
    if args.stage == "build":
        args.folder.mkdir(parents=True, exist_ok=True)
        create_fixture(args)
        return
    bpy.ops.wm.open_mainfile(filepath=str(args.folder / "camera.blend"), load_ui=False)
    scene = bpy.context.scene
    if args.stage == "bfu":
        export_bfu(scene, args)
    else:
        evaluate = reference if args.stage == "reference" else export_cameras
        write_json(args.folder / f"{args.stage}.json", evaluate(scene))


if __name__ == "__main__":
    main()

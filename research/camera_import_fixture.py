"""Make Blender camera packages and independent projection references for UE."""
import json
from math import radians
from pathlib import Path
import sys

import bpy
from bpy_extras.object_utils import world_to_camera_view
from mathutils import Quaternion, Vector

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from camera.export_blender import build_publication
from research.camera_fixture import LANDMARKS, build_camera_rig


def write_case(root, name, scene, landmarks):
    package, _ = build_publication(scene)
    reference = []
    for frame in range(scene.frame_start, scene.frame_end + 1):
        scene.frame_set(frame)
        camera = scene.camera.evaluated_get(bpy.context.evaluated_depsgraph_get())
        ndc = []
        for point in landmarks:
            projected = world_to_camera_view(scene, camera, Vector(point))
            assert projected.z > 0
            ndc.append([projected.x, 1 - projected.y])
        reference.append(ndc)
    path = root / (name + ".json")
    path.write_text(json.dumps(dict(package=package, landmarks=landmarks, reference=reference)) + "\n",
                    encoding="utf-8")


def new_scene(fps, base, size):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.frame_start, scene.frame_end = 101, 112
    render = scene.render
    render.fps, render.fps_base = fps, base
    render.resolution_x, render.resolution_y = size
    render.resolution_percentage = 100
    return scene


def animated_camera(scene, sensor_fit):
    data = bpy.data.cameras.new("Rolling lens")
    camera = bpy.data.objects.new("Rolling Cam", data)
    scene.collection.objects.link(camera)
    scene.camera = camera
    camera.location = (0, 0, 1.3)
    camera.rotation_mode = "QUATERNION"
    data.sensor_fit = sensor_fit
    forward = Vector((1, 0, 0)).to_track_quat("-Z", "Y")
    previous_rotation = None
    for frame, roll, lens, width, height, shift in [
        (101, 165, 32, 30, 18, (0.075, -0.035)),
        (112, 195, 55, 42, 27, (-0.05, 0.02)),
    ]:
        rotation = forward @ Quaternion((0, 0, 1), radians(roll))
        if previous_rotation is not None and rotation.dot(previous_rotation) < 0:
            rotation.negate()
        camera.rotation_quaternion = rotation
        previous_rotation = rotation
        camera.keyframe_insert("rotation_quaternion", frame=frame)
        data.lens, data.sensor_width, data.sensor_height = lens, width, height
        data.shift_x, data.shift_y = shift
        for property in ("lens", "sensor_width", "sensor_height", "shift_x", "shift_y"):
            data.keyframe_insert(property, frame=frame)


def main():
    directory = Path(sys.argv[sys.argv.index("--") + 1])
    directory.mkdir(parents=True, exist_ok=True)
    scene = new_scene(24, 1.001, (1920, 1080))
    build_camera_rig(scene, (101, 106, 110))
    write_case(directory, "Montage", scene, LANDMARKS)

    landmarks = [(12, 0.3, 1.7), (10, -0.5, 0.8), (9, 0.7, 1.4), (7, 0, 2), (8, -0.7, 1.0)]
    scene = new_scene(25, 1, (1080, 1920))
    animated_camera(scene, "VERTICAL")
    write_case(directory, "Portrait", scene, landmarks)

    scene = new_scene(24, 1, (1440, 1080))
    scene.render.pixel_aspect_x = 4
    scene.render.pixel_aspect_y = 3
    animated_camera(scene, "AUTO")
    write_case(directory, "AutoPixels", scene, landmarks)
    scene.camera.data.type = "PANO"
    try:
        build_publication(scene)
    except ValueError as error:
        assert "unsupported PANO projection" in str(error)
    else:
        raise AssertionError("Panoramic camera was exported as perspective")


if __name__ == "__main__":
    main()

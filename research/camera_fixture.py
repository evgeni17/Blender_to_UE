"""Shared synthetic camera rig for the original probe and the comparison."""
import bpy

LANDMARKS = [(2, 0, 0), (4, 1, 0.6), (5, 1, 0), (3, 2, 1), (6, 3, 0.6)]


def build_camera_rig(scene, cuts):
    def add(name, data=None):
        obj = bpy.data.objects.new(name, data)
        scene.collection.objects.link(obj)
        return obj

    rig = add("Rig")
    for frame, x in [(scene.frame_start, 0), (scene.frame_end, 1.3)]:
        rig.location.x = x
        rig.keyframe_insert("location", frame=frame)
    cameras = []
    for name, pos in [("CamA", (1, -8, 3)), ("CamB", (8, -9, 4))]:
        camera = add(name, bpy.data.cameras.new(name))
        camera.parent = rig
        camera.location = pos
        camera.data.sensor_fit = "HORIZONTAL"
        camera.data.sensor_width = 36
        if name == "CamB":
            camera.data.shift_x, camera.data.shift_y = 0.075, -0.035
        target = add("Target")
        target.location = (4, 1, 0.3)
        constraint = camera.constraints.new("TRACK_TO")
        constraint.target = target
        constraint.track_axis = "TRACK_NEGATIVE_Z"
        constraint.up_axis = "UP_Y"
        for frame, lens in [(scene.frame_start, 32), (scene.frame_end, 51)]:
            camera.data.lens = lens
            camera.data.keyframe_insert("lens", frame=frame)
        cameras.append(camera)
    scene.camera = cameras[0]
    for frame, camera in zip(cuts, (cameras[0], cameras[1], cameras[0])):
        scene.timeline_markers.new(camera.name, frame=frame).camera = camera
    scene.frame_set(scene.frame_start)

"""Validate the v1 camera publication before changing an Unreal project."""

from bisect import bisect_left
from fractions import Fraction
from math import gcd, hypot
from uuid import UUID

if __package__:
    from .timing import FRAME_MIN, FRAME_MAX, sequencer_timing
else:
    from timing import FRAME_MIN, FRAME_MAX, sequencer_timing


def fields(value, path, *required):
    if not isinstance(value, dict) or set(value) != set(required):
        raise ValueError(f"{path} must contain exactly: {', '.join(required)}")


def integer(value, path, minimum=FRAME_MIN):
    if type(value) is not int or not minimum <= value <= FRAME_MAX:
        raise ValueError(f"{path} must be an integer in [{minimum}, {FRAME_MAX}]")
    return value


def ratio(value, path):
    fields(value, path, "numerator", "denominator")
    numerator = integer(value["numerator"], path + ".numerator", 1)
    denominator = integer(value["denominator"], path + ".denominator", 1)
    if gcd(numerator, denominator) != 1:
        raise ValueError(f"{path} must be in lowest terms")
    return Fraction(numerator, denominator)


def record_id(value, path):
    try:
        if str(UUID(value)) == value:
            return value
    except (TypeError, ValueError, AttributeError):
        pass
    raise ValueError(f"{path} must be a lowercase UUID")


def records(value, path):
    if not isinstance(value, list) or not value:
        raise ValueError(f"{path} must be a nonempty array")
    return value


def number(value, path, positive=False):
    if type(value) not in (int, float) or not -3.4e38 <= value <= 3.4e38 or (positive and value <= 0):
        raise ValueError(f"{path} must be a valid {'positive ' if positive else ''}finite number")


def vector(value, path):
    if not isinstance(value, list) or len(value) != 3:
        raise ValueError(f"{path} must be a three-element array")
    for coordinate in value:
        number(coordinate, path)
    return value


def check_camera(camera, first, end, samples_by_camera):
    fields(camera, "camera", "id", "name", "samples")
    camera_id = record_id(camera["id"], "camera.id")
    if camera_id in samples_by_camera:
        raise ValueError(f"Duplicate camera.id {camera_id}")
    name = camera["name"]
    if not isinstance(name, str) or not name.strip():
        raise ValueError(f"Camera {camera_id} is missing its name")
    frames = []
    for sample in records(camera["samples"], f"{name}.samples"):
        fields(sample, f"{name}.samples[]", "frame", "position_cm", "forward", "right", "up",
               "focal_length_mm", "filmback")
        frame = integer(sample["frame"], f"{name}.frame")
        path = f"{name} frame {frame}"
        if not first <= frame < end or (frames and frame <= frames[-1]):
            raise ValueError(f"{path} lies outside the range or is out of order")
        frames.append(frame)
        vector(sample["position_cm"], f"{path}.position_cm")
        f, r, up = [vector(sample[key], f"{path}.{key}") for key in ("forward", "right", "up")]
        cross = [f[1] * r[2] - f[2] * r[1], f[2] * r[0] - f[0] * r[2], f[0] * r[1] - f[1] * r[0]]
        unit_axes = all(abs(hypot(*axis) - 1) <= 1e-5 for axis in (f, r, up))
        perpendicular = abs(sum(a * b for a, b in zip(f, r))) <= 1e-5
        matching_up = hypot(*(a - b for a, b in zip(cross, up))) <= 1e-5
        if not (unit_axes and perpendicular and matching_up):
            raise ValueError(f"{path} has an invalid camera basis")
        number(sample["focal_length_mm"], f"{path}.focal_length_mm", positive=True)
        film = sample["filmback"]
        fields(film, f"{path}.filmback", "width_mm", "height_mm", "offset_x_mm", "offset_y_mm")
        for key in ("width_mm", "height_mm", "offset_x_mm", "offset_y_mm"):
            number(film[key], f"{path}.filmback.{key}", positive=key in ("width_mm", "height_mm"))
    samples_by_camera[camera_id] = frames


def validate_package(data):
    fields(data, "publication", "format", "version", "scene_id", "coordinate_system", "timeline",
           "image", "cameras", "shots")
    if data["format"] != "b2ue.cameras" or type(data["version"]) is not int or data["version"] != 1:
        raise ValueError("Expected b2ue.cameras version 1")
    if data["coordinate_system"] != "unreal_world_cm":
        raise ValueError("Expected unreal_world_cm camera coordinates")
    record_id(data["scene_id"], "scene_id")

    timeline = data["timeline"]
    fields(timeline, "timeline", "fps", "start_frame", "end_frame_exclusive")
    fps = ratio(timeline["fps"], "timeline.fps")
    first = integer(timeline["start_frame"], "timeline.start_frame")
    end = integer(timeline["end_frame_exclusive"], "timeline.end_frame_exclusive")
    tick_rate, _ = sequencer_timing(fps.numerator, fps.denominator, first, end)

    image = data["image"]
    fields(image, "image", "width", "height", "pixel_aspect")
    width = integer(image["width"], "image.width", 1)
    height = integer(image["height"], "image.height", 1)
    square_width = width * ratio(image["pixel_aspect"], "image.pixel_aspect")
    square_raster = (square_width.numerator, height * square_width.denominator)
    for dimension in square_raster:
        integer(dimension, "square-pixel reference dimensions", 1)

    samples_by_camera = {}
    for camera in records(data["cameras"], "cameras"):
        check_camera(camera, first, end, samples_by_camera)
    shot_ids = set()
    next_start = first
    for shot in records(data["shots"], "shots"):
        fields(shot, "shot", "id", "name", "camera_id", "start_frame", "end_frame_exclusive")
        shot_id = record_id(shot["id"], "shot.id")
        camera_id = record_id(shot["camera_id"], f"{shot_id}.camera_id")
        if shot_id in shot_ids or camera_id not in samples_by_camera:
            raise ValueError(f"Duplicate shot ID or unknown camera in shot {shot_id}")
        if not isinstance(shot["name"], str) or not shot["name"].strip():
            raise ValueError(f"Shot {shot_id} is missing its name")
        shot_ids.add(shot_id)
        start = integer(shot["start_frame"], f"{shot_id}.start_frame")
        stop = integer(shot["end_frame_exclusive"], f"{shot_id}.end_frame_exclusive")
        if start != next_start or not start < stop <= end:
            raise ValueError(f"Shot {shot_id} does not continue the publication range")
        frames = samples_by_camera[camera_id]
        if bisect_left(frames, stop) - bisect_left(frames, start) != stop - start:
            raise ValueError(f"Camera {camera_id} has missing samples in shot {shot_id}")
        next_start = stop
    if next_start != end:
        raise ValueError("Camera cuts do not cover the playback range")
    return fps, tick_rate, square_raster

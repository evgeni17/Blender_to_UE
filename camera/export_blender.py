"""Publish Blender's camera timeline as a version 1 cameras.json file."""

import argparse
from collections import Counter
from fractions import Fraction
from math import isfinite
import json
from pathlib import Path
import sys
from tempfile import NamedTemporaryFile
from uuid import UUID, uuid4

import bpy

if __package__:
    from .timing import sequencer_timing
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from timing import sequencer_timing


SCENE_ID = "b2ue_scene_id"
CAMERA_ID = "b2ue_camera_id"
REGISTRY = "b2ue_camera_registry_v1"
TRANSITIONS = {"CROSS", "GAMMA_CROSS", "WIPE"}


class PublicationError(ValueError):
    """Keep the CLI message stable while providing the Blender UI text."""

    def __init__(self, message, ru):
        super().__init__(message)
        self.ru = ru


def existing_id(owner, key, counts):
    value = owner.get(key)
    if value is None:
        return str(uuid4())
    try:
        if str(UUID(value)) != value:
            raise ValueError
    except (ValueError, AttributeError, TypeError) as error:
        raise PublicationError(
            f"{owner.name_full!r} has an invalid {key}. Restore the original UUID from a backup",
            f"У {owner.name_full!r} неверный {key}. Восстановите UUID из резервной копии.") from error
    if counts[value] > 1:
        raise PublicationError(
            f"{owner.name_full!r} shares {key} {value} with another source. Resolve the duplicate ID.",
            f"У {owner.name_full!r} дублируется {key} {value}. Устраните повтор ID.")
    return value


def check_vse(scene, first, end):
    editor = scene.sequence_editor
    if not editor or not scene.render.use_sequencer:
        return

    def picture_strips(strips, start, stop):
        for strip in strips:
            left = max(start, strip.frame_final_start)
            right = min(stop, strip.frame_final_end)
            if strip.mute or strip.type == "SOUND" or left >= right:
                continue
            if strip.type == "META":
                yield from picture_strips(strip.strips, left, right)
            else:
                yield strip

    descriptions = []
    for strip in picture_strips(editor.strips, first, end):
        kind = strip.type
        if kind in TRANSITIONS:
            kind = f"transition {kind}"
        if strip.type == "SPEED" or len(getattr(strip, "retiming_keys", ()) or ()):
            kind = f"retiming {kind}"
        descriptions.append(f"{strip.name!r} ({kind})")
    if descriptions:
        strips_ru = ", ".join(descriptions).replace("(transition ", "(переход ").replace("(retiming ", "(изменение скорости ")
        raise PublicationError(
            "VSE picture strips overlap the export range. Export the camera timeline separately: "
                         + ", ".join(descriptions),
            f"В диапазон попали видеополосы VSE — {strips_ru}. Отключите вывод видеомонтажа для экспорта камер.")


def camera_markers(scene):
    markers = sorted((m for m in scene.timeline_markers if m.camera), key=lambda m: m.frame)
    for left, right in zip(markers, markers[1:]):
        if left.frame == right.frame:
            raise PublicationError(
                f"Camera markers {left.name!r} and {right.name!r} share frame {left.frame}. Move or unbind one marker",
                f"Маркеры {left.name!r} и {right.name!r} стоят на кадре {left.frame}. Переместите один или отвяжите камеру.")
    return markers


def plan_sources(scene, markers):
    if markers:
        return [(marker, marker.camera, marker.name) for marker in markers]
    if scene.camera:
        return [(None, scene.camera, "Scene camera")]
    raise PublicationError(
        "The scene needs a camera or a camera-bound timeline marker",
        "Назначьте камеру сцены или привяжите камеру к маркеру.")


def get_identities(scene, sources, accept_changes):
    previous = json.loads(scene.get(REGISTRY, "{}"))
    linked_before = previous.get("linked_cameras", {})
    shots_before = previous.get("shots", {})
    cameras, linked, shots = {}, {}, {}
    scene_id = existing_id(scene, SCENE_ID, Counter(s.get(SCENE_ID) for s in bpy.data.scenes))
    properties = [(scene, SCENE_ID, scene_id)]
    scene_objects = set(scene.objects)
    camera_counts = Counter(obj.get(CAMERA_ID) for obj in bpy.data.objects if obj.type == "CAMERA")

    for _, camera, _ in sources:
        if camera in cameras:
            continue
        if camera.type != "CAMERA" or camera not in scene_objects:
            raise PublicationError(
                f"{camera.name_full!r} is not a camera in scene {scene.name_full!r}. Bind a camera from this scene",
                f"В сцене {scene.name_full!r} нет камеры {camera.name_full!r}. Привяжите камеру из этой сцены.")
        if camera.is_missing or not camera.data or camera.data.is_missing:
            raise PublicationError(
                f"{camera.name_full!r} has missing camera data. Relink the source library",
                f"Нет данных камеры {camera.name_full!r}. Восстановите связь с библиотекой.")
        if camera.is_editable:
            camera_id = existing_id(camera, CAMERA_ID, camera_counts)
            properties.append((camera, CAMERA_ID, camera_id))
        else:
            library = camera.library
            library_path = Path(bpy.path.abspath(library.filepath, library=library.parent)).resolve()
            key = json.dumps([str(library_path), camera.name_full])
            camera_id = linked_before.get(key) or str(uuid4())
            linked[key] = camera_id
        cameras[camera] = camera_id

    shot_ids = []
    source_labels = {}
    for marker, camera, label in sources:
        key = json.dumps([marker.name, marker.frame, cameras[camera]]) if marker else "scene_camera"
        shot_id = shots_before.get(key) or str(uuid4())
        shots[key] = shot_id
        source_labels[key] = f"{label!r} at frame {marker.frame}" if marker else label
        shot_ids.append(shot_id)

    if previous and not accept_changes:
        changed_links = linked_before.keys() != linked.keys()
        if shots_before.keys() != shots.keys() or changed_links:
            unmatched = [source_labels[k] for k in shots if k not in shots_before]
            items_ru = ", ".join(unmatched).replace(" at frame ", " на кадре ") or "удалены маркеры или изменены связанные камеры"
            items = ", ".join(unmatched) or "removed markers or changed linked cameras"
            raise PublicationError(
                f"Camera or shot identity changed: {items}. "
                             "Review the edit, then pass --accept-identity-changes to publish it.",
                f"Смена ID камер или планов — {items_ru}. Проверьте монтаж и включите «Подтвердить изменения камер и планов».")
    if len(set(cameras.values())) != len(cameras) or len(set(shot_ids)) != len(shot_ids):
        raise PublicationError(
            "Camera or shot UUIDs in the scene registry are not unique. Restore the registry from a backup",
            "В реестре повторяются ID камер или планов. Восстановите реестр из резервной копии.")

    properties.append((scene, REGISTRY, json.dumps(dict(linked_cameras=linked, shots=shots), sort_keys=True)))
    return scene_id, cameras, shot_ids, properties


def cut_ranges(sources, shot_ids, camera_ids, first, end):
    # Blender uses the last marker before the playhead, or the earliest marker
    # when the playhead precedes every camera marker.
    cuts = [(first, 0)]
    for index, (marker, _, _) in enumerate(sources):
        if marker is not None and marker.frame <= first:
            cuts[0] = (first, index)
        elif index > 0 and first < marker.frame < end:
            cuts.append((marker.frame, index))

    stops = [frame for frame, _ in cuts[1:]] + [end]
    shots = []
    for (start, index), stop in zip(cuts, stops):
        _, camera, name = sources[index]
        shots.append((camera, dict(id=shot_ids[index], name=name, camera_id=camera_ids[camera],
                                  start_frame=start, end_frame_exclusive=stop)))
    return shots


def ue_vector(vector, scale=1):
    return [vector.x * scale, -vector.y * scale, vector.z * scale]


def camera_axes(matrix, name, frame):
    basis = matrix.to_3x3().normalized()
    right, up, back = basis.col
    determinant = right.cross(up).dot(back)
    skew = max(abs(right.dot(up)), abs(right.dot(back)), abs(up.dot(back)))
    # Constraints can accumulate float32 drift. Match the v1 validator's axis
    # tolerance and remove only that drift before writing a rigid UE rotation.
    if not (determinant >= 1 - 1e-5 and skew <= 1e-5):
        reason = "mirrored" if determinant < 0 else "singular" if determinant == 0 else "sheared"
        reason_ru = {"mirrored": "зеркальное отражение", "singular": "вырожденная матрица",
                     "sheared": "перекос осей"}[reason]
        raise PublicationError(
            f"Camera {name!r} has a {reason} transform at frame {frame} "
                         f"(normalized determinant {determinant:.7g}, axis error {skew:.7g}). "
                         "Bake the camera on a rigid transform",
            f"Камера {name!r}, кадр {frame} — {reason_ru} (определитель {determinant:.7g}, отклонение осей {skew:.7g}). Запеките движение на камеру без искажений.")
    if skew > 1e-6 or determinant < 1 - 1e-6:
        right, up, back = basis.to_quaternion().to_matrix().col
    return right, up, back


def sample_camera(scene, camera, frame, centimeters_per_unit):
    evaluated = camera.evaluated_get(bpy.context.evaluated_depsgraph_get())
    lens = evaluated.data
    if lens.type != "PERSP":
        raise PublicationError(
            f"Camera {camera.name_full!r} has unsupported {lens.type} projection at frame {frame}. Use a perspective camera",
            f"Камера {camera.name_full!r} — проекция {lens.type} на кадре {frame} не поддерживается. Используйте перспективную камеру.")

    matrix = evaluated.matrix_world
    right, up, back = camera_axes(matrix, camera.name_full, frame)

    # Camera.view_frame includes sensor fitting, shift and image pixel aspect.
    window = lens.view_frame(scene=scene)
    x = [corner.x * lens.lens / -corner.z for corner in window]
    y = [corner.y * lens.lens / -corner.z for corner in window]
    film = dict(width_mm=max(x) - min(x), height_mm=max(y) - min(y),
                offset_x_mm=(max(x) + min(x)) / 2, offset_y_mm=(max(y) + min(y)) / 2)
    return dict(frame=frame, position_cm=ue_vector(matrix.translation, centimeters_per_unit),
                forward=ue_vector(-back), right=ue_vector(right), up=ue_vector(up),
                focal_length_mm=lens.lens, filmback=film)


def centimeters_per_unit(scene):
    units = scene.unit_settings
    scale = 100 if units.system == "NONE" else 100 * units.scale_length
    if not isfinite(scale) or scale <= 0:
        raise PublicationError(
            "Set a positive finite Unit Scale in Scene Properties",
            "Задайте положительный масштаб единиц в свойствах сцены.")
    return scale


def build_publication(scene, accept_changes=False, *, frame_range=None, selected=None):
    if scene != bpy.context.scene:
        raise PublicationError(
            "Activate the source scene before sampling its cameras",
            "Сделайте исходную сцену активной.")
    first, last = frame_range if frame_range is not None else (scene.frame_start, scene.frame_end)
    if first > last:
        raise PublicationError(
            "Start frame must be at or before end frame",
            "Начальный кадр не может быть позже конечного.")
    end = last + 1
    render = scene.render
    centimeters = centimeters_per_unit(scene)
    if not isfinite(render.fps_base) or render.fps_base <= 0 or render.fps <= 0:
        raise PublicationError(
            "Set a positive frame rate and base in Output Properties",
            "Задайте положительные значения частоты кадров и её базы.")
    fps = Fraction(render.fps) / Fraction(f"{render.fps_base:.7g}")
    try:
        sequencer_timing(fps.numerator, fps.denominator, first, end)
    except ValueError as error:
        raise PublicationError(
            f"{error}. Check the frame rate ({fps} fps) and shorten the range {first}–{last}",
            f"Не удалось задать время в Sequencer. Проверьте частоту {fps} кадр/с и сократите диапазон {first}–{last}.") from error
    pixels = Fraction(f"{render.pixel_aspect_x:.7g}") / Fraction(f"{render.pixel_aspect_y:.7g}")
    image = dict(width=max(1, render.resolution_x * render.resolution_percentage // 100),
                 height=max(1, render.resolution_y * render.resolution_percentage // 100),
                 pixel_aspect=dict(numerator=pixels.numerator, denominator=pixels.denominator))
    check_vse(scene, first, end)
    sources = plan_sources(scene, camera_markers(scene))
    scene_id, camera_ids, shot_ids, properties = get_identities(scene, sources, accept_changes)
    cuts = cut_ranges(sources, shot_ids, camera_ids, first, end)

    if selected is not None:
        for camera, shot in cuts:
            if camera not in selected:
                raise PublicationError(
                    f"Select camera {camera.name_full!r} for frame {shot['start_frame']} "
                                 "or narrow the export range",
                    f"Выделите камеру {camera.name_full!r} для кадра {shot['start_frame']} или сократите диапазон.")

    layer = bpy.context.view_layer
    active = layer.objects.active
    selected_before = {obj for obj in layer.objects if obj.select_get(view_layer=layer)}
    cameras = {}
    initial_frame, subframe, initial_camera = scene.frame_current, scene.frame_subframe, scene.camera
    try:
        for camera, shot in cuts:
            entry = cameras.setdefault(camera, dict(id=camera_ids[camera], name=camera.name, samples=[]))
            for frame in range(shot["start_frame"], shot["end_frame_exclusive"]):
                scene.frame_set(frame)
                entry["samples"].append(sample_camera(scene, camera, frame, centimeters))
    finally:
        scene.frame_set(initial_frame, subframe=subframe)
        scene.camera = initial_camera
        for obj in layer.objects:
            wanted = obj in selected_before
            if obj.select_get(view_layer=layer) != wanted:
                obj.select_set(wanted, view_layer=layer)
        if layer.objects.active != active:
            layer.objects.active = active

    timeline = dict(fps=dict(numerator=fps.numerator, denominator=fps.denominator),
                    start_frame=first, end_frame_exclusive=end)
    data = dict(format="b2ue.cameras", version=1, scene_id=scene_id, coordinate_system="unreal_world_cm",
                timeline=timeline, image=image, cameras=list(cameras.values()), shots=[shot for _, shot in cuts])
    return data, [(owner, key, value) for owner, key, value in properties if owner.get(key) != value]


def publish(scene, destination, *, save_ids=False, accept_changes=False, frame_range=None, selected=None):
    source = Path(bpy.data.filepath).resolve()
    if not bpy.data.filepath or not scene.is_editable:
        raise PublicationError(
            "Open a saved, editable Blender scene before publishing cameras",
            "Сначала сохраните сцену в доступный для записи файл .blend.")
    if destination == source or destination.suffix.lower() != ".json":
        raise PublicationError(
            "Choose a .json output path separate from the Blender file",
            "Укажите отдельный файл .json для публикации.")
    data, changes = build_publication(scene, accept_changes, frame_range=frame_range, selected=selected)
    if changes and not save_ids:
        raise PublicationError(
            "Publication needs to save stable IDs in the .blend. Pass --save-ids to save them.",
            "Включите «Сохранить новые ID и все правки в .blend». Будут сохранены все изменения сцены.")

    payload = json.dumps(data, indent=2, allow_nan=False) + "\n"
    destination.parent.mkdir(parents=True, exist_ok=True)
    file = NamedTemporaryFile(mode="w", encoding="utf-8", dir=destination.parent, delete=False)
    temporary = Path(file.name)
    try:
        with file:
            file.write(payload)
        if changes:
            previous = [(owner, key, owner.get(key)) for owner, key, _ in changes]
            try:
                for owner, key, value in changes:
                    owner[key] = value
                if bpy.ops.wm.save_mainfile() != {"FINISHED"}:
                    raise PublicationError(
                        f"Could not save stable IDs in {source}",
                        f"Не удалось сохранить ID в файле {source}.")
            except Exception:
                for owner, key, value in reversed(previous):
                    if value is None:
                        if key in owner:
                            del owner[key]
                    else:
                        owner[key] = value
                raise
        temporary.replace(destination)
    finally:
        temporary.unlink(missing_ok=True)
    return data


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=lambda path: Path(path).resolve())
    parser.add_argument("--save-ids", action="store_true", help="Save new camera and shot IDs in the source .blend")
    parser.add_argument("--accept-identity-changes", action="store_true",
                        help="Acknowledge changes to the previously published marker or linked camera identities")
    args = parser.parse_args(sys.argv[sys.argv.index("--") + 1:])
    data = publish(bpy.context.scene, args.output, save_ids=args.save_ids, accept_changes=args.accept_identity_changes)
    print(f"Published {len(data['cameras'])} cameras and {len(data['shots'])} shots to {args.output}")


if __name__ == "__main__":
    main()

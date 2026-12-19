"""Scene selection, shared ID transaction and staged publication."""
from contextlib import contextmanager
import json
from pathlib import Path
from tempfile import TemporaryDirectory

import bpy

from .export_blender import build_publication
from .names import labels, latin, slug, unique


def sources(context, settings):
    pool = list(bpy.data.scenes) if settings.all_scenes else [context.scene]
    result = [s for s in pool if any(o.type == "CAMERA" for o in s.objects)]
    if not result:
        raise ValueError("Нет сцен с камерами" if settings.all_scenes else "В активной сцене нет камер")
    return result


@contextmanager
def activated(context, scene):
    window = context.window
    original, layer = window.scene, window.view_layer
    camera = scene.camera
    try:
        if original != scene:
            window.scene = scene
        if not camera and not any(m.camera for m in scene.timeline_markers):
            scene.camera = min((o for o in scene.objects if o.type == "CAMERA"), key=lambda o: o.name)
        yield
    finally:
        if scene.camera != camera:
            scene.camera = camera
        if original != scene:
            window.scene = original
            window.view_layer = layer


def geometry(scene, folder, data, settings):
    from .export_packed import publish as packed
    from .motion import bake
    from .evaluated import write_static
    excluded = bake(folder / "Motion", data, settings.world_bake) if settings.motion else set()
    path = folder / "geometry.usdc"
    if (settings.motion and settings.world_bake) or not any(o.type == "MESH" for o in scene.objects):
        write_static(path, excluded)
    else:
        packed(path, exclude=excluded, fallback="MATERIAL", slot_name=latin)


def commit(staging, root, entries, full, batch):
    # Replace only our own files. Keep the previous set until the index is committed.
    files = []
    for item in entries:
        base = Path(item["folder"])
        if full:
            if (root / base / "Motion").exists():
                raise ValueError("В папке уже есть Motion. Для новой сцены выберите другую папку.")
            if (staging / base / "Motion").exists():
                files.append(base / "Motion")
            files.append(base / "geometry.usdc")
        files.append(base / "cameras.json")
    if batch:
        files.append(Path("scenes.json"))
    previous = []
    try:
        for i, relative in enumerate(files):
            target = root / relative
            target.parent.mkdir(exist_ok=True)
            backup = staging / f".previous-{i}"
            if target.is_file():
                target.replace(backup)
            previous.append((relative, backup))
            (staging / relative).replace(target)
    except OSError:
        for relative, backup in reversed(previous):
            target = root / relative
            if not (staging / relative).exists():
                target.replace(staging / relative)
            if backup.exists():
                backup.replace(target)
        raise


def export(context, root, settings, operator):
    scenes = sources(context, settings)
    if not bpy.data.filepath or not all(s.is_editable for s in scenes):
        raise ValueError("Сохраните файл .blend с доступными для записи сценами")
    batch = len(scenes) > 1
    entries, previous, used = [], [], set()
    count = 0
    root.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=root) as temp:
        staging = Path(temp)
        try:
            for scene in scenes:
                with activated(context, scene):
                    data, changes = build_publication(scene, operator.accept_changes, **settings.options(context))
                    if changes and not operator.save_ids:
                        raise ValueError("Включите «Сохранить новые ID и все правки в .blend»")
                    for owner, key, value in changes:
                        previous.append((owner, key, owner.get(key)))
                        owner[key] = value
                    labels(data)
                    count += len(data["shots"])
                    name = unique(slug(scene.name), used) if batch else ""
                    entries.append(dict(folder=name, scene_id=data["scene_id"]))
                    folder = staging / name
                    folder.mkdir(exist_ok=True)
                    if operator.include_geometry:
                        if (root / name / "Motion").exists():
                            raise ValueError("В папке уже есть Motion. Для новой сцены выберите другую папку.")
                        geometry(scene, folder, data, settings)
                    (folder / "cameras.json").write_text(json.dumps(data, indent=2, allow_nan=False) + "\n",
                                                         encoding="utf-8")
            if batch:
                index = dict(format="b2ue.scenes", version=1, scenes=entries)
                (staging / "scenes.json").write_text(json.dumps(index, indent=2), encoding="utf-8")
            if previous and bpy.ops.wm.save_mainfile() != {"FINISHED"}:
                raise RuntimeError("Не удалось сохранить ID в .blend")
        except Exception:
            for owner, key, value in reversed(previous):
                if value is None:
                    del owner[key]
                else:
                    owner[key] = value
            raise
        commit(staging, root, entries, operator.include_geometry, batch)
    return len(entries), count, root / ("scenes.json" if batch else "cameras.json")

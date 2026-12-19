"""Editor entry point for the Blender camera publication."""
import json
import re
from pathlib import Path
from uuid import uuid4

import unreal as u

from .import_unreal import import_publication
from .names import latin, labels
from .package_validation import validate_package

MENU = "LevelEditor.MainMenu.Tools"
entry = None


@u.uclass()
class B2UEImportOptions(u.Object):
    publication = u.uproperty(u.FilePath, meta={"Category": "Import", "FilePathFilter": "json"})
    content_folder = u.uproperty(str, meta={"Category": "Import", "ToolTip": "Folder under /Game"})
    include_geometry = u.uproperty(bool, meta={"Category": "Import", "ToolTip": "Import geometry and motion for all entries in scenes.json or one cameras.json"})
    update_cameras_only = u.uproperty(bool, meta={"Category": "Import", "ToolTip": "Update only cameras on existing maps. Takes priority over Include Geometry."})


def unique_fields(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"Duplicate JSON field {key!r}")
        result[key] = value
    return result


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8-sig"), object_pairs_hook=unique_fields)


def packages(source, data, folder):
    if not isinstance(data, dict) or data.get("format") != "b2ue.scenes":
        return [(source, data, folder)]
    entries = data.get("scenes")
    if data.get("version") != 1 or not isinstance(entries, list) or not entries:
        raise ValueError("Invalid scenes.json")
    result, paths, ids = [], set(), set()
    for entry in entries:
        key = entry["folder"]
        if not re.fullmatch(r"[a-zA-Z0-9_]+", key) or key.lower() in paths:
            raise ValueError("Invalid or duplicate scene folder")
        path = source.parent / key / "cameras.json"
        if path.resolve().parent.parent != source.parent.resolve():
            raise ValueError("Scene outside publication")
        package = read_json(path)
        validate_package(package)
        if package["scene_id"] != entry["scene_id"] or package["scene_id"] in ids:
            raise ValueError("Mismatched or duplicate scene ID")
        paths.add(key.lower())
        ids.add(package["scene_id"])
        result.append((path, package, folder + "/" + key))
    return result


def import_file(filename, folder, include_geometry=True, update_cameras_only=False):
    directory = Path(u.Paths.convert_relative_path_to_full(u.Paths.project_saved_dir())) / "B2UE"
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"import-{uuid4().hex}.json"
    folder = latin(folder)
    report = dict(source=filename, folder=folder, scenes=[], cameras=0, shots=0, warnings=[], status="failed")

    def warn(message):
        report["warnings"].append(message)
        u.log_warning(message)

    with path.open("x", encoding="utf-8") as stream:
        try:
            source = Path(filename)
            if source.suffix.lower() != ".json" or not source.is_file():
                raise ValueError("Choose an existing scenes.json or cameras.json file")
            entries = packages(source, read_json(source), folder)
            mode = "cameras" if update_cameras_only else "full" if include_geometry else "new"
            report["mode"] = mode
            if mode != "new":
                from .bundle import import_bundle
                for path_in, package, target in entries:
                    if path_in.name != "cameras.json":
                        raise ValueError("Select scenes.json or cameras.json for a scene publication")
                    if mode == "full" and not path_in.with_name("geometry.usdc").is_file():
                        raise ValueError(f"{target}: missing geometry.usdc")
            for path_in, package, target in entries:
                if mode == "new":
                    validate_package(package)
                    labels(package)
                    import_publication(package, target, warn=warn, start_at_zero=True)
                else:
                    import_bundle(path_in.parent, target, mode=mode, warn=warn, start_at_zero=True)
                report["scenes"].append(dict(map=target + "/Animatic", sequence=target + "/LS_Animatic"))
                report["cameras"] += len(package["cameras"])
                report["shots"] += len(package["shots"])
            report.update(status="success", **report["scenes"][-1])
        except Exception as error:
            report["error"] = str(error)
        report["warning_count"] = len(report["warnings"])
        json.dump(report, stream, indent=2)
    return report, path


def choose(options):
    return u.EditorDialog.show_object_details_view("Import Blender Scene", options)


def notify(message):
    u.EditorDialog.show_message("Blender Scene", message, u.AppMsgType.OK)


@u.uclass()
class B2UEImportEntry(u.ToolMenuEntryScript):
    @u.ufunction(override=True)
    def execute(self, context):
        options = B2UEImportOptions()
        options.content_folder = "/Game/Animatics/Blender_Shots"
        options.include_geometry = True
        if not choose(options):
            return
        try:
            report, path = import_file(options.publication.file_path, options.content_folder,
                                       options.include_geometry, options.update_cameras_only)
        except OSError as error:
            notify(f"Cannot write report. Check Saved/B2UE and the Content Browser.\n{error}")
            return
        result = report.get("error")
        if not result:
            paths = [item["sequence"] for item in report["scenes"]]
            result = "\n".join(paths[:8])
            if len(paths) > 8:
                result += f"\n... and {len(paths) - 8} more in the report"
        notify(f"{result}\n{len(report['scenes'])} scenes, {report['cameras']} cameras, {report['shots']} shots, "
               f"{report['warning_count']} warnings\nReport: {path}")


def register():
    global entry
    if entry is None:
        entry = B2UEImportEntry()
        entry.init_entry("B2UE", MENU, "B2UE", "ImportCameras", "Import Blender Scene...",
                         "Import cameras, USD and motion clips, or update cameras")
        entry.register_menu_entry()
        u.ToolMenus.get().refresh_all_widgets()

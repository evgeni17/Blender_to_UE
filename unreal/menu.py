"""Editor entry point for the Blender camera publication."""
import json
from pathlib import Path
from uuid import uuid4

import unreal as u

from .import_unreal import import_publication

MENU = "LevelEditor.MainMenu.Tools"
entry = None


@u.uclass()
class B2UEImportOptions(u.Object):
    publication = u.uproperty(u.FilePath, meta={"Category": "Import", "FilePathFilter": "json"})
    content_folder = u.uproperty(str, meta={"Category": "Import", "ToolTip": "Folder under /Game"})
    include_geometry = u.uproperty(bool, meta={"Category": "Import", "ToolTip": "Import geometry.usdc and any Motion clips beside cameras.json"})
    update_cameras_only = u.uproperty(bool, meta={"Category": "Import", "ToolTip": "Update an existing B2UE scene with USD"})


def unique_fields(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"Duplicate JSON field {key!r}")
        result[key] = value
    return result


def import_file(filename, folder, include_geometry=False, update_cameras_only=False):
    directory = Path(u.Paths.convert_relative_path_to_full(u.Paths.project_saved_dir())) / "B2UE"
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"import-{uuid4().hex}.json"
    report = dict(source=filename, folder=folder, cameras=0, shots=0, warnings=[], status="failed")

    def warn(message):
        report["warnings"].append(message)
        u.log_warning(message)

    with path.open("x", encoding="utf-8") as stream:
        try:
            source = Path(filename)
            if source.suffix.lower() != ".json" or not source.is_file():
                raise ValueError("Choose an existing cameras.json file")
            data = json.loads(source.read_text(encoding="utf-8-sig"), object_pairs_hook=unique_fields)
            if isinstance(data, dict):
                for key in ("cameras", "shots"):
                    if isinstance(data.get(key), list):
                        report[key] = len(data[key])
            if include_geometry or update_cameras_only:
                if include_geometry and update_cameras_only:
                    raise ValueError("Choose either Include Geometry or Update Cameras Only")
                if source.name != "cameras.json":
                    raise ValueError("Select cameras.json for a scene publication")
                from .bundle import import_bundle
                report["mode"] = "full" if include_geometry else "cameras"
                import_bundle(source.parent, folder, mode=report["mode"], warn=warn, start_at_zero=True)
            else:
                import_publication(data, folder, warn=warn, start_at_zero=True)
            report.update(status="success", map=folder + "/Animatic", sequence=folder + "/LS_Animatic")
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
        if not choose(options):
            return
        try:
            report, path = import_file(options.publication.file_path, options.content_folder,
                                       options.include_geometry, options.update_cameras_only)
        except OSError as error:
            notify(f"Cannot write report. Check Saved/B2UE and the Content Browser.\n{error}")
            return
        result = report.get("error") or report["sequence"]
        notify(f"{result}\n{report['cameras']} cameras, {report['shots']} shots, "
               f"{report['warning_count']} warnings\nReport: {path}")


def register():
    global entry
    if entry is None:
        entry = B2UEImportEntry()
        entry.init_entry("B2UE", MENU, "B2UE", "ImportCameras", "Import Blender Scene...",
                         "Import cameras, USD and motion clips, or update cameras")
        entry.register_menu_entry()
        u.ToolMenus.get().refresh_all_widgets()

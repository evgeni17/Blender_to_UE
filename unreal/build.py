"""Build a project plugin with the same importer as the command line."""
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED

ui = Path(__file__).resolve().parent
camera = ui.parent / "camera"
target = ui.parent / "dist" / "B2UE.zip"
target.parent.mkdir(exist_ok=True)
root = "B2UE/Content/Python"
with ZipFile(target, "w", ZIP_DEFLATED) as archive:
    archive.write(ui / "B2UE.uplugin", "B2UE/B2UE.uplugin")
    archive.write(ui / "init_unreal.py", f"{root}/init_unreal.py")
    archive.write(ui / "menu.py", f"{root}/b2ue/__init__.py")
    archive.write(ui.parent / "geometry/import_unreal.py", f"{root}/b2ue/bundle.py")
    archive.write(ui.parent / "geometry/import_skin.py", f"{root}/b2ue/import_skin.py")
    archive.write(ui / "motion.py", f"{root}/b2ue/motion.py")
    for module in ("names.py", "import_unreal.py", "package_validation.py", "timing.py"):
        archive.write(camera / module, f"{root}/b2ue/{module}")
print(target)

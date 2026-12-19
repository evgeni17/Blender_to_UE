"""Build the installable zip from the UI and shared CLI sources."""
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED

ui = Path(__file__).resolve().parent
camera = ui.parent / "camera"
geometry = ui.parent / "geometry"
target = ui.parent / "dist" / "b2ue_cameras.zip"
target.parent.mkdir(exist_ok=True)
with ZipFile(target, "w", ZIP_DEFLATED) as archive:
    for source in (ui / "COPYING", ui / "blender_manifest.toml", ui / "__init__.py", ui / "diagnostics.py",
                   camera / "export_blender.py", camera / "timing.py",
                   ui / "scenes.py", camera / "names.py", ui / "evaluated.py", ui / "motion.py", geometry / "export_skin.py",
                   geometry / "export_packed.py", geometry / "display_color.py"):
        archive.write(source, source.name)
print(target)

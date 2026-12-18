"""Bundle only the two installable archives, guide and checksums."""
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
from zipfile import ZipFile, ZIP_STORED

root = Path(__file__).resolve().parent
dist = root / "dist"
version = json.loads((root / "unreal/B2UE.uplugin").read_text())["VersionName"]
manifest = (root / "addon/blender_manifest.toml").read_text()
if re.search(r'^version = "([^"]+)"', manifest, re.M).group(1) != version:
    raise ValueError("Blender and Unreal versions differ")
for folder in ("addon", "unreal"):
    subprocess.run([sys.executable, str(root / folder / "build.py")], check=True)
target = dist / f"B2UE-{version}.zip"
files = [dist / "b2ue_cameras.zip", dist / "B2UE.zip", root / "INSTALL.md"]
with ZipFile(target, "w", ZIP_STORED) as kit:
    checks = []
    for path in files:
        data = path.read_bytes()
        checks.append(f"{hashlib.sha256(data).hexdigest()}  {path.name}")
        kit.writestr(path.name, data)
    kit.writestr("SHA256SUMS", "\n".join(checks) + "\n")
print(target)

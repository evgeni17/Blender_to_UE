#!/bin/bash
set -eu
cd "$(dirname "$0")/.."
lab="$(mktemp -d /tmp/b2ue-addon.XXXXXX)"
echo "$lab"
blender="${B2UE_BLENDER:-/Applications/Blender.app/Contents/MacOS/Blender}"
unreal="${B2UE_UNREAL:-/Users/Shared/Epic Games/UE_5.8/Engine/Binaries/Mac/UnrealEditor-Cmd}"
python3 addon/build.py
export BLENDER_USER_RESOURCES="$lab/profile"
"$blender" -b --factory-startup --command extension install-file -r user_default -e "$PWD/dist/b2ue_cameras.zip"
"$blender" -b --disable-autoexec --python-exit-code 1 --python research/addon_probe.py -- "$lab"
"$blender" -b --factory-startup --disable-autoexec --python-exit-code 1 --python research/camera_export_probe.py -- "$lab/fixture" > "$lab/cli.log" 2>&1
cp research/Lab.uproject "$lab/"
mkdir "$lab/camera"
cp camera/{import_unreal,package_validation,timing}.py "$lab/camera/"
B2UE_CAMERAS_JSON="$lab/out/cameras.json" B2UE_CONTENT_FOLDER=/Game/AddonTest \
    "$unreal" "$lab/Lab.uproject" -run=pythonscript -script="$lab/camera/import_unreal.py" \
    -unattended -nullrhi -nosound -nosplash -nop4 -NoShaderCompile -NoAnalytics -stdout > "$lab/ue.log" 2>&1
test -s "$lab/Content/AddonTest/Animatic.umap"
test -s "$lab/Content/AddonTest/LS_Animatic.uasset"
echo "PASS Unreal map and Level Sequence"

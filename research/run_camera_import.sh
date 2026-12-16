#!/bin/bash
set -eu

research_dir="$(cd "$(dirname "$0")" && pwd)"
workspace="$(dirname "$research_dir")"
blender="${B2UE_BLENDER:-/Applications/Blender.app/Contents/MacOS/Blender}"
unreal="${B2UE_UNREAL:-/Users/Shared/Epic Games/UE_5.8/Engine/Binaries/Mac/UnrealEditor-Cmd}"
lab="$(mktemp -d /tmp/b2ue-camera-import.XXXXXX)"
echo "Maps, logs and results: $lab"

mkdir "$lab/research" "$lab/camera"
cp "$research_dir/Lab.uproject" "$lab/"
cp "$research_dir/camera_import_probe.py" "$lab/research/"
cp "$workspace/camera/import_unreal.py" "$workspace/camera/package_validation.py" "$workspace/camera/timing.py" "$lab/camera/"
BLENDER_USER_RESOURCES="$lab/profile" "$blender" -b --factory-startup --disable-autoexec \
    --python-exit-code 1 --python "$research_dir/camera_import_fixture.py" -- "$lab/fixture" > "$lab/blender.log" 2>&1
"$unreal" "$lab/Lab.uproject" -run=pythonscript -script="$lab/research/camera_import_probe.py" \
    -unattended -nullrhi -nosound -nosplash -nop4 -NoShaderCompile -NoAnalytics -stdout > "$lab/ue.log" 2>&1
B2UE_REOPEN=1 "$unreal" "$lab/Lab.uproject" -run=pythonscript -script="$lab/research/camera_import_probe.py" \
    -unattended -nullrhi -nosound -nosplash -nop4 -NoShaderCompile -NoAnalytics -stdout > "$lab/reopen.log" 2>&1
printf '%s\n' "$lab/camera_import_results.json"
printf '%s\n' "$lab/camera_reopen_results.json"

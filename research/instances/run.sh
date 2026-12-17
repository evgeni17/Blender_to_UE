#!/bin/bash
set -eu
cd "$(dirname "$0")/../.."
lab="$(mktemp -d /tmp/b2ue-instances.XXXXXX)"
echo "$lab"
cp research/Lab.uproject research/instances/check.py "$lab/"
blender="${B2UE_BLENDER:-/Applications/Blender.app/Contents/MacOS/Blender}"
ue="${B2UE_UNREAL:-/Users/Shared/Epic Games/UE_5.8/Engine/Binaries/Mac/UnrealEditor-Cmd}"
BLENDER_USER_RESOURCES="$lab/profile" "$blender" -b --factory-startup --disable-autoexec \
    --python-exit-code 1 --python research/instances/build.py -- "$lab" > "$lab/build.log" 2>&1
"$ue" "$lab/Lab.uproject" -run=pythonscript -script="$lab/check.py" -nullrhi -unattended \
    -nosound -nosplash -nop4 -NoShaderCompile -DisablePlugins=HoudiniEngine -NoAnalytics -stdout > "$lab/check.log" 2>&1
cat "$lab/results.json"

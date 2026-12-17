#!/bin/bash
set -eu
cd "$(dirname "$0")/../.."
lab="$(mktemp -d /tmp/b2ue-motion.XXXXXX)"
echo "$lab"
mkdir "$lab"/{geometry,camera,research}
cp camera/{import_unreal,package_validation,timing}.py "$lab/camera/"
cp geometry/import_motion.py "$lab/geometry/"
cp research/camera_import_probe.py "$lab/research/"
cp research/Lab.uproject research/motion/check.py "$lab/"
blender="${B2UE_BLENDER:-/Applications/Blender.app/Contents/MacOS/Blender}"
ue="${B2UE_UNREAL:-/Users/Shared/Epic Games/UE_5.8/Engine/Binaries/Mac/UnrealEditor-Cmd}"
BLENDER_USER_RESOURCES="$lab/profile" "$blender" -b --factory-startup --disable-autoexec \
    --python-exit-code 1 --python research/motion/build.py -- "$lab" > "$lab/build.log" 2>&1
for n in 0 1; do
    REOPEN="$n" "$ue" "$lab/Lab.uproject" -run=pythonscript -script="$lab/check.py" -nullrhi -unattended \
        -nosound -nosplash -nop4 -NoShaderCompile -DisablePlugins=HoudiniEngine -NoAnalytics -stdout > "$lab/check$n.log" 2>&1
done
cmp "$lab/results.json" "$lab/reopen.json"
cat "$lab/results.json"

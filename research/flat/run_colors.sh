#!/bin/bash
set -eu
cd "$(dirname "$0")"
lab="$(mktemp -d /tmp/b2ue-colors.XXXXXX)"
echo "$lab"
export BLENDER_USER_RESOURCES="$lab/profile"
blender="${B2UE_BLENDER:-/Applications/Blender.app/Contents/MacOS/Blender}"
"$blender" -b --factory-startup --disable-autoexec --python-exit-code 1 --python build.py -- "$lab"
"$blender" -b --factory-startup --disable-autoexec "$lab/flat.blend" --python-exit-code 1 \
    --python color_probe.py -- "$lab"

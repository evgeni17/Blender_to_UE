#!/bin/bash
set -eu
cd "$(dirname "$0")/../.."
lab="$(mktemp -d /tmp/b2ue-bench.XXXXXX)"
echo "$lab"
blender="${B2UE_BLENDER:-/Applications/Blender.app/Contents/MacOS/Blender}"
BLENDER_USER_RESOURCES="$lab/profile" "$blender" -b --factory-startup --disable-autoexec \
    --python-exit-code 1 --python research/benchmark/build.py -- "$lab" > "$lab/build.log" 2>&1

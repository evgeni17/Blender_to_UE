#!/bin/bash
set -eu
cd "$(dirname "$0")/../.."
lab=$(mktemp -d /tmp/b2ue-inventory.XXXXXX)
echo "$lab"
original="$PWD/blender_test/dmz_export.blend"
copy="$PWD/blender_test/$(basename "$lab").blend"
test ! -e "$copy"
cp -n "$original" "$copy"
trap 'rm -f "$copy"' EXIT
cmp "$original" "$copy"
shasum -a 256 "$original" > "$lab/source.sha256"
blender="${B2UE_BLENDER:-/Applications/Blender.app/Contents/MacOS/Blender}"
BLENDER_USER_RESOURCES="$lab/profile" "$blender" -b --factory-startup --disable-autoexec \
    "$copy" --python-exit-code 1 --python research/pilot/inventory.py -- "$lab/detail.json" \
    > "$lab/blender.log" 2>&1
shasum -a 256 -c "$lab/source.sha256"
cmp "$original" "$copy"
python3 research/pilot/summary.py "$lab/detail.json" > "$lab/summary.json"
echo "$lab/detail.json"
echo "$lab/summary.json"

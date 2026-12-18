#!/bin/bash
set -eu
cd "$(dirname "$0")/../.."
lab="$1"
source_file="$PWD/blender_test/dmz_export.blend"
copy="$lab.blend"
test ! -e "$copy"
cp -n "$source_file" "$copy"
trap 'rm -f "$copy"' EXIT
cmp "$source_file" "$copy"
if test -f "$lab/source.sha256"; then
    shasum -a 256 -c "$lab/source.sha256"
else
    shasum -a 256 "$source_file" > "$lab/source.sha256"
fi
BLENDER_USER_RESOURCES="$lab/profile" "${B2UE_BLENDER:-/Applications/Blender.app/Contents/MacOS/Blender}" \
    -b --factory-startup --disable-autoexec "$copy" --python-exit-code 1 \
    --python "$2" -- "$lab" > "$lab/$(basename "$2").log" 2>&1
shasum -a 256 -c "$lab/source.sha256"
cmp "$source_file" "$copy"

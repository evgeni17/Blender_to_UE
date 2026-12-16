#!/bin/bash
set -eu

if [[ $# != 1 ]]; then
    echo "Usage: bash research/run_camera_comparison.sh /absolute/path/to/BFU-4.4.8.zip" >&2
    exit 2
fi

addon_zip="$(cd "$(dirname "$1")" && pwd)/$(basename "$1")"
research_dir="$(cd "$(dirname "$0")" && pwd)"
blender="${B2UE_BLENDER:-/Applications/Blender.app/Contents/MacOS/Blender}"
unreal="${B2UE_UNREAL:-/Users/Shared/Epic Games/UE_5.8/Engine/Binaries/Mac/UnrealEditor-Cmd}"
lab="$(mktemp -d /tmp/b2ue-cameras.XXXXXX)"
echo "Logs and results: $lab"
printf '%s  %s\n' eed9bc6d5297f7c4e42b3073d7e9d7ca3d4d0f5996caf132573a1d3a805e28a3 "$addon_zip" | shasum -a 256 -c

mkdir "$lab/Content"
cp "$research_dir/Lab.uproject" "$lab/"
cp "$research_dir/camera_unreal.py" "$research_dir/camera_sequence.py" "$lab/Content/"
BLENDER_USER_RESOURCES="$lab/bfu_profile" "$blender" -b --factory-startup --disable-autoexec \
    --command extension install-file -r user_default "$addon_zip" > "$lab/install.log" 2>&1

run_blender() {
    local profile="$1"
    shift
    BLENDER_USER_RESOURCES="$lab/$profile" "$blender" -b -t 2 --factory-startup --disable-autoexec \
        --python-exit-code 1 --python "$research_dir/camera_blender.py" -- "$@"
}

run_case() {
    local folder="$lab/$1"
    shift
    mkdir "$folder"
    run_blender control_profile build "$folder" "$@" > "$folder/build.log" 2>&1
    run_blender control_profile reference "$folder" > "$folder/reference.log" 2>&1
    run_blender control_profile control "$folder" > "$folder/control.log" 2>&1
    run_blender bfu_profile bfu "$folder" > "$folder/bfu.log" 2>&1
}

run_case short24 --fps-base 1
run_case short23976
run_case long23976 --last 1112 --cuts 1101 1110

"$unreal" "$lab/Lab.uproject" -run=pythonscript -script="$lab/Content/camera_unreal.py" \
    -unattended -nullrhi -nosound -nosplash -nop4 -NoShaderCompile -NoAnalytics -stdout > "$lab/ue.log" 2>&1
printf '%s\n' "$lab/comparison.json"

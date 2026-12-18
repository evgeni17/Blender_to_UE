#!/bin/bash
set -eu
cd "$(dirname "$0")/../.."
lab=$(mktemp -d "$PWD/blender_test/slice.XXXXXX")
echo "$lab"
original="$PWD/blender_test/dmz_export.blend"
copy="$lab.blend"
test ! -e "$copy"
cp -n "$original" "$copy"
trap 'rm -f "$copy"' EXIT
cmp "$original" "$copy"
shasum -a 256 "$original" > "$lab/source.sha256"
blender="${B2UE_BLENDER:-/Applications/Blender.app/Contents/MacOS/Blender}"
ue="${B2UE_UNREAL:-/Users/Shared/Epic Games/UE_5.8/Engine/Binaries/Mac/UnrealEditor-Cmd}"
mkdir "$lab"/{edit,packed,mapped}
for mode in mapped packed; do
    BLENDER_USER_RESOURCES="$lab/profile" "$blender" -b --factory-startup --disable-autoexec \
        "$copy" --python-exit-code 1 --python research/pilot/slice_build.py -- "$mode" "$lab" > "$lab/$mode-build.log" 2>&1
    cat "$lab/${mode}_build.json"
done
cmp "$lab/mapped_reference.json" "$lab/packed_reference.json"
shasum -a 256 -c "$lab/source.sha256"
cmp "$original" "$copy"
for mode in mapped packed; do
    cp research/Lab.uproject "$lab/$mode/"
    "$ue" "$lab/$mode/Lab.uproject" -run=pythonscript -script="$PWD/research/pilot/slice_check.py" \
        -nullrhi -unattended -nosound -nosplash -nop4 -NoShaderCompile -DisablePlugins=HoudiniEngine \
        -NoAnalytics -stdout > "$lab/$mode.log" 2>&1
    cat "$lab/$mode/results.json"
done
mkdir -p "$lab/motion/Config"
cp research/Lab.uproject "$lab/motion/"
for phase in update reopen; do
    PILOT_PHASE="$phase" "$ue" "$lab/motion/Lab.uproject" -run=pythonscript \
        -script="$PWD/research/pilot/slice_motion.py" -nullrhi -unattended -nosound -nosplash \
        -nop4 -NoShaderCompile -DisablePlugins=HoudiniEngine -NoAnalytics -stdout > "$lab/$phase.log" 2>&1
    cat "$lab/$phase.json"
done
cmp "$lab/update.json" "$lab/reopen.json"
python3 research/pilot/slice_report.py "$lab"
printf '%s\n' '[/Script/EngineSettings.GameMapsSettings]' \
    'EditorStartupMap=/Game/PilotSlice/Animatic.Animatic' > "$lab/motion/Config/DefaultEngine.ini"

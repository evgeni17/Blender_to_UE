#!/bin/bash
set -eu
cd "$(dirname "$0")/../.."
lab=$(mktemp -d "$PWD/blender_test/pilot.XXXXXX")
echo "$lab"
original="$PWD/blender_test/dmz_export.blend"
copy="$lab.blend"
test ! -e "$copy"
cp -n "$original" "$copy"
trap 'rm -f "$copy"' EXIT
cmp "$original" "$copy"
shasum -a 256 "$original" > "$lab/source.sha256"
blender="${B2UE_BLENDER:-/Applications/Blender.app/Contents/MacOS/Blender}"
BLENDER_USER_RESOURCES="$lab/profile" "$blender" -b --factory-startup --disable-autoexec \
    "$copy" --python-exit-code 1 --python research/pilot/cameras.py -- "$lab" > "$lab/blender.log" 2>&1
shasum -a 256 -c "$lab/source.sha256"
cmp "$original" "$copy"
ue="${B2UE_UNREAL:-/Users/Shared/Epic Games/UE_5.8/Engine/Binaries/Mac/UnrealEditor-Cmd}"
mkdir -p "$lab/project/Config"
cp research/Lab.uproject "$lab/project/"
for phase in import reopen; do
    PILOT_PHASE="$phase" "$ue" "$lab/project/Lab.uproject" -run=pythonscript \
        -script="$PWD/research/pilot/verify_cameras.py" -nullrhi -unattended -nosound -nosplash \
        -nop4 -NoShaderCompile -DisablePlugins=HoudiniEngine -NoAnalytics -stdout > "$lab/$phase.log" 2>&1
    cat "$lab/$phase.json"
done
cmp "$lab/import.json" "$lab/reopen.json"
printf '%s\n' '[/Script/EngineSettings.GameMapsSettings]' \
    'EditorStartupMap=/Game/Pilot/Animatic.Animatic' > "$lab/project/Config/DefaultEngine.ini"
editor="${B2UE_GAME_EDITOR:-/Users/Shared/Epic Games/UE_5.8/Engine/Binaries/Mac/UnrealEditor.app/Contents/MacOS/UnrealEditor}"
"$ue" "$lab/project/Lab.uproject" -run=pythonscript -script="$PWD/research/pilot/render_controls.py" \
    -nullrhi -unattended -nosound -nosplash -nop4 -NoShaderCompile -DisablePlugins=HoudiniEngine \
    -NoAnalytics -stdout > "$lab/setup.log" 2>&1
"$editor" "$lab/project/Lab.uproject" /Game/Pilot/Animatic -game \
    "-MoviePipelineConfig=$lab/project/Saved/MovieRenderPipeline/QueueManifest.utxt" \
    -RenderOffscreen -unattended -nosound -nosplash -nop4 -NoAnalytics -notexturestreaming \
    -DisablePlugins=HoudiniEngine -stdout \
    "-ExecCmds=r.MotionBlurQuality 0,r.DepthOfFieldQuality 0,r.BloomQuality 0,r.EyeAdaptationQuality 0" \
    > "$lab/render.log" 2>&1
python3 research/pilot/measure.py "$lab"

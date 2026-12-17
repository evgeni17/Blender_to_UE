#!/bin/bash
set -eu
cd "$(dirname "$0")/../.."
lab="$(mktemp -d /tmp/b2ue-flat-ue.XXXXXX)"
echo "$lab"
ue="${B2UE_UNREAL:-/Users/Shared/Epic Games/UE_5.8/Engine/Binaries/Mac/UnrealEditor-Cmd}"
editor="${B2UE_GAME_EDITOR:-/Users/Shared/Epic Games/UE_5.8/Engine/Binaries/Mac/UnrealEditor.app/Contents/MacOS/UnrealEditor}"
cp research/Lab.uproject geometry/flat_material.py research/flat/ue_setup.py "$lab/"
bash research/flat/run_colors.sh > "$lab/colors.log" 2>&1
source_dir="$(head -1 "$lab/colors.log")"
if [[ $# == 0 ]]; then
    cp "$source_dir/flat.usdc" "$lab/"
else
    cp "$1" "$lab/flat.usdc"
fi
blender="${B2UE_BLENDER:-/Applications/Blender.app/Contents/MacOS/Blender}"
BLENDER_USER_RESOURCES="$lab/profile" "$blender" -b --factory-startup --disable-autoexec "$source_dir/flat.blend" \
    --python-exit-code 1 --python research/flat/read_normals.py -- "$lab" > "$lab/normals.log" 2>&1
"$ue" "$lab/Lab.uproject" -run=pythonscript -script="$lab/ue_setup.py" \
    -unattended -nullrhi -nosound -nosplash -nop4 -NoShaderCompile -DisablePlugins=HoudiniEngine -NoAnalytics -stdout > "$lab/setup.log" 2>&1
"$editor" "$lab/Lab.uproject" /Game/Flat/Vertex -game \
    "-MoviePipelineConfig=$lab/Saved/MovieRenderPipeline/QueueManifest.utxt" \
    -RenderOffscreen -unattended -nosound -nosplash -nop4 -DisablePlugins=HoudiniEngine -NoAnalytics -notexturestreaming -stdout \
    "-ExecCmds=r.MotionBlurQuality 0,r.DepthOfFieldQuality 0,r.BloomQuality 0,r.AntiAliasingMethod 0,r.Tonemapper.GrainQuantization 0" \
    > "$lab/render.log" 2>&1
python3 research/flat/check_materials.py "$lab"
python3 research/flat/compare.py "$lab" research/flat

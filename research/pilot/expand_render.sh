#!/bin/bash
set -eu
lab="$1"
editor="${B2UE_GAME_EDITOR:-/Users/Shared/Epic Games/UE_5.8/Engine/Binaries/Mac/UnrealEditor.app/Contents/MacOS/UnrealEditor}"
manifest="$lab/user/Saved/MovieRenderPipeline/QueueManifest.utxt"
test -s "$manifest"
"$editor" "$lab/project/Lab.uproject" /Game/Expanded/Animatic -game -UserDir="$lab/user" \
    "-MoviePipelineConfig=$manifest" -RenderOffscreen -unattended -nosound -nosplash \
    -nop4 -NoAnalytics -notexturestreaming -DisablePlugins=HoudiniEngine -stdout \
    "-ExecCmds=r.MotionBlurQuality 0,r.DepthOfFieldQuality 0,r.BloomQuality 0,r.EyeAdaptationQuality 0" \
    > "$lab/render.log" 2>&1
for ((i=2019;i<=2435;i++)); do test -s "$lab/renders/$i.png"; done
ffmpeg -loglevel error -y -framerate 24 -start_number 2019 -i "$lab/renders/%04d.png" \
    -frames:v 417 -c:v libx264 -pix_fmt yuv420p -crf 16 "$lab/preview.mp4"
test "$(ffprobe -v error -select_streams v:0 -show_entries stream=nb_frames -of csv=p=0 "$lab/preview.mp4")" = 417

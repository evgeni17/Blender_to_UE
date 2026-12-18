#!/bin/bash
set -eu
lab="$1"
editor="${B2UE_GAME_EDITOR:-/Users/Shared/Epic Games/UE_5.8/Engine/Binaries/Mac/UnrealEditor.app/Contents/MacOS/UnrealEditor}"
"$editor" "$lab/project/Lab.uproject" /Game/Expanded/Animatic -game -UserDir="$lab/game" \
    -RenderOffscreen -unattended -nosound -nosplash -nop4 -NoAnalytics -DisablePlugins=HoudiniEngine \
    -windowed -ResX=1280 -ResY=540 -ForceRes -benchmark -fps=24 -benchmarkseconds=20 \
    -csvCaptureFrames=450 -stdout "-ExecCmds=r.VSync 0,t.MaxFPS 0,r.ScreenPercentage 100,r.GPUCsvStatsEnabled 1,r.MotionBlurQuality 0" \
    > "$lab/game.log" 2>&1

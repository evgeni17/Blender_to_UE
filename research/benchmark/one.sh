#!/bin/bash
set -eu
cd "$(dirname "$0")/../.."
p="$1/$2_$3_$4"
mkdir "$p"
cp research/Lab.uproject research/benchmark/probe.py "$p/"
ue="${B2UE_EDITOR:-/Users/Shared/Epic Games/UE_5.8/Engine/Binaries/Mac/UnrealEditor.app/Contents/MacOS/UnrealEditor}"
"$ue" "$p/Lab.uproject" -UserDir="$p/user" -ExecutePythonScript="$p/probe.py" -RenderOffscreen -unattended \
    -nosound -nosplash -nop4 -NoCrashDialog -DisablePlugins=HoudiniEngine -NoAnalytics -stdout > "$p/check.log" 2>&1
test -s "$p/probe.json" || { cat "$p/error.txt"; exit 1; }

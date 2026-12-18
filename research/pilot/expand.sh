#!/bin/bash
set -eu
cd "$(dirname "$0")/../.."
lab=$(mktemp -d "$PWD/blender_test/expand.XXXXXX")
echo "$lab"
editor="${B2UE_GAME_EDITOR:-/Users/Shared/Epic Games/UE_5.8/Engine/Binaries/Mac/UnrealEditor.app/Contents/MacOS/UnrealEditor}"
blender="${B2UE_BLENDER:-/Applications/Blender.app/Contents/MacOS/Blender}"
for step in build skin reference; do
    bash research/pilot/expand_blender.sh "$lab" "research/pilot/expand_$step.py"
    echo "$step $SECONDS" >> "$lab/elapsed.txt"
done
mkdir -p "$lab/project/Content/Expanded/Source" "$lab/project/Config"
cp "$lab"/usd/* "$lab/project/Content/Expanded/Source/"
python3 - "$lab/project/Lab.uproject" <<'PY'
import json, sys
from pathlib import Path
project = json.loads(Path("research/Lab.uproject").read_text())
project["Plugins"].extend(dict(Name=name,Enabled=True) for name in ("AlembicImporter","GeometryCache"))
Path(sys.argv[1]).write_text(json.dumps(project))
PY
run_pilot_editor() {
    local step="$1"
    local userdir
    userdir="$lab/user"
    if test "$step" = profile; then userdir="$lab/verify"; fi
    "$editor" "$lab/project/Lab.uproject" -UserDir="$userdir" \
        -ExecutePythonScript="$PWD/research/pilot/expand_$step.py" -RenderOffscreen \
        -unattended -nosound -nosplash -nop4 -NoCrashDialog -DisablePlugins=HoudiniEngine \
        -NoAnalytics -stdout > "$lab/$step.log" 2>&1
    test -s "$lab/$step.json"
    if test "$step" = cache; then test -s "$lab/look.json"; fi
    echo "$step $SECONDS" >> "$lab/elapsed.txt"
}
for step in scene cache profile play environment; do
    run_pilot_editor "$step"
done
"$blender" -b --factory-startup --disable-autoexec --python-exit-code 1 \
    --python research/pilot/expand_bind.py \
    --python research/pilot/expand_abc.py \
    --python research/pilot/expand_measure.py -- "$lab"
cat > "$lab/project/Config/DefaultUSDCore.ini" <<'INI'
[/Script/USDClasses.UsdProjectSettings]
ReferenceDisplayColorTwoSidedMaterial=/Game/Expanded/Preview/M_World.M_World
ReferenceDisplayColorMaterial=/Game/Expanded/Preview/M_World.M_World
INI
run_pilot_editor studio
bash research/pilot/expand_render.sh "$lab"
echo "render $SECONDS" >> "$lab/elapsed.txt"
bash research/pilot/expand_game.sh "$lab"
python3 research/pilot/expand_stats.py "$lab"
echo "game $SECONDS" >> "$lab/elapsed.txt"
printf '\n%s\n' '[/Script/EngineSettings.GameMapsSettings]' \
    'EditorStartupMap=/Game/Expanded/Animatic.Animatic' >> "$lab/project/Config/DefaultEngine.ini"

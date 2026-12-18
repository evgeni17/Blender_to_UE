#!/bin/bash
set -eu
cd "$(dirname "$0")/../.."
lab="$(mktemp -d /tmp/b2ue-combined.XXXXXX)"
echo "$lab"
blender="${B2UE_BLENDER:-/Applications/Blender.app/Contents/MacOS/Blender}"
ue="${B2UE_UNREAL:-/Users/Shared/Epic Games/UE_5.8/Engine/Binaries/Mac/UnrealEditor-Cmd}"
BLENDER_USER_RESOURCES="$lab/profile" "$blender" -b --factory-startup --disable-autoexec \
    --python-exit-code 1 --python research/combined/build.py -- "$lab" > "$lab/build.log" 2>&1
mkdir "$lab/skin"
BLENDER_USER_RESOURCES="$lab/profile" "$blender" -b --factory-startup --disable-autoexec \
    --python-exit-code 1 --python research/skin/build.py -- "$lab/skin" > "$lab/skin.log" 2>&1
for name in original relocated; do
    project="$lab/$name"
    mkdir -p "$project"/{geometry,research,camera}
    cp research/combined/{check,editorial}.py "$project/"
    cp research/camera_import_probe.py "$project/research/"
    cp camera/{import_unreal,package_validation,timing}.py "$project/camera/"
    cp geometry/{import_unreal,import_skin}.py "$project/geometry/"
    export B2UE_RELOCATED=0
    if [[ "$name" == relocated ]]; then
        mv "$lab/original" "$lab/archived"
        unzip -q "$lab/Combined_UE58.zip" -d "$project"
        mv "$lab/publication" "$lab/offline"
        export B2UE_RELOCATED=1
    else
        cp research/Lab.uproject "$project/"
    fi
    "$ue" "$project/Lab.uproject" -run=pythonscript -script="$project/check.py" -nullrhi -unattended \
        -nosound -nosplash -nop4 -NoShaderCompile -DisablePlugins=HoudiniEngine -NoAnalytics -stdout > "$project/check.log" 2>&1
    cat "$project/results.json"
    if [[ "$name" == original ]]; then
        python3 research/combined/revisions.py "$lab" "$ue"
        mkdir -p "$project/Config"
        printf '%s\n' '[/Script/EngineSettings.GameMapsSettings]' \
            'EditorStartupMap=/Game/Animatics/Combined/Animatic.Animatic' > "$project/Config/DefaultEngine.ini"
        (cd "$project" && zip -qr "$lab/Combined_UE58.zip" Lab.uproject Config/DefaultEngine.ini Content/Animatics/Combined)
    fi
done
cmp "$lab/archived/results.json" "$lab/relocated/results.json"
for phase in update reopen; do
    B2UE_PHASE="$phase" "$ue" "$project/Lab.uproject" -run=pythonscript \
        -script="$PWD/research/combined/reimport.py" -nullrhi -unattended -nosound -nosplash \
        -nop4 -NoShaderCompile -DisablePlugins=HoudiniEngine -NoAnalytics -stdout > "$project/$phase.log" 2>&1
    cat "$project/$phase.json"
done
cmp "$project/update.json" "$project/reopen.json"

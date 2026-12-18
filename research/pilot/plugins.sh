#!/bin/bash
# Run only against the approved pilot revision and its existing reference.
set -eu
cd "$(dirname "$0")/../.."
source_file="${1:?Pass the original pilot blend file}"
reference="${2:?Pass the reference run directory}"
test -f "$reference/dynamic.json"
test -f "$source_file"
lab=$(mktemp -d "$PWD/blender_test/plugin.XXXXXX")
echo "$lab"
copy="$(dirname "$source_file")/$(basename "$lab").blend"
test ! -e "$copy"
shasum -a 256 "$source_file" > "$lab/source.sha256"
cp -n "$source_file" "$copy"
cmp "$source_file" "$copy"
blender="${B2UE_BLENDER:-/Applications/Blender.app/Contents/MacOS/Blender}"
editor="${B2UE_GAME_EDITOR:-/Users/Shared/Epic Games/UE_5.8/Engine/Binaries/Mac/UnrealEditor.app/Contents/MacOS/UnrealEditor}"
python3 addon/build.py
python3 unreal/build.py
export BLENDER_USER_RESOURCES="$lab/profile"
"$blender" -b --factory-startup --command extension install-file -r user_default -e "$PWD/dist/b2ue_cameras.zip" > "$lab/install.log" 2>&1
"$blender" -b --factory-startup --disable-autoexec --addons bl_ext.user_default.b2ue_cameras "$copy" \
    --python-exit-code 1 --python research/pilot/plugin_publish.py -- "$lab" "$reference" > "$lab/pub.log" 2>&1
shasum -a 256 -c "$lab/source.sha256"
cp "$reference"/{skin_reference,cache_reference}.json "$lab/"
ln -s publication/cameras.json "$lab/cameras.json"
ln -s publication/Motion/Deform.abc "$lab/Complex.abc"
mkdir -p "$lab/project/Config"
cp research/Lab.uproject "$lab/project/"
unzip -q dist/B2UE.zip -d "$lab/project/Plugins"
run_editor() {
    "$editor" "$lab/project/Lab.uproject" -UserDir="$lab/$1" -ExecutePythonScript="$PWD/research/pilot/$2.py" \
        -RenderOffscreen -unattended -nosound -nosplash -nop4 -NoCrashDialog -DisablePlugins=HoudiniEngine \
        -NoAnalytics "-ini:EditorSettings:[/Script/UnrealEd.AnalyticsPrivacySettings]:bSendUsageData=False" \
        -stdout > "$lab/$2.log" 2>&1
    test -s "$lab/$3.json"
}
"$blender" -b --factory-startup --disable-autoexec --python-exit-code 1 \
    --python research/pilot/plugin_compare.py -- "$lab" "$reference"
run_editor user plugin_import import
printf '\n%s\n' '[/Script/EngineSettings.GameMapsSettings]' \
    'EditorStartupMap=/Game/Expanded/Animatic.Animatic' >> "$lab/project/Config/DefaultEngine.ini"
run_editor verify expand_profile profile
"$blender" -b --factory-startup --disable-autoexec --python-exit-code 1 \
    --python research/pilot/expand_abc.py --python research/pilot/expand_measure.py -- "$lab"
bash research/pilot/expand_render.sh "$lab" 0
bash research/pilot/expand_game.sh "$lab"
python3 research/pilot/expand_stats.py "$lab"
ffmpeg -v error -start_number 2019 -i "$reference/renders/%04d.png" -start_number 0 -i "$lab/renders/%04d.png" \
    -filter_complex "[0:v]format=yuv444p[a];[1:v]format=yuv444p[b];[a][b]ssim=stats_file=$lab/ssim.log" \
    -frames:v 417 -f null -
test "$(wc -l < "$lab/ssim.log")" -eq 417
ffmpeg -v error -start_number 2019 -i "$reference/renders/%04d.png" -start_number 0 -i "$lab/renders/%04d.png" \
    -filter_complex "[0:v][1:v]hstack,select='eq(n,34)+eq(n,69)+eq(n,213)+eq(n,309)+eq(n,351)+eq(n,357)',scale=904:-1,tile=1x6" \
    -frames:v 1 -q:v 2 "$lab/pairs.jpg"

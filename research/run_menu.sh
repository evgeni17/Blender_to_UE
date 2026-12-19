#!/bin/bash
set -eu
cd "$(dirname "$0")/.."
lab="$(mktemp -d /tmp/b2ue-menu.XXXXXX)"
echo "$lab"
blender="${B2UE_BLENDER:-/Applications/Blender.app/Contents/MacOS/Blender}"
editor="${B2UE_EDITOR:-/Users/Shared/Epic Games/UE_5.8/Engine/Binaries/Mac/UnrealEditor.app/Contents/MacOS/UnrealEditor}"
python3 addon/build.py
python3 unreal/build.py
export BLENDER_USER_RESOURCES="$lab/profile"
"$blender" -b --factory-startup --command extension install-file -r user_default -e "$PWD/dist/b2ue_cameras.zip" > "$lab/install.log" 2>&1
"$blender" -b --disable-autoexec --python-exit-code 1 --python research/addon_probe.py -- "$lab" > "$lab/blender.log" 2>&1
"$blender" -b --disable-autoexec --python-exit-code 1 --python research/motion_probe.py -- "$lab" > "$lab/motion.log" 2>&1
"$blender" -b --disable-autoexec --python-exit-code 1 --python research/scenes_probe.py -- "$lab" > "$lab/scenes.log" 2>&1
echo '{"FileVersion":3,"EngineAssociation":"5.8"}' > "$lab/Lab.uproject"
unzip -q dist/B2UE.zip -d "$lab/Plugins"
"$editor" "$lab/Lab.uproject" -UserDir="$lab/user" -ExecutePythonScript="$PWD/research/menu_probe.py" \
    -unattended -RenderOffscreen -nosound -nosplash -nop4 -NoAnalytics -NoCrashDialog \
    "-ini:EditorSettings:[/Script/UnrealEd.AnalyticsPrivacySettings]:bSendUsageData=False" -stdout > "$lab/ue.log" 2>&1
test -s "$lab/Content/AddonTest/Animatic.umap"
test -s "$lab/Content/AddonTest/LS_Animatic.uasset"
cat "$lab/passed.txt"
cat "$lab/animated.txt"
cat "$lab/world.txt"
cat "$lab/multi.txt"
# The verifier reads deformed vertices via Geometry Script. The importer ran without it.
echo '{"FileVersion":3,"EngineAssociation":"5.8","Plugins":[{"Name":"GeometryScripting","Enabled":true}]}' > "$lab/Lab.uproject"
"$editor" "$lab/Lab.uproject" -UserDir="$lab/user" -ExecutePythonScript="$PWD/research/motion_reopen.py" \
    -unattended -RenderOffscreen -nosound -nosplash -nop4 -NoAnalytics -NoCrashDialog \
    "-ini:EditorSettings:[/Script/UnrealEd.AnalyticsPrivacySettings]:bSendUsageData=False" -stdout > "$lab/reopen.log" 2>&1
cat "$lab/reopen.txt"

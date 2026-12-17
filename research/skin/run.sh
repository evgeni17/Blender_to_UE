#!/bin/bash
set -eu
cd "$(dirname "$0")/../.."
lab="$(mktemp -d /tmp/b2ue-skin.XXXXXX)"
echo "$lab"
mkdir "$lab/geometry"
cp geometry/import_skin.py "$lab/geometry/"
cp research/Lab.uproject research/skin/check.py "$lab/"
python3 -c 'import json,sys;p=sys.argv[1];d=json.load(open(p));d["Plugins"].extend(dict(Name=n,Enabled=True) for n in ("AlembicImporter","GeometryCache"));open(p,"w").write(json.dumps(d))' "$lab/Lab.uproject"
blender="${B2UE_BLENDER:-/Applications/Blender.app/Contents/MacOS/Blender}"
ue="${B2UE_EDITOR:-/Users/Shared/Epic Games/UE_5.8/Engine/Binaries/Mac/UnrealEditor.app/Contents/MacOS/UnrealEditor}"
BLENDER_USER_RESOURCES="$lab/profile" "$blender" -b --factory-startup --disable-autoexec \
    --python-exit-code 1 --python research/skin/build.py -- "$lab" > "$lab/build.log" 2>&1
"$ue" "$lab/Lab.uproject" -UserDir="$lab/user" -ExecutePythonScript="$lab/check.py" -RenderOffscreen -unattended \
    -nosound -nosplash -nop4 -NoCrashDialog -DisablePlugins=HoudiniEngine -NoAnalytics -stdout > "$lab/check.log" 2>&1
python3 research/skin/compare.py "$lab"
mkdir -p "$lab/Config" "$lab/reopened"
printf '%s\n' '[/Script/EngineSettings.GameMapsSettings]' 'EditorStartupMap=/Game/TestSkin/BendMap.BendMap' > "$lab/Config/DefaultEngine.ini"
(cd "$lab" && zip -qr Skin_UE58.zip Lab.uproject Config/DefaultEngine.ini Content/TestSkin Content/Cache skin.blend Strip.fbx Bend.abc Copies.abc)
unzip -q "$lab/Skin_UE58.zip" -d "$lab/reopened"
copy="$lab/reopened"
cp -R "$lab/geometry" "$lab/check.py" "$lab/reference.json" "$copy/"
REOPEN=1 "$ue" "$copy/Lab.uproject" -UserDir="$copy/user" -ExecutePythonScript="$copy/check.py" -RenderOffscreen -unattended \
    -nosound -nosplash -nop4 -NoCrashDialog -DisablePlugins=HoudiniEngine -NoAnalytics -stdout > "$copy/check.log" 2>&1
python3 research/skin/compare.py "$copy"
cmp "$lab/results.json" "$copy/results.json"

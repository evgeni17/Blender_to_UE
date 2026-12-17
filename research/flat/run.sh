#!/bin/bash
set -eu
cd "$(dirname "$0")"
lab="$(mktemp -d /tmp/b2ue-flat.XXXXXX)"
echo "$lab"
export BLENDER_USER_RESOURCES="$lab/profile"
"${B2UE_BLENDER:-/Applications/Blender.app/Contents/MacOS/Blender}" -b --factory-startup --disable-autoexec \
  --python-exit-code 1 --python build.py -- "$lab"
python3 verify.py "$lab"

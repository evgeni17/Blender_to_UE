"""Offline publication for a closed, content-only UE project."""
import argparse
import ctypes
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

FILES = {"full": ("cameras.json", "geometry.usdc"), "geometry": ("geometry.usdc",),
         "cameras": ("cameras.json",)}
WORKER = Path(__file__).with_name("revision_worker.py").resolve()


def digest(path):
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def inventory(root):
    files = {}
    if root.is_symlink():
        raise ValueError(f"Unexpected symlink: {root}")
    for path in root.rglob("*"):
        if path.is_symlink():
            raise ValueError(f"Unexpected symlink: {path}")
        if path.is_file():
            files[path.relative_to(root)] = digest(path)
    return files


def exchange(a, b):
    # Both names remain usable even if the caller is interrupted during the swap.
    libc = ctypes.CDLL(None, use_errno=True)
    if sys.platform == "darwin":
        result = libc.renamex_np(os.fsencode(a), os.fsencode(b), 2)  # RENAME_SWAP
    elif sys.platform == "linux":
        result = libc.renameat2(-100, os.fsencode(a), -100, os.fsencode(b), 2)
    else:
        raise RuntimeError("Directory exchange requires macOS or Linux")
    if result:
        error = ctypes.get_errno()
        raise OSError(error, os.strerror(error))


def check_bundle(root, folder, expected):
    state = json.loads((root / "Source/publication.json").read_text())
    if state["folder"] != folder or state["sha256"] != expected or not state["placements"]:
        raise ValueError("Invalid publication manifest")
    for name, value in expected.items():
        if digest(root / "Source" / name) != value:
            raise ValueError(f"Incorrect source hash: {name}")
    required = ["Animatic.umap", "LS_Animatic.uasset"]
    package = json.loads((root / "Source/cameras.json").read_text())
    if package["scene_id"] != state["scene_id"]:
        raise ValueError("Scene mismatch")
    for shot in package["shots"]:
        record = state["editorial"]["shots"][shot["id"]]
        if record["camera"] != shot["camera_id"]:
            raise ValueError("Camera mismatch")
        path = record["path"]
        if not path.startswith(folder + "/shots/") or ".." in path or len(record["layers"]) != 3:
            raise ValueError("Unexpected shot path or layer count")
        shot_path = Path(path[len(folder)+1:])
        required.append(shot_path.with_suffix(".uasset"))
        for department in ("Animation", "Light", "VFX"):
            required.append(shot_path.parent / "sub" / f"{department}_{shot_path.name}.uasset")
    for name in required:
        if not (root / name).is_file() or not (root / name).stat().st_size:
            raise ValueError(f"Missing asset: {name}")
    return state


def restore(project, folder, previous):
    """Swap a saved publication with the active one in a closed project."""
    base = Path(project).resolve(strict=True).parent
    previous = Path(previous).resolve(strict=True)
    if (previous.name != "bundle" or previous.parent.parent != base / "Saved/B2UE"
            or not re.fullmatch(r"/Game(?:/[A-Za-z0-9_]+)+", folder)):
        raise ValueError("Invalid backup or content path")
    active = base / "Content" / folder[6:]
    if active.resolve() != active:
        raise ValueError("Unexpected symlink")
    owners = set()
    for root in (active, previous):
        inventory(root)
        state = check_bundle(root, folder, {n: digest(root / "Source" / n) for n in FILES["full"]})
        owners.add((state["scene_id"], state["owner"]))
    if len(owners) != 1:
        raise ValueError("Different publication owners")
    exchange(previous, active)


def publish(project, folder, source, editor, mode="full"):
    project = Path(project).resolve(strict=True)
    if project.suffix != ".uproject" or not re.fullmatch(r"/Game(?:/[A-Za-z0-9_]+)+", folder):
        raise ValueError("Expected a .uproject file and a /Game folder")
    base = project.parent
    if (base / "Plugins").exists() or json.loads(project.read_text(encoding="utf-8-sig")).get("Modules"):
        raise ValueError("Use a content-only project without project-local plugins")
    relative = Path("Content") / folder[6:]
    active = base / relative
    if active.resolve() != active:
        raise ValueError("Publication path must not use symlinks")
    before = inventory(active)
    existing = active.exists()
    if existing:
        expected = {name: digest(active / "Source" / name) for name in FILES["full"]}
        old = check_bundle(active, folder, expected)
    elif mode != "full":
        raise ValueError("First publication requires full mode")
    else:
        expected = {}
    history = base / "Saved/B2UE"
    history.mkdir(parents=True, exist_ok=True)
    revision = Path(tempfile.mkdtemp(prefix="rev-", dir=history))
    incoming = revision / "input"
    incoming.mkdir()
    for name in FILES[mode]:
        shutil.copyfile(Path(source) / name, incoming / name)
        expected[name] = digest(incoming / name)
    with tempfile.TemporaryDirectory(dir=revision) as tmp:
        work = Path(tmp)
        shutil.copy2(project, work / project.name)
        for part in ("Content", "Config"):
            if (base / part).exists():
                shutil.copytree(base / part, work / part)
        staged = work / relative
        if inventory(staged) != before:
            raise RuntimeError("Publication changed during copy")
        log = revision / "import.log"
        env = dict(os.environ, B2UE_INPUT=str(incoming), B2UE_FOLDER=folder, B2UE_MODE=mode)
        with log.open("wb") as stream:
            result = subprocess.run([str(editor), str(work / project.name), "-run=pythonscript",
                                     f"-script={WORKER}", "-nullrhi", "-unattended", "-nosound",
                                     "-nosplash", "-nop4", "-NoShaderCompile", "-NoAnalytics",
                                     "-DisablePlugins=HoudiniEngine", "-stdout"],
                                    env=env, stdout=stream, stderr=subprocess.STDOUT)
        if result.returncode or not (work / "verified").is_file():
            raise RuntimeError(f"Import failed, active files unchanged. See {log}")
        state = check_bundle(staged, folder, expected)
        if existing and (state["owner"], state["scene_id"]) != (old["owner"], old["scene_id"]):
            raise ValueError("Publication owner changed")
        after = inventory(staged)
        if before.keys() - after.keys():
            raise RuntimeError("Missing files in staged publication")
        if active.exists() != existing or inventory(active) != before:
            raise RuntimeError("Active publication changed during import")
        if after == before:
            return None
        # The previous revision must survive cleanup of the scratch project.
        previous = revision / "bundle"
        staged.rename(previous)
        if existing:
            exchange(previous, active)
            return previous
        active.parent.mkdir(parents=True, exist_ok=True)
        previous.rename(active)
        return None


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project")
    parser.add_argument("folder")
    parser.add_argument("source")
    parser.add_argument("--editor")
    parser.add_argument("--restore", action="store_true")
    parser.add_argument("--mode", choices=FILES, default="full")
    args = parser.parse_args()
    if args.restore:
        restore(args.project, args.folder, args.source)
    elif args.editor:
        print("Previous bundle:", publish(args.project, args.folder, args.source, args.editor, args.mode))
    else:
        parser.error("--editor is required for publication")

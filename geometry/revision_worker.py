"""Executed only inside an isolated Unreal commandlet."""
import os
from pathlib import Path
import sys
import unreal as u

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from geometry.import_unreal import import_bundle


def run():
    work = Path(u.Paths.convert_relative_path_to_full(u.Paths.project_dir())).resolve()
    incoming = Path(os.environ["B2UE_INPUT"]).resolve()
    if incoming != work.parent / "input" or not incoming.is_dir():
        raise RuntimeError("Expected isolated project")
    folder = os.environ["B2UE_FOLDER"]
    world, sequence = import_bundle(incoming, folder, mode=os.environ["B2UE_MODE"])
    if import_bundle(work / "Content" / folder[6:] / "Source", folder) != (world, sequence):
        raise RuntimeError("Failed to verify saved publication")
    (work / "verified").write_text("ok")


if __name__ == "__main__":
    run()

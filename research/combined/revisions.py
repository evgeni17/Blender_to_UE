"""Exercise the offline publisher on the combined fixture between UE sessions."""
import json
from pathlib import Path
import shutil
import sys
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from geometry import revision

lab = Path(sys.argv[1])
project = lab / "original/Lab.uproject"
folder = "/Game/Animatics/Combined"
active = project.parent / "Content" / folder[6:]
before = revision.inventory(active)
incoming = lab / "update"
incoming.mkdir()
shutil.copy2(lab / "publication/cameras.json", incoming)
shutil.copy2(lab / "move/geometry.usdc", incoming)
args = project, folder, incoming, sys.argv[2]
with patch.object(revision, "WORKER", Path(__file__).resolve().with_name("fail_worker.py")):
    try:
        revision.publish(*args)
    except RuntimeError as error:
        log = Path(str(error).split("See ")[-1])
        assert "Injected failure after USD attachment" in log.read_text(errors="replace"), error
    else:
        raise AssertionError("Expected failed commandlet")
assert revision.inventory(active) == before
previous = revision.publish(*args)
assert revision.inventory(previous) == before
state = json.loads((active / "Source/publication.json").read_text())
assert state["sha256"] == {p.name: revision.digest(p) for p in incoming.iterdir()}
assert revision.inventory(active) != before
revision.restore(project, folder, previous)
assert revision.inventory(active) == before
print("Verified failed import, publication and rollback:", len(before), "files")

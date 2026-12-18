"""Inject an exception after camera saves and stage attachment, before map save."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from geometry import import_unreal, revision_worker

attach = import_unreal.attach


def fail(*args):
    attach(*args)
    raise RuntimeError("Injected failure after USD attachment")


import_unreal.attach = fail
revision_worker.run()

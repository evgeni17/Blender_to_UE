"""Aggregate the local inventory without publishing asset names or paths."""
from collections import Counter
import json
from pathlib import Path
import sys


def summarize(data):
    objects = data["objects"]
    meshes = data["meshes"]
    active = data["scenes"][data["active_scene"]]

    def stats(names):
        rows = [objects[n] for n in names]
        rigs = [o["animation"] for o in rows if o["type"] == "ARMATURE"]
        return dict(objects=len(rows), types=Counter(o["type"] for o in rows),
                    pose_actions=sum(bool(a.get("pose_channels")) for a in rigs),
                    nla_rigs=sum(bool(a.get("nla")) for a in rigs),
                    modifiers=Counter(m["type"] for o in rows for m in o["modifiers"]),
                    lights=Counter(o["kind"] for o in rows if o["type"] == "LIGHT"))

    def counts(refs):
        return dict(mesh_objects=sum(refs.values()), unique_meshes=len(refs),
                    unique_faces=sum(meshes[m]["faces"] for m in refs),
                    faces_by_object=sum(meshes[m]["faces"]*count for m, count in refs.items()))

    scenes = []
    for scene in [active] + [s for s in data["scenes"].values() if s is not active]:
        markers = scene["markers"]
        assert not scene["camera"] or scene["camera"] in scene["objects"]
        assert all(m["camera"] in scene["objects"] for m in markers)
        scenes.append(dict(start=scene["start"], end=scene["end"], current=scene["current"],
                           fps=scene["fps"][0]/scene["fps"][1], resolution=scene["resolution"],
                           camera=bool(scene["camera"]), markers=len(markers),
                           vse_strips=len(scene["vse"] or []), roots=len(scene["root"]["children"]),
                           layers=len(scene["layers"]), **stats(scene["objects"]),
                           **counts(scene["root"]["meshes"])))
    layer = active["layers"][data["active_layer"]]
    colors = Counter((c["name"], c["domain"], c["type"])
                     for mesh in meshes.values() for c in mesh["colors"])
    assert {key[0] for key in colors} <= {"Color", "Attribute"}, "Review color names before sharing"
    groups = [g for g in data["groups"].values() if g["type"] == "GEOMETRY"]
    heavy = sorted((counts(c["meshes"]) for c in data["collections"].values()),
                   key=lambda row: row["faces_by_object"], reverse=True)
    libraries = data["libraries"].values()
    cuts = [m["frame"] for m in active["markers"] if active["start"] < m["frame"] <= active["end"]]
    prior = [m for m in active["markers"] if m["frame"] <= active["start"]]
    assert prior[-1]["camera"] == active["camera"] and active["current"] < cuts[0]
    return dict(blender=data["blender"], active_first=scenes, cuts=cuts,
                first_marker=prior[-1]["frame"], excluded_roots=len(layer["excluded"]),
                active_layer=stats(layer["objects"]), visible=stats(data["viewport_visible"]),
                workbench=active["workbench"], transform=active["transform"],
                saved_views=[{k:v for k,v in view.items() if k != "screen"}
                             for view in data["views"] if view["screen"] == data["screen"]],
                libraries=[{k:v for k,v in lib.items() if k not in ("path", "parent")} for lib in libraries],
                library_paths=len({lib["path"] for lib in libraries}),
                collections=len(data["collections"]), largest_collections=heavy[:3],
                file=stats(objects), armature_data=data["armatures"], actions=data["actions"],
                instances=Counter(o["instance"] for o in objects.values()),
                geometry_groups=groups, particles=data["particles"], caches=data["caches"],
                meshes=len(meshes), shapes=sum(m["shape_keys"] for m in meshes.values()),
                mesh_totals={key:sum(m[key] for m in meshes.values())
                             for key in ("vertices", "edges", "faces", "corners")},
                max_faces=max(m["faces"] for m in meshes.values()),
                colored_meshes=sum(bool(m["colors"]) for m in meshes.values()),
                attributes=[dict(name=n, domain=d, type=t, count=count)
                            for (n,d,t),count in sorted(colors.items())])


if __name__ == "__main__":
    result = summarize(json.loads(Path(sys.argv[1]).read_text()))
    print(json.dumps(result, indent=2, sort_keys=True))

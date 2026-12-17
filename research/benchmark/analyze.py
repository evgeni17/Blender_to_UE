"""Summarize fresh editor processes and retain the sampled frame series for review."""
from collections import Counter
import csv
import json
import math
from pathlib import Path
from statistics import median
import sys


def percentile(values, p):
    return sorted(values)[math.ceil(len(values)*p)-1]


def inspect(root):
    row = json.loads((root / "probe.json").read_text())
    mode, count, run = row["mode"], row["count"], row["run"]
    assert root.name == f"{mode}_{count}_{run}"
    assert row["components"] == (1 if mode == "packed" else count)
    folder = root / "user/Saved/Profiling"
    profile, = (folder / "CSV").glob("*.csv")
    with profile.open(encoding="utf-8-sig") as file:
        frames = list(csv.DictReader(file))[:200]
    # Drop profile startup and shutdown. Timing excludes mesh-stat readbacks.
    samples = frames[10:190]
    times = [float(f["FrameTime"]) for f in samples]
    assert len(times) == 180 and min(times) > 0
    base = [float(f["GPU/Basepass"]) for f in samples]
    assert sum(x > 0 for x in base) >= 170, (root, base)
    row["min_gpu_instances"] = min(int(f["GPUSceneInstanceCount"]) for f in samples)
    assert row["min_gpu_instances"] >= count, root
    row["max_rhi_draws"] = max(int(f["RHI/DrawCalls"]) for f in samples)
    ticks = row.pop("tick_ms")
    assert len(ticks) == 180 and abs(median(times) - median(ticks)) < 1
    row.update(median_ms=median(times), p95_ms=percentile(times,.95),
               over_budget=sum(t>1000/24 for t in times), basepass_ms=median(base),
               tick_median_ms=median(ticks), rss_delta_mib=row["final_mib"]-row["baseline_mib"])
    row["usd_bytes"] = (root.parent / f"{mode}_{count}_1.usdc").stat().st_size
    draws = {}
    for view in (0,45,135):
        path, = folder.glob(f"MeshDrawCommandStats-View{view}-*.csv")
        with path.open(encoding="utf-8-sig") as file:
            entries = list(csv.DictReader(file))
        assert entries
        totals = Counter()
        for entry in entries:
            assert entry["ResourceName"] == ("SM_Mesh" if mode == "packed" else "SM_Tile")
            totals[entry["Pass"]] += int(entry["VisibleInstances"])
        assert 0 < totals["BasePass"] == totals["DepthPass"] <= count, (root,view,totals)
        if view == 0:
            assert totals["BasePass"] == count, (root, totals)
        draws[view] = dict(commands=dict(Counter(e["Pass"] for e in entries)), visible=dict(totals))
    row["mesh_draws"] = draws
    log = (root / "check.log").read_text(errors="replace")
    row["ism_stat_warning"] = "DrawData.VisibleInstanceCount <= DrawData.TotalInstanceCount" in log
    row["startup_errors"] = log.count("LogAutomationTest: Error: Condition failed")
    row = {k:round(v,5) if isinstance(v,float) else v for k,v in row.items()}
    return row, times, base


def summarize(rows):
    assert len({tuple(row["size"]) for row in rows}) == 1
    summary = []
    for count in (1000,10000):
        views = [r["mesh_draws"] for r in rows if r["count"] == count]
        for view in (0,45,135):
            assert len({v[view]["visible"]["BasePass"] for v in views}) == 1, (count,view)
    for count in (1000,10000):
        for mode in ("mapped","packed"):
            runs = [r for r in rows if r["mode"] == mode and r["count"] == count]
            assert {r["run"] for r in runs} == {"1","2","3"} and len(runs) == 3
            stats = {key:median(r[key] for r in runs) for key in
                     ("open_ms","update_ms","final_mib","rss_delta_mib","median_ms","p95_ms","basepass_ms")}
            summary.append(dict(mode=mode,count=count,**stats,worst_p95_ms=max(r["p95_ms"] for r in runs),
                                over_budget=sum(r["over_budget"] for r in runs)))
    return summary


if __name__ == "__main__":
    lab = Path(sys.argv[1])
    rows = []
    with (lab / "frames.csv").open("w", newline="") as file:
        writer = csv.writer(file, lineterminator="\n")
        writer.writerow(["mode","count","run","index","frame_ms","gpu_basepass_ms"])
        for n in (1,2,3):
            for count in (1000,10000):
                for mode in ("mapped","packed"):
                    row, times, base = inspect(lab / f"{mode}_{count}_{n}")
                    rows.append(row)
                    writer.writerows([mode,count,n,i,t,base[i]] for i,t in enumerate(times))
    summary = summarize(rows)
    (lab / "results.json").write_text(json.dumps(dict(summary=summary,runs=rows),indent=2)+"\n")
    print(json.dumps(summary,indent=2))

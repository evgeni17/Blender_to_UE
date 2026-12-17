#!/bin/bash
set -eu
cd "$(dirname "$0")/../.."
lab="${1:-$(bash research/benchmark/build.sh)}"
echo "$lab"
for n in 1 2 3; do
    modes="packed mapped"
    if [[ $n == 2 ]]; then modes="mapped packed"; fi
    for count in 1000 10000; do
        for mode in $modes; do
            if [[ -s "$lab/${mode}_${count}_${n}/probe.json" ]]; then continue; fi
            echo "$(date +%T) $mode $count $n"
            bash research/benchmark/one.sh "$lab" "$mode" "$count" "$n"
        done
    done
done
python3 research/benchmark/analyze.py "$lab"

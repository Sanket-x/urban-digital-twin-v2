#!/usr/bin/env bash
# waits for the running v2 experiment chain, then runs the remaining v2 work
cd "D:/Projectss/urban-digital-twin"
OUT="$1"
until grep -q "=== policies" "$OUT" && [ "$(grep -c 'done in' "$OUT")" -ge 5 ]; do sleep 20; done
PY=.venv/Scripts/python.exe
$PY -c "import sqlite3; c=sqlite3.connect('experiments/registry.sqlite'); c.execute(\"delete from experiment_runs where experiment='E5-ambulance'\"); c.commit()"
for e in ambulance weather playbook multi-horizon sensors; do
  echo "=== $e"; $PY cli.py experiment $e --workers 10 2>&1 | grep -v -E "rtree|RuntimeWarning|nanmean" | tail -40
done
for f in ambulance_corridor monsoon_evening_mixed expo_fair_mixed; do
  echo "=== showcase $f"; $PY cli.py run --scenario-json scenarios/showcase/$f.json --trajectories --source showcase 2>&1 | grep -E '"(run_id|status|error|total_delay_veh_h|ambulance_travel_time_s|vehicles_loaded)"'
done
echo "QUEUE DONE"
